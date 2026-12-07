#!/usr/bin/env python3
"""capsula.api.main (MVP)

API mínima para demo local (stateless).

Regras:
- A API é apenas adaptador HTTP ("garçom").
- Toda a lógica de materialização vive em `capsula.services.materializer`.
- Não toca no core (engine/bridge) nem importa `capsula.network` como pacote.

Rodar:
  source .venv/bin/activate
  python -m uvicorn capsula.api.main:app --reload --port 8000
"""

from __future__ import annotations

import json
import mimetypes
import os
import tempfile
from pathlib import Path
from typing import Any

from fastapi import FastAPI, HTTPException, UploadFile, File, Form, Request, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
from fastapi.background import BackgroundTasks
from fastapi.responses import FileResponse


# ==========================================================
# Access audit helpers (server-side, enterprise)
# ==========================================================

def _client_ip(request: Request) -> str:
    # Se estiver atrás de proxy (nginx), respeita X-Forwarded-For (primeiro IP).
    xff = request.headers.get('x-forwarded-for') or request.headers.get('X-Forwarded-For')
    if xff:
        return xff.split(',')[0].strip()
    try:
        return request.client.host if request.client else ''
    except Exception:
        return ''

def _user_agent(request: Request) -> str:
    return (request.headers.get('user-agent') or request.headers.get('User-Agent') or '')[:300]

def _auditoria_local(registro: dict) -> None:
    try:
        from capsula.node.config import capsula_root
        with open(capsula_root() / "auditoria_acessos.jsonl", "a", encoding="utf-8") as f:
            f.write(json.dumps(registro, ensure_ascii=False) + "\n")
    except Exception:
        pass

def audit_document_access(*, request: Request, action: str, fingerprint: str, address: str, bid: int, file_hash: str, meta: dict | None = None):
    try:
        # IP e navegador ficam num log LOCAL deste nó. Na chain eles seriam
        # copiados para todos os nós da rede e ligariam a carteira a uma pessoa.
        _auditoria_local({
            'ts': now_ts(), 'action': action, 'address': str(address or ''),
            'bid': int(bid), 'ip': _client_ip(request), 'user_agent': _user_agent(request),
        })
        m = {
            'action': action,
            **{k: v for k, v in (meta or {}).items() if k not in _CAMPOS_PRIVADOS_EVENTO},
        }
        record_event(CapsulaEvent(type='DOCUMENT_ACCESS', fingerprint=str(fingerprint or ''), address=str(address or ''), bid=int(bid), file_hash=str(file_hash or ''), timestamp=now_ts(), meta=m))
    except Exception:
        pass
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from capsula.wallet.capsula_wallet import Wallet

# Proprietary modules (may be missing in public repo)
try:
    from capsula.services.materializer import materialize_bid_to_path, normalize_mnemonic
except ImportError:
    materialize_bid_to_path = None
    def normalize_mnemonic(m): return (m or "").strip()

try:
    from capsula.services.uploader import upload_bytes
except ImportError:
    upload_bytes = None

try:
    from capsula.services import contract_engine
except ImportError:
    contract_engine = None

from capsula.services.wallet_service import create_wallet
from capsula.services import fs_service
from capsula.services import registry
from capsula.services import marketplace
from capsula.services import token_service
from capsula.services import icp_service
from capsula.storage.fs_ledger_blocks import list_block_files, load_block, summarize_block, count_block_files

from capsula.auth.session_store import InMemorySessionStore
from capsula.auth.middleware import SessionAuthMiddleware
from capsula.marketplace import escrow as _escrow
from capsula.marketplace import listings as _listings
from capsula.social import posts as _posts
from capsula.services import chat_p2p as _chat_p2p
from capsula.auth.challenge import (
    ChallengeStore,
    ChallengeError,
    fingerprint_from_auth_key,
    verify_challenge_signature,
)

from capsula.storage.fs_event_ledger import FsEventLedger
from capsula.storage.events import CapsulaEvent, now_ts
from capsula.storage.fs_events import (
    derive_fs_master_key,
    new_id_128,
    FolderCreatePayload,
    FolderRenamePayload,
    FolderMovePayload,
    FolderDeletePayload,
    FileUploadPayload,
    FileRenamePayload,
    FileMovePayload,
    FileDeletePayload,
    FileRestorePayload,
    FsLedgerEvent,
)
from capsula.storage.fs_event_chain import FsEventChainRegistry
from capsula.storage.fs_replay import replay_from_ledger, validate_state_invariants

from capsula.consensus.block_validator import validate_block_core
from capsula.consensus.node_registry import get_nodes
from capsula.consensus.signing import verify_body

from capsula.services.sign_link_service import create_sign_token,resolve_sign_token,delete_sign_token
from capsula.services import indexer as _indexer
from capsula.services import antispam as _antispam
from capsula.services import node_tracker as _node_tracker
from capsula.services.storage_challenge import get_challenge_store
from capsula.services.node_shard_registry import get_node_shard_registry
from capsula.services import token_economics as _token_economics
from capsula.services.pricing_engine import get_pricing_engine as _get_pricing_engine

from pathlib import Path
import json

# CAPSULA_HOME: permite rodar nós de teste sem escrever no ~/.capsula de verdade
BASE_DIR = Path(os.environ.get("CAPSULA_HOME") or (Path.home() / ".capsula"))
NODE_STORAGE_DIR = BASE_DIR / 'node_storage'
NODE_SHARDS_DIR = NODE_STORAGE_DIR / 'shards'
NODE_SHARDS_DIR.mkdir(parents=True, exist_ok=True)

INDEX_DIR = BASE_DIR / "index"
INDEX_DIR.mkdir(parents=True, exist_ok=True)

INDEX_FILE = INDEX_DIR / "cases_index.json"

# Token (CEDUCOIN) meta (one-time genesis guard)
TOKEN_DIR = BASE_DIR / 'token'
TOKEN_DIR.mkdir(parents=True, exist_ok=True)
TOKEN_META_FILE = TOKEN_DIR / 'token.meta.json'

# ---------------------------------------------------------------------------
# Proof-of-Storage — constantes e singletons (inicialização lazy)
# ---------------------------------------------------------------------------
_MAX_STORAGE_GB  = float(os.environ.get("CAPSULA_NODE_MAX_STORAGE_GB", 100))
_MAX_REWARD_HB   = float(os.environ.get("CAPSULA_NODE_REWARD_MAX_HB", 0.1))
_CHALLENGE_REQ   = os.environ.get("CAPSULA_NODE_CHALLENGE_REQUIRED", "1") != "0"
_CHALLENGE_TTL_S = int(os.environ.get("CAPSULA_NODE_CHALLENGE_VALIDITY_S", 1800))

_challenge_store = get_challenge_store()
_node_shard_registry = get_node_shard_registry()


def load_index():
    if INDEX_FILE.exists():
        return json.loads(INDEX_FILE.read_text())
    return {"cases": {}, "addresses": {}}

def save_index(index):
    INDEX_FILE.write_text(json.dumps(index, indent=2))

def update_index_from_manifest(manifest: dict, bid: str):

    case_id = manifest.get("case_id")
    case_title = manifest.get("case_title")

    if not case_id:
        return

    index = load_index()

    # --- Atualiza CASE ---
    case = index["cases"].setdefault(case_id, {
    "case_title": case_title,
    "bids": [],
    "participants": {},

    # status jurídico
    "contract_status": "pending",
    "sealed_at": None,

    # ⭐ NOVOS CAMPOS DO SISTEMA
    "views": 0,
    "last_viewed_at": None,
    "storage_mode": "private",
    "reference": False,
    "created_at": None,
    })

    # atualiza status do contrato
    case["contract_status"] = manifest.get("contract_status", "pending")
    case["sealed_at"] = manifest.get("sealed_at")

    # ==============================
    # NOVOS METADADOS DO MANIFEST
    # ==============================

    if manifest.get("timestamp"):
        case["created_at"] = manifest.get("timestamp")

    if manifest.get("views"):
        case["views"] = manifest.get("views")

    if manifest.get("last_viewed_at"):
        case["last_viewed_at"] = manifest.get("last_viewed_at")

    if manifest.get("reference"):
        case["reference"] = True

    if manifest.get("storage_mode"):
        case["storage_mode"] = manifest.get("storage_mode")

    if bid not in case["bids"]:
        case["bids"].append(bid)

    # --- Atualiza participantes ---
    for p in manifest.get("participants", []):
        addr = p["address"]
        role = p["role"]

        case["participants"].setdefault(addr, [])
        if role not in case["participants"][addr]:
            case["participants"][addr].append(role)

        # Atualiza endereço → cases
        index["addresses"].setdefault(addr, [])
        if case_id not in index["addresses"][addr]:
            index["addresses"][addr].append(case_id)

    save_index(index)

# ==========================================================
# Shards dirs
# ==========================================================

PKG_DIR = Path(__file__).resolve().parents[1]  # .../capsula/

DEFAULT_SHARDS_DIRS = [
    os.environ.get("CAPSULA_SHARDS_DIR"),
    str(BASE_DIR / "shards"),
    str(PKG_DIR.parent / "shards"),
    str(PKG_DIR / "shards"),
]

SHARDS_DIRS = [Path(p).expanduser().resolve() for p in DEFAULT_SHARDS_DIRS if p]

try:
    (BASE_DIR / "shards").mkdir(parents=True, exist_ok=True)
except Exception:
    pass


def _find_bid_dir(fingerprint: str, bid: int) -> Path:
    wanted = f"bid_{bid:06d}"
    for root in SHARDS_DIRS:
        p = root / f"wallet_{fingerprint}" / wanted
        if p.exists() and p.is_dir():
            return p
    return Path("")


def _cleanup_file(path: str) -> None:
    try:
        os.remove(path)
    except Exception:
        pass


# ==========================================================
# Schemas
# ==========================================================

class WalletIn(BaseModel):
    mnemonic: str = Field(..., description="12/24 palavras BIP-39")
    passphrase: str = Field("", description="13ª palavra opcional")


class WalletMaybe(BaseModel):
    """Mesmo shape do WalletIn, mas com mnemonic opcional.

    Usado quando a autenticação por sessão está habilitada:
    - o cliente não precisa reenviar mnemonic/passphrase em todas as chamadas;
    - a API reinjeta credenciais a partir da sessão (RAM+TTL).

    Quando ENABLE_SESSION_AUTH está desabilitado, a API exige mnemonic como antes.
    """

    mnemonic: str | None = Field(None, description="12/24 palavras BIP-39")
    passphrase: str = Field("", description="13ª palavra opcional")


class BidIn(WalletIn):
    bid: int


class BidMaybe(WalletMaybe):
    bid: int

class SignMerkleBody(WalletMaybe):
    bid: int
    role: str | None = "signer"
    assinatura: str = ""    # Ed25519 feita no navegador (ver crypto/assinatura_documento.py)

class SignTokenBody(WalletMaybe):
    role: str | None = None   # o papel vem do link; enviado, só confere se é o mesmo
    assinatura: str = ""

class LoginIn(WalletIn):
    pass


class FsListIn(WalletMaybe):
    path: str = "/"


class FsMkdirIn(WalletMaybe):
    path: str


class FsRenameIn(WalletMaybe):
    old_path: str
    new_path: str


class FsMoveIn(WalletMaybe):
    src_path: str
    dst_folder: str


# --- Schemas protocolo FS v2 (event sourcing) ---

class FsV2FolderCreateIn(WalletMaybe):
    parent_id: str = "ROOT"
    name: str

class FsV2FolderRenameIn(WalletMaybe):
    folder_id: str
    name: str

class FsV2FolderMoveIn(WalletMaybe):
    folder_id: str
    new_parent_id: str

class FsV2FolderDeleteIn(WalletMaybe):
    folder_id: str
    recursive: bool = True

class FsV2FileRegisterIn(WalletMaybe):
    """Registra arquivo já enviado ao storage."""
    parent_id: str = "ROOT"
    name: str
    mime: str
    size_bytes: int
    blob_cid: str   # hash do conteúdo no storage
    file_key: str   # chave AES do blob, cifrada com master_key pelo cliente

class FsV2FileRenameIn(WalletMaybe):
    file_id: str
    name: str

class FsV2FileMoveIn(WalletMaybe):
    file_id: str
    new_parent_id: str

class FsV2FileDeleteIn(WalletMaybe):
    file_id: str
    permanent: bool = False

class FsV2FileRestoreIn(WalletMaybe):
    file_id: str
    restore_to: str = "ROOT"


class MarketListIn(WalletMaybe):
    bid: int
    price: float = 0.0
    currency: str = 'SEDUC'
    license: str = 'view'


class MarketUnlistIn(WalletMaybe):
    bid: int


class TokenGenesisIn(BaseModel):
    to: str
    amount: float
    token: str = 'CEDUCOIN'
    secret: str | None = None


class TokenFaucetIn(BaseModel):
    to: str | None = None
    address: str | None = None  # alias para `to`
    amount: float = 100.0
    token: str = 'CEDUCOIN'


class TokenAirdropIn(BaseModel):
    address: str                # carteira que vai receber

class TokenBuyCreateIn(BaseModel):
    address: str                # carteira que vai receber os tokens
    amount_cedu: float          # quantidade desejada em CEDUCOIN

class TokenBuyWebhookIn(BaseModel):
    order_id: str
    webhook_secret: str = ""    # validado contra CAPSULA_BUY_WEBHOOK_SECRET

class TokenSellCreateIn(WalletMaybe):
    """Vender CEDUCOIN de volta e receber em Pix.

    Exige a seed (WalletMaybe) porque criar a ordem MOVE as moedas do
    vendedor para a pool — diferente da compra, onde ninguem perde nada ao
    criar a ordem e por isso basta informar o endereco.
    """
    amount_cedu: float
    pix_key: str                # chave Pix de quem vende (recebe o dinheiro)


class TokenSellPayIn(BaseModel):
    order_id: str
    webhook_secret: str = ""    # CAPSULA_SELL_WEBHOOK_SECRET (ou o de compra)
    comprovante: str = ""       # id da transacao Pix, para auditoria


class TokenSellCancelIn(WalletMaybe):
    order_id: str


class TokenTransferIn(WalletMaybe):
    to: str
    amount: float
    token: str = 'CEDUCOIN'


# ---- escrow de entrega (marketplace P2P) ----

class EscrowCriarIn(WalletMaybe):
    vendedor: str
    valor: int
    arbitro: str = ''
    listing_id: str = ''
    prazo_envio_dias: float = 7.0


class EscrowEnviarIn(WalletMaybe):
    order_id: str
    rastreio: str = ''
    prazo_confirmacao_dias: float = 14.0


class EscrowLiberarIn(WalletMaybe):
    order_id: str
    chave: str


class EscrowOrderIn(WalletMaybe):
    order_id: str


class EscrowContestarIn(WalletMaybe):
    order_id: str
    motivo: str


class EscrowArbitrarIn(WalletMaybe):
    order_id: str
    favorecido: str
    justificativa: str = ''


# ---- anúncios de produto ----

class AnuncioCriarIn(WalletMaybe):
    titulo: str
    preco: int
    categoria: str = 'outros'
    tipo: str = 'fisico'
    descricao: str = ''
    fotos: list[str] = []
    estoque: int = 1
    regiao: str = ''


class AnuncioAtualizarIn(WalletMaybe):
    listing_id: str
    campos: dict = {}


class AnuncioIdIn(WalletMaybe):
    listing_id: str


# ---- feed social ----

class PostCriarIn(WalletMaybe):
    texto: str
    listing_id: str = ''


class PostIdIn(WalletMaybe):
    post_id: str


class PostComentarIn(WalletMaybe):
    post_id: str
    texto: str


class ShardStoreIn(BaseModel):
    shard_hash: str
    data_b64: str
    meta: dict = {}


class MarketBuyIn(WalletMaybe):
    fingerprint: str
    bid: int
    token: str = 'CEDUCOIN'


class AuditAccessIn(BaseModel):
    """Evento de auditoria de acesso (server-side).

    Pode ser usado por páginas públicas (sign.html) com token.
    """

    token: str | None = None
    fingerprint: str
    bid: int
    action: str = "preview"


# --- Ownership / Social / Profile schemas ---

class OwnershipTransferIn(WalletMaybe):
    file_hash: str
    to_address: str

class CommentIn(WalletMaybe):
    file_hash: str
    text: str

class ReactionIn(WalletMaybe):
    file_hash: str
    reaction_type: str = "like"  # "like" | "star"

class ProfileUpdateIn(WalletMaybe):
    name: str = ""
    bio: str = ""

class LegalContractDeployIn(BaseModel):
    mnemonic: str | None = None
    passphrase: str = ""
    template_id: str
    title: str
    parties: dict[str, str]
    full_text: str
    public: bool = True
    parent_contract_id: str | None = None
    amendment_reason: str | None = None


# ==========================================================
# Session auth (feature-flag)
# ==========================================================

def _session_auth_enabled() -> bool:
    return os.environ.get("CAPSULA_ENABLE_SESSION_AUTH", "0").lower() in ("1", "true", "yes", "on")


def _session_ttl_seconds() -> int:
    try:
        return int(os.environ.get("CAPSULA_SESSION_TTL_SECONDS", str(15 * 60)))
    except Exception:
        return 15 * 60


SESSION_STORE = InMemorySessionStore(ttl_seconds=_session_ttl_seconds())
SESSION_STORE.start_background_cleanup()

# Desafios de login não-custodial (challenge-response). TTL curto, uso único.
CHALLENGE_STORE = ChallengeStore(ttl_seconds=int(os.environ.get("CAPSULA_CHALLENGE_TTL", "120")))


# ==========================================================
# Event ledger (filesystem-only; sem sqlite/DB)
# ==========================================================

def _ledger_root() -> Path:
    return Path(os.environ.get("CAPSULA_LEDGER_DIR", str(BASE_DIR / "ledger"))).expanduser().resolve()


def _ledger_mine_interval() -> int:
    # default produção: 5 minutos
    try:
        return int(os.environ.get("CAPSULA_LEDGER_MINE_INTERVAL", "300"))
    except Exception:
        return 300


def _ledger_threshold() -> int:
    # default produção: threshold alto para bursts
    try:
        return int(os.environ.get("CAPSULA_LEDGER_MINE_THRESHOLD", "100"))
    except Exception:
        return 200


EVENT_LEDGER = FsEventLedger(
    root_dir=_ledger_root(),
    mine_interval_seconds=_ledger_mine_interval(),
    mine_threshold_events=_ledger_threshold(),
)

# O genesis entra ANTES de qualquer mineração: se um evento pendente virasse o
# bloco 1, este nó estaria fora da rede desde o primeiro segundo.
from capsula.node import genesis as _genesis
from capsula.consenso import autorizacao as _autorizacao
from capsula.consenso import config as _consenso_config
from capsula.consenso import lote as _lote
from capsula.consenso import rede_propria as _rede_propria
_rede_propria.preparar()      # rede de teste de um nó só (CAPSULA_REDE_PROPRIA=1); sem a variável, não faz nada
CONSENSO = _consenso_config.carregar()
GENESIS = _genesis.garantir(EVENT_LEDGER, CONSENSO)
if GENESIS.get("compativel"):
    print(f"[rede] genesis {GENESIS['genesis'][:16]}… ({GENESIS['status']})")
else:
    print(f"[rede] ATENÇÃO: {GENESIS.get('detalhe') or GENESIS.get('status')}")

# Com consenso, bloco só nasce por proposta e votos (consenso/bft.py): minerar
# sozinho criaria um fork que nenhum outro nó aceita.
if not CONSENSO.ativo:
    EVENT_LEDGER.start_auto_mine()

# Registry de cadeias FS por owner (persiste sequence + prev_event_hash em disco)
_FS_CHAINS_DIR = BASE_DIR / "fs_chains"
FS_CHAIN_REGISTRY = FsEventChainRegistry(chain_dir=str(_FS_CHAINS_DIR))

# ==========================================================
# Ledger helper — sempre registra e minera
# ==========================================================

def record_fs_event(event: FsLedgerEvent) -> None:
    """Adiciona FsLedgerEvent ao pending e minera por lote (mesmo critério de record_event)."""
    if CONSENSO.ativo:
        from capsula.storage.fs_events import validate_envelope as _validar_envelope
        _validar_envelope(event)
        if _lote.adicionar({**event.to_dict(), "_prova": _autorizacao.prova_atual()}):
            return
        EVENT_LEDGER.add_fs_event(event, extra={"_prova": _autorizacao.prova_atual()})
        return
    EVENT_LEDGER.add_fs_event(event)
    try:
        if EVENT_LEDGER.pending_count() >= EVENT_LEDGER.mine_threshold_events:
            EVENT_LEDGER.mine_once(force=True)
    except Exception:
        pass


def _indexar_um(event) -> None:
    try:
        import dataclasses
        ev = dataclasses.asdict(event) if dataclasses.is_dataclass(event) else dict(event)
        _indexer.update_index_from_event(EVENT_LEDGER.root_dir, ev)
    except Exception:
        pass


def record_event(event: CapsulaEvent):
    """Registra evento no pending (mempool) e minera SOMENTE por lote.

    Regra enterprise (estilo Ethereum):
    - eventos entram na fila (pending)
    - bloco só é gerado automaticamente quando pending >= threshold
    - mineração por evento é proibida
    """
    if CONSENSO.ativo:
        # provas de quem pediu (e do operador, neste nó se ele tiver a chave):
        # sem elas o evento não passa nas regras de nenhum outro nó
        _autorizacao.anexar(event, operador_publico=CONSENSO.operador)
        import json as _json
        if _lote.adicionar(_json.loads(event.to_canonical_json_bytes())):
            _indexar_um(event)            # o lote é gravado no fim da requisição
            return
    EVENT_LEDGER.add_event(event)
    # auto-mine apenas quando o lote atinge o threshold (sem consenso)
    try:
        if not CONSENSO.ativo and EVENT_LEDGER.pending_count() >= EVENT_LEDGER.mine_threshold_events:
            EVENT_LEDGER.mine_once(force=True)
    except Exception:
        pass
    _indexar_um(event)          # índices incrementais (cache rebuildável)


PROTECTED_PATHS = (
    "/wallet/inspect",
    "/bids/list",
    "/bid/upload",
    "/bid/materialize",
    "/fs/",
)


def _charge_ledger_fee(w, reason: str) -> None:
    """Registra taxa fixa de Categoria B (TOKEN_BURN).

    Categoria B: 0,02 CEDU por operação de ledger (contrato, marketplace,
    assinatura, transferência de propriedade). 100% protocolo (burn).
    Falhas silenciosas — não bloqueia a operação principal.
    """
    try:
        from capsula.services.pricing_engine import LEDGER_FEE, get_pricing_engine
        fee = LEDGER_FEE
        # Verifica saldo mínimo (fail-open: se não conseguir, cobra assim mesmo no ledger)
        try:
            bal = token_service.get_balance(
                blocks_dir=EVENT_LEDGER.blocks_dir, address=w.address, token='CEDUCOIN'
            )
            if bal < fee:
                return  # saldo insuficiente para taxa B → ignora (MVP: soft fail)
        except Exception:
            pass
        record_event(CapsulaEvent(
            type='TOKEN_BURN',
            fingerprint=w.fingerprint,
            address=w.address,
            bid=0,
            file_hash='',
            timestamp=now_ts(),
            meta={
                'token':   'CEDUCOIN',
                'from':    w.address,
                'amount':  fee,
                'reason':  reason,
                'category': 'B',
            },
        ))
    except Exception:
        pass


_SOCIAL_GAS = 0.005  # Categoria C — micro-gas social (comment/react)


def _charge_social_gas(w, reason: str) -> None:
    """Registra micro-taxa de Categoria C (TOKEN_BURN).

    Categoria C: 0,005 CEDU por operação social (comentário, reação).
    Completamente fail-open — nunca bloqueia a operação.
    """
    try:
        try:
            bal = token_service.get_balance(
                blocks_dir=EVENT_LEDGER.blocks_dir, address=w.address, token='CEDUCOIN'
            )
            if bal < _SOCIAL_GAS:
                return  # saldo insuficiente → ignora silenciosamente
        except Exception:
            pass
        record_event(CapsulaEvent(
            type='TOKEN_BURN',
            fingerprint=w.fingerprint,
            address=w.address,
            bid=0,
            file_hash='',
            timestamp=now_ts(),
            meta={
                'token':    'CEDUCOIN',
                'from':     w.address,
                'amount':   _SOCIAL_GAS,
                'reason':   reason,
                'category': 'C',
            },
        ))
    except Exception:
        pass


def _resolve_creds(request: Request, mnemonic: str | None, passphrase: str | None) -> tuple[str, str]:
    """Resolve (mnemonic, passphrase) sem alterar o pipeline.

    - Sessão NÃO-CUSTODIAL (challenge-response): o servidor não tem a seed.
      O cliente precisa enviá-la apenas nesta requisição (uso pontual, nunca
      armazenada) enquanto a cripto de arquivo roda no servidor.
    - Sessão CUSTODIAL (login legado): usa a seed guardada na sessão.
    - Sem sessão auth: exige mnemonic como antes.
    """

    if _session_auth_enabled():
        sess = getattr(request.state, "session", None)
        if mnemonic:
            _seed_so_no_proprio_no(request)
        if not sess:
            # em teoria o middleware já barrou
            raise HTTPException(status_code=401, detail="missing session")
        if sess.is_custodial:
            return sess.mnemonic, sess.passphrase
        # sessão sem seed: aceita mnemonic pontual no corpo da requisição
        if mnemonic:
            return mnemonic, passphrase or ""
        raise HTTPException(
            status_code=409,
            detail=(
                "sessão não-custodial: o servidor não guarda sua seed. "
                "Envie 'mnemonic' nesta requisição (uso pontual) ou use /auth/login (legado)."
            ),
        )

    if not mnemonic:
        raise HTTPException(status_code=400, detail=(
            "mnemonic é obrigatório — ou assine a requisição (a interface faz isso "
            "sozinha, sem enviar a seed)"))
    _seed_so_no_proprio_no(request)
    if CONSENSO.ativo:
        # no próprio nó, com a seed: o nó assina as provas em nome do dono
        try:
            _autorizacao.definir_carteira_local(Wallet.from_seed(normalize_mnemonic(mnemonic), passphrase=passphrase or ""))
        except Exception:
            pass
    return mnemonic, passphrase or ""


_ENDERECOS_LOCAIS = {"127.0.0.1", "::1", "localhost", "testclient"}


def _pedido_do_proprio_computador(request: Request) -> bool:
    ip = _client_ip(request)
    return ip in _ENDERECOS_LOCAIS or ip.startswith("::ffff:127.")


def _seed_so_no_proprio_no(request: Request) -> None:
    """A seed só é aceita de quem está no MESMO computador que o nó.

    Pela rede, a interface assina as requisições e a seed nunca sai do
    navegador. Um cliente que ainda mande a seed para um nó remoto é recusado
    aqui, em vez de funcionar em silêncio entregando as 12 palavras.
    CAPSULA_ACEITAR_SEED_REMOTA=1 reabre (só para quem sabe o que está fazendo).
    """
    if _pedido_do_proprio_computador(request):
        return
    if os.environ.get("CAPSULA_ACEITAR_SEED_REMOTA", "") == "1":
        return
    raise HTTPException(status_code=403, detail=(
        "este nó não aceita a seed pela rede. A interface do Capsula assina as "
        "operações sem enviar as 12 palavras; arquivos e assinatura de documentos "
        "só funcionam no seu próprio nó."))


def _identidade(request: Request, mnemonic: str | None = None, passphrase: str | None = None):
    """Quem está pedindo: pela assinatura (padrão) ou pela seed (só no próprio nó).

    Devolve um objeto com .address e .fingerprint, os únicos campos da carteira
    que as rotas de identidade usam.
    """
    ident = getattr(request.state, "capsula_identidade", None)
    if ident is not None:
        return ident
    m, p = _resolve_creds(request, mnemonic, passphrase)
    w = Wallet.from_seed(normalize_mnemonic(m), passphrase=p)
    return Identidade(address=w.address, fingerprint=w.fingerprint,
                      chave_publica=w.auth_public_key, bid_counter=w.bid_counter, origem="seed")


# ==========================================================
# App
# ==========================================================

app = FastAPI(title="Capsula API (MVP)", version="0.2.0")

if CONSENSO.ativo:
    # o mais interno: fecha o lote depois que a rota terminou
    app.add_middleware(_lote.LoteMiddleware, pasta_pendentes=lambda: EVENT_LEDGER.pending_dir)

app.add_middleware(
    SessionAuthMiddleware,
    store=SESSION_STORE,
    enabled=_session_auth_enabled,
    protected_paths=PROTECTED_PATHS,
)

# Confere requisições assinadas (seed fica no navegador). Fica por dentro do
# CORS, para que respostas de erro também levem o cabeçalho de CORS.
from capsula.auth.requisicao_assinada import AssinaturaMiddleware, Identidade
from capsula.crypto import chat_provas as _chat_provas
from capsula.crypto import assinatura_documento as _assinatura_doc
app.add_middleware(AssinaturaMiddleware)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
)


def _indexar_bloco_recebido(bloco: dict) -> None:
    """Blocos vindos de outros nós também precisam entrar nos índices."""
    for ev in bloco.get("events") or []:
        try:
            _indexer.update_index_from_event(EVENT_LEDGER.root_dir, ev)
        except Exception:
            pass


NO_CONSENSO = None
if CONSENSO.ativo and GENESIS.get("compativel"):
    from capsula.consenso.bft import No as _NoConsenso
    NO_CONSENSO = _NoConsenso(
        EVENT_LEDGER, CONSENSO, pasta=BASE_DIR / "consenso",
        chave_privada=os.environ.get("CAPSULA_VALIDADOR_CHAVE", "").strip(),
        peers=lambda: REDE.peers.conhecidos(), ao_confirmar=_indexar_bloco_recebido)
    print(f"[consenso] {CONSENSO.n} validadores, quórum {CONSENSO.quorum}; "
          f"este nó {'É' if NO_CONSENSO.validador else 'não é'} validador")

# Nonces das requisições assinadas: sobrevivem a reinício e, com consenso, um
# nonce que já está na chain (pedido feito em qualquer nó) é recusado aqui também.
from capsula.auth import requisicao_assinada as _ra_nonces
_ra_nonces.ligar_nonces_em_disco(
    BASE_DIR / "auth",
    na_chain=(lambda chave, nonce: (chave, nonce) in NO_CONSENSO.estado.nonces) if NO_CONSENSO else None)

from capsula.node.rede import Rede as _Rede
REDE = _Rede(EVENT_LEDGER, GENESIS, ao_aceitar=_indexar_bloco_recebido,
             aceitar_certificado=(lambda b: NO_CONSENSO.confirmar(b, b.get("certificado"))) if NO_CONSENSO else None)


@app.on_event("startup")
def _startup_rede() -> None:
    """Liga a descoberta de peers e a sincronização da chain.

    As pools NÃO são mais cunhadas aqui: vêm no bloco genesis, igual em todo nó.
    Cunhar no startup fazia cada instalação criar mais 10 milhões de moedas.
    """
    REDE.iniciar()
    if NO_CONSENSO is not None:
        NO_CONSENSO.iniciar()


@app.on_event("shutdown")
def _shutdown_rede() -> None:
    REDE.parar()
    if NO_CONSENSO is not None:
        NO_CONSENSO.parar()


@app.get("/health")
def health() -> dict:
    return {
        "ok": True,
        "shards_dirs": [str(p) for p in SHARDS_DIRS],
        "env": {"CAPSULA_SHARDS_DIR": os.environ.get("CAPSULA_SHARDS_DIR")},
    }

@app.post('/shard/store')
def shard_store(body: ShardStoreIn) -> dict:
    """Armazena shard em node_storage (modo voluntário).

    Segurança mínima:
    - valida sha256(data) == shard_hash
    """
    import base64, hashlib
    sh = (body.shard_hash or '').strip().lower()
    if not sh:
        raise HTTPException(400, 'shard_hash obrigatório')
    try:
        data = base64.b64decode(body.data_b64.encode('ascii'))
    except Exception:
        raise HTTPException(400, 'data_b64 inválido')
    if hashlib.sha256(data).hexdigest() != sh:
        raise HTTPException(400, 'hash mismatch')
    out = NODE_SHARDS_DIR / f'{sh}.bin'
    out.write_bytes(data)
    return {'ok': True, 'stored': True, 'path': str(out)}


@app.get('/shard/has/{shard_hash}')
def shard_has(shard_hash: str) -> dict:
    sh = (shard_hash or '').strip().lower()
    p = NODE_SHARDS_DIR / f'{sh}.bin'
    return {'shard_hash': sh, 'has': p.exists()}


@app.get('/shard/fetch/{shard_hash}')
def shard_fetch(shard_hash: str):
    sh = (shard_hash or '').strip().lower()
    p = NODE_SHARDS_DIR / f'{sh}.bin'
    if not p.exists():
        raise HTTPException(404, 'shard not found')
    return FileResponse(str(p), media_type='application/octet-stream', filename=f'{sh}.bin', headers={'Cache-Control': 'no-store'})

@app.get('/node/storage/status')
def node_storage_status() -> dict:
    """Status do storage do node (node_storage/shards).

    Útil para dashboard/rede.
    """
    try:
        total_files = 0
        total_bytes = 0
        for fp in NODE_SHARDS_DIR.glob('*.bin'):
            try:
                st = fp.stat()
                total_files += 1
                total_bytes += int(st.st_size)
            except Exception:
                continue
        return {
            'ok': True,
            'shards_dir': str(NODE_SHARDS_DIR),
            'shards_count': total_files,
            'shards_bytes': total_bytes,
        }
    except Exception as e:
        raise HTTPException(status_code=400, detail=str(e))



@app.post("/wallet/create")
def wallet_create(request: Request) -> dict:
    # Stateless: retorna mnemonic para o usuário guardar.
    # A seed é GERADA aqui, então o nó a conhece: só vale no próprio computador.
    # A interface gera a seed no navegador (frontend/chaves.js).
    _seed_so_no_proprio_no(request)
    w = create_wallet()
    return {"mnemonic": w.mnemonic, "fingerprint": w.fingerprint, "address": w.address}

@app.get("/contract/status")
def contract_status(fingerprint: str, bid: int):

    bid_dir = _find_bid_dir(fingerprint, bid)
    if not bid_dir:
        raise HTTPException(404, "BID não encontrado")

    manifest_path = bid_dir / "manifest.json"
    if not manifest_path.exists():
        raise HTTPException(404, "manifest não encontrado")

    manifest = json.loads(manifest_path.read_text())

    # antes bastava existir uma entrada com o papel: agora a assinatura é conferida
    conferidas = _assinatura_doc.assinaturas_conferidas(manifest, dono_fingerprint=fingerprint, bid=int(bid))
    roles = [s.get("role", "signer") for s in conferidas if s["conferencia"]["valida"]]
    invalidas = [s.get("role", "signer") for s in conferidas if not s["conferencia"]["valida"]]

    required = {"advogado","cliente"}

    if required.issubset(set(roles)):
        status = "valid"
    elif roles:
        status = "partial"
    else:
        status = "pending"

    return {
        "status": status,
        "roles_signed": roles,
        "signatures_count": len(roles),
        "assinaturas_nao_conferidas": invalidas,
    }

@app.get("/contract/proof")
def contract_proof(fingerprint: str, bid: int):

    bid_dir = _find_bid_dir(fingerprint, bid)
    if not bid_dir:
        raise HTTPException(404, "BID não encontrado")

    manifest_path = bid_dir / "manifest.json"
    if not manifest_path.exists():
        raise HTTPException(404, "manifest não encontrado")

    manifest = json.loads(manifest_path.read_text())

    events = EVENT_LEDGER.events_by_bid(fingerprint, bid, limit=500)

    return {
        "document": {
            "file_hash": manifest.get("file_hash"),
            "merkle_root": manifest.get("merkle_root"),
        },
        "signatures": _assinatura_doc.assinaturas_conferidas(manifest, dono_fingerprint=fingerprint, bid=int(bid)),
        "formato_assinatura": _assinatura_doc.FORMATO,
        "contract_status": manifest.get("contract_status", "pending"),
        "sealed_at": manifest.get("sealed_at"),
        "ledger_events": events
    }

# ==========================================================
# Auth (session)
# ==========================================================


class ChallengeIn(BaseModel):
    auth_public_key: str = Field(..., description="Chave pública Ed25519 (hex, 32 bytes)")


class VerifyIn(BaseModel):
    auth_public_key: str = Field(..., description="Chave pública Ed25519 (hex, 32 bytes)")
    challenge: str = Field(..., description="Desafio recebido em /auth/challenge")
    signature: str = Field(..., description="Assinatura Ed25519 do desafio (hex)")


@app.post("/auth/challenge")
def auth_challenge(body: ChallengeIn) -> dict:
    """Passo 1 do login NÃO-CUSTODIAL: pede um desafio.

    O cliente envia apenas sua chave pública — nunca a seed.
    """
    try:
        data = CHALLENGE_STORE.issue(body.auth_public_key)
        return {"challenge": data.challenge, "expires_at": data.expires_at}
    except ChallengeError as e:
        raise HTTPException(status_code=400, detail=str(e))


@app.post("/auth/verify")
def auth_verify(body: VerifyIn) -> dict:
    """Passo 2 do login NÃO-CUSTODIAL: envia a assinatura do desafio.

    O servidor verifica a assinatura Ed25519 e cria a sessão SEM a seed.
    """
    if not CHALLENGE_STORE.consume(body.challenge, body.auth_public_key):
        raise HTTPException(status_code=401, detail="desafio inválido, expirado ou já usado")
    if not verify_challenge_signature(body.challenge, body.signature, body.auth_public_key):
        raise HTTPException(status_code=401, detail="assinatura inválida")

    sess = SESSION_STORE.create_auth_session(
        fingerprint=fingerprint_from_auth_key(body.auth_public_key),
        auth_public_key=body.auth_public_key,
    )
    return {
        "session_token": sess.token,
        "fingerprint": sess.fingerprint,
        "expires": sess.expires_at,
        "custodial": False,
    }


@app.post("/auth/login")
def auth_login(request: Request, body: LoginIn) -> dict:
    """Login LEGADO (custodial): envia a seed ao servidor. Só no próprio computador.

    Prefira /auth/challenge + /auth/verify, onde a seed nunca sai do cliente.
    Mantido para os fluxos que ainda dependem de cripto no servidor.

    - Deriva wallet normalmente (fingerprint/address/htrfs_key).
    - Armazena mnemonic/passphrase somente em memória, com TTL.
    - Não persiste em disco.

    Retorna token para uso em `Authorization: Bearer <token>`.
    """

    try:
        # Deriva wallet para validar e obter fingerprint
        _seed_so_no_proprio_no(request)
        w = Wallet.from_seed(normalize_mnemonic(body.mnemonic), passphrase=body.passphrase)
        sess = SESSION_STORE.create_session(
            fingerprint=w.fingerprint,
            mnemonic=normalize_mnemonic(body.mnemonic),
            passphrase=body.passphrase,
        )
        return {"session_token": sess.token, "fingerprint": sess.fingerprint, "expires": sess.expires_at}
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=400, detail=str(e))


@app.post("/auth/logout")
def auth_logout(request: Request) -> dict:
    """Encerra sessão (best-effort).

    Endpoint público: se um Bearer token for enviado, ele é invalidado.
    """

    auth = request.headers.get("authorization") or request.headers.get("Authorization") or ""
    parts = auth.split(None, 1)
    if len(parts) == 2 and parts[0].lower() == "bearer":
        SESSION_STORE.delete(parts[1].strip())
    return {"ok": True}


@app.post("/wallet/inspect")
def wallet_inspect(request: Request, body: WalletMaybe) -> dict:
    try:
        w = _identidade(request, body.mnemonic, body.passphrase)
        return {"fingerprint": w.fingerprint, "address": w.address, "bid_counter": w.bid_counter}
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=400, detail=str(e))
    
# ==========================================================
# Merkle Multi-Signature (NEW)
# ==========================================================

REQUIRED_ROLES = {"cliente", "advogado"}


def _documento(dono_fingerprint: str, bid: int) -> tuple[Path, dict]:
    bid_dir = _find_bid_dir(dono_fingerprint, bid)
    if not bid_dir:
        raise HTTPException(404, "BID não encontrado")
    manifest_path = bid_dir / "manifest.json"
    if not manifest_path.exists():
        raise HTTPException(404, "manifest não encontrado")
    return manifest_path, json.loads(manifest_path.read_text(encoding="utf-8"))


def _registrar_assinatura_documento(request: Request, *, dono_fingerprint: str, bid: int,
                                    identidade, papel: str, assinatura: str,
                                    mnemonic: str | None, passphrase: str | None,
                                    metodo: str) -> dict:
    """Confere e grava uma assinatura. Usado pela assinatura direta e pelo link.

    Assinada (padrão): o navegador assinou; aqui só se confere.
    Seed (só no próprio nó): o nó assina com a chave do endereço do dono dele.
    """
    manifest_path, manifest = _documento(dono_fingerprint, bid)
    if manifest.get("contract_status") == "sealed":
        raise HTTPException(400, "contrato já selado")

    merkle_root = str(manifest.get("merkle_root") or "")
    file_hash = str(manifest.get("file_hash") or "")
    papel = (papel or "signer").strip().lower()

    try:
        if identidade.origem == "seed":
            m, p = _resolve_creds(request, mnemonic, passphrase)
            carteira = Wallet.from_seed(normalize_mnemonic(m), passphrase=p)
            assinatura = _assinatura_doc.assinar_com_carteira(
                carteira, merkle_root=merkle_root, file_hash=file_hash, papel=papel,
                dono_fingerprint=dono_fingerprint, bid=bid)
        _assinatura_doc.conferir_campos(merkle_root=merkle_root, file_hash=file_hash, papel=papel,
                                        dono_fingerprint=dono_fingerprint, bid=bid)
    except _assinatura_doc.ErroDocumento as e:
        raise HTTPException(400, str(e))

    entrada = {
        "formato": _assinatura_doc.FORMATO,
        "fingerprint": identidade.fingerprint,
        "address": identidade.address,
        "role": papel,
        "signature": str(assinatura or "").lower(),
        "public_key": identidade.chave_publica,
        "timestamp": now_ts(),
        "method": metodo,
    }
    conferencia = _assinatura_doc.conferir(entrada, merkle_root=merkle_root, file_hash=file_hash,
                                           dono_fingerprint=dono_fingerprint, bid=bid)
    if not conferencia["valida"]:
        raise HTTPException(400, "assinatura recusada: " + conferencia["motivo"])

    # um endereço, um papel: antes o mesmo endereço assinava como advogado E
    # cliente e selava o contrato sozinho
    for s in _assinatura_doc.assinaturas_conferidas(manifest, dono_fingerprint=dono_fingerprint, bid=bid):
        if not s["conferencia"]["valida"]:
            continue
        if s.get("address") == identidade.address:
            raise HTTPException(400, f"este endereço já assinou este documento como {s.get('role')}")
        if s.get("role") == papel and papel in REQUIRED_ROLES:
            raise HTTPException(400, f"o papel {papel} já foi assinado por outro endereço")

    manifest.setdefault("signatures", []).append(entrada)

    # só assinatura CONFERIDA conta para selar
    if REQUIRED_ROLES.issubset(_assinatura_doc.papeis_validos(manifest, dono_fingerprint=dono_fingerprint, bid=bid)):
        manifest["contract_status"] = "sealed"
        manifest["sealed_at"] = now_ts()
        record_event(CapsulaEvent(type="CONTRACT_SEALED", fingerprint=dono_fingerprint,
                                  address=identidade.address, bid=bid, file_hash=merkle_root,
                                  timestamp=now_ts()))

    manifest_path.write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    update_index_from_manifest(manifest, str(bid))

    from hashlib import sha256
    record_event(CapsulaEvent(
        type="SIGN", fingerprint=identidade.fingerprint, address=identidade.address, bid=bid,
        file_hash=merkle_root, timestamp=now_ts(),
        meta={"role": papel, "method": metodo, "formato": _assinatura_doc.FORMATO,
              "dono": dono_fingerprint,
              "signature_hash": sha256(entrada["signature"].encode()).hexdigest()}))

    try:
        audit_document_access(request=request, action="sign", fingerprint=identidade.fingerprint,
                              address=identidade.address, bid=int(bid), file_hash=merkle_root,
                              meta={"role": papel, "route": "api:/sign/" + metodo})
    except Exception:
        pass

    return {"ok": True, "role": papel,
            "signatures_count": len(manifest["signatures"]),
            "contract_status": manifest.get("contract_status", "pending")}


@app.post("/sign/merkle")
def sign_merkle(request: Request, body: SignMerkleBody):
    """O dono assina o próprio documento."""
    w = _identidade(request, body.mnemonic, body.passphrase)
    return _registrar_assinatura_documento(
        request, dono_fingerprint=w.fingerprint, bid=int(body.bid), identidade=w,
        papel=body.role or "signer", assinatura=body.assinatura,
        mnemonic=body.mnemonic, passphrase=body.passphrase, metodo="direct")


def _base_publica(request: Request) -> tuple[str, bool]:
    """Endereço do nó para montar links. Avisa quando só funciona nesta máquina."""
    base = (os.environ.get("CAPSULA_SELF_URL") or str(request.base_url)).rstrip("/")
    from urllib.parse import urlsplit
    host = (urlsplit(base).hostname or "").lower()
    return base, host in ("localhost", "127.0.0.1", "::1")


@app.post("/sign/link")
def create_sign_link(request: Request, body: SignMerkleBody):
    """Gera um link de assinatura para outra pessoa.

    O link abre a INTERFACE VERIFICADA (/#assinar=...), não mais a sign.html:
    quem assina cola o link no verificador, que confere o código antes de rodar,
    e a seed fica no navegador dessa pessoa.
    """
    w = _identidade(request, body.mnemonic, body.passphrase)
    _, manifest = _documento(w.fingerprint, body.bid)

    # o link serve para UM papel, escolhido aqui por quem convida
    papel = (body.role or "").strip().lower()
    if not _assinatura_doc.papel_valido(papel):
        raise HTTPException(400, "escolha o papel de quem vai assinar (ex.: cliente)")
    if manifest.get("contract_status") == "sealed":
        raise HTTPException(400, "contrato já selado")
    if papel in REQUIRED_ROLES and papel in _assinatura_doc.papeis_validos(
            manifest, dono_fingerprint=w.fingerprint, bid=int(body.bid)):
        raise HTTPException(400, f"o papel {papel} já foi assinado neste documento")

    token = create_sign_token(w.fingerprint, body.bid, papel)
    base, so_local = _base_publica(request)
    return {
        "sign_url": f"{base}/#assinar={token}",
        "token": token,
        "papel": papel,
        "fingerprint": w.fingerprint,
        "bid": int(body.bid),
        "aviso": ("Este link aponta para localhost e só abre neste computador. Defina "
                  "CAPSULA_SELF_URL com o endereço público do nó para compartilhar.") if so_local else None,
    }


@app.post("/sign/by-token")
def sign_by_token(request: Request, token: str, body: SignTokenBody):
    """Outra pessoa assina pelo link, com a assinatura feita no navegador dela.

    A seed de quem assina não passa por aqui — antes ela ia para o nó do dono do
    documento. Pela rede, só requisição assinada é aceita.
    """
    data = resolve_sign_token(token)
    if not data:
        raise HTTPException(404, "token inválido")
    w = _identidade(request, body.mnemonic, body.passphrase)

    pedido = (body.role or "").strip().lower()
    papel_do_link = data.get("papel")
    if papel_do_link:
        if pedido and pedido != papel_do_link:
            raise HTTPException(400, f"este link é para assinar como {papel_do_link}")
        papel = papel_do_link
    else:
        # link gerado antes de o papel ficar gravado: quem assina escolhe
        papel = pedido or "signer"

    r = _registrar_assinatura_documento(
        request, dono_fingerprint=str(data["fingerprint"]), bid=int(data["bid"]), identidade=w,
        papel=papel, assinatura=body.assinatura,
        mnemonic=body.mnemonic, passphrase=body.passphrase, metodo="link")
    delete_sign_token(token)   # link de uso único
    return r


@app.get("/sign/resolve")
def sign_resolve(token: str):
    """Metadados do documento para quem vai assinar (sem exigir seed).

    As assinaturas vêm com a conferência feita aqui, mas a interface confere de
    novo no navegador: o que o nó diz não é prova.
    """
    data = resolve_sign_token(token)
    if not data:
        raise HTTPException(404, "token inválido")

    fingerprint = str(data["fingerprint"])
    bid = int(data["bid"])
    _, manifest = _documento(fingerprint, bid)

    mode = str(manifest.get('access_mode') or 'private').lower()
    filename = manifest.get('filename')
    file_hash = manifest.get('file_hash')
    merkle_root = manifest.get('merkle_root')
    owner = manifest.get('owner')

    preview_url = None
    if mode == 'public':
        preview_url = f"/bid/public?fingerprint={fingerprint}&bid={bid}"

    assinaturas = _assinatura_doc.assinaturas_conferidas(manifest, dono_fingerprint=fingerprint, bid=bid)
    return {
        'token': token,
        'papel': data.get('papel'),   # None = link antigo, sem papel fixo
        'fingerprint': fingerprint,
        'bid': bid,
        'access_mode': mode,
        'owner': owner,
        'filename': filename,
        'file_hash': file_hash,
        'merkle_root': merkle_root,
        'preview_url': preview_url,
        'formato_assinatura': _assinatura_doc.FORMATO,
        'papeis_obrigatorios': sorted(REQUIRED_ROLES),
        'manifest': {
            'filename': filename,
            'file_hash': file_hash,
            'merkle_root': merkle_root,
            'owner': owner,
            'access_mode': mode,
            'participants': manifest.get('participants', []),
            'signatures': assinaturas,
            'contract_status': manifest.get('contract_status', 'pending'),
            'sealed_at': manifest.get('sealed_at'),
        }
    }


@app.post("/audit/access")
def audit_access(request: Request, body: AuditAccessIn) -> dict:
    """Registra evento DOCUMENT_ACCESS no ledger (server-side).

    - Se body.token existir: resolve token e valida que fingerprint/bid batem.
    - Não exige mnemonic (útil para páginas públicas).
    """
    try:
        fp = str(body.fingerprint).strip()
        bid = int(body.bid)

        if body.token:
            data = resolve_sign_token(body.token)
            if not data:
                raise HTTPException(404, 'token inválido')
            if str(data.get('fingerprint')) != fp or int(data.get('bid')) != bid:
                raise HTTPException(403, 'token não corresponde ao documento')

        bid_dir = _find_bid_dir(fp, bid)
        if not bid_dir:
            raise HTTPException(404, 'BID não encontrado')

        manifest_path = bid_dir / 'manifest.json'
        file_hash = ''
        owner = ''
        if manifest_path.exists():
            try:
                m = json.loads(manifest_path.read_text(encoding='utf-8'))
                file_hash = str(m.get('file_hash') or '')
                owner = str(m.get('owner') or '')
            except Exception:
                pass

        audit_document_access(
            request=request,
            action=str(body.action or 'preview'),
            fingerprint=fp,
            address='',
            bid=bid,
            file_hash=file_hash,
            meta={'route': 'api:/audit/access', 'owner': owner},
        )

        return {'ok': True}
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=400, detail=str(e))


@app.post("/bids/list")
def bids_list(request: Request, body: WalletMaybe) -> dict:
    try:
        w = _identidade(request, body.mnemonic, body.passphrase)

        bids: list[dict[str, Any]] = []
        seen: set[int] = set()

        for root in SHARDS_DIRS:
            base = root / f"wallet_{w.fingerprint}"
            if not base.exists():
                continue
            for p in sorted(base.glob("bid_*")):
                if not p.is_dir():
                    continue
                try:
                    bid_num = int(p.name.split("_")[1])
                except Exception:
                    continue
                if bid_num in seen:
                    continue
                seen.add(bid_num)

                manifest_path = p / "manifest.json"
                info: dict[str, Any] = {
                    "bid": bid_num,
                    "path": str(p),
                    "root": str(root),
                    "has_manifest": manifest_path.exists(),
                }
                if manifest_path.exists():
                    try:
                        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
                        info["filename"] = manifest.get("filename")
                        info["transport"] = manifest.get("transport")
                        info["version"] = manifest.get("version")
                        info["access_mode"] = manifest.get("access_mode")
                        # compat UI: alguns lugares ainda leem storage_mode
                        info["storage_mode"] = manifest.get("storage_mode") or manifest.get("access_mode")
                        ts = manifest.get("timestamp")
                        # Alguns manifests antigos guardam timestamp como string/hex.
                        # Para a UI (Data), queremos epoch seconds (float).
                        if ts is None:
                            ts = manifest_path.stat().st_mtime
                        else:
                            try:
                                ts = float(ts)
                            except Exception:
                                ts = manifest_path.stat().st_mtime
                        info["timestamp"] = ts
                    except Exception:
                        # fallback mínimo mesmo se JSON falhar
                        try:
                            info["timestamp"] = manifest_path.stat().st_mtime
                        except Exception:
                            pass
                bids.append(info)

        bids.sort(key=lambda x: x["bid"])
        return {"fingerprint": w.fingerprint, "bids": bids}
    except Exception as e:
        raise HTTPException(status_code=400, detail=str(e))


@app.post("/bid/manifest")
def bid_manifest(request: Request, body: BidIn) -> dict:
    _seed_so_no_proprio_no(request)
    try:
        w = Wallet.from_seed(normalize_mnemonic(body.mnemonic), passphrase=body.passphrase)
        bid_dir = _find_bid_dir(w.fingerprint, body.bid)
        if not bid_dir:
            raise HTTPException(status_code=404, detail="BID não encontrado")
        manifest_path = bid_dir / "manifest.json"
        if not manifest_path.exists():
            raise HTTPException(status_code=404, detail="manifest.json não encontrado")
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        return {"fingerprint": w.fingerprint, "bid": body.bid, "manifest": manifest}
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=400, detail=str(e))


@app.post("/bid/upload")
async def bid_upload(
    request: Request,
    mnemonic: str | None = Form(None),
    passphrase: str = Form(""),
    path: str | None = Form(None),
    access_mode: str = Form("private"),
    force_copy: bool = Form(False),
    storage_months: int = Form(0),   # 0 = usa default do PricingEngine
    file: UploadFile = File(...),
):
    try:
        mnemonic, passphrase = _resolve_creds(request, mnemonic, passphrase)

        # Preferimos gravar no diretório oficial fora do código (1º da lista)
        shards_base = SHARDS_DIRS[0]
        data = await file.read()
        if not data:
            raise HTTPException(status_code=400, detail="Arquivo vazio")

        # Proteção: camada 1 (tamanho) + controle econômico (saldo)
        # Categoria A: custo proporcional a tamanho × meses de storage.
        _ok, _msg = _antispam.check_file_size(data)
        if not _ok:
            raise HTTPException(status_code=413, detail=_msg)
        _w_spam = Wallet.from_seed(normalize_mnemonic(mnemonic), passphrase=passphrase)
        _storage_months = storage_months if storage_months > 0 else None  # None = usa default
        _ok, _msg, _cost = _antispam.check_balance(
            EVENT_LEDGER.blocks_dir, _w_spam.address, "upload",
            size_bytes=len(data), storage_months=_storage_months,
        )
        if not _ok:
            raise HTTPException(status_code=402, detail=_msg)
        # Resolve meses efetivos para incluir no response
        try:
            from capsula.services.pricing_engine import STORAGE_MONTHS_DEF
            _eff_months = storage_months if storage_months > 0 else STORAGE_MONTHS_DEF
        except Exception:
            _eff_months = max(1, storage_months or 1)

        # Deduplicação enterprise: autoridade = Registry (Ledger)
        # Se já existir e não forçado, pedimos confirmação do usuário.
        try:
            import hashlib as _hashlib
            fh = _hashlib.sha256(data).hexdigest()
            reg = registry.lookup_file_hash(ledger_root=_ledger_root(), file_hash=fh)
            mode = (access_mode or "private").strip().lower()
            if mode not in ("private", "public"):
                mode = "private"

            # Política: PUBLIC não permite duplicar o MESMO conteúdo (evita "NFT fake").
            # Se já existe no ledger, sempre retornamos alerta (mesmo se force_copy=true).
            if reg and reg.get("exists") and mode == 'public':
                return {
                    "duplicate_detected": True,
                    "file_hash": fh,
                    "original": reg.get("original"),
                    "access_mode": mode,
                    "not_allowed": True,
                    "hint": "Arquivo PUBLIC já existe no registry (ledger). Não é permitido subir novamente o mesmo conteúdo em PUBLIC. Use o BID existente.",
                }

            if reg and reg.get("exists") and not force_copy:
                decision = ("COPY_PRIVATE" if mode == "private" else "REFERENCE_PUBLIC")

                # Dedup jurídico: registramos a detecção ANTES da decisão.
                try:
                    wtmp = Wallet.from_seed(normalize_mnemonic(mnemonic), passphrase=passphrase)
                    record_event(CapsulaEvent(type='DUPLICATE_DETECTED', fingerprint=wtmp.fingerprint, address=wtmp.address, bid=None, file_hash=str(fh), timestamp=now_ts(), meta={
                        'route': 'api:/bid/upload',
                        'access_mode': mode,
                        'recommended_decision': decision,
                        'original': reg.get('original'),
                    }))
                except Exception:
                    pass

                return {
                    "duplicate_detected": True,
                    "file_hash": fh,
                    "original": reg.get("original"),
                    "access_mode": mode,
                    "recommended_decision": decision,
                    "hint": (
                        "Arquivo já existe no registry (ledger). "
                        "PRIVATE: cria shards locais (cópia independente) + registra decisão no ledger. "
                        "PUBLIC: pode criar referência. "
                        "Envie novamente com force_copy=true para confirmar."
                    ),
                }
        except Exception:
            pass

        mode = (access_mode or "private").strip().lower()
        if mode not in ("private", "public"):
            mode = "private"

        if not upload_bytes:
            raise HTTPException(status_code=501, detail="Funcionalidade proprietária (Bifrost Uploader) não disponível neste nó público.")

        result, manifest = upload_bytes(
            mnemonic=mnemonic,
            passphrase=passphrase,
            shards_base=shards_base,
            filename=file.filename or "upload.bin",
            data=data,
            is_public=(mode == "public"),
        )

        # Dedup jurídico (confirmação explícita): se force_copy=true e o manifest traz origin/dedup_detected,
        # registramos um evento de decisão.
        try:
            if force_copy:
                wtmp = Wallet.from_seed(normalize_mnemonic(mnemonic), passphrase=passphrase)
                o = (manifest or {}).get('origin') if isinstance(manifest, dict) else None
                record_event(CapsulaEvent(type='DUPLICATE_DECISION', fingerprint=wtmp.fingerprint, address=wtmp.address, bid=int(result.bid), file_hash=str(result.file_hash), timestamp=now_ts(), meta={
                    'route': 'api:/bid/upload',
                    'access_mode': mode,
                    'decision': ('COPY_PRIVATE' if mode=='private' else 'REFERENCE_PUBLIC'),
                    'user_confirmed': True,
                    'origin': o,
                }))
        except Exception:
            pass

        # Auditoria de distribuição de shards (rede voluntária)
        try:
            sn = (manifest or {}).get('storage_nodes') if isinstance(manifest, dict) else None
            shs = (manifest or {}).get('shards') if isinstance(manifest, dict) else None
            if isinstance(sn, dict) and isinstance(shs, list):
                # index por cor -> (hash, seq)
                by_color = {}
                for it in shs:
                    if not isinstance(it, dict):
                        continue
                    c = it.get('color')
                    if not c:
                        continue
                    by_color[str(c)] = {'hash': it.get('hash'), 'sequence': it.get('sequence'), 'filename': it.get('filename')}

                wtmp = Wallet.from_seed(normalize_mnemonic(mnemonic), passphrase=passphrase)
                for color, peers in sn.items():
                    info = by_color.get(str(color)) or {}
                    shard_hash_val = info.get('hash')
                    record_event(CapsulaEvent(type='SHARD_STORED_REMOTE', fingerprint=wtmp.fingerprint, address=wtmp.address, bid=int(result.bid), file_hash=str(result.file_hash), timestamp=now_ts(), meta={
                        'color': str(color),
                        'sequence': info.get('sequence'),
                        'shard_hash': shard_hash_val,
                        'filename': info.get('filename'),
                        'peers': peers,
                        'replication': len(peers) if isinstance(peers, list) else 0,
                        'route': 'api:/bid/upload',
                    }))
                    # Registra no NodeShardRegistry para Proof-of-Storage
                    if shard_hash_val and isinstance(peers, list):
                        for peer_url in peers:
                            try:
                                matched = next(
                                    (n for n in _node_tracker._tracker.active_nodes() if n.url == peer_url),
                                    None,
                                )
                                if matched:
                                    _node_shard_registry.register_shard(matched.node_id, shard_hash_val)
                            except Exception:
                                pass
        except Exception:
            pass
        # print(">>> UPDATE INDEX CHAMADO", manifest.get("case_id"))
        # registra no filesystem virtual (metadata)
        try:
            w = Wallet.from_seed(normalize_mnemonic(mnemonic), passphrase=passphrase)
            target_path = path or ("/" + (result.filename or "upload.bin").lstrip("/"))
            fs_service.register_upload(
                shards_base=shards_base,
                fingerprint=w.fingerprint,
                path=target_path,
                bid=int(result.bid),
                file_hash=str(result.file_hash),
                size=int(result.size_original),
            )
        except Exception:
            pass

        # registra evento leve (não guarda shards)
        try:
            w = Wallet.from_seed(normalize_mnemonic(mnemonic), passphrase=passphrase)
            record_event(
                CapsulaEvent(
                    type="UPLOAD",
                    fingerprint=w.fingerprint,
                    address=w.address,
                    bid=int(result.bid),
                    file_hash=str(result.file_hash),
                    timestamp=now_ts(),
                    filename=str(result.filename),
                    size_original=int(result.size_original),
                    meta={"shards_base": str(shards_base)},
                )
            )
        

            # Registro global de conteúdo (origem/cópia)
            try:
                o = (manifest or {}).get('origin') if isinstance(manifest, dict) else None
                otype = (o or {}).get('type') if isinstance(o, dict) else None
                if otype == 'copy':
                    record_event(CapsulaEvent(type='DOCUMENT_COPY_CREATED', fingerprint=w.fingerprint, address=w.address, bid=int(result.bid), file_hash=str(result.file_hash), timestamp=now_ts(), meta={'route':'api:/bid/upload', 'origin': o}))
                else:
                    record_event(CapsulaEvent(type='DOCUMENT_REGISTERED', fingerprint=w.fingerprint, address=w.address, bid=int(result.bid), file_hash=str(result.file_hash), timestamp=now_ts(), meta={'route':'api:/bid/upload'}))
            except Exception:
                pass

            # Taxa de upload: queima tokens proporcional ao tamanho
            try:
                if _cost > 0:
                    record_event(CapsulaEvent(
                        type='TOKEN_BURN',
                        fingerprint=w.fingerprint,
                        address=w.address,
                        bid=0,
                        file_hash='',
                        timestamp=now_ts(),
                        meta={
                            'token': 'CEDUCOIN',
                            'from': w.address,
                            'amount': _cost,
                            'reason': 'upload_fee',
                            'size_bytes': len(data),
                            'storage_months': _eff_months,
                            'price_per_kb': _get_pricing_engine().get_price_per_kb(),
                        },
                    ))
            except Exception:
                pass

            # Registra upload no PricingEngine para ajuste dinâmico de preço
            try:
                _get_pricing_engine().record_upload()
            except Exception:
                pass
        except Exception:
            pass

        # ==========================================================
        # Atualizar índice global de cases
        # ==========================================================
        # atualizar índice se existir case_id
        try:
            manifest_path = Path(result.bid_dir) / "manifest.json"
            if manifest_path.exists():
                manifest = json.loads(manifest_path.read_text())
                update_index_from_manifest(manifest, str(result.bid))
        except Exception as e:
            print("INDEX ERROR:", e)

        return {
            "bid": result.bid,
            "bid_dir": result.bid_dir,
            "filename": result.filename,
            "file_hash": result.file_hash,
            "size_original": result.size_original,
            "fingerprint": result.fingerprint,
            "shards_base": str(shards_base),
        }
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=400, detail=str(e))


@app.get("/chain/head")
def chain_head() -> dict:
    """Altura e hash do último bloco, e de qual rede este nó é (genesis).

    É a primeira coisa que um peer pergunta: se o genesis não bate, os dois
    nós estão em redes diferentes e não adianta continuar.
    """
    return {
        "index": int(EVENT_LEDGER._last_index),
        "hash": str(EVENT_LEDGER._last_hash or ""),
        "genesis": GENESIS["genesis"] if GENESIS.get("compativel") else GENESIS.get("bloco_1_local"),
        "compativel": bool(GENESIS.get("compativel")),
        "consenso": bool(NO_CONSENSO),
    }


@app.get("/chain/hashes")
def chain_hashes(de: int = 1, ate: int = 1) -> dict:
    """Hashes de um intervalo de blocos (até 1000). Leve: sem os eventos.

    Serve para dois nós acharem o último bloco em comum sem baixar blocos inteiros.
    """
    from capsula.node.ledger_sync import MAX_HASHES_POR_PEDIDO, hashes_locais
    if de < 1 or ate < de:
        raise HTTPException(400, "intervalo inválido")
    if ate - de + 1 > MAX_HASHES_POR_PEDIDO:
        raise HTTPException(400, f"no máximo {MAX_HASHES_POR_PEDIDO} por pedido")
    hs = hashes_locais(EVENT_LEDGER.blocks_dir, de, ate)
    return {"hashes": [{"index": i, "hash": h} for i, h in sorted(hs.items())]}


# ==========================================================
# Consenso (capsula/consenso). Só responde com a rede configurada com validadores.
# ==========================================================

def _no_consenso():
    if NO_CONSENSO is None:
        raise HTTPException(404, "esta rede não usa consenso (rede.json sem validadores)")
    return NO_CONSENSO


class _ConsensoEventoIn(BaseModel):
    # dict = um evento; list = os eventos de uma requisição, que entram juntos
    evento: dict | list


class _ConsensoConfirmarIn(BaseModel):
    bloco: dict
    certificado: dict


@app.get("/consenso/status")
def consenso_status() -> dict:
    if NO_CONSENSO is None:
        return {"ativo": False}
    return {**NO_CONSENSO.status(), "rede": CONSENSO.nome, "operador": CONSENSO.operador,
            "validadores_da_rede": list(CONSENSO.validadores)}


@app.post("/consenso/evento")
def consenso_evento(body: _ConsensoEventoIn) -> dict:
    """Evento repassado por outro nó para entrar num bloco (ele ainda será julgado)."""
    ok, msg = _no_consenso().receber_evento(body.evento)
    if not ok:
        raise HTTPException(400, msg)
    return {"ok": True, "detalhe": msg}


@app.post("/consenso/votar")
def consenso_votar(body: dict) -> dict:
    ok, r = _no_consenso().votar(body)
    if not ok:
        raise HTTPException(409, r.get("motivo") or "voto recusado")
    return r


@app.get("/consenso/voto/{altura}")
def consenso_voto(altura: int) -> dict:
    """O voto deste nó nesta altura — responde mesmo sem voto (ver bft.voto_publico)."""
    return _no_consenso().voto_publico(altura)


@app.post("/consenso/confirmar")
def consenso_confirmar(body: _ConsensoConfirmarIn) -> dict:
    ok, msg = _no_consenso().confirmar(body.bloco, body.certificado)
    if not ok:
        raise HTTPException(409, msg)
    return {"ok": True, "detalhe": msg}


@app.get("/chain/blocks")
def chain_blocks(limit: int = 20, offset: int = 0) -> dict:
    """Ledger definitivo (filesystem-only) com paginação.

    Inclui blocos legados (.json) e novos (.block).
    """

    files = list_block_files(EVENT_LEDGER.blocks_dir, limit=limit, offset=offset)
    total = count_block_files(EVENT_LEDGER.blocks_dir)
    blocks = []
    for p in files:
        try:
            b = load_block(str(p))
            blocks.append(summarize_block(b, path=str(p)))
        except Exception:
            continue

    return {
        "count": len(blocks),
        "total": total,
        "offset": offset,
        "nodes_active": len(get_nodes()) or 1,
        "blocks": blocks,
    }


_CAMPOS_PRIVADOS_EVENTO = ('ip', 'user_agent', 'client_ip')


def _sanitizar_bloco_publico(bloco: dict) -> dict:
    """Remove dados pessoais do bloco antes de expor publicamente.

    O ledger interno guarda o IP em alguns eventos (ex.: controle de abuso do
    airdrop). Esse endpoint é público e sem autenticação, então devolvê-lo
    permitiria ligar endereço de carteira -> IP, quebrando o pseudonimato.
    O bloco em disco não muda: a limpeza é só na resposta.
    """
    if not isinstance(bloco, dict):
        return bloco
    eventos = bloco.get('events')
    if not isinstance(eventos, list):
        return bloco
    limpos = []
    redigido = False
    for ev in eventos:
        if isinstance(ev, dict) and isinstance(ev.get('meta'), dict):
            meta = {k: v for k, v in ev['meta'].items() if k not in _CAMPOS_PRIVADOS_EVENTO}
            if len(meta) != len(ev['meta']):
                redigido = True
            ev = {**ev, 'meta': meta}
        limpos.append(ev)
    saida = {**bloco, 'events': limpos}
    if redigido:
        # sem o campo removido o merkle não fecha: quem sincroniza precisa saber
        # que este bloco não é verificável, em vez de achar que o peer mentiu
        saida['redigido'] = True
    return saida


@app.get("/chain/block")
def chain_block(path: str | None = None, index: int | None = None) -> dict:
    """Carrega o JSON do bloco do ledger definitivo.

    Aceita ?path=<caminho_absoluto> ou ?index=<N>.
    Dados pessoais (IP) são removidos da resposta — ver _sanitizar_bloco_publico.
    """

    try:
        if path is None and index is None:
            raise HTTPException(status_code=400, detail="Informe path ou index")
        if index is not None:
            # Constrói o caminho a partir do índice
            block_path = EVENT_LEDGER.blocks_dir / f"block_{index:08d}.block"
            if not block_path.exists():
                # Tenta formato legado .json
                block_path = EVENT_LEDGER.blocks_dir / f"block_{index:08d}.json"
            path = str(block_path)
        bloco = _sanitizar_bloco_publico(load_block(path))
        if NO_CONSENSO is not None and isinstance(bloco, dict) and bloco.get("index"):
            cert = NO_CONSENSO.certificado(int(bloco["index"]))
            if cert:
                bloco["certificado"] = cert
        return bloco
    except HTTPException:
        raise
    except FileNotFoundError as e:
        raise HTTPException(status_code=404, detail=str(e))
    except Exception as e:
        raise HTTPException(status_code=400, detail=str(e))


@app.get('/bid/public')
def bid_public(request: Request, fingerprint: str, bid: int, background: BackgroundTasks):
    """Download público (sem seed) para BIDs com access_mode=public.

    - Lê manifest do BID
    - Usa chave derivada do owner (sha256(owner_address))
    - Materializa e retorna FileResponse
    """
    try:
        bid_dir = _find_bid_dir(fingerprint, bid)
        if not bid_dir:
            raise HTTPException(status_code=404, detail='BID não encontrado')
        manifest_path = bid_dir / 'manifest.json'
        if not manifest_path.exists():
            raise HTTPException(status_code=404, detail='manifest não encontrado')
        manifest = json.loads(manifest_path.read_text(encoding='utf-8'))
        mode = str(manifest.get('access_mode') or 'private').lower()
        if mode != 'public':
            raise HTTPException(status_code=403, detail='BID não é público')

        filename = manifest.get('filename') or f'bid_{bid:06d}.bin'
        suffix = Path(filename).suffix or '.bin'
        tmp = tempfile.NamedTemporaryFile(prefix=f'capsula_pub_{fingerprint}_{bid:06d}_', suffix=suffix, delete=False)
        tmp_path = tmp.name
        tmp.close()

        if not materialize_bid_to_path:
            raise HTTPException(status_code=501, detail="Funcionalidade proprietária (Bifrost Materializer) não disponível neste nó público.")

        # Materialização pública: chamamos o materializer com mnemonic dummy;
        # Ele usa access_mode=public para escolher a chave pelo owner.
        materialize_bid_to_path(
            mnemonic='abandon abandon abandon abandon abandon abandon abandon abandon abandon abandon abandon about',
            passphrase='',
            bid=bid,
            shards_dirs=SHARDS_DIRS,
            pkg_dir=PKG_DIR,
            output_path=tmp_path,
            dono_fingerprint=fingerprint,   # a pasta é do dono, não da seed fictícia
        )

        media_type, _ = mimetypes.guess_type(filename)
        if not media_type:
            media_type = 'application/octet-stream'

        background.add_task(_cleanup_file, tmp_path)

        # Evento de acesso público
        try:
            audit_document_access(request=request, action="public_download", fingerprint=fingerprint, address="", bid=int(bid), file_hash=str(manifest.get("file_hash") or ""), meta={"route": "api:/bid/public"})
            # mantém evento ACCESS por compatibilidade
            record_event(CapsulaEvent(type="ACCESS", fingerprint=fingerprint, address="", bid=int(bid), file_hash=str(manifest.get("file_hash") or ""), timestamp=now_ts(), filename=str(filename), meta={"route": "api:/bid/public"}))
        except Exception:
            pass

        return FileResponse(tmp_path, media_type=media_type, filename=filename, headers={'Cache-Control': 'no-store'}, background=background)

    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=400, detail=str(e))


@app.post("/bid/materialize")
def bid_materialize(request: Request, body: BidMaybe, background: BackgroundTasks):
    try:
        mnemonic, passphrase = _resolve_creds(request, body.mnemonic, body.passphrase)

        # Usa a wallet só para achar o BID e nomear o tmp corretamente
        w = Wallet.from_seed(normalize_mnemonic(mnemonic), passphrase=passphrase)
        bid_dir = _find_bid_dir(w.fingerprint, body.bid)
        if not bid_dir:
            raise HTTPException(status_code=404, detail="BID não encontrado")

        filename = f"bid_{body.bid:06d}.bin"
        manifest_path = bid_dir / "manifest.json"
        if manifest_path.exists():
            try:
                manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
                filename = manifest.get("filename") or filename
            except Exception:
                pass

        suffix = Path(filename).suffix or ".bin"
        tmp = tempfile.NamedTemporaryFile(prefix=f"capsula_bid_{body.bid:06d}_", suffix=suffix, delete=False)
        tmp_path = tmp.name
        tmp.close()

        if not materialize_bid_to_path:
            raise HTTPException(status_code=501, detail="Funcionalidade proprietária (Bifrost Materializer) não disponível neste nó público.")

        # Garçom: chama o materializer
        materialize_bid_to_path(
            mnemonic=mnemonic,
            passphrase=passphrase,
            bid=body.bid,
            shards_dirs=SHARDS_DIRS,
            pkg_dir=PKG_DIR,
            output_path=tmp_path,
        )

        media_type, _ = mimetypes.guess_type(filename)
        if not media_type:
            media_type = "application/octet-stream"

        background.add_task(_cleanup_file, tmp_path)

        # registra evento leve (não guarda shards)
        try:
            expected_file_hash = None
            if manifest_path.exists():
                try:
                    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
                    expected_file_hash = manifest.get("file_hash")
                except Exception:
                    pass

            record_event(
                CapsulaEvent(
                    type="MATERIALIZE",
                    fingerprint=w.fingerprint,
                    address=w.address,
                    bid=int(body.bid),
                    file_hash=str(expected_file_hash or ""),
                    timestamp=now_ts(),
                    filename=str(filename),
                    meta={"route": "api:/bid/materialize"},
                )
            )

            audit_document_access(request=request, action="materialize", fingerprint=w.fingerprint, address=w.address, bid=int(body.bid), file_hash=str(expected_file_hash or ''), meta={"route": "api:/bid/materialize"})

            # ==========================================
        except Exception:
            pass

        return FileResponse(
            tmp_path,
            media_type=media_type,
            filename=filename,
            headers={"Cache-Control": "no-store"},
            background=background,
        )

    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=400, detail=str(e))


# ==========================================================
# Consensus endpoints (PoA soft)
# ==========================================================


@app.post("/consensus/submit-block")
async def consensus_submit_block(request: Request):
    """Recebe um bloco de um peer e tenta anexar ao ledger local.

    MVP:
    - valida core (hash/merkle)
    - só aceita se for o próximo bloco (extends head)

    Desligado por padrão. Sem autenticação, qualquer pessoa na internet podia
    empurrar um bloco válido — por exemplo, cunhando moeda para si — e ele
    entrava na chain. A sincronização agora é por PUXAR, de peers confiáveis
    (ver capsula/node/rede.py), então este endpoint não é mais necessário.
    CAPSULA_ACEITAR_BLOCOS_EMPURRADOS=1 religa (só em rede fechada).
    """
    if os.environ.get("CAPSULA_ACEITAR_BLOCOS_EMPURRADOS", "") != "1":
        raise HTTPException(status_code=403, detail=(
            "este nó não aceita blocos empurrados; a sincronização é feita "
            "puxando de peers confiáveis"))
    try:
        body = await request.json()
        ok, msg = EVENT_LEDGER.accept_block(body)
        if not ok:
            raise HTTPException(status_code=400, detail=msg)
        return {"ok": True, "message": msg}
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=400, detail=str(e))


@app.post("/consensus/validate-block")
async def consensus_validate_block(request: Request):
    """Valida bloco proposto por outro nó (rede privada).

    Segurança (Ed25519 por nó — sem segredo compartilhado):
    - exige headers X-Capsula-Node-Id + X-Capsula-Signature
    - assinatura Ed25519 do body feita pela chave PRIVADA do nó que envia
    - verificada com a chave PÚBLICA daquele node-id, registrada em
      CAPSULA_CONSENSUS_NODES ("id=url|pubkey")
    """
    from capsula.consensus.node_registry import get_node

    body = await request.body()
    node_id = request.headers.get("X-Capsula-Node-Id", "")
    sig = request.headers.get("X-Capsula-Signature", "")

    node = get_node(node_id) if node_id else None
    if node is None:
        raise HTTPException(status_code=403, detail="node not authorized")
    if not node.pubkey:
        raise HTTPException(status_code=403, detail="node has no registered public key")

    if not verify_body(body, sig, node.pubkey):
        raise HTTPException(status_code=403, detail="invalid signature")

    try:
        block = json.loads(body.decode("utf-8"))
    except Exception:
        raise HTTPException(status_code=400, detail="invalid json")

    ok, detail = validate_block_core(block)
    return {"valid": ok, "detail": detail}


# ==========================================================
# Ledger endpoints (auditoria)
# ==========================================================

# ==========================================================
# BID TIMELINE (audit trail)
# ==========================================================

@app.get("/cases/search")
def search_case(case_id: str | None = None, q: str | None = None):
    """
    Busca um processo pelo ID (?case_id=) ou por texto livre (?q=).
    """
    index = load_index()
    cases_dict = index.get("cases", {})

    if case_id:
        case = cases_dict.get(case_id)
        if not case:
            raise HTTPException(404, "case não encontrado")
        return {"case_id": case_id, "data": case}

    if q:
        q_lower = q.lower()
        results = []
        for cid, cdata in cases_dict.items():
            text = (cid + " " + json.dumps(cdata, ensure_ascii=False)).lower()
            if q_lower in text:
                results.append({"case_id": cid, "data": cdata})
        return {"query": q, "total": len(results), "results": results}

    raise HTTPException(400, "Informe case_id ou q")


@app.get("/cases/by-address")
def search_by_address(address: str):
    """
    Lista todos os processos que um endereço participou.
    """
    index = load_index()

    cases = index["addresses"].get(address)
    if not cases:
        return {"address": address, "cases": []}

    result = []

    for case_id in cases:
        case_data = index["cases"].get(case_id)
        if case_data:
            result.append({
                "case_id": case_id,
                "data": case_data
            })

    return {
        "address": address,
        "cases": result
    }

# ==========================================================
# Filesystem virtual (Dropbox-like)
# ==========================================================


@app.get("/fs/list")
def fs_list(request: Request, path: str = "/", mnemonic: str | None = None, passphrase: str = "") -> dict:
    """Lista pasta virtual.

    - Com session auth ON: usa sessão e ignora mnemonic/passphrase.
    - Com OFF: aceita mnemonic/passphrase (query) para MVP local.
    """

    w = _identidade(request, mnemonic, passphrase)
    shards_base = SHARDS_DIRS[0]
    return fs_service.list_path(shards_base=shards_base, fingerprint=w.fingerprint, path=path)


@app.post("/fs/mkdir")
def fs_mkdir(request: Request, body: FsMkdirIn) -> dict:
    w = _identidade(request, body.mnemonic, body.passphrase)
    shards_base = SHARDS_DIRS[0]
    return fs_service.mkdir(shards_base=shards_base, fingerprint=w.fingerprint, path=body.path)


@app.post("/fs/rename")
def fs_rename(request: Request, body: FsRenameIn) -> dict:
    w = _identidade(request, body.mnemonic, body.passphrase)
    shards_base = SHARDS_DIRS[0]
    return fs_service.rename(
        shards_base=shards_base,
        fingerprint=w.fingerprint,
        old_path=body.old_path,
        new_path=body.new_path,
    )


@app.post("/fs/move")
def fs_move(request: Request, body: FsMoveIn) -> dict:
    m, p = _resolve_creds(request, body.mnemonic, body.passphrase)
    w = Wallet.from_seed(normalize_mnemonic(m), passphrase=p)
    shards_base = SHARDS_DIRS[0]
    return fs_service.move(
        shards_base=shards_base,
        fingerprint=w.fingerprint,
        src_path=body.src_path,
        dst_folder=body.dst_folder,
    )


# ==========================================================
# Filesystem v2 — event sourcing (FS_* / PUB_* no ledger)
# ==========================================================

def _fs_wallet_and_key(request: Request, mnemonic, passphrase):
    """Resolve wallet e master_key para operações FS v2."""
    m, p = _resolve_creds(request, mnemonic, passphrase)
    w = Wallet.from_seed(normalize_mnemonic(m), passphrase=p)
    master_key = derive_fs_master_key(w.seed)
    chain = FS_CHAIN_REGISTRY.get(w.address)
    return w, master_key, chain


def _fs_event_response(event: FsLedgerEvent, extra: dict | None = None) -> dict:
    return {
        "ok": True,
        "event_id": event.event_id,
        "event_type": event.event_type,
        "sequence": event.sequence,
        **(extra or {}),
    }


@app.post("/fs/v2/folder/create")
def fs_v2_folder_create(request: Request, body: FsV2FolderCreateIn) -> dict:
    """Cria pasta. Registra FS_FOLDER_CREATE no ledger."""
    w, master_key, chain = _fs_wallet_and_key(request, body.mnemonic, body.passphrase)
    folder_id = new_id_128()
    event = chain.build(
        "FS_FOLDER_CREATE",
        FolderCreatePayload(folder_id=folder_id, parent_id=body.parent_id, name=body.name),
        master_key=master_key,
    )
    record_fs_event(event)
    chain.commit(event)
    return _fs_event_response(event, {"folder_id": folder_id})


@app.post("/fs/v2/folder/rename")
def fs_v2_folder_rename(request: Request, body: FsV2FolderRenameIn) -> dict:
    """Renomeia pasta. Registra FS_FOLDER_RENAME no ledger."""
    w, master_key, chain = _fs_wallet_and_key(request, body.mnemonic, body.passphrase)
    event = chain.build(
        "FS_FOLDER_RENAME",
        FolderRenamePayload(folder_id=body.folder_id, name=body.name),
        master_key=master_key,
    )
    record_fs_event(event)
    chain.commit(event)
    return _fs_event_response(event)


@app.post("/fs/v2/folder/move")
def fs_v2_folder_move(request: Request, body: FsV2FolderMoveIn) -> dict:
    """Move pasta para outro pai. Registra FS_FOLDER_MOVE no ledger."""
    w, master_key, chain = _fs_wallet_and_key(request, body.mnemonic, body.passphrase)
    event = chain.build(
        "FS_FOLDER_MOVE",
        FolderMovePayload(folder_id=body.folder_id, new_parent_id=body.new_parent_id),
        master_key=master_key,
    )
    record_fs_event(event)
    chain.commit(event)
    return _fs_event_response(event)


@app.post("/fs/v2/folder/delete")
def fs_v2_folder_delete(request: Request, body: FsV2FolderDeleteIn) -> dict:
    """Deleta pasta (e filhos se recursive=True). Registra FS_FOLDER_DELETE no ledger."""
    w, master_key, chain = _fs_wallet_and_key(request, body.mnemonic, body.passphrase)
    event = chain.build(
        "FS_FOLDER_DELETE",
        FolderDeletePayload(folder_id=body.folder_id, recursive=body.recursive),
        master_key=master_key,
    )
    record_fs_event(event)
    chain.commit(event)
    return _fs_event_response(event)


@app.post("/fs/v2/file/register")
def fs_v2_file_register(request: Request, body: FsV2FileRegisterIn) -> dict:
    """Registra arquivo já enviado ao storage. Registra FS_FILE_UPLOAD no ledger."""
    w, master_key, chain = _fs_wallet_and_key(request, body.mnemonic, body.passphrase)
    file_id = new_id_128()
    event = chain.build(
        "FS_FILE_UPLOAD",
        FileUploadPayload(
            file_id=file_id,
            parent_id=body.parent_id,
            name=body.name,
            mime=body.mime,
            size_bytes=body.size_bytes,
            blob_cid=body.blob_cid,
            file_key=body.file_key,
        ),
        master_key=master_key,
    )
    record_fs_event(event)
    chain.commit(event)
    return _fs_event_response(event, {"file_id": file_id})


@app.post("/fs/v2/file/rename")
def fs_v2_file_rename(request: Request, body: FsV2FileRenameIn) -> dict:
    """Renomeia arquivo. Registra FS_FILE_RENAME no ledger."""
    w, master_key, chain = _fs_wallet_and_key(request, body.mnemonic, body.passphrase)
    event = chain.build(
        "FS_FILE_RENAME",
        FileRenamePayload(file_id=body.file_id, name=body.name),
        master_key=master_key,
    )
    record_fs_event(event)
    chain.commit(event)
    return _fs_event_response(event)


@app.post("/fs/v2/file/move")
def fs_v2_file_move(request: Request, body: FsV2FileMoveIn) -> dict:
    """Move arquivo para outra pasta. Registra FS_FILE_MOVE no ledger."""
    w, master_key, chain = _fs_wallet_and_key(request, body.mnemonic, body.passphrase)
    event = chain.build(
        "FS_FILE_MOVE",
        FileMovePayload(file_id=body.file_id, new_parent_id=body.new_parent_id),
        master_key=master_key,
    )
    record_fs_event(event)
    chain.commit(event)
    return _fs_event_response(event)


@app.post("/fs/v2/file/delete")
def fs_v2_file_delete(request: Request, body: FsV2FileDeleteIn) -> dict:
    """Envia arquivo para lixeira (permanent=False) ou deleta definitivamente.
    Registra FS_FILE_DELETE no ledger."""
    w, master_key, chain = _fs_wallet_and_key(request, body.mnemonic, body.passphrase)
    event = chain.build(
        "FS_FILE_DELETE",
        FileDeletePayload(file_id=body.file_id, permanent=body.permanent),
        master_key=master_key,
    )
    record_fs_event(event)
    chain.commit(event)
    return _fs_event_response(event)


@app.post("/fs/v2/file/restore")
def fs_v2_file_restore(request: Request, body: FsV2FileRestoreIn) -> dict:
    """Restaura arquivo da lixeira. Registra FS_FILE_RESTORE no ledger."""
    w, master_key, chain = _fs_wallet_and_key(request, body.mnemonic, body.passphrase)
    event = chain.build(
        "FS_FILE_RESTORE",
        FileRestorePayload(file_id=body.file_id, restore_to=body.restore_to),
        master_key=master_key,
    )
    record_fs_event(event)
    chain.commit(event)
    return _fs_event_response(event)


@app.post("/fs/v2/tree")
def fs_v2_tree(request: Request, body: WalletMaybe) -> dict:
    """
    Reconstrói e retorna a árvore completa do filesystem via replay do ledger.

    Replay é determinístico: mesmo ledger → mesmo estado.
    Retorna árvore navegável com pastas, arquivos e lixeira.

    Nota: replay completo (sem snapshot). Para produção, usar snapshot + replay incremental.
    """
    w, master_key, _ = _fs_wallet_and_key(request, body.mnemonic, body.passphrase)
    state = replay_from_ledger(EVENT_LEDGER, master_key, w.address)

    if not state.is_valid():
        raise HTTPException(
            status_code=409,
            detail={
                "error": "INCONSISTENT",
                "message": "Filesystem inconsistente. Execute reparação.",
                "reason": state.error,
            },
        )

    ok, invariant_errors = validate_state_invariants(state)
    tree = state.to_tree()
    tree["invariants_ok"] = ok
    if not ok:
        tree["invariant_errors"] = invariant_errors

    return tree


@app.get("/fs/v2/events")
def fs_v2_events(
    request: Request,
    mnemonic: str | None = None,
    passphrase: str = "",
    limit: int = 100,
    include_pending: bool = False,
) -> dict:
    """Lista eventos FS v2 do owner autenticado (mais recentes primeiro)."""
    w = _identidade(request, mnemonic, passphrase)
    events = EVENT_LEDGER.iter_fs_events_by_owner(
        w.address, limit=limit, include_pending=include_pending
    )
    # Remove payload do retorno (privado) — retorna apenas envelope
    safe = [
        {k: v for k, v in ev.items() if k not in ("payload", "_block", "_pending")}
        for ev in events
    ]
    return {"owner_bid": w.address, "count": len(safe), "events": safe}


# ==========================================================
# Economia dinâmica — preço e stats da rede
# ==========================================================

@app.get("/network/price")
def network_price() -> dict:
    """Preço atual de upload por KB e GB, com tendência e reward_rate dos nodes."""
    s = _get_pricing_engine().get_stats()
    return {
        "price_per_kb":        s["price_per_kb"],
        "price_per_gb":        s["price_per_gb_month"],
        "price_per_gb_brl":    s["price_per_gb_month_brl"],
        "reward_rate_per_gb":  s["reward_rate_per_gb"],
        "trend":               s["trend"],
        "usage_pct":           s["usage_pct"],
        "window_remaining_s":  s["window_remaining_s"],
    }


@app.get("/network/stats")
def network_stats() -> dict:
    """Estatísticas completas da economia dinâmica: histórico, configuração, contadores."""
    return _get_pricing_engine().get_stats()


@app.post("/ledger/mine")
def ledger_mine() -> dict:
    """Minerar bloco manualmente e acionar ajuste de preço."""
    if CONSENSO.ativo:
        raise HTTPException(409, "com consenso, blocos só nascem por proposta e votos dos validadores")
    mined = EVENT_LEDGER.mine_once(force=True)
    # Ajuste dinâmico de preço a cada bloco minerado
    try:
        _get_pricing_engine().trigger_adjustment()
    except Exception:
        pass
    return {"ok": True, "mined": mined}


@app.get("/ledger/validate")
def ledger_validate() -> dict:
    ok, msg, stats = EVENT_LEDGER.validate_chain()
    return {"valid": ok, "message": msg, "stats": stats}


@app.get("/ledger/status")
def ledger_status() -> dict:
    return EVENT_LEDGER.status()


@app.get("/ledger/stats")
def ledger_stats() -> dict:
    """Estatísticas completas do ledger: blocos, eventos, tipos, endereços ativos."""
    import collections

    total_blocks = count_block_files(EVENT_LEDGER.blocks_dir)
    pending = EVENT_LEDGER.pending_count()

    # Agrega eventos de todos os blocos
    event_types: dict = collections.Counter()
    addresses: set = set()
    total_events = 0

    all_files = sorted(
        list(EVENT_LEDGER.blocks_dir.glob("block_*.block")) +
        list(EVENT_LEDGER.blocks_dir.glob("block_*.json"))
    )
    for fp in all_files:
        try:
            b = json.loads(fp.read_text(encoding="utf-8"))
            for ev in b.get("events") or []:
                if not isinstance(ev, dict):
                    continue
                total_events += 1
                t = ev.get("type") or ev.get("event") or "UNKNOWN"
                event_types[t] += 1
                addr = ev.get("address") or ev.get("fingerprint")
                if addr:
                    addresses.add(addr)
        except Exception:
            continue

    return {
        "total_blocks": total_blocks,
        "total_events": total_events,
        "pending_events": pending,
        "unique_addresses": len(addresses),
        "event_types": dict(event_types.most_common()),
        "head_hash": EVENT_LEDGER._last_hash or "",
        "head_index": EVENT_LEDGER._last_index,
    }


@app.get("/ledger/pending")
def ledger_pending(limit: int = 200) -> dict:
    """Retorna eventos pendentes (mempool) do ledger enterprise.

    Observação: isso é um explorer/debug endpoint; a fonte jurídica continua sendo blocks/*.block.
    """
    try:
        evs = EVENT_LEDGER.iter_pending_events(limit=int(limit))
    except Exception:
        evs = []
    return {"count": len(evs), "events": evs}


@app.get("/events/recent")
def events_recent(limit: int = 200) -> dict:
    return {"events": EVENT_LEDGER.iter_recent_events(limit=limit)}


@app.get("/events/by_wallet")
def events_by_wallet(fingerprint: str, limit: int = 200) -> dict:
    return {"fingerprint": fingerprint, "events": EVENT_LEDGER.events_by_fingerprint(fingerprint, limit=limit)}


@app.get("/events/feed")
def events_feed(
    limit: int = 50,
    event_type: str | None = None,
    address: str | None = None,
    q: str | None = None,
) -> dict:
    """Feed de eventos com filtros opcionais.

    - ?event_type=UPLOAD  → filtra por tipo
    - ?address=CAPS...    → filtra por endereço ou fingerprint
    - ?q=texto            → busca texto livre em todos os campos
    """
    evs = EVENT_LEDGER.iter_recent_events(limit=max(limit, 2000))

    if event_type:
        et = event_type.upper()
        evs = [e for e in evs if (e.get("type") or e.get("event") or "").upper() == et]

    if address:
        evs = [e for e in evs if address in (e.get("address", "") or e.get("fingerprint", "") or "")]

    if q:
        q_lower = q.lower()
        evs = [e for e in evs if q_lower in json.dumps(e, ensure_ascii=False).lower()]

    return {
        "total": len(evs),
        "limit": limit,
        "filters": {"event_type": event_type, "address": address, "q": q},
        "events": evs[:limit],
    }


@app.get("/events/by_bid")
def events_by_bid(fingerprint: str, bid: int, limit: int = 200) -> dict:
    return {"fingerprint": fingerprint, "bid": bid, "events": EVENT_LEDGER.events_by_bid(fingerprint, bid, limit=limit)}


@app.get("/registry/file")
def registry_file(file_hash: str, limit_copies: int = 2000) -> dict:
    """Registry oficial por ledger: original/cópias por file_hash.

    Fonte de verdade: blocks/*.block.
    """
    try:
        return registry.get_file_registry(blocks_dir=EVENT_LEDGER.blocks_dir, file_hash=file_hash, limit_copies=int(limit_copies))
    except Exception as e:
        raise HTTPException(status_code=400, detail=str(e))


@app.post("/registry/rebuild-cache")
def registry_rebuild_cache() -> dict:
    """Reconstrói cube_index (cache) a partir do ledger (fonte de verdade).

    Útil após migração/import.
    """
    try:
        from capsula.services import cube_index
        return registry.rebuild_cube_cache(blocks_dir=EVENT_LEDGER.blocks_dir, cube_index_mod=cube_index)
    except Exception as e:
        raise HTTPException(status_code=400, detail=str(e))


@app.post('/token/genesis')
def token_genesis(body: TokenGenesisIn) -> dict:
    """Executa GENESIS mint (uma única vez).

    Proteção:
    - trava via ~/.capsula/token/token.meta.json
    - opcional: exige CAPSULA_TOKEN_GENESIS_SECRET

    ATENÇÃO: use só em ambiente controlado.
    """
    try:
        token = str(body.token or 'CEDUCOIN').upper()
        if token != 'CEDUCOIN':
            raise HTTPException(400, 'token não suportado (MVP: CEDUCOIN)')

        expected = os.environ.get('CAPSULA_TOKEN_GENESIS_SECRET', '').strip()
        if expected:
            if not body.secret or str(body.secret).strip() != expected:
                raise HTTPException(403, 'secret inválido')

        # already initialized?
        if TOKEN_META_FILE.exists():
            try:
                meta = json.loads(TOKEN_META_FILE.read_text(encoding='utf-8'))
                if meta.get('genesis_done'):
                    raise HTTPException(409, 'genesis já executado')
            except HTTPException:
                raise
            except Exception:
                # se corrompido, não permite executar de novo
                raise HTTPException(409, 'token.meta.json inválido; abortando')

        to = str(body.to or '').strip()
        amt = float(body.amount or 0)
        if not to or amt <= 0:
            raise HTTPException(400, 'to/amount inválidos')

        record_event(CapsulaEvent(type='TOKEN_MINT', fingerprint='', address='', bid=0, file_hash='', timestamp=now_ts(), meta={
            'token': 'CEDUCOIN',
            'to': to,
            'amount': amt,
            'reason': 'genesis',
            'route': 'api:/token/genesis',
        }))

        TOKEN_META_FILE.write_text(json.dumps({'genesis_done': True, 'token': 'CEDUCOIN', 'to': to, 'amount': amt, 'at': now_ts()}, indent=2), encoding='utf-8')

        return {'ok': True, 'genesis_done': True, 'token': 'CEDUCOIN', 'to': to, 'amount': amt}
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=400, detail=str(e))


@app.post('/token/faucet')
def token_faucet(body: TokenFaucetIn) -> dict:
    """Faucet DEV (opcional).

    Habilita com env: CAPSULA_DEV_FAUCET=1
    """
    if os.environ.get('CAPSULA_DEV_FAUCET', '0') not in ('1','true','yes','on'):
        raise HTTPException(404, 'not found')
    try:
        token = str(body.token or 'CEDUCOIN').upper()
        if token != 'CEDUCOIN':
            raise HTTPException(400, 'token não suportado (MVP: CEDUCOIN)')
        to = str(body.to or body.address or '').strip()
        amt = float(body.amount or 0)
        if not to or amt <= 0:
            raise HTTPException(400, 'to/address e amount são obrigatórios')

        record_event(CapsulaEvent(type='TOKEN_MINT', fingerprint='', address='', bid=0, file_hash='', timestamp=now_ts(), meta={
            'token': 'CEDUCOIN',
            'to': to,
            'amount': amt,
            'reason': 'dev_faucet',
            'route': 'api:/token/faucet',
        }))

        return {'ok': True, 'token': 'CEDUCOIN', 'to': to, 'amount': amt}
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=400, detail=str(e))


@app.post('/token/airdrop')
def token_airdrop(body: TokenAirdropIn, request: Request) -> dict:
    """Airdrop de boas-vindas (produção).

    Limites:
    - 1 por endereço (para sempre)
    - CAPSULA_AIRDROP_MAX_IP_DAY por IP por dia (default 3)
    - CAPSULA_AIRDROP_MAX_TOTAL_DAY por dia no sistema (default 1000)
    - Respeita MAX_SUPPLY
    """
    address = str(body.address or "").strip()
    if not address:
        raise HTTPException(400, "address obrigatório")

    ip = _client_ip(request)
    ok, msg = _token_economics.check_airdrop(EVENT_LEDGER.blocks_dir, address, ip)
    if not ok:
        raise HTTPException(409, msg)

    amt = _token_economics.AIRDROP_AMOUNT
    lock_days = _token_economics.AIRDROP_LOCK_DAYS
    try:
        pool_addr = _token_economics.POOL_ADDRESSES["AIRDROP"]
        record_event(CapsulaEvent(
            type='TOKEN_TRANSFER',
            fingerprint='', address='', bid=0, file_hash='',
            timestamp=now_ts(),
            meta={
                'token': 'CEDUCOIN',
                'from': pool_addr,
                'to': address,
                'amount': amt,
                'reason': 'airdrop_welcome',
            },
        ))
        record_event(CapsulaEvent(
            type='AIRDROP_GRANTED',
            fingerprint='', address=address, bid=0, file_hash='',
            timestamp=now_ts(),
            meta={
                'token': 'CEDUCOIN',
                'to': address,
                'amount': amt,
                'lock_days': lock_days,
            },
        ))
        _token_economics.record_airdrop(address, ip)
        _token_economics.get_lock_store().lock(address, amt, lock_days, "airdrop_lock")
    except Exception as e:
        raise HTTPException(500, f"Erro ao registrar airdrop: {e}")

    return {
        'ok': True,
        'address': address,
        'amount': amt,
        'token': 'CEDUCOIN',
        'locked_for_days': lock_days,
        'msg': (
            f'Bem-vindo! {amt:.1f} CEDUCOIN adicionados. '
            f'Ficam bloqueados para transferência por {lock_days} dias — '
            f'use para fazer uploads à vontade!'
        ),
    }


# ==========================================================
# Venda / recompra de CEDUCOIN (o inverso da compra)
#
# Na compra o usuário paga primeiro e recebe as moedas depois. Aqui é o
# operador que paga — então as moedas do vendedor são TRAVADAS na criação da
# ordem. Sem isso ele venderia, receberia o Pix e gastaria as mesmas moedas
# antes da confirmação.
# ==========================================================

@app.get('/token/sell/cotacao')
def token_sell_cotacao() -> dict:
    """Quanto vale vender agora, e quanto ainda cabe no caixa do dia."""
    store = _token_economics.get_sell_store()
    return {
        'preco_compra_brl':   _token_economics.CEDU_PRICE_BRL,
        'preco_recompra_brl': _token_economics.CEDU_BUYBACK_BRL,
        'spread_brl':         round(_token_economics.CEDU_PRICE_BRL
                                    - _token_economics.CEDU_BUYBACK_BRL, 4),
        'minimo_cedu':        _token_economics.SELL_MIN_CEDU,
        'maximo_cedu':        _token_economics.SELL_MAX_CEDU,
        'caixa_disponivel_brl': store.caixa_disponivel_brl(),
        'prazo_pagamento_horas': _token_economics.SELL_PAY_DEADLINE_H,
        'disponivel': bool(_token_economics.PIX_KEY) and store.caixa_disponivel_brl() > 0,
    }


@app.post('/token/sell/create_order')
def token_sell_create_order(request: Request, body: TokenSellCreateIn) -> dict:
    """Cria a ordem de venda e TRAVA as moedas na pool.

    A partir daqui o vendedor não pode mais gastar essas moedas: ou ele
    recebe o Pix, ou cancela após o prazo e elas voltam.
    """
    try:
        w = _identidade(request, body.mnemonic, body.passphrase)
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(400, str(e))

    qtd = float(body.amount_cedu or 0)
    pix = str(body.pix_key or '').strip()
    store = _token_economics.get_sell_store()

    if not pix:
        raise HTTPException(400, 'informe a chave Pix que vai receber o dinheiro')
    if qtd <= 0:
        raise HTTPException(400, 'amount_cedu deve ser positivo')
    if qtd < _token_economics.SELL_MIN_CEDU:
        raise HTTPException(400, f'mínimo por ordem: {_token_economics.SELL_MIN_CEDU:g} CEDUCOIN')
    if qtd > _token_economics.SELL_MAX_CEDU:
        raise HTTPException(400, f'máximo por ordem: {_token_economics.SELL_MAX_CEDU:g} CEDUCOIN')
    if not _token_economics.PIX_KEY:
        raise HTTPException(503, 'recompra não configurada. Contate o administrador.')

    saldo = token_service.get_balance(blocks_dir=EVENT_LEDGER.blocks_dir,
                                      address=w.address, token='CEDUCOIN')
    if saldo < qtd:
        raise HTTPException(400, f'saldo insuficiente: tem {saldo:g}, quer vender {qtd:g}')

    # tokens travados (ex.: airdrop com lock) não podem ser sacados —
    # senão a venda vira rota para burlar o bloqueio
    _lock_ok, _lock_msg = _token_economics.get_lock_store().check_transfer(w.address, qtd, saldo)
    if not _lock_ok:
        raise HTTPException(403, _lock_msg)

    valor_brl = round(qtd * _token_economics.CEDU_BUYBACK_BRL, 2)
    if valor_brl > store.caixa_disponivel_brl():
        raise HTTPException(409, (
            f'caixa do dia esgotado. Disponível agora: '
            f'R$ {store.caixa_disponivel_brl():.2f}. Tente uma quantidade menor '
            f'ou volte amanhã.'
        ))

    order = store.create(w.address, qtd, pix, _client_ip(request))

    # TRAVA: as moedas saem do vendedor e ficam na pool até a ordem fechar
    pool = _token_economics.POOL_ADDRESSES['SALE']
    record_event(CapsulaEvent(
        type='TOKEN_TRANSFER', fingerprint=w.fingerprint, address=w.address,
        bid=0, file_hash='', timestamp=now_ts(),
        meta={'token': 'CEDUCOIN', 'from': w.address, 'to': pool, 'amount': qtd,
              'reason': 'sell_lock', 'order_id': order['order_id'],
              'amount_brl': valor_brl, 'route': 'api:/token/sell/create_order'},
    ))

    return {
        'ok': True,
        'order_id':    order['order_id'],
        'amount_cedu': qtd,
        'amount_brl':  valor_brl,
        'pix_destino': pix,
        'status':      order['status'],
        'prazo_pagamento': order['prazo_pagamento'],
        'msg': (
            f'Ordem criada. {qtd:g} CEDUCOIN foram travados e você receberá '
            f'R$ {valor_brl:.2f} na chave Pix informada em até '
            f'{_token_economics.SELL_PAY_DEADLINE_H:g}h. Se o pagamento não sair '
            f'nesse prazo, você pode cancelar e recuperar as moedas.'
        ),
        'aviso': ('O valor de recompra é menor que o de compra '
                  f'(R$ {_token_economics.CEDU_BUYBACK_BRL:g} contra '
                  f'R$ {_token_economics.CEDU_PRICE_BRL:g} por CEDUCOIN).'),
    }


@app.get('/token/sell/order/{order_id}')
def token_sell_order_status(order_id: str) -> dict:
    """Consulta uma ordem de venda (sem expor o IP de quem criou)."""
    order = _token_economics.get_sell_store().get(order_id)
    if not order:
        raise HTTPException(404, 'ordem não encontrada')
    return {k: v for k, v in order.items() if k != 'ip'}


@app.get('/token/sell/orders')
def token_sell_orders(address: str = '') -> dict:
    """Ordens de venda de um endereço (ou todas, para o operador)."""
    orders = _token_economics.get_sell_store().list_orders(address or None)
    return {'count': len(orders),
            'orders': [{k: v for k, v in o.items() if k != 'ip'} for o in orders]}


@app.post('/token/sell/pay')
def token_sell_pay(body: TokenSellPayIn) -> dict:
    """Operador confirma que fez o Pix. As moedas travadas ficam com a pool.

    Protegido por CAPSULA_SELL_WEBHOOK_SECRET — sem ele, qualquer um marcaria
    ordens como pagas e o vendedor perderia as moedas sem receber nada.
    """
    store = _token_economics.get_sell_store()
    ok, msg = store.marcar_pago(body.order_id, body.webhook_secret, body.comprovante)
    if not ok:
        raise HTTPException(400, msg)

    order = store.get(body.order_id)
    record_event(CapsulaEvent(
        type='SELL_PAID', fingerprint='', address=str(order['address']),
        bid=0, file_hash='', timestamp=now_ts(),
        meta={'order_id': order['order_id'], 'amount_cedu': order['amount_cedu'],
              'amount_brl': order['amount_brl'], 'comprovante': order.get('comprovante', ''),
              'reason': 'sell_paid'},
    ))
    return {'ok': True, 'order_id': order['order_id'], 'status': 'pago',
            'amount_brl': order['amount_brl']}


@app.post('/token/sell/cancel')
def token_sell_cancel(request: Request, body: TokenSellCancelIn) -> dict:
    """Prazo venceu sem pagamento: o vendedor recupera as moedas travadas."""
    try:
        w = _identidade(request, body.mnemonic, body.passphrase)
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(400, str(e))

    store = _token_economics.get_sell_store()
    order = store.get(body.order_id)
    if not order:
        raise HTTPException(404, 'ordem não encontrada')
    if order['address'] != w.address:
        raise HTTPException(403, 'esta ordem não é sua')

    # marca primeiro: se duas requisicoes chegarem juntas, so uma passa daqui
    # e so uma emite o evento de devolucao
    pode, motivo = store.marcar_cancelada(body.order_id, 'prazo de pagamento expirado')
    if not pode:
        raise HTTPException(409, motivo)

    # devolve as moedas travadas
    pool = _token_economics.POOL_ADDRESSES['SALE']
    record_event(CapsulaEvent(
        type='TOKEN_TRANSFER', fingerprint=w.fingerprint, address=w.address,
        bid=0, file_hash='', timestamp=now_ts(),
        meta={'token': 'CEDUCOIN', 'from': pool, 'to': w.address,
              'amount': order['amount_cedu'], 'reason': 'sell_refund',
              'order_id': order['order_id'], 'route': 'api:/token/sell/cancel'},
    ))

    return {'ok': True, 'order_id': order['order_id'], 'status': 'cancelada',
            'devolvido_cedu': order['amount_cedu'],
            'msg': 'Prazo vencido sem pagamento. As moedas voltaram para você.'}


@app.get('/token/airdrop/stats')
def token_airdrop_stats() -> dict:
    """Estatísticas públicas do airdrop."""
    return _token_economics.airdrop_stats()


@app.post('/token/buy/create_order')
def token_buy_create_order(body: TokenBuyCreateIn, request: Request) -> dict:
    """Cria uma ordem de compra via Pix.

    Retorna a chave Pix e o valor em BRL a transferir.
    O token é mintado após confirmação do pagamento via /token/buy/webhook.

    Configurar:
      CAPSULA_PIX_KEY       = chave Pix do operador
      CAPSULA_CEDU_PRICE_BRL = preço em R$ (default 2.0)
    """
    address = str(body.address or "").strip()
    if not address:
        raise HTTPException(400, "address obrigatório")
    if body.amount_cedu <= 0:
        raise HTTPException(400, "amount_cedu deve ser positivo")

    # Verifica se a pool de venda tem saldo suficiente
    _pool_sale = _token_economics.POOL_ADDRESSES["SALE"]
    _pool_sale_bal = token_service.get_balance(
        blocks_dir=EVENT_LEDGER.blocks_dir, address=_pool_sale, token="CEDUCOIN"
    )
    if _pool_sale_bal < body.amount_cedu:
        raise HTTPException(409, (
            f"Pool de venda insuficiente. "
            f"Disponível: {_pool_sale_bal:,.4f} CEDUCOIN."
        ))

    if not _token_economics.PIX_KEY:
        raise HTTPException(503, "Pagamento via Pix não configurado. Contate o administrador.")

    ip = _client_ip(request)
    store = _token_economics.get_buy_store()
    store.expire_old()
    order = store.create(address, body.amount_cedu, ip)

    return {
        'ok': True,
        'order_id':   order['order_id'],
        'address':    order['address'],
        'amount_cedu': order['amount_cedu'],
        'amount_brl': order['amount_brl'],
        'pix_key':    order['pix_key'],
        'expires_at': order['expires_at'],
        'status':     order['status'],
        'msg': (
            f"Transfira R$ {order['amount_brl']:.2f} para a chave Pix "
            f"'{order['pix_key']}' com o ID {order['order_id'][:8]} no campo mensagem. "
            f"Seu crédito de {order['amount_cedu']} CEDUCOIN será liberado após confirmação."
        ),
    }


@app.get('/token/buy/order/{order_id}')
def token_buy_order_status(order_id: str) -> dict:
    """Consulta o status de uma ordem de compra."""
    store = _token_economics.get_buy_store()
    order = store.get(order_id)
    if not order:
        raise HTTPException(404, "ordem não encontrada")
    return {k: v for k, v in order.items() if k != 'ip'}  # não expõe IP


@app.post('/token/buy/webhook')
def token_buy_webhook(body: TokenBuyWebhookIn) -> dict:
    """Confirma pagamento e minta tokens. Chamado pelo gateway de pagamento ou admin.

    Configurar CAPSULA_BUY_WEBHOOK_SECRET para validar a origem.
    """
    store = _token_economics.get_buy_store()
    ok, msg = store.confirm_paid(body.order_id, body.webhook_secret)
    if not ok:
        raise HTTPException(400, msg)

    order = store.get(body.order_id)
    if not order:
        raise HTTPException(404, "ordem não encontrada após confirmação")

    # Verifica saldo da pool de venda (não minta novo supply)
    pool_addr = _token_economics.POOL_ADDRESSES["SALE"]
    pool_bal = token_service.get_balance(
        blocks_dir=EVENT_LEDGER.blocks_dir, address=pool_addr, token="CEDUCOIN"
    )
    if pool_bal < order['amount_cedu']:
        raise HTTPException(503, (
            f"Pool de venda sem saldo suficiente. "
            f"Disponível: {pool_bal:.4f} CEDUCOIN, solicitado: {order['amount_cedu']}."
        ))

    try:
        record_event(CapsulaEvent(
            type='TOKEN_TRANSFER',
            fingerprint='', address='', bid=0, file_hash='',
            timestamp=now_ts(),
            meta={
                'token': 'CEDUCOIN',
                'from': pool_addr,
                'to': order['address'],
                'amount': order['amount_cedu'],
                'reason': 'purchase_pix',
                'order_id': order['order_id'],
                'amount_brl': order['amount_brl'],
            },
        ))
        store.mark_minted(body.order_id)
    except Exception as e:
        raise HTTPException(500, f"Erro ao transferir da pool: {e}")

    return {
        'ok': True,
        'order_id': order['order_id'],
        'address': order['address'],
        'amount_cedu': order['amount_cedu'],
        'status': 'minted',
    }


@app.get('/token/supply')
def token_supply() -> dict:
    """Informações públicas sobre o supply do CEDUCOIN."""
    total_minted = _token_economics.get_circulating_supply(EVENT_LEDGER.blocks_dir)
    # Soma saldos das pools (ainda não distribuído)
    pool_total = sum(
        token_service.get_balance(
            blocks_dir=EVENT_LEDGER.blocks_dir,
            address=addr,
            token="CEDUCOIN"
        )
        for addr in _token_economics.POOL_ADDRESSES.values()
    )
    in_circulation = max(0.0, total_minted - pool_total)
    return {
        'token': 'CEDUCOIN',
        'max_supply': _token_economics.MAX_SUPPLY,
        'total_minted': round(total_minted, 4),
        'in_circulation': round(in_circulation, 4),  # em mãos de usuários
        'in_pools': round(pool_total, 4),              # reservado nas pools
        'cedu_price_brl': _token_economics.CEDU_PRICE_BRL,
        'airdrop_amount': _token_economics.AIRDROP_AMOUNT,
    }


@app.get('/token/pools')
def token_pools() -> dict:
    """Saldos públicos das pools internas do protocolo Capsula."""
    pools = {}
    for key, addr in _token_economics.POOL_ADDRESSES.items():
        bal = token_service.get_balance(
            blocks_dir=EVENT_LEDGER.blocks_dir, address=addr, token="CEDUCOIN"
        )
        genesis = _token_economics.POOL_GENESIS[addr]
        pools[key] = {
            "address": addr,
            "balance": round(bal, 4),
            "genesis": genesis,
            "distributed": round(genesis - bal, 4),
            "pct_remaining": round(bal / genesis * 100, 2) if genesis > 0 else 0.0,
        }
    return {"token": "CEDUCOIN", "pools": pools}


@app.get('/token/balance')
def token_balance(address: str, token: str = 'CEDUCOIN') -> dict:
    try:
        bal = token_service.get_balance(blocks_dir=EVENT_LEDGER.blocks_dir, address=address, token=token)
        lock_info = _token_economics.get_lock_store().lock_info(address)
        free = bal - lock_info.get("amount", 0.0) if lock_info.get("locked") else bal
        return {
            'address': address,
            'token': token.upper(),
            'balance': bal,
            'free': round(max(0.0, free), 6),
            'lock': lock_info,
        }
    except Exception as e:
        raise HTTPException(status_code=400, detail=str(e))


@app.post('/token/transfer')
def token_transfer(request: Request, body: TokenTransferIn) -> dict:
    try:
        w = _identidade(request, body.mnemonic, body.passphrase)
        token = str(body.token or 'CEDUCOIN').upper()
        if token != 'CEDUCOIN':
            raise HTTPException(400, 'token não suportado (MVP: CEDUCOIN)')
        to = str(body.to or '').strip()
        amt = float(body.amount or 0)
        if not to or amt <= 0:
            raise HTTPException(400, 'to/amount inválidos')

        from capsula.services.pricing_engine import LEDGER_FEE as _transfer_gas
        _total_needed = round(amt + _transfer_gas, 8)
        bal = token_service.get_balance(blocks_dir=EVENT_LEDGER.blocks_dir, address=w.address, token=token)
        if bal < _total_needed:
            raise HTTPException(400, f'saldo insuficiente: tem {bal}, precisa {_total_needed} ({amt} + {_transfer_gas} gas)')

        # Verifica lock de airdrop — tokens bloqueados não podem ser transferidos
        _lock_ok, _lock_msg = _token_economics.get_lock_store().check_transfer(w.address, amt, bal)
        if not _lock_ok:
            raise HTTPException(403, _lock_msg)

        record_event(CapsulaEvent(type='TOKEN_TRANSFER', fingerprint=w.fingerprint, address=w.address, bid=0, file_hash='', timestamp=now_ts(), meta={
            'token': token,
            'from': w.address,
            'to': to,
            'amount': amt,
            'route': 'api:/token/transfer',
        }))
        # Gas fixo de transferência — Categoria B (protocolo)
        record_event(CapsulaEvent(type='TOKEN_BURN', fingerprint=w.fingerprint, address=w.address, bid=0, file_hash='', timestamp=now_ts(), meta={
            'token': 'CEDUCOIN', 'from': w.address, 'amount': _transfer_gas,
            'reason': 'transfer_gas', 'category': 'B',
        }))

        return {'ok': True, 'token': token, 'from': w.address, 'to': to, 'amount': amt, 'gas': _transfer_gas}
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=400, detail=str(e))


# ==========================================================
# Escrow de entrega (marketplace P2P)
#
# Fluxo: criar (trava) -> enviar -> liberar com a chave.
# Travas: sem envio no prazo -> reembolso; sem confirmação após o envio ->
# libera ao vendedor (impede extorsão). Disputa -> árbitro decide.
# ==========================================================

_DIA = 24 * 3600.0


def _escrow_state(order_id: str):
    """Estado atual da ordem, recalculado dos eventos do ledger."""
    st = _escrow.compute_state(ledger_root=_ledger_root(), order_id=order_id)
    if not st.existe:
        raise HTTPException(404, 'ordem não encontrada')
    return st


def _escrow_mover(*, de: str, para: str, valor: int, token: str, w, order_id: str, motivo: str) -> None:
    """Move o saldo gravando um TOKEN_TRANSFER no ledger."""
    record_event(CapsulaEvent(
        type='TOKEN_TRANSFER', fingerprint=w.fingerprint, address=w.address,
        bid=0, file_hash='', timestamp=now_ts(),
        meta={'token': token, 'from': de, 'to': para, 'amount': float(valor),
              'route': f'api:/escrow/{motivo}', 'order_id': order_id},
    ))


def _escrow_registrar(ev: dict, w) -> None:
    """Grava o evento de escrow no ledger, preservando o meta do módulo."""
    record_event(CapsulaEvent(
        type=ev['type'], fingerprint=w.fingerprint, address=w.address,
        bid=0, file_hash='', timestamp=float(ev['timestamp']), meta=ev['meta'],
    ))


@app.post('/escrow/criar')
def escrow_criar(request: Request, body: EscrowCriarIn) -> dict:
    """Comprador cria a ordem: as moedas ficam TRAVADAS no endereço de escrow.

    Devolve a CHAVE DE ENTREGA uma única vez — é o comprador que a guarda e
    só a passa ao receber o produto. O servidor guarda apenas o hash.
    """
    try:
        w = _identidade(request, body.mnemonic, body.passphrase)

        valor = int(body.valor or 0)
        vendedor = str(body.vendedor or '').strip()
        if valor <= 0:
            raise HTTPException(400, 'valor deve ser positivo')
        if not vendedor:
            raise HTTPException(400, 'vendedor é obrigatório')
        if vendedor == w.address:
            raise HTTPException(400, 'comprador e vendedor não podem ser o mesmo')

        saldo = token_service.get_balance(blocks_dir=EVENT_LEDGER.blocks_dir,
                                          address=w.address, token='CEDUCOIN')
        if saldo < valor:
            raise HTTPException(400, f'saldo insuficiente: tem {saldo}, precisa {valor}')

        # tokens travados (ex.: airdrop com lock de 14 dias) não podem ir para escrow —
        # senão o escrow viraria uma rota para burlar o bloqueio
        _lock_ok, _lock_msg = _token_economics.get_lock_store().check_transfer(
            w.address, float(valor), saldo)
        if not _lock_ok:
            raise HTTPException(403, _lock_msg)

        ev, chave = _escrow.evento_criar(
            comprador=w.address, vendedor=vendedor, valor=valor,
            arbitro=str(body.arbitro or ''), listing_id=str(body.listing_id or ''),
            prazo_envio=float(body.prazo_envio_dias or 7.0) * _DIA,
        )
        order_id = ev['meta']['order_id']

        _escrow_registrar(ev, w)

        # compra veio de um anúncio: dá baixa no estoque
        if body.listing_id:
            it = _listings.get_listing(ledger_root=_ledger_root(), listing_id=body.listing_id)
            if it and it.disponivel():
                _escrow_registrar(
                    _listings.evento_vendido(listing_id=body.listing_id, order_id=order_id), w)
        _escrow_mover(de=w.address, para=ev['meta']['escrow_address'], valor=valor,
                      token='CEDUCOIN', w=w, order_id=order_id, motivo='criar')

        return {
            'ok': True,
            'order_id': order_id,
            'escrow_address': ev['meta']['escrow_address'],
            'valor': valor,
            'vendedor': vendedor,
            'chave_entrega': chave,
            'aviso': 'GUARDE ESTA CHAVE. Ela não é mostrada de novo e só você a tem. '
                     'Passe-a ao vendedor apenas quando receber o produto.',
        }
    except HTTPException:
        raise
    except ValueError as e:
        raise HTTPException(400, str(e))
    except Exception as e:
        raise HTTPException(status_code=400, detail=str(e))


@app.post('/escrow/enviar')
def escrow_enviar(request: Request, body: EscrowEnviarIn) -> dict:
    """Vendedor marca como enviado (inicia o prazo de confirmação)."""
    try:
        w = _identidade(request, body.mnemonic, body.passphrase)
        st = _escrow_state(body.order_id)

        if w.address != st.vendedor:
            raise HTTPException(403, 'apenas o vendedor pode marcar como enviado')
        if st.estado != _escrow.AGUARDANDO_ENVIO:
            raise HTTPException(409, f'ordem não está aguardando envio (estado: {st.estado})')

        ev = _escrow.evento_enviar(
            order_id=st.order_id, vendedor=w.address, rastreio=str(body.rastreio or ''),
            prazo_confirmacao=float(body.prazo_confirmacao_dias or 14.0) * _DIA)
        _escrow_registrar(ev, w)

        st2 = _escrow.compute_state(ledger_root=_ledger_root(), order_id=st.order_id)
        return {'ok': True, 'estado': st2.estado, 'prazo_confirmacao': st2.prazo_confirmacao}
    except HTTPException:
        raise
    except ValueError as e:
        raise HTTPException(400, str(e))
    except Exception as e:
        raise HTTPException(status_code=400, detail=str(e))


@app.post('/escrow/liberar')
def escrow_liberar(request: Request, body: EscrowLiberarIn) -> dict:
    """Comprador confirma o recebimento com a chave: paga o vendedor."""
    try:
        w = _identidade(request, body.mnemonic, body.passphrase)
        st = _escrow_state(body.order_id)

        if w.address != st.comprador:
            raise HTTPException(403, 'apenas o comprador pode liberar com a chave')

        ev = _escrow.evento_liberar(order_id=st.order_id, chave=str(body.chave or ''), state=st)
        _escrow_registrar(ev, w)
        _escrow_mover(de=st.escrow_address, para=st.vendedor, valor=st.valor,
                      token=st.token, w=w, order_id=st.order_id, motivo='liberar')

        return {'ok': True, 'estado': _escrow.CONCLUIDA, 'pago_para': st.vendedor,
                'valor': st.valor}
    except HTTPException:
        raise
    except ValueError as e:
        # chave inválida / estado errado
        raise HTTPException(400, str(e))
    except Exception as e:
        raise HTTPException(status_code=400, detail=str(e))


@app.post('/escrow/liberar-por-prazo')
def escrow_liberar_prazo(request: Request, body: EscrowOrderIn) -> dict:
    """Comprador sumiu após o envio: vendedor recebe (anti-extorsão)."""
    try:
        w = _identidade(request, body.mnemonic, body.passphrase)
        st = _escrow_state(body.order_id)

        if w.address != st.vendedor:
            raise HTTPException(403, 'apenas o vendedor pode acionar o prazo')

        ev = _escrow.evento_liberar_por_prazo(order_id=st.order_id, state=st)
        _escrow_registrar(ev, w)
        _escrow_mover(de=st.escrow_address, para=st.vendedor, valor=st.valor,
                      token=st.token, w=w, order_id=st.order_id, motivo='liberar-por-prazo')

        return {'ok': True, 'estado': _escrow.CONCLUIDA, 'pago_para': st.vendedor,
                'valor': st.valor, 'motivo': 'prazo de confirmação expirado'}
    except HTTPException:
        raise
    except ValueError as e:
        raise HTTPException(409, str(e))
    except Exception as e:
        raise HTTPException(status_code=400, detail=str(e))


@app.post('/escrow/reembolsar')
def escrow_reembolsar(request: Request, body: EscrowOrderIn) -> dict:
    """Vendedor não enviou no prazo: comprador recupera o dinheiro."""
    try:
        w = _identidade(request, body.mnemonic, body.passphrase)
        st = _escrow_state(body.order_id)

        if w.address != st.comprador:
            raise HTTPException(403, 'apenas o comprador pode pedir o reembolso')

        ev = _escrow.evento_reembolsar_por_prazo(order_id=st.order_id, state=st)
        _escrow_registrar(ev, w)
        _escrow_mover(de=st.escrow_address, para=st.comprador, valor=st.valor,
                      token=st.token, w=w, order_id=st.order_id, motivo='reembolsar')

        return {'ok': True, 'estado': _escrow.REEMBOLSADA, 'devolvido_para': st.comprador,
                'valor': st.valor, 'motivo': 'prazo de envio expirado'}
    except HTTPException:
        raise
    except ValueError as e:
        raise HTTPException(409, str(e))
    except Exception as e:
        raise HTTPException(status_code=400, detail=str(e))


@app.post('/escrow/contestar')
def escrow_contestar(request: Request, body: EscrowContestarIn) -> dict:
    """Comprador ou vendedor abre disputa (congela até o árbitro decidir)."""
    try:
        w = _identidade(request, body.mnemonic, body.passphrase)
        st = _escrow_state(body.order_id)

        if w.address not in (st.comprador, st.vendedor):
            raise HTTPException(403, 'apenas comprador ou vendedor podem contestar')
        if st.estado not in (_escrow.AGUARDANDO_ENVIO, _escrow.EM_TRANSITO):
            raise HTTPException(409, f'ordem não pode ser contestada (estado: {st.estado})')
        if not st.arbitro:
            raise HTTPException(409, 'esta ordem não tem árbitro designado')

        ev = _escrow.evento_contestar(order_id=st.order_id, autor=w.address,
                                      motivo=str(body.motivo or ''))
        _escrow_registrar(ev, w)
        return {'ok': True, 'estado': _escrow.EM_DISPUTA, 'arbitro': st.arbitro}
    except HTTPException:
        raise
    except ValueError as e:
        raise HTTPException(400, str(e))
    except Exception as e:
        raise HTTPException(status_code=400, detail=str(e))


@app.post('/escrow/arbitrar')
def escrow_arbitrar(request: Request, body: EscrowArbitrarIn) -> dict:
    """Árbitro designado decide a disputa (2-de-3)."""
    try:
        w = _identidade(request, body.mnemonic, body.passphrase)
        st = _escrow_state(body.order_id)

        if w.address != st.arbitro:
            raise HTTPException(403, 'apenas o árbitro designado pode decidir')

        favorecido = str(body.favorecido or '').strip()
        ev = _escrow.evento_arbitrar(order_id=st.order_id, arbitro=w.address,
                                     favorecido=favorecido,
                                     justificativa=str(body.justificativa or ''), state=st)
        _escrow_registrar(ev, w)
        _escrow_mover(de=st.escrow_address, para=favorecido, valor=st.valor,
                      token=st.token, w=w, order_id=st.order_id, motivo='arbitrar')

        return {'ok': True, 'favorecido': favorecido, 'valor': st.valor}
    except HTTPException:
        raise
    except ValueError as e:
        raise HTTPException(400, str(e))
    except Exception as e:
        raise HTTPException(status_code=400, detail=str(e))


# ==========================================================
# Anúncios de produto (vitrine do marketplace)
# ==========================================================

@app.post('/anuncios/criar')
def anuncio_criar(request: Request, body: AnuncioCriarIn) -> dict:
    """Publica um anúncio. Só o dono pode alterá-lo depois."""
    try:
        w = _identidade(request, body.mnemonic, body.passphrase)

        _ok, _msg = _antispam.check_rate(w.address, 'anuncio')
        if not _ok:
            raise HTTPException(429, _msg)

        ev = _listings.evento_criar(
            vendedor=w.address, titulo=body.titulo, preco=int(body.preco),
            categoria=body.categoria, tipo=body.tipo, descricao=body.descricao,
            fotos=list(body.fotos or []), estoque=int(body.estoque), regiao=body.regiao)
        _escrow_registrar(ev, w)
        return {'ok': True, 'listing_id': ev['meta']['listing_id'],
                'aviso': 'o anúncio aparece na vitrine após a confirmação do bloco'}
    except HTTPException:
        raise
    except ValueError as e:
        raise HTTPException(400, str(e))
    except Exception as e:
        raise HTTPException(status_code=400, detail=str(e))


@app.get('/anuncios/buscar')
def anuncio_buscar(q: str = '', categoria: str = '', tipo: str = '', vendedor: str = '',
                   preco_min: int = 0, preco_max: int = 0, ordenar: str = 'recentes',
                   limite: int = 24, offset: int = 0) -> dict:
    """Vitrine: busca por texto (ignora acento), categoria, tipo, faixa de preço."""
    return _listings.buscar(
        ledger_root=_ledger_root(), q=q, categoria=categoria, tipo=tipo,
        vendedor=vendedor, preco_min=preco_min, preco_max=preco_max,
        ordenar=ordenar, limite=min(int(limite), 100), offset=int(offset))


@app.get('/anuncios/categorias')
def anuncio_categorias() -> dict:
    return {'categorias': _listings.CATEGORIAS,
            'tipos': [_listings.TIPO_FISICO, _listings.TIPO_DIGITAL]}


@app.post('/anuncios/atualizar')
def anuncio_atualizar(request: Request, body: AnuncioAtualizarIn) -> dict:
    try:
        w = _identidade(request, body.mnemonic, body.passphrase)
        it = _listings.get_listing(ledger_root=_ledger_root(), listing_id=body.listing_id)
        if not it:
            raise HTTPException(404, 'anúncio não encontrado')
        if it.vendedor != w.address:
            raise HTTPException(403, 'apenas o dono pode alterar o anúncio')

        ev = _listings.evento_atualizar(listing_id=body.listing_id, vendedor=w.address,
                                        campos=dict(body.campos or {}))
        _escrow_registrar(ev, w)
        return {'ok': True, 'listing_id': body.listing_id}
    except HTTPException:
        raise
    except ValueError as e:
        raise HTTPException(400, str(e))
    except Exception as e:
        raise HTTPException(status_code=400, detail=str(e))


@app.post('/anuncios/pausar')
def anuncio_pausar(request: Request, body: AnuncioIdIn) -> dict:
    return _anuncio_acao(request, body, _listings.evento_pausar, 'pausado')


@app.post('/anuncios/reativar')
def anuncio_reativar(request: Request, body: AnuncioIdIn) -> dict:
    return _anuncio_acao(request, body, _listings.evento_reativar, 'ativo')


@app.post('/anuncios/encerrar')
def anuncio_encerrar(request: Request, body: AnuncioIdIn) -> dict:
    return _anuncio_acao(request, body, _listings.evento_encerrar, 'encerrado')


def _anuncio_acao(request: Request, body: AnuncioIdIn, construtor, novo_estado: str) -> dict:
    try:
        w = _identidade(request, body.mnemonic, body.passphrase)
        it = _listings.get_listing(ledger_root=_ledger_root(), listing_id=body.listing_id)
        if not it:
            raise HTTPException(404, 'anúncio não encontrado')
        if it.vendedor != w.address:
            raise HTTPException(403, 'apenas o dono pode alterar o anúncio')

        ev = construtor(listing_id=body.listing_id, vendedor=w.address)
        _escrow_registrar(ev, w)
        return {'ok': True, 'listing_id': body.listing_id, 'estado': novo_estado}
    except HTTPException:
        raise
    except ValueError as e:
        raise HTTPException(400, str(e))
    except Exception as e:
        raise HTTPException(status_code=400, detail=str(e))


# ==========================================================
# Feed social (posts, curtidas, comentários)
# ==========================================================

@app.post('/posts/publicar')
def post_publicar(request: Request, body: PostCriarIn) -> dict:
    try:
        w = _identidade(request, body.mnemonic, body.passphrase)

        _ok, _msg = _antispam.check_rate(w.address, 'post')
        if not _ok:
            raise HTTPException(429, _msg)

        ev = _posts.evento_publicar(autor=w.address, texto=body.texto,
                                    listing_id=str(body.listing_id or ''))
        _escrow_registrar(ev, w)
        return {'ok': True, 'post_id': ev['meta']['post_id'],
                'hashtags': ev['meta']['hashtags']}
    except HTTPException:
        raise
    except ValueError as e:
        raise HTTPException(400, str(e))
    except Exception as e:
        raise HTTPException(status_code=400, detail=str(e))


@app.get('/posts')
def posts_listar(autor: str = '', hashtag: str = '', eu: str = '',
                 ordenar: str = 'recentes', limite: int = 30, offset: int = 0) -> dict:
    """Timeline pública. `eu` marca quais posts o endereço já curtiu."""
    return _posts.listar(ledger_root=_ledger_root(), autor=autor, hashtag=hashtag,
                         eu=eu, ordenar=ordenar, limite=min(int(limite), 100),
                         offset=int(offset))


@app.post('/posts/curtir')
def post_curtir(request: Request, body: PostIdIn) -> dict:
    """Curtir/descurtir (alterna). Não custa taxa — é evento leve."""
    try:
        w = _identidade(request, body.mnemonic, body.passphrase)
        if not _posts.get_post(ledger_root=_ledger_root(), post_id=body.post_id):
            raise HTTPException(404, 'post não encontrado')

        _escrow_registrar(_posts.evento_curtir(post_id=body.post_id, quem=w.address), w)
        return {'ok': True, 'post_id': body.post_id}
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=400, detail=str(e))


@app.post('/posts/comentar')
def post_comentar(request: Request, body: PostComentarIn) -> dict:
    try:
        w = _identidade(request, body.mnemonic, body.passphrase)

        _ok, _msg = _antispam.check_rate(w.address, 'comment')
        if not _ok:
            raise HTTPException(429, _msg)
        if not _posts.get_post(ledger_root=_ledger_root(), post_id=body.post_id):
            raise HTTPException(404, 'post não encontrado')

        ev = _posts.evento_comentar(post_id=body.post_id, autor=w.address, texto=body.texto)
        _escrow_registrar(ev, w)
        return {'ok': True, 'post_id': body.post_id}
    except HTTPException:
        raise
    except ValueError as e:
        raise HTTPException(400, str(e))
    except Exception as e:
        raise HTTPException(status_code=400, detail=str(e))


@app.post('/posts/apagar')
def post_apagar(request: Request, body: PostIdIn) -> dict:
    try:
        w = _identidade(request, body.mnemonic, body.passphrase)
        p = _posts.get_post(ledger_root=_ledger_root(), post_id=body.post_id)
        if not p:
            raise HTTPException(404, 'post não encontrado')
        if p['autor'] != w.address:
            raise HTTPException(403, 'apenas o autor pode apagar o post')

        _escrow_registrar(_posts.evento_apagar(post_id=body.post_id, autor=w.address), w)
        return {'ok': True}
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=400, detail=str(e))


@app.get('/posts/{post_id}')
def post_detalhe(post_id: str, eu: str = '') -> dict:
    p = _posts.get_post(ledger_root=_ledger_root(), post_id=post_id, eu=eu)
    if not p:
        raise HTTPException(404, 'post não encontrado')
    return p


@app.get('/anuncios/{listing_id}')
def anuncio_detalhe(listing_id: str) -> dict:
    it = _listings.get_listing(ledger_root=_ledger_root(), listing_id=listing_id)
    if not it:
        raise HTTPException(404, 'anúncio não encontrado')
    return it.to_dict()


@app.get('/escrow/{order_id}')
def escrow_status(order_id: str) -> dict:
    """Estado público da ordem (não expõe a chave, só o hash)."""
    st = _escrow.compute_state(ledger_root=_ledger_root(), order_id=order_id)
    if not st.existe:
        raise HTTPException(404, 'ordem não encontrada')
    return st.to_dict()


@app.post('/market/buy')
def market_buy(request: Request, body: MarketBuyIn) -> dict:
    """Compra de licença (MVP) usando CEDUCOIN.

    - Somente listings PUBLIC
    - Sem escrow
    - Registra TOKEN_TRANSFER + LICENSE_GRANTED
    """
    try:
        buyer = _identidade(request, body.mnemonic, body.passphrase)
        token = str(body.token or 'CEDUCOIN').upper()
        if token != 'CEDUCOIN':
            raise HTTPException(400, 'token não suportado (MVP: CEDUCOIN)')

        fp = str(body.fingerprint or '').strip()
        bid = int(body.bid)
        listing = marketplace.get_listing_state(blocks_dir=EVENT_LEDGER.blocks_dir, fingerprint=fp, bid=bid)
        if not listing:
            raise HTTPException(404, 'listing não encontrado ou não está ativo')

        price = float(listing.get('price') or 0)
        currency = str(listing.get('currency') or 'CEDUCOIN').upper()
        if currency != 'CEDUCOIN':
            raise HTTPException(400, 'listing não está em CEDUCOIN')
        if price <= 0:
            raise HTTPException(400, 'listing sem preço')

        seller = str(listing.get('owner') or '').strip()
        if not seller:
            raise HTTPException(400, 'listing sem owner')

        from capsula.services.pricing_engine import LEDGER_FEE as _mkt_gas, MARKETPLACE_FEE_PCT as _mkt_pct
        _mkt_fee   = round(price * _mkt_pct, 8)   # 3% sobre o valor
        _mkt_total = round(price + _mkt_fee + _mkt_gas, 8)
        bal = token_service.get_balance(blocks_dir=EVENT_LEDGER.blocks_dir, address=buyer.address, token='CEDUCOIN')
        if bal < _mkt_total:
            raise HTTPException(400, f'saldo insuficiente: tem {bal}, precisa {_mkt_total} ({price} preço + {_mkt_fee} taxa 3% + {_mkt_gas} gas)')

        record_event(CapsulaEvent(type='TOKEN_TRANSFER', fingerprint=buyer.fingerprint, address=buyer.address, bid=bid, file_hash=str(listing.get('file_hash') or ''), timestamp=now_ts(), meta={
            'token': 'CEDUCOIN',
            'from': buyer.address,
            'to': seller,
            'amount': price,
            'route': 'api:/market/buy',
            'listing': {'fingerprint': fp, 'bid': bid},
        }))
        # Taxa de marketplace — Categoria B: 3% + gas (protocolo)
        record_event(CapsulaEvent(type='TOKEN_BURN', fingerprint=buyer.fingerprint, address=buyer.address, bid=bid, file_hash='', timestamp=now_ts(), meta={
            'token': 'CEDUCOIN', 'from': buyer.address,
            'amount': round(_mkt_fee + _mkt_gas, 8),
            'reason': 'marketplace_fee', 'category': 'B',
            'fee_pct': _mkt_pct, 'price': price,
        }))

        license_type = str(listing.get('license') or 'view')
        file_hash_buy = str(listing.get('file_hash') or '')

        record_event(CapsulaEvent(type='LICENSE_GRANTED', fingerprint=buyer.fingerprint, address=buyer.address, bid=bid, file_hash=file_hash_buy, timestamp=now_ts(), meta={
            'license': license_type,
            'seller': seller,
            'price': price,
            'currency': 'CEDUCOIN',
            'route': 'api:/market/buy',
            'listing': {'fingerprint': fp, 'bid': bid},
        }))

        # Transferência total de propriedade quando license == "transfer"
        if license_type == 'transfer' and file_hash_buy:
            record_event(CapsulaEvent(type='OWNERSHIP_TRANSFERRED', fingerprint=buyer.fingerprint, address=buyer.address, bid=bid, file_hash=file_hash_buy, timestamp=now_ts(), meta={
                'from': seller,
                'to': buyer.address,
                'via': 'market_buy',
                'tx_id': '',
                'route': 'api:/market/buy',
            }))

        return {'ok': True, 'buyer': buyer.address, 'seller': seller, 'fingerprint': fp, 'bid': bid, 'price': price, 'fee': _mkt_fee, 'gas': _mkt_gas, 'token': 'CEDUCOIN', 'license': license_type}
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=400, detail=str(e))


@app.get('/market/listings')
def market_listings(limit: int = 100, enrich: bool = True) -> dict:
    try:
        items = marketplace.get_active_listings(blocks_dir=EVENT_LEDGER.blocks_dir, limit=int(limit))
        out = []
        for it in items:
            try:
                fp = str(it.get('fingerprint') or '')
                bid = int(it.get('bid') or 0)
                fh = str(it.get('file_hash') or '')
                it['public_url'] = f"/bid/public?fingerprint={fp}&bid={bid}"
                it['registry_url'] = f"/registry/file?file_hash={fh}" if fh else None
                if enrich and fh:
                    try:
                        reg = registry.get_file_registry(blocks_dir=EVENT_LEDGER.blocks_dir, file_hash=fh, limit_copies=10)
                        it['registry'] = {
                            'original': reg.get('original'),
                            'counts': reg.get('counts'),
                        }
                    except Exception:
                        pass
            except Exception:
                pass
            out.append(it)
        return {'count': len(out), 'listings': out}
    except Exception as e:
        raise HTTPException(status_code=400, detail=str(e))


@app.post('/market/list')
def market_list(request: Request, body: MarketListIn) -> dict:
    try:
        w = _identidade(request, body.mnemonic, body.passphrase)
        _ok, _msg = _antispam.check_rate(w.address, "list")
        if not _ok:
            raise HTTPException(status_code=429, detail=_msg)
        _ok, _msg = _antispam.check_balance(EVENT_LEDGER.blocks_dir, w.address, "list")
        if not _ok:
            raise HTTPException(status_code=402, detail=_msg)
        bid_dir = _find_bid_dir(w.fingerprint, int(body.bid))
        if not bid_dir:
            raise HTTPException(404, 'BID não encontrado')
        manifest_path = bid_dir / 'manifest.json'
        if not manifest_path.exists():
            raise HTTPException(404, 'manifest não encontrado')
        manifest = json.loads(manifest_path.read_text(encoding='utf-8'))
        mode = str(manifest.get('access_mode') or 'private').lower()
        if mode != 'public':
            raise HTTPException(400, 'Somente documentos PUBLIC podem ser listados no marketplace')

        file_hash = str(manifest.get('file_hash') or '')
        filename = str(manifest.get('filename') or f'bid_{int(body.bid):06d}.bin')
        owner = str(manifest.get('owner') or w.address)

        _charge_ledger_fee(w, 'market_list')  # Categoria B: 0,02 CEDU
        record_event(CapsulaEvent(type='MARKET_LISTED', fingerprint=w.fingerprint, address=w.address, bid=int(body.bid), file_hash=file_hash, timestamp=now_ts(), meta={
            'price': float(body.price or 0),
            'currency': str(body.currency or 'CEDUCOIN'),
            'license': str(body.license or 'view'),
            'filename': filename,
            'owner': owner,
            'access_mode': 'public',
            'route': 'api:/market/list',
        }))

        return {'ok': True, 'listed': True, 'bid': int(body.bid), 'file_hash': file_hash}
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=400, detail=str(e))


@app.post('/market/unlist')
def market_unlist(request: Request, body: MarketUnlistIn) -> dict:
    try:
        w = _identidade(request, body.mnemonic, body.passphrase)
        bid_dir = _find_bid_dir(w.fingerprint, int(body.bid))
        if not bid_dir:
            raise HTTPException(404, 'BID não encontrado')

        # best-effort: pega file_hash do manifest se existir
        file_hash = ''
        mp = bid_dir / 'manifest.json'
        if mp.exists():
            try:
                m = json.loads(mp.read_text(encoding='utf-8'))
                file_hash = str(m.get('file_hash') or '')
            except Exception:
                pass

        record_event(CapsulaEvent(type='MARKET_UNLISTED', fingerprint=w.fingerprint, address=w.address, bid=int(body.bid), file_hash=file_hash, timestamp=now_ts(), meta={'route':'api:/market/unlist'}))
        return {'ok': True, 'unlisted': True, 'bid': int(body.bid)}
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=400, detail=str(e))


# ==========================================================
# Ownership transfer
# ==========================================================

@app.post('/ownership/transfer')
def ownership_transfer(request: Request, body: OwnershipTransferIn) -> dict:
    """Transfere propriedade de um documento para outro endereço."""
    try:
        w = _identidade(request, body.mnemonic, body.passphrase)
        file_hash = str(body.file_hash or '').strip()
        to_address = str(body.to_address or '').strip()
        if not file_hash:
            raise HTTPException(400, 'file_hash obrigatório')
        if not to_address:
            raise HTTPException(400, 'to_address obrigatório')

        # Verifica que o caller é o owner atual
        current = _indexer.get_current_owner(EVENT_LEDGER.root_dir, file_hash)
        if current and current != w.address:
            raise HTTPException(403, f'somente o dono atual pode transferir (atual: {current})')

        _charge_ledger_fee(w, 'ownership_transfer')  # Categoria B: 0,02 CEDU
        record_event(CapsulaEvent(
            type='OWNERSHIP_TRANSFERRED',
            fingerprint=w.fingerprint,
            address=w.address,
            bid=0,
            file_hash=file_hash,
            timestamp=now_ts(),
            meta={
                'from': w.address,
                'to': to_address,
                'via': 'direct_transfer',
                'tx_id': '',
                'route': 'api:/ownership/transfer',
            },
        ))
        return {'ok': True, 'file_hash': file_hash, 'from': w.address, 'to': to_address}
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=400, detail=str(e))


@app.get('/ownership/current')
def ownership_current(file_hash: str) -> dict:
    """Retorna o dono atual de um arquivo (via índice)."""
    try:
        entry = _indexer.get_ownership_entry(EVENT_LEDGER.root_dir, file_hash)
        if not entry:
            return {'file_hash': file_hash, 'current_owner': None, 'original_owner': None}
        return {
            'file_hash': file_hash,
            'current_owner': entry.get('current_owner'),
            'original_owner': entry.get('original_owner'),
        }
    except Exception as e:
        raise HTTPException(status_code=400, detail=str(e))


@app.get('/ownership/history')
def ownership_history(file_hash: str) -> dict:
    """Retorna o histórico de transfers de um arquivo."""
    try:
        entry = _indexer.get_ownership_entry(EVENT_LEDGER.root_dir, file_hash)
        if not entry:
            return {'file_hash': file_hash, 'history': []}
        return {
            'file_hash': file_hash,
            'current_owner': entry.get('current_owner'),
            'original_owner': entry.get('original_owner'),
            'history': entry.get('history') or [],
        }
    except Exception as e:
        raise HTTPException(status_code=400, detail=str(e))


# ==========================================================
# Social — comentários e reações
# ==========================================================

@app.post('/social/comment')
def social_comment(request: Request, body: CommentIn) -> dict:
    """Adiciona um comentário imutável ao ledger."""
    try:
        w = _identidade(request, body.mnemonic, body.passphrase)
        _ok, _msg = _antispam.check_rate(w.address, "comment")
        if not _ok:
            raise HTTPException(status_code=429, detail=_msg)
        file_hash = str(body.file_hash or '').strip()
        text = str(body.text or '').strip()
        if not file_hash:
            raise HTTPException(400, 'file_hash obrigatório')
        if not text:
            raise HTTPException(400, 'texto do comentário não pode ser vazio')

        import uuid as _uuid
        comment_id = _uuid.uuid4().hex

        _charge_social_gas(w, 'comment_gas')  # Categoria C: 0,005 CEDU

        record_event(CapsulaEvent(
            type='COMMENT_ADDED',
            fingerprint=w.fingerprint,
            address=w.address,
            bid=0,
            file_hash=file_hash,
            timestamp=now_ts(),
            meta={
                'text': text,
                'comment_id': comment_id,
                'commenter': w.address,
                'route': 'api:/social/comment',
            },
        ))
        return {'ok': True, 'comment_id': comment_id, 'file_hash': file_hash, 'author': w.address}
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=400, detail=str(e))


@app.get('/social/comments')
def social_comments(file_hash: str, limit: int = 50) -> dict:
    """Retorna comentários de um arquivo (via índice social)."""
    try:
        s = _indexer.get_social(EVENT_LEDGER.root_dir, file_hash)
        comments = (s.get('comments') or [])[-int(limit):]
        return {
            'file_hash': file_hash,
            'comments_count': s.get('comments_count') or 0,
            'comments': comments,
        }
    except Exception as e:
        raise HTTPException(status_code=400, detail=str(e))


@app.post('/social/react')
def social_react(request: Request, body: ReactionIn) -> dict:
    """Adiciona uma reação a um arquivo (idempotente por wallet+tipo)."""
    try:
        w = _identidade(request, body.mnemonic, body.passphrase)
        _ok, _msg = _antispam.check_rate(w.address, "react")
        if not _ok:
            raise HTTPException(status_code=429, detail=_msg)
        file_hash = str(body.file_hash or '').strip()
        reaction_type = str(body.reaction_type or 'like').lower()
        if not file_hash:
            raise HTTPException(400, 'file_hash obrigatório')
        if reaction_type not in ('like', 'star'):
            raise HTTPException(400, 'reaction_type deve ser "like" ou "star"')

        # Idempotência: não emite duplicata
        if _indexer.check_already_reacted(EVENT_LEDGER.root_dir, file_hash, w.address, reaction_type):
            return {'ok': True, 'duplicate': True, 'file_hash': file_hash, 'reaction_type': reaction_type}

        _charge_social_gas(w, 'react_gas')  # Categoria C: 0,005 CEDU

        record_event(CapsulaEvent(
            type='REACTION_ADDED',
            fingerprint=w.fingerprint,
            address=w.address,
            bid=0,
            file_hash=file_hash,
            timestamp=now_ts(),
            meta={
                'reaction_type': reaction_type,
                'reactor': w.address,
                'route': 'api:/social/react',
            },
        ))
        return {'ok': True, 'duplicate': False, 'file_hash': file_hash, 'reaction_type': reaction_type}
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=400, detail=str(e))


@app.get('/social/reactions')
def social_reactions(file_hash: str) -> dict:
    """Retorna contagem de reações para um arquivo."""
    try:
        s = _indexer.get_social(EVENT_LEDGER.root_dir, file_hash)
        return {
            'file_hash': file_hash,
            'like': s.get('likes') or 0,
            'star': s.get('stars') or 0,
        }
    except Exception as e:
        raise HTTPException(status_code=400, detail=str(e))


# ==========================================================
# Perfil
# ==========================================================

@app.post('/profile/update')
def profile_update(request: Request, body: ProfileUpdateIn) -> dict:
    """Atualiza nome/bio do perfil no ledger."""
    try:
        w = _identidade(request, body.mnemonic, body.passphrase)
        _ok, _msg = _antispam.check_rate(w.address, "profile")
        if not _ok:
            raise HTTPException(status_code=429, detail=_msg)
        record_event(CapsulaEvent(
            type='PROFILE_UPDATED',
            fingerprint=w.fingerprint,
            address=w.address,
            bid=0,
            file_hash='',
            timestamp=now_ts(),
            meta={
                'name': str(body.name or '').strip(),
                'bio': str(body.bio or '').strip(),
                'route': 'api:/profile/update',
            },
        ))
        return {'ok': True, 'address': w.address}
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=400, detail=str(e))


@app.get('/profile/{address}')
def profile_get(address: str) -> dict:
    """Retorna perfil, arquivos atuais e stats de um endereço."""
    try:
        profile = _indexer.get_profile(EVENT_LEDGER.root_dir, address)
        stats = _indexer.get_stats(EVENT_LEDGER.root_dir, address)
        owned = _indexer.get_owned_files(EVENT_LEDGER.root_dir, address)
        return {
            'address': address,
            'profile': profile,
            'stats': stats,
            'owned_files': owned,
        }
    except Exception as e:
        raise HTTPException(status_code=400, detail=str(e))


# ==========================================================
# Rebuild index (admin/dev)
# ==========================================================

@app.get('/index/rebuild')
def index_rebuild() -> dict:
    """Reconstrói todos os índices do zero varrendo o ledger."""
    try:
        result = _indexer.rebuild_all_indexes(EVENT_LEDGER.root_dir)
        return result
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


# ==========================================================
# Feed
# ==========================================================

@app.get('/feed')
def feed(limit: int = 30, sort: str = 'hot') -> dict:
    """Feed de arquivos com atividade social.

    sort: hot | new | top
    activity_score = likes*3 + comments*5 + recency_boost
    recency_boost = max(0, 100 - floor((now - listed_at) / 3600))
    """
    try:
        import math as _math
        now_t = now_ts()
        items = marketplace.get_active_listings(blocks_dir=EVENT_LEDGER.blocks_dir, limit=500)
        enriched = []
        for it in items:
            fh = str(it.get('file_hash') or '')
            s = _indexer.get_social(EVENT_LEDGER.root_dir, fh) if fh else {}
            likes = int(s.get('likes') or 0)
            stars = int(s.get('stars') or 0)
            comments_count = int(s.get('comments_count') or 0)
            listed_at = float(it.get('listed_at') or 0)
            elapsed_hours = (now_t - listed_at) / 3600 if listed_at else 9999
            recency_boost = max(0, 100 - _math.floor(elapsed_hours))
            activity_score = likes * 3 + stars * 2 + comments_count * 5 + recency_boost

            owner_addr = str(it.get('owner') or '')
            current_owner = _indexer.get_current_owner(EVENT_LEDGER.root_dir, fh) if fh else None

            enriched.append({
                **it,
                'social': {'likes': likes, 'stars': stars, 'comments_count': comments_count},
                'current_owner': current_owner or owner_addr,
                'activity_score': activity_score,
                'recency_boost': recency_boost,
            })

        if sort == 'hot':
            enriched.sort(key=lambda x: x['activity_score'], reverse=True)
        elif sort == 'new':
            enriched.sort(key=lambda x: float(x.get('listed_at') or 0), reverse=True)
        elif sort == 'top':
            enriched.sort(key=lambda x: (x['social']['likes'] + x['social']['stars']), reverse=True)

        return {'count': len(enriched[:limit]), 'sort': sort, 'items': enriched[:limit]}
    except Exception as e:
        raise HTTPException(status_code=400, detail=str(e))


@app.get("/events/proof")
def events_proof(event_hash: str) -> dict:
    p = EVENT_LEDGER.proof(event_hash)
    if not p:
        raise HTTPException(status_code=404, detail="event not found")
    return p


# =============================
# SMART CONTRACTS (MVP)
# =============================

from pydantic import BaseModel


def _st_dict(st) -> dict:
    """Converte ContractState em dict JSON-serializável (set → list)."""
    d = st.__dict__.copy()
    if isinstance(d.get('signed_roles'), set):
        d['signed_roles'] = sorted(d['signed_roles'])
    return d


class ContractCreateIn(BaseModel):
    mnemonic: str | None = None
    passphrase: str = ""
    template_id: str
    parties: dict[str, str]
    params: dict[str, Any] = {}


class ContractSignIn(BaseModel):
    mnemonic: str | None = None
    passphrase: str = ""
    contract_id: str
    role: str


class ContractDepositIn(BaseModel):
    mnemonic: str | None = None
    passphrase: str = ""
    contract_id: str
    amount: int


class ContractAcceptIn(BaseModel):
    mnemonic: str | None = None
    passphrase: str = ""
    contract_id: str


class ContractDisputeIn(BaseModel):
    mnemonic: str | None = None
    passphrase: str = ""
    contract_id: str
    reason: str = ""
    arbitrator: str | None = None


class ContractArbitrateIn(BaseModel):
    mnemonic: str | None = None
    passphrase: str = ""
    contract_id: str
    decision: str  # "release" | "refund"
    reason: str = ""


class ContractCancelIn(BaseModel):
    mnemonic: str | None = None
    passphrase: str = ""
    contract_id: str
    reason: str = ""


class ContractMilestoneIn(BaseModel):
    mnemonic: str | None = None
    passphrase: str = ""
    contract_id: str
    milestone_id: str
    description: str = ""
    amount: int = 0


class ContractMilestoneReviewIn(BaseModel):
    mnemonic: str | None = None
    passphrase: str = ""
    contract_id: str
    milestone_id: str
    approved_amount: int = 0
    reason: str = ""


class ContractGrantAccessIn(BaseModel):
    mnemonic: str | None = None
    passphrase: str = ""
    contract_id: str
    access_token: str | None = None


class ContractConfirmDeliveryIn(BaseModel):
    mnemonic: str | None = None
    passphrase: str = ""
    contract_id: str


class ContractRoyaltyDistributeIn(BaseModel):
    mnemonic: str | None = None
    passphrase: str = ""
    contract_id: str
    amount: int


class ContractSlaBreachIn(BaseModel):
    mnemonic: str | None = None
    passphrase: str = ""
    contract_id: str
    description: str = ""
    penalty_amount: int = 0


# Templates com escrow e role do pagador
_ESCROW_TEMPLATES = {'service', 'data_sale', 'data_license', 'sla'}
_PAYER_ROLE = {'service': 'client', 'data_sale': 'buyer', 'data_license': 'licensee', 'sla': 'client'}


@app.get('/contract/templates')
def contract_templates() -> dict:
    if not contract_engine:
        return {'count': 0, 'templates': [], 'hint': 'Smart Contracts não disponíveis.'}
    tdir = Path(__file__).resolve().parent.parent / 'contracts' / 'templates'
    items = contract_engine.load_templates(tdir)
    # remove internals
    for it in items:
        it.pop('_path', None)
    return {'count': len(items), 'templates': items}


@app.post('/contract/create')
def contract_create(request: Request, body: ContractCreateIn) -> dict:
    if not contract_engine:
        raise HTTPException(status_code=501, detail="Funcionalidade proprietária (Smart Contracts) não disponível neste nó público.")
    try:
        w = _identidade(request, body.mnemonic, body.passphrase)

        payload = {
            'template_id': str(body.template_id),
            'parties': body.parties or {},
            'params': body.params or {},
            'created_by': w.address,
        }
        cid = contract_engine.compute_contract_id(payload)

        _charge_ledger_fee(w, 'contract_create')  # Categoria B: 0,02 CEDU
        record_event(CapsulaEvent(type='CONTRACT_CREATED', fingerprint=w.fingerprint, address=w.address, bid=None, file_hash=None, timestamp=now_ts(), meta={
            'route': 'api:/contract/create',
            'contract_id': cid,
            'template_id': str(body.template_id),
            'parties': body.parties or {},
            'params': body.params or {},
        }))

        st = contract_engine.compute_state(ledger_root=_ledger_root(), contract_id=cid)
        return {'ok': True, 'contract_id': cid, 'state': _st_dict(st), 'escrow_address': st.escrow_address}
    except Exception as e:
        raise HTTPException(status_code=400, detail=str(e))


@app.post('/contract/sign')
def contract_sign(request: Request, body: ContractSignIn) -> dict:
    if not contract_engine:
        raise HTTPException(status_code=501, detail="Smart Contracts não disponíveis.")
    try:
        w = _identidade(request, body.mnemonic, body.passphrase)

        _charge_ledger_fee(w, 'contract_sign')  # Categoria B: 0,02 CEDU
        # registra assinatura (no MVP é um aceite; pode ser amarrado ao fluxo sign-link depois)
        record_event(CapsulaEvent(type='CONTRACT_SIGNED', fingerprint=w.fingerprint, address=w.address, bid=None, file_hash=None, timestamp=now_ts(), meta={
            'route': 'api:/contract/sign',
            'contract_id': str(body.contract_id),
            'role': str(body.role),
        }))

        st = contract_engine.compute_state(ledger_root=_ledger_root(), contract_id=str(body.contract_id))
        return {'ok': True, 'state': _st_dict(st)}
    except Exception as e:
        raise HTTPException(status_code=400, detail=str(e))


@app.post('/contract/deposit')
def contract_deposit(request: Request, body: ContractDepositIn) -> dict:
    if not contract_engine:
        raise HTTPException(status_code=501, detail="Smart Contracts não disponíveis.")
    try:
        w = _identidade(request, body.mnemonic, body.passphrase)

        st = contract_engine.compute_state(ledger_root=_ledger_root(), contract_id=str(body.contract_id))
        if st.template_id not in _ESCROW_TEMPLATES:
            raise HTTPException(status_code=400, detail='Este tipo de contrato não aceita depósito em escrow.')

        payer_role = _PAYER_ROLE.get(st.template_id, 'client')
        payer_addr = st.parties.get(payer_role)
        if not payer_addr or payer_addr != w.address:
            raise HTTPException(status_code=403, detail=f'Somente o {payer_role.upper()} pode depositar neste contrato.')

        amt = int(body.amount)
        if amt <= 0:
            raise HTTPException(status_code=400, detail='amount deve ser > 0')

        # trava fundos no escrow
        esc = st.escrow_address or contract_engine.escrow_address_for(st.contract_id)

        record_event(CapsulaEvent(type='FUNDS_LOCKED', fingerprint=w.fingerprint, address=w.address, bid=None, file_hash=None, timestamp=now_ts(), meta={
            'route': 'api:/contract/deposit',
            'contract_id': st.contract_id,
            'token': 'CEDUCOIN',
            'amount': amt,
            'from': w.address,
            'to': esc,
        }))

        record_event(CapsulaEvent(type='TOKEN_TRANSFER', fingerprint=w.fingerprint, address=w.address, bid=None, file_hash=None, timestamp=now_ts(), meta={
            'route': 'api:/contract/deposit',
            'token': 'CEDUCOIN',
            'amount': amt,
            'from': w.address,
            'to': esc,
            'reason': 'escrow_deposit',
            'contract_id': st.contract_id,
        }))

        st2 = contract_engine.compute_state(ledger_root=_ledger_root(), contract_id=st.contract_id)
        return {'ok': True, 'escrow_address': esc, 'state': _st_dict(st2)}
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=400, detail=str(e))


@app.post('/contract/accept')
def contract_accept(request: Request, body: ContractAcceptIn) -> dict:
    if not contract_engine:
        raise HTTPException(status_code=501, detail="Smart Contracts não disponíveis.")
    try:
        w = _identidade(request, body.mnemonic, body.passphrase)

        st = contract_engine.compute_state(ledger_root=_ledger_root(), contract_id=str(body.contract_id))
        if st.template_id != 'service':
            raise HTTPException(status_code=400, detail='Este contrato não suporta aceite de entrega.')

        client_addr = st.parties.get('client')
        if not client_addr or client_addr != w.address:
            raise HTTPException(status_code=403, detail='Somente o CONTRATANTE (client) pode aceitar a entrega.')

        provider_addr = st.parties.get('provider')
        if not provider_addr:
            raise HTTPException(status_code=400, detail='provider não definido no contrato')

        amount = int(st.params.get('amount') or 0)
        if amount <= 0:
            raise HTTPException(status_code=400, detail='amount inválido no contrato')

        # deadline opcional (placeholder)
        dl = st.params.get('deadline_acceptance_ts')
        if dl:
            try:
                if float(time.time()) > float(dl):
                    record_event(CapsulaEvent(type='CONTRACT_FAILED', fingerprint=w.fingerprint, address=w.address, bid=None, file_hash=None, timestamp=now_ts(), meta={
                        'route': 'api:/contract/accept',
                        'contract_id': st.contract_id,
                        'error': 'deadline_acceptance_exceeded',
                        'deadline_acceptance_ts': dl,
                    }))
                    raise HTTPException(status_code=400, detail='Prazo de aceite excedido (deadline_acceptance_ts).')
            except HTTPException:
                raise
            except Exception:
                pass

        esc = st.escrow_address or contract_engine.escrow_address_for(st.contract_id)

        record_event(CapsulaEvent(type='DELIVERABLE_ACCEPTED', fingerprint=w.fingerprint, address=w.address, bid=None, file_hash=None, timestamp=now_ts(), meta={
            'route': 'api:/contract/accept',
            'contract_id': st.contract_id,
        }))

        # Escrow release: 3% taxa protocolo + restante ao provider
        from capsula.services.pricing_engine import MARKETPLACE_FEE_PCT as _esc_pct
        _esc_fee     = round(amount * _esc_pct, 8)
        _provider_amt = round(amount - _esc_fee, 8)

        # executa: escrow -> provider (líquido)
        record_event(CapsulaEvent(type='TOKEN_TRANSFER', fingerprint=w.fingerprint, address=w.address, bid=None, file_hash=None, timestamp=now_ts(), meta={
            'route': 'api:/contract/accept',
            'token': 'CEDUCOIN',
            'amount': _provider_amt,
            'from': esc,
            'to': provider_addr,
            'reason': 'service_payment_release',
            'contract_id': st.contract_id,
        }))
        # 3% taxa de contrato — Categoria B (protocolo)
        record_event(CapsulaEvent(type='TOKEN_BURN', fingerprint=w.fingerprint, address=w.address, bid=None, file_hash=None, timestamp=now_ts(), meta={
            'token': 'CEDUCOIN', 'from': esc,
            'amount': _esc_fee,
            'reason': 'contract_fee', 'category': 'B',
            'fee_pct': _esc_pct, 'contract_id': st.contract_id,
        }))

        record_event(CapsulaEvent(type='CONTRACT_COMPLETED', fingerprint=w.fingerprint, address=w.address, bid=None, file_hash=None, timestamp=now_ts(), meta={
            'route': 'api:/contract/accept',
            'contract_id': st.contract_id,
            'amount_gross': amount, 'fee': _esc_fee, 'amount_net': _provider_amt,
        }))

        st2 = contract_engine.compute_state(ledger_root=_ledger_root(), contract_id=st.contract_id)
        return {'ok': True, 'state': _st_dict(st2)}
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=400, detail=str(e))


@app.get('/contract/state')
def contract_state(contract_id: str) -> dict:
    if not contract_engine:
        raise HTTPException(status_code=501, detail="Smart Contracts não disponíveis.")
    try:
        st = contract_engine.compute_state(ledger_root=_ledger_root(), contract_id=str(contract_id))
        return {'ok': True, 'state': _st_dict(st)}
    except Exception as e:
        raise HTTPException(status_code=400, detail=str(e))


@app.get('/contract/list')
def contract_list(address: str, limit: int = 200) -> dict:
    if not contract_engine:
        return {'count': 0, 'contracts': [], 'hint': 'Smart Contracts não disponíveis.'}
    try:
        ledger_root = _ledger_root()
        blocks_dir = ledger_root/'blocks'
        pending_dir = ledger_root/'pending'

        # varre apenas CONTRACT_CREATED (blocks+pending)
        items = []

        def _push(ev: dict, confirmed: bool, block: dict | None = None):
            meta = ev.get('meta') or {}
            parties = meta.get('parties') or {}
            if not isinstance(parties, dict):
                return
            if address not in parties.values():
                return
            cid = meta.get('contract_id')
            if not cid:
                return
            items.append({
                'contract_id': cid,
                'template_id': meta.get('template_id'),
                'parties': parties,
                'params': meta.get('params') or {},
                'timestamp': ev.get('timestamp'),
                'confirmed': confirmed,
                'block': block,
            })

        for b in contract_engine._iter_blocks(blocks_dir):
            for ev in (b.get('events') or []):
                if not isinstance(ev, dict):
                    continue
                if (ev.get('type') or ev.get('event')) != 'CONTRACT_CREATED':
                    continue
                _push(ev, True, {'index': b.get('index'), 'timestamp': b.get('timestamp'), 'hash': b.get('hash')})

        for ev in contract_engine._iter_pending(pending_dir):
            if (ev.get('type') or ev.get('event')) != 'CONTRACT_CREATED':
                continue
            _push(ev, False, None)

        items.sort(key=lambda x: float(x.get('timestamp') or 0), reverse=True)
        items = items[: int(limit)]

        # inclui estado resumido
        out = []
        for it in items:
            st = contract_engine.compute_state(ledger_root=ledger_root, contract_id=str(it['contract_id']))
            out.append({**it, 'status': st.status, 'escrow_address': st.escrow_address})

        return {'count': len(out), 'contracts': out}
    except Exception as e:
        raise HTTPException(status_code=400, detail=str(e))



@app.post('/contract/sign-icp')
async def contract_sign_icp(
    request: Request,
    contract_id: str = Form(...),
    role: str = Form(...),
    mnemonic: str | None = Form(None),
    passphrase: str = Form(''),
    pfx_password: str = Form(''),
    pfx: UploadFile = File(...),
):
    """Assina um contrato via ICP-Brasil A1 (PFX).

    - Não persiste certificado nem senha.
    - Assina payload canônico do contrato (contract_id + snapshot).
    """
    try:
        w = _identidade(request, mnemonic, passphrase)

        st = contract_engine.compute_state(ledger_root=_ledger_root(), contract_id=str(contract_id))
        if not st.template_id:
            raise HTTPException(status_code=404, detail='Contrato não encontrado')

        role = str(role)
        expected_addr = (st.parties or {}).get(role)
        if not expected_addr:
            raise HTTPException(status_code=400, detail=f'Role inválida ou não definida no contrato: {role}')
        if expected_addr != w.address:
            raise HTTPException(status_code=403, detail='A wallet ativa não corresponde ao address exigido para esta role no contrato.')

        # payload canônico
        payload = {
            'contract_id': st.contract_id,
            'template_id': st.template_id,
            'parties': st.parties,
            'params': st.params,
            'timestamp_server': now_ts(),
            'ledger_network': 'capsula-v1',
        }
        signed_payload_hash = hashlib.sha256(icp_service.canonical_json_bytes(payload)).hexdigest()

        pfx_bytes = await pfx.read()
        if not pfx_bytes:
            raise HTTPException(status_code=400, detail='PFX vazio')

        key, cert, _ = icp_service.load_pkcs12(pfx_bytes, password=pfx_password)
        info = icp_service.cert_info(cert)

        signature_b64 = icp_service.sign_hash_sha256(key, signed_payload_hash)
        if not icp_service.verify_hash_sha256(cert, signed_payload_hash, signature_b64):
            raise HTTPException(status_code=400, detail='Falha ao verificar assinatura ICP (self-check)')

        # registra evento no ledger
        record_event(CapsulaEvent(type='ICP_SIGNATURE_REGISTERED', fingerprint=w.fingerprint, address=w.address, bid=None, file_hash=None, timestamp=now_ts(), meta={
            'route': 'api:/contract/sign-icp',
            'contract_id': st.contract_id,
            'role': role,
            'signed_payload_hash': signed_payload_hash,
            'signature_b64': signature_b64,
            'cert_subject': info.subject,
            'cert_issuer': info.issuer,
            'cert_serial': info.serial,
            'cert_not_valid_before': info.not_valid_before,
            'cert_not_valid_after': info.not_valid_after,
        }))

        # também registra como CONTRACT_SIGNED (para o engine funcionar agora)
        record_event(CapsulaEvent(type='CONTRACT_SIGNED', fingerprint=w.fingerprint, address=w.address, bid=None, file_hash=None, timestamp=now_ts(), meta={
            'route': 'api:/contract/sign-icp',
            'contract_id': st.contract_id,
            'role': role,
            'method': 'icp_a1',
            'signed_payload_hash': signed_payload_hash,
        }))

        st2 = contract_engine.compute_state(ledger_root=_ledger_root(), contract_id=st.contract_id)
        return {
            'ok': True,
            'contract_id': st.contract_id,
            'role': role,
            'signed_payload_hash': signed_payload_hash,
            'cert': info.__dict__,
            'state': _st_dict(st2),
        }

    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=400, detail=str(e))


# ---------------------------------------------------------------------------
# SMART CONTRACTS — endpoints enterprise
# ---------------------------------------------------------------------------

@app.post('/contract/dispute')
def contract_dispute(request: Request, body: ContractDisputeIn) -> dict:
    """Abre uma disputa em contrato ativo. Qualquer parte pode registrar."""
    if not contract_engine:
        raise HTTPException(status_code=501, detail="Smart Contracts não disponíveis.")
    try:
        w = _identidade(request, body.mnemonic, body.passphrase)

        st = contract_engine.compute_state(ledger_root=_ledger_root(), contract_id=str(body.contract_id))
        if not st.template_id:
            raise HTTPException(status_code=404, detail='Contrato não encontrado.')
        if w.address not in (st.parties or {}).values():
            raise HTTPException(status_code=403, detail='Somente partes do contrato podem abrir disputa.')
        if st.status in ('completed', 'cancelled', 'refunded', 'failed', 'expired'):
            raise HTTPException(status_code=400, detail=f'Contrato já encerrado (status={st.status}).')

        record_event(CapsulaEvent(
            type='CONTRACT_DISPUTE_FILED',
            fingerprint=w.fingerprint, address=w.address,
            bid=None, file_hash=None, timestamp=now_ts(),
            meta={
                'route': 'api:/contract/dispute',
                'contract_id': st.contract_id,
                'filed_by': w.address,
                'reason': str(body.reason or ''),
                'arbitrator': str(body.arbitrator or ''),
            }
        ))

        st2 = contract_engine.compute_state(ledger_root=_ledger_root(), contract_id=st.contract_id)
        return {'ok': True, 'state': _st_dict(st2)}
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=400, detail=str(e))


@app.post('/contract/arbitrate')
def contract_arbitrate(request: Request, body: ContractArbitrateIn) -> dict:
    """Árbitro resolve a disputa: decision='release' (paga prestador) ou 'refund' (devolve ao pagador)."""
    if not contract_engine:
        raise HTTPException(status_code=501, detail="Smart Contracts não disponíveis.")
    try:
        w = _identidade(request, body.mnemonic, body.passphrase)

        st = contract_engine.compute_state(ledger_root=_ledger_root(), contract_id=str(body.contract_id))
        if not st.template_id:
            raise HTTPException(status_code=404, detail='Contrato não encontrado.')
        if st.status != 'disputed':
            raise HTTPException(status_code=400, detail='Contrato não está em disputa.')

        decision = str(body.decision or '').lower()
        if decision not in ('release', 'refund'):
            raise HTTPException(status_code=400, detail="decision deve ser 'release' ou 'refund'.")

        record_event(CapsulaEvent(
            type='CONTRACT_ARBITRATED',
            fingerprint=w.fingerprint, address=w.address,
            bid=None, file_hash=None, timestamp=now_ts(),
            meta={
                'route': 'api:/contract/arbitrate',
                'contract_id': st.contract_id,
                'arbitrator': w.address,
                'decision': decision,
                'reason': str(body.reason or ''),
            }
        ))

        # executa a decisão financeira
        amount = int(st.params.get('amount') or 0)
        esc = st.escrow_address
        if esc and amount > 0:
            payer_role = _PAYER_ROLE.get(st.template_id, 'client')
            payer_addr = st.parties.get(payer_role, '')
            # papéis do "recebedor": provider / seller / licensor / distributor
            payee_roles = {'service': 'provider', 'data_sale': 'seller', 'data_license': 'licensor', 'sla': 'provider'}
            payee_addr = st.parties.get(payee_roles.get(st.template_id, 'provider'), '')

            to_addr = payee_addr if decision == 'release' else payer_addr
            reason = 'arbitration_release' if decision == 'release' else 'arbitration_refund'

            if to_addr:
                record_event(CapsulaEvent(
                    type='TOKEN_TRANSFER',
                    fingerprint=w.fingerprint, address=w.address,
                    bid=None, file_hash=None, timestamp=now_ts(),
                    meta={
                        'route': 'api:/contract/arbitrate',
                        'token': 'CEDUCOIN',
                        'amount': amount,
                        'from': esc,
                        'to': to_addr,
                        'reason': reason,
                        'contract_id': st.contract_id,
                    }
                ))

        if decision == 'refund':
            record_event(CapsulaEvent(
                type='REFUND_ISSUED',
                fingerprint=w.fingerprint, address=w.address,
                bid=None, file_hash=None, timestamp=now_ts(),
                meta={'route': 'api:/contract/arbitrate', 'contract_id': st.contract_id}
            ))
        else:
            record_event(CapsulaEvent(
                type='CONTRACT_COMPLETED',
                fingerprint=w.fingerprint, address=w.address,
                bid=None, file_hash=None, timestamp=now_ts(),
                meta={'route': 'api:/contract/arbitrate', 'contract_id': st.contract_id}
            ))

        st2 = contract_engine.compute_state(ledger_root=_ledger_root(), contract_id=st.contract_id)
        return {'ok': True, 'decision': decision, 'state': _st_dict(st2)}
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=400, detail=str(e))


@app.post('/contract/cancel')
def contract_cancel(request: Request, body: ContractCancelIn) -> dict:
    """Cancela o contrato. Qualquer parte pode solicitar cancelamento."""
    if not contract_engine:
        raise HTTPException(status_code=501, detail="Smart Contracts não disponíveis.")
    try:
        w = _identidade(request, body.mnemonic, body.passphrase)

        st = contract_engine.compute_state(ledger_root=_ledger_root(), contract_id=str(body.contract_id))
        if not st.template_id:
            raise HTTPException(status_code=404, detail='Contrato não encontrado.')
        if w.address not in (st.parties or {}).values():
            raise HTTPException(status_code=403, detail='Somente partes do contrato podem cancelar.')
        if st.status in ('completed', 'cancelled', 'refunded', 'failed'):
            raise HTTPException(status_code=400, detail=f'Contrato já encerrado (status={st.status}).')

        record_event(CapsulaEvent(
            type='CONTRACT_CANCELLED',
            fingerprint=w.fingerprint, address=w.address,
            bid=None, file_hash=None, timestamp=now_ts(),
            meta={
                'route': 'api:/contract/cancel',
                'contract_id': st.contract_id,
                'cancelled_by': w.address,
                'reason': str(body.reason or ''),
            }
        ))

        # devolve fundos em escrow se houver
        esc = st.escrow_address
        if esc and st.funds_locked > 0:
            payer_role = _PAYER_ROLE.get(st.template_id, 'client')
            payer_addr = st.parties.get(payer_role, '')
            if payer_addr:
                record_event(CapsulaEvent(
                    type='TOKEN_TRANSFER',
                    fingerprint=w.fingerprint, address=w.address,
                    bid=None, file_hash=None, timestamp=now_ts(),
                    meta={
                        'route': 'api:/contract/cancel',
                        'token': 'CEDUCOIN',
                        'amount': st.funds_locked,
                        'from': esc,
                        'to': payer_addr,
                        'reason': 'cancellation_refund',
                        'contract_id': st.contract_id,
                    }
                ))

        st2 = contract_engine.compute_state(ledger_root=_ledger_root(), contract_id=st.contract_id)
        return {'ok': True, 'state': _st_dict(st2)}
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=400, detail=str(e))


@app.post('/contract/milestone')
def contract_milestone_submit(request: Request, body: ContractMilestoneIn) -> dict:
    """Prestador envia milestone para aprovação (contratos service/sla)."""
    if not contract_engine:
        raise HTTPException(status_code=501, detail="Smart Contracts não disponíveis.")
    try:
        w = _identidade(request, body.mnemonic, body.passphrase)

        st = contract_engine.compute_state(ledger_root=_ledger_root(), contract_id=str(body.contract_id))
        if st.template_id not in ('service', 'sla'):
            raise HTTPException(status_code=400, detail='Milestones só disponíveis em contratos service/sla.')
        if w.address not in (st.parties.get('provider', ''), st.parties.get('provider')):
            provider_addr = st.parties.get('provider')
            if not provider_addr or provider_addr != w.address:
                raise HTTPException(status_code=403, detail='Somente o PRESTADOR (provider) pode enviar milestones.')
        if st.status in ('completed', 'cancelled', 'refunded', 'failed', 'expired'):
            raise HTTPException(status_code=400, detail=f'Contrato encerrado (status={st.status}).')

        record_event(CapsulaEvent(
            type='MILESTONE_SUBMITTED',
            fingerprint=w.fingerprint, address=w.address,
            bid=None, file_hash=None, timestamp=now_ts(),
            meta={
                'route': 'api:/contract/milestone',
                'contract_id': st.contract_id,
                'milestone_id': str(body.milestone_id),
                'description': str(body.description or ''),
                'amount': int(body.amount or 0),
                'submitted_by': w.address,
            }
        ))

        st2 = contract_engine.compute_state(ledger_root=_ledger_root(), contract_id=st.contract_id)
        return {'ok': True, 'milestone_id': str(body.milestone_id), 'state': _st_dict(st2)}
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=400, detail=str(e))


@app.post('/contract/milestone/approve')
def contract_milestone_approve(request: Request, body: ContractMilestoneReviewIn) -> dict:
    """Contratante aprova um milestone e libera pagamento parcial."""
    if not contract_engine:
        raise HTTPException(status_code=501, detail="Smart Contracts não disponíveis.")
    try:
        w = _identidade(request, body.mnemonic, body.passphrase)

        st = contract_engine.compute_state(ledger_root=_ledger_root(), contract_id=str(body.contract_id))
        client_addr = st.parties.get('client')
        if not client_addr or client_addr != w.address:
            raise HTTPException(status_code=403, detail='Somente o CONTRATANTE (client) pode aprovar milestones.')

        mid = str(body.milestone_id)
        pending = [m for m in st.milestones if m['milestone_id'] == mid and m['status'] == 'pending']
        if not pending:
            raise HTTPException(status_code=404, detail=f'Milestone {mid!r} não encontrado ou não está pendente.')

        approved_amount = int(body.approved_amount or pending[0].get('amount') or 0)
        esc = st.escrow_address
        provider_addr = st.parties.get('provider', '')

        record_event(CapsulaEvent(
            type='MILESTONE_APPROVED',
            fingerprint=w.fingerprint, address=w.address,
            bid=None, file_hash=None, timestamp=now_ts(),
            meta={
                'route': 'api:/contract/milestone/approve',
                'contract_id': st.contract_id,
                'milestone_id': mid,
                'amount': approved_amount,
                'approved_by': w.address,
            }
        ))

        # libera pagamento parcial do escrow → provider
        if esc and approved_amount > 0 and provider_addr:
            record_event(CapsulaEvent(
                type='TOKEN_TRANSFER',
                fingerprint=w.fingerprint, address=w.address,
                bid=None, file_hash=None, timestamp=now_ts(),
                meta={
                    'route': 'api:/contract/milestone/approve',
                    'token': 'CEDUCOIN',
                    'amount': approved_amount,
                    'from': esc,
                    'to': provider_addr,
                    'reason': 'milestone_payment',
                    'contract_id': st.contract_id,
                    'milestone_id': mid,
                }
            ))

        st2 = contract_engine.compute_state(ledger_root=_ledger_root(), contract_id=st.contract_id)
        return {'ok': True, 'milestone_id': mid, 'approved_amount': approved_amount, 'state': _st_dict(st2)}
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=400, detail=str(e))


@app.post('/contract/milestone/reject')
def contract_milestone_reject(request: Request, body: ContractMilestoneReviewIn) -> dict:
    """Contratante rejeita um milestone (solicita revisão)."""
    if not contract_engine:
        raise HTTPException(status_code=501, detail="Smart Contracts não disponíveis.")
    try:
        w = _identidade(request, body.mnemonic, body.passphrase)

        st = contract_engine.compute_state(ledger_root=_ledger_root(), contract_id=str(body.contract_id))
        client_addr = st.parties.get('client')
        if not client_addr or client_addr != w.address:
            raise HTTPException(status_code=403, detail='Somente o CONTRATANTE (client) pode rejeitar milestones.')

        mid = str(body.milestone_id)
        pending = [m for m in st.milestones if m['milestone_id'] == mid and m['status'] == 'pending']
        if not pending:
            raise HTTPException(status_code=404, detail=f'Milestone {mid!r} não encontrado ou não está pendente.')

        record_event(CapsulaEvent(
            type='MILESTONE_REJECTED',
            fingerprint=w.fingerprint, address=w.address,
            bid=None, file_hash=None, timestamp=now_ts(),
            meta={
                'route': 'api:/contract/milestone/reject',
                'contract_id': st.contract_id,
                'milestone_id': mid,
                'reason': str(body.reason or ''),
                'rejected_by': w.address,
            }
        ))

        st2 = contract_engine.compute_state(ledger_root=_ledger_root(), contract_id=st.contract_id)
        return {'ok': True, 'milestone_id': mid, 'state': _st_dict(st2)}
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=400, detail=str(e))


@app.post('/contract/grant-access')
def contract_grant_access(request: Request, body: ContractGrantAccessIn) -> dict:
    """Vendedor/licenciante concede acesso ao dado (data_sale/data_license)."""
    if not contract_engine:
        raise HTTPException(status_code=501, detail="Smart Contracts não disponíveis.")
    try:
        w = _identidade(request, body.mnemonic, body.passphrase)

        st = contract_engine.compute_state(ledger_root=_ledger_root(), contract_id=str(body.contract_id))
        if st.template_id not in ('data_sale', 'data_license'):
            raise HTTPException(status_code=400, detail='Grant-access só disponível em contratos data_sale/data_license.')

        granter_role = 'seller' if st.template_id == 'data_sale' else 'licensor'
        granter_addr = st.parties.get(granter_role)
        if not granter_addr or granter_addr != w.address:
            raise HTTPException(status_code=403, detail=f'Somente o {granter_role.upper()} pode conceder acesso.')
        if st.status != 'awaiting_access_grant':
            raise HTTPException(status_code=400, detail=f'Contrato não aguarda concessão de acesso (status={st.status}).')

        ev_type = 'ACCESS_GRANTED' if st.template_id == 'data_sale' else 'LICENSE_GRANTED'
        record_event(CapsulaEvent(
            type=ev_type,
            fingerprint=w.fingerprint, address=w.address,
            bid=None, file_hash=None, timestamp=now_ts(),
            meta={
                'route': 'api:/contract/grant-access',
                'contract_id': st.contract_id,
                'granted_by': w.address,
                'access_token': str(body.access_token or ''),
                'bid': str(st.params.get('bid') or ''),
            }
        ))

        st2 = contract_engine.compute_state(ledger_root=_ledger_root(), contract_id=st.contract_id)
        return {'ok': True, 'event': ev_type, 'state': _st_dict(st2)}
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=400, detail=str(e))


@app.post('/contract/confirm-delivery')
def contract_confirm_delivery(request: Request, body: ContractConfirmDeliveryIn) -> dict:
    """Comprador confirma recebimento do dado/acesso (data_sale). Libera pagamento ao vendedor."""
    if not contract_engine:
        raise HTTPException(status_code=501, detail="Smart Contracts não disponíveis.")
    try:
        w = _identidade(request, body.mnemonic, body.passphrase)

        st = contract_engine.compute_state(ledger_root=_ledger_root(), contract_id=str(body.contract_id))
        if st.template_id != 'data_sale':
            raise HTTPException(status_code=400, detail='Confirm-delivery só disponível em contratos data_sale.')

        buyer_addr = st.parties.get('buyer')
        if not buyer_addr or buyer_addr != w.address:
            raise HTTPException(status_code=403, detail='Somente o COMPRADOR (buyer) pode confirmar o recebimento.')
        if st.status != 'awaiting_confirmation':
            raise HTTPException(status_code=400, detail=f'Contrato não aguarda confirmação (status={st.status}).')

        seller_addr = st.parties.get('seller', '')
        amount = int(st.params.get('amount') or 0)
        esc = st.escrow_address

        record_event(CapsulaEvent(
            type='DELIVERY_CONFIRMED',
            fingerprint=w.fingerprint, address=w.address,
            bid=None, file_hash=None, timestamp=now_ts(),
            meta={'route': 'api:/contract/confirm-delivery', 'contract_id': st.contract_id}
        ))

        # libera escrow → seller
        if esc and amount > 0 and seller_addr:
            record_event(CapsulaEvent(
                type='TOKEN_TRANSFER',
                fingerprint=w.fingerprint, address=w.address,
                bid=None, file_hash=None, timestamp=now_ts(),
                meta={
                    'route': 'api:/contract/confirm-delivery',
                    'token': 'CEDUCOIN',
                    'amount': amount,
                    'from': esc,
                    'to': seller_addr,
                    'reason': 'data_sale_payment_release',
                    'contract_id': st.contract_id,
                }
            ))

        record_event(CapsulaEvent(
            type='CONTRACT_COMPLETED',
            fingerprint=w.fingerprint, address=w.address,
            bid=None, file_hash=None, timestamp=now_ts(),
            meta={'route': 'api:/contract/confirm-delivery', 'contract_id': st.contract_id}
        ))

        st2 = contract_engine.compute_state(ledger_root=_ledger_root(), contract_id=st.contract_id)
        return {'ok': True, 'state': _st_dict(st2)}
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=400, detail=str(e))


@app.post('/contract/royalty/distribute')
def contract_royalty_distribute(request: Request, body: ContractRoyaltyDistributeIn) -> dict:
    """Distribuidor registra distribuição de royalties ao criador."""
    if not contract_engine:
        raise HTTPException(status_code=501, detail="Smart Contracts não disponíveis.")
    try:
        w = _identidade(request, body.mnemonic, body.passphrase)

        st = contract_engine.compute_state(ledger_root=_ledger_root(), contract_id=str(body.contract_id))
        if st.template_id != 'royalty':
            raise HTTPException(status_code=400, detail='Este endpoint é exclusivo para contratos royalty.')

        distributor_addr = st.parties.get('distributor')
        if not distributor_addr or distributor_addr != w.address:
            raise HTTPException(status_code=403, detail='Somente o DISTRIBUIDOR pode registrar royalties.')
        if st.status not in ('active',):
            raise HTTPException(status_code=400, detail=f'Contrato não está ativo (status={st.status}).')

        amount = int(body.amount)
        if amount <= 0:
            raise HTTPException(status_code=400, detail='amount deve ser > 0')

        creator_addr = st.parties.get('creator', '')
        royalty_pct = float(st.params.get('royalty_percent') or 0)

        record_event(CapsulaEvent(
            type='ROYALTY_DISTRIBUTED',
            fingerprint=w.fingerprint, address=w.address,
            bid=None, file_hash=None, timestamp=now_ts(),
            meta={
                'route': 'api:/contract/royalty/distribute',
                'contract_id': st.contract_id,
                'amount': amount,
                'royalty_percent': royalty_pct,
                'from': w.address,
                'to': creator_addr,
            }
        ))

        if creator_addr and amount > 0:
            record_event(CapsulaEvent(
                type='TOKEN_TRANSFER',
                fingerprint=w.fingerprint, address=w.address,
                bid=None, file_hash=None, timestamp=now_ts(),
                meta={
                    'route': 'api:/contract/royalty/distribute',
                    'token': 'CEDUCOIN',
                    'amount': amount,
                    'from': w.address,
                    'to': creator_addr,
                    'reason': 'royalty_payment',
                    'contract_id': st.contract_id,
                }
            ))

        st2 = contract_engine.compute_state(ledger_root=_ledger_root(), contract_id=st.contract_id)
        return {'ok': True, 'amount': amount, 'royalties_total': st2.royalties_distributed, 'state': _st_dict(st2)}
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=400, detail=str(e))


@app.post('/contract/sla/breach')
def contract_sla_breach(request: Request, body: ContractSlaBreachIn) -> dict:
    """Registra violação de SLA — penalidade aplicada automaticamente pelo engine."""
    if not contract_engine:
        raise HTTPException(status_code=501, detail="Smart Contracts não disponíveis.")
    try:
        w = _identidade(request, body.mnemonic, body.passphrase)

        st = contract_engine.compute_state(ledger_root=_ledger_root(), contract_id=str(body.contract_id))
        if st.template_id != 'sla':
            raise HTTPException(status_code=400, detail='SLA breach só disponível em contratos sla.')
        if w.address not in (st.parties or {}).values():
            raise HTTPException(status_code=403, detail='Somente partes do contrato podem registrar violação de SLA.')
        if st.status not in ('active', 'awaiting_signatures', 'awaiting_funds'):
            raise HTTPException(status_code=400, detail=f'Contrato não está ativo (status={st.status}).')

        penalty = int(body.penalty_amount or 0)
        # calcula penalidade automática se não informada
        if penalty <= 0:
            base = int(st.params.get('amount') or 0)
            pct = float(st.params.get('sla_penalty_percent') or 0)
            penalty = int(base * pct / 100) if base and pct else 0

        record_event(CapsulaEvent(
            type='SLA_BREACH_RECORDED',
            fingerprint=w.fingerprint, address=w.address,
            bid=None, file_hash=None, timestamp=now_ts(),
            meta={
                'route': 'api:/contract/sla/breach',
                'contract_id': st.contract_id,
                'recorded_by': w.address,
                'description': str(body.description or ''),
                'penalty_amount': penalty,
            }
        ))

        # aplica penalidade: escrow → client (devolvido)
        esc = st.escrow_address
        client_addr = st.parties.get('client', '')
        if esc and penalty > 0 and client_addr:
            record_event(CapsulaEvent(
                type='TOKEN_TRANSFER',
                fingerprint=w.fingerprint, address=w.address,
                bid=None, file_hash=None, timestamp=now_ts(),
                meta={
                    'route': 'api:/contract/sla/breach',
                    'token': 'CEDUCOIN',
                    'amount': penalty,
                    'from': esc,
                    'to': client_addr,
                    'reason': 'sla_penalty',
                    'contract_id': st.contract_id,
                }
            ))

        record_event(CapsulaEvent(
            type='CONTRACT_FAILED',
            fingerprint=w.fingerprint, address=w.address,
            bid=None, file_hash=None, timestamp=now_ts(),
            meta={'route': 'api:/contract/sla/breach', 'contract_id': st.contract_id, 'reason': 'sla_breach'}
        ))

        st2 = contract_engine.compute_state(ledger_root=_ledger_root(), contract_id=st.contract_id)
        return {'ok': True, 'penalty_applied': penalty, 'state': _st_dict(st2)}
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=400, detail=str(e))


@app.get('/contract/audit')
def contract_audit(contract_id: str) -> dict:
    """Trilha de auditoria completa de um contrato: todos os eventos + estado atual."""
    if not contract_engine:
        raise HTTPException(status_code=501, detail="Smart Contracts não disponíveis.")
    try:
        ledger_root = _ledger_root()
        st = contract_engine.compute_state(ledger_root=ledger_root, contract_id=str(contract_id))
        if not st.template_id:
            raise HTTPException(status_code=404, detail='Contrato não encontrado.')

        # enriquece cada evento com tipo legível
        events_out = []
        for ev in st.events:
            events_out.append({
                'type': ev.get('type') or ev.get('event'),
                'timestamp': ev.get('timestamp'),
                'address': ev.get('address'),
                'confirmed': ev.get('_confirmed', False),
                'block': ev.get('_block'),
                'meta': {k: v for k, v in (ev.get('meta') or {}).items()
                         if k not in ('route',)},
            })

        return {
            'ok': True,
            'contract_id': str(contract_id),
            'state': _st_dict(st),
            'events_count': len(events_out),
            'events': events_out,
        }
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=400, detail=str(e))


# ==========================================================
# Contratos Jurídicos (texto + hash + ledger)
# ==========================================================

_LEGAL_CONTRACTS_DIR = BASE_DIR / 'legal_contracts'

def _legal_contract_dir(contract_id: str) -> Path:
    d = _LEGAL_CONTRACTS_DIR / contract_id
    d.mkdir(parents=True, exist_ok=True)
    return d

def _legal_iter_events():
    """Itera eventos LEGAL_CONTRACT_DEPLOY em blocks + pending."""
    import hashlib as _hashlib
    ledger_root = _ledger_root()
    blocks_dir = ledger_root / 'blocks'
    pending_dir = ledger_root / 'pending'
    evs = []
    if blocks_dir.exists():
        for bf in sorted(blocks_dir.iterdir()):
            if not bf.suffix == '.json':
                continue
            try:
                b = json.loads(bf.read_text())
                for ev in (b.get('events') or []):
                    if (ev.get('type') or ev.get('event')) == 'LEGAL_CONTRACT_DEPLOY':
                        evs.append(ev)
            except Exception:
                pass
    if pending_dir.exists():
        for pf in sorted(pending_dir.iterdir()):
            if not pf.suffix == '.json':
                continue
            try:
                ev = json.loads(pf.read_text())
                if (ev.get('type') or ev.get('event')) == 'LEGAL_CONTRACT_DEPLOY':
                    evs.append(ev)
            except Exception:
                pass
    return evs


@app.post('/legal_contract/deploy')
def legal_contract_deploy(request: Request, body: LegalContractDeployIn) -> dict:
    """Registra contrato jurídico textual no ledger com hash imutável."""
    import hashlib as _hashlib
    try:
        w = _identidade(request, body.mnemonic, body.passphrase)
    except Exception as e:
        raise HTTPException(status_code=400, detail=str(e))

    if not body.title.strip():
        raise HTTPException(status_code=400, detail='Título obrigatório.')
    if not body.full_text.strip():
        raise HTTPException(status_code=400, detail='Corpo do contrato obrigatório.')
    if not body.parties:
        raise HTTPException(status_code=400, detail='Informe ao menos uma parte.')

    # FIX 3 — nonce aleatório (não timestamp) para evitar colisão em concorrência
    text_hash = _hashlib.sha256(body.full_text.encode('utf-8')).hexdigest()
    nonce = os.urandom(8).hex()
    raw_id = f"{w.address}:{text_hash}:{nonce}"
    contract_id = "LEGAL_" + _hashlib.sha256(raw_id.encode()).hexdigest()[:32]
    ts = now_ts()

    # FIX 2 — versão derivada do ledger (fonte de verdade), não do disco
    # FIX 2b — valida existência do parent no ledger antes de aceitar aditivo
    version = 1
    if body.parent_contract_id:
        all_evs = _legal_iter_events()

        # valida: parent deve existir no ledger
        parent_ev = next(
            (ev for ev in all_evs
             if (ev.get('meta') or {}).get('contract_id') == body.parent_contract_id),
            None,
        )
        if not parent_ev:
            raise HTTPException(
                status_code=404,
                detail=f"Contrato pai não encontrado no ledger: {body.parent_contract_id}",
            )

        # versão = max(versão do parent + todas versões de aditivos do mesmo parent) + 1
        chain_versions = []
        for ev in all_evs:
            m = ev.get('meta') or {}
            if m.get('contract_id') == body.parent_contract_id:
                chain_versions.append(int(m.get('version', 1)))
            elif m.get('parent_contract_id') == body.parent_contract_id:
                chain_versions.append(int(m.get('version', 1)))
        version = max(chain_versions, default=1) + 1

    # FIX 5 — verificação explícita de saldo antes de chamar fee (hard check)
    try:
        from capsula.services.pricing_engine import LEDGER_FEE
        bal = token_service.get_balance(
            blocks_dir=EVENT_LEDGER.blocks_dir, address=w.address, token='CEDUCOIN',
        )
        if bal < LEDGER_FEE:
            raise HTTPException(
                status_code=402,
                detail=f'Saldo insuficiente: {bal:.4f} CEDC. Taxa necessária: {LEDGER_FEE} CEDC.',
            )
    except HTTPException:
        raise
    except Exception:
        pass  # pricing_engine indisponível → não bloqueia (degraded mode)
    _charge_ledger_fee(w, 'contract_create')

    # persiste (meta.json sem full_text — texto fica em contract.txt)
    cdir = _legal_contract_dir(contract_id)
    meta = {
        'contract_id': contract_id,
        'template_id': body.template_id,
        'title': body.title,
        'parties': body.parties,
        'text_hash': text_hash,
        'public': body.public,
        'parent_contract_id': body.parent_contract_id,
        'amendment_reason': body.amendment_reason,
        'version': version,
        'deployer': w.address,
        'timestamp': ts,
    }
    (cdir / 'meta.json').write_text(json.dumps(meta, indent=2, ensure_ascii=False))
    (cdir / 'contract.txt').write_text(body.full_text, encoding='utf-8')

    # registra no ledger
    record_event(CapsulaEvent(
        type='LEGAL_CONTRACT_DEPLOY',
        fingerprint=w.fingerprint,
        address=w.address,
        bid=0,
        file_hash=text_hash,
        timestamp=ts,
        meta=meta,
    ))

    return {
        'ok': True,
        'contract_id': contract_id,
        'text_hash': text_hash,
        'version': version,
        'timestamp': ts,
    }


@app.get('/legal_contract/by_address')
def legal_contract_by_address(address: str, limit: int = 50) -> dict:
    """Lista contratos jurídicos onde o endereço é uma das partes."""
    evs = _legal_iter_events()
    results = []
    seen = set()
    for ev in reversed(evs):
        meta = ev.get('meta') or {}
        parties = meta.get('parties') or {}
        if address not in parties.values():
            continue
        cid = meta.get('contract_id')
        if not cid or cid in seen:
            continue
        seen.add(cid)
        results.append({
            'contract_id': cid,
            'template_id': meta.get('template_id'),
            'title': meta.get('title'),
            'parties': parties,
            'text_hash': meta.get('text_hash'),
            'public': meta.get('public', True),
            'parent_contract_id': meta.get('parent_contract_id'),
            'amendment_reason': meta.get('amendment_reason'),
            'version': meta.get('version', 1),
            'deployer': meta.get('deployer'),
            'timestamp': ev.get('timestamp'),
        })
    results.sort(key=lambda x: float(x.get('timestamp') or 0), reverse=True)
    return {'count': len(results[:limit]), 'contracts': results[:limit]}


@app.get('/legal_contract/{contract_id}')
def legal_contract_get(contract_id: str) -> dict:
    """Retorna metadados + texto (se público) de um contrato jurídico."""
    meta_path = _LEGAL_CONTRACTS_DIR / contract_id / 'meta.json'
    txt_path = _LEGAL_CONTRACTS_DIR / contract_id / 'contract.txt'

    # FIX 6 — carrega ledger uma única vez e reutiliza para meta + amendments
    all_evs = _legal_iter_events()

    if not meta_path.exists():
        # reconstrói do ledger (fonte de verdade)
        meta = None
        for ev in all_evs:
            m = ev.get('meta') or {}
            if m.get('contract_id') == contract_id:
                meta = m
                break
        if not meta:
            raise HTTPException(status_code=404, detail='Contrato não encontrado.')
    else:
        meta = json.loads(meta_path.read_text())

    full_text = None
    if meta.get('public', True) and txt_path.exists():
        full_text = txt_path.read_text(encoding='utf-8')

    # reutiliza all_evs já carregados para buscar aditivos
    amendment_chain = []
    for ev in all_evs:
        m = ev.get('meta') or {}
        if m.get('parent_contract_id') == contract_id:
            amendment_chain.append({
                'contract_id': m.get('contract_id'),
                'version': m.get('version', 2),
                'timestamp': ev.get('timestamp'),
                'amendment_reason': m.get('amendment_reason'),
            })
    amendment_chain.sort(key=lambda x: int(x.get('version', 2)))

    return {
        'ok': True,
        **meta,
        'full_text': full_text,
        'amendment_chain': amendment_chain,
    }


@app.post('/legal/identity/register')
async def legal_identity_register(
    request: Request,
    mnemonic: str | None = Form(None),
    passphrase: str = Form(''),
    label: str = Form(''),
    pfx_password: str = Form(''),
    pfx: UploadFile = File(...),
):
    """Registra uma identidade jurídica (ICP-Brasil) vinculada à wallet ativa.

    MVP: não armazena certificado; apenas registra metadados e prova no ledger.
    """
    try:
        w = _identidade(request, mnemonic, passphrase)

        pfx_bytes = await pfx.read()
        if not pfx_bytes:
            raise HTTPException(status_code=400, detail='PFX vazio')

        key, cert, _ = icp_service.load_pkcs12(pfx_bytes, password=pfx_password)
        info = icp_service.cert_info(cert)

        # ID determinístico (não-secreto) do certificado
        legal_id_payload = {
            'subject': info.subject,
            'issuer': info.issuer,
            'serial': info.serial,
        }
        legal_identity_id = hashlib.sha256(icp_service.canonical_json_bytes(legal_id_payload)).hexdigest()

        record_event(CapsulaEvent(type='LEGAL_IDENTITY_REGISTERED', fingerprint=w.fingerprint, address=w.address, bid=None, file_hash=None, timestamp=now_ts(), meta={
            'route': 'api:/legal/identity/register',
            'legal_identity_id': legal_identity_id,
            'label': str(label or ''),
            'cert_subject': info.subject,
            'cert_issuer': info.issuer,
            'cert_serial': info.serial,
            'cert_not_valid_before': info.not_valid_before,
            'cert_not_valid_after': info.not_valid_after,
        }))

        return {'ok': True, 'legal_identity_id': legal_identity_id, 'cert': info.__dict__}

    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=400, detail=str(e))


# ==========================================================
# Anti-spam — status de quota por wallet
# ==========================================================

@app.get("/antispam/status")
def antispam_status(address: str) -> dict:
    """Retorna o estado atual de quota de operações para o endereço informado."""
    address = str(address or "").strip()
    if not address:
        raise HTTPException(status_code=400, detail="address obrigatório")
    return _antispam.get_status(address)


# ==========================================================
# Rede Distribuída — registry de nodes
# ==========================================================

class NodeRegisterIn(BaseModel):
    node_id: str
    url: str
    storage_gb: float = 10.0
    version: str = "0.1.0"
    address: str = ""


class NodeHeartbeatIn(BaseModel):
    node_id: str
    shards: list[str] = []   # hashes dos shards que o node declara possuir


@app.post("/node/register")
def node_register(body: NodeRegisterIn) -> dict:
    """Registra um node na rede. Sem autenticação — qualquer node pode se registrar."""
    node_id = str(body.node_id or "").strip()
    url = str(body.url or "").strip()
    if not node_id:
        raise HTTPException(status_code=400, detail="node_id obrigatório")
    if not url:
        raise HTTPException(status_code=400, detail="url obrigatória")
    address = str(body.address or "").strip()
    node = _node_tracker._tracker.register(
        node_id=node_id,
        url=url,
        storage_gb=float(body.storage_gb or 10.0),
        version=str(body.version or "0.1.0"),
        address=address,
    )

    # Bônus de node: 1 vez por endereço — transfer da pool FOUNDATION
    node_bonus = 0.0
    bonus_store = _token_economics.get_node_bonus_store()
    if address and bonus_store.can_claim(address):
        bonus = _token_economics.NODE_BONUS_AMOUNT
        _pool_found = _token_economics.POOL_ADDRESSES["FOUNDATION"]
        _pool_found_bal = token_service.get_balance(
            blocks_dir=EVENT_LEDGER.blocks_dir, address=_pool_found, token="CEDUCOIN"
        )
        if _pool_found_bal >= bonus:
            try:
                record_event(CapsulaEvent(
                    type='TOKEN_TRANSFER',
                    fingerprint='', address='', bid=0, file_hash='',
                    timestamp=now_ts(),
                    meta={
                        'token': 'CEDUCOIN',
                        'from': _pool_found,
                        'to': address,
                        'amount': bonus,
                        'reason': 'node_operator_bonus',
                        'node_id': node_id,
                    },
                ))
                bonus_store.record(address)
                node_bonus = bonus
            except Exception:
                pass

    return {
        "ok": True,
        "node_id": node.node_id,
        "registered_at": node.registered_at,
        "address": node.address,
        "node_bonus": node_bonus,
    }


@app.post("/node/heartbeat")
def node_heartbeat(body: NodeHeartbeatIn) -> dict:
    """
    Atualiza o heartbeat de um node registrado.

    Recebe lista de shards declarados pelo node, compara com o registry,
    e emite um challenge de Proof-of-Storage quando necessário.
    Tokens NÃO são mintados aqui — apenas em /node/challenge/respond.
    """
    import time as _time
    node_id = str(body.node_id or "").strip()
    if not node_id:
        raise HTTPException(status_code=400, detail="node_id obrigatório")
    ok = _node_tracker._tracker.heartbeat(node_id)
    if not ok:
        raise HTTPException(status_code=404, detail="Node não encontrado — registre-se primeiro")

    # Expira challenges antigos
    _challenge_store.expire_old()

    # Compara shards esperados vs declarados
    coverage = _node_shard_registry.compare(node_id, body.shards)
    coverage_pct = coverage["coverage_pct"]

    # Decide se emite novo challenge
    node = _node_tracker._tracker.get_node(node_id)
    challenge_out = None
    now = _time.time()

    if node is not None:
        should_challenge = (
            node.last_challenge_at == 0.0                              # primeiro heartbeat
            or (now - node.last_passed_at) > _CHALLENGE_TTL_S         # prova expirada
            or coverage_pct < 90                                       # divergência >10%
        )
        if should_challenge:
            shard_hash = _node_shard_registry.pick_challenge_shard(node_id, body.shards)
            if shard_hash:
                shard_path = NODE_SHARDS_DIR / f"{shard_hash}.bin"
                if shard_path.exists():
                    try:
                        shard_bytes = shard_path.read_bytes()
                        challenge = _challenge_store.issue(node_id, shard_bytes, shard_hash)
                        node.last_challenge_at = now
                        challenge_out = {
                            "id": challenge.challenge_id,
                            "shard_hash": challenge.shard_hash,
                            "offset": challenge.offset,
                            "length": challenge.length,
                            "expires_at": challenge.expires_at,
                        }
                    except Exception:
                        pass

    challenge_score = node.challenge_score if node else 1.0
    suspended_until = node.suspended_until if node else 0.0
    suspended = suspended_until > now

    return {
        "ok": True,
        "next_heartbeat_in_s": 60,
        "challenge": challenge_out,
        "coverage_pct": coverage_pct,
        "challenge_score": challenge_score,
        "suspended": suspended,
        "suspended_until": suspended_until if suspended else None,
    }


class NodeChallengeRespondIn(BaseModel):
    node_id: str
    challenge_id: str
    response_hash: str


@app.post("/node/challenge/respond")
def node_challenge_respond(body: NodeChallengeRespondIn) -> dict:
    """
    Processa a resposta do node ao challenge de Proof-of-Storage.

    Se correto: atualiza score, minta tokens proporcionais ao storage × score.
    Se incorreto: penaliza score. Sem tokens.
    """
    node_id = str(body.node_id or "").strip()
    challenge_id = str(body.challenge_id or "").strip()
    response_hash = str(body.response_hash or "").strip()

    if not node_id or not challenge_id or not response_hash:
        raise HTTPException(status_code=400, detail="node_id, challenge_id e response_hash são obrigatórios")

    passed, msg = _challenge_store.respond(challenge_id, response_hash)
    _node_tracker._tracker.update_challenge_result(node_id, passed)

    node = _node_tracker._tracker.get_node(node_id)
    score_after = node.challenge_score if node else (0.7 if passed else 0.0)
    suspended_until = node.suspended_until if node else 0.0
    import time as _time
    suspended = suspended_until > _time.time()

    reward = 0.0
    if passed and not suspended and node and node.address:
        eff_gb = min(node.storage_gb, _MAX_STORAGE_GB)
        # Usa reward_rate dinâmico do PricingEngine (sobe quando rede ocupada)
        try:
            rate = _get_pricing_engine().get_reward_rate()
        except Exception:
            rate = float(os.environ.get("CAPSULA_NODE_REWARD_PER_GB_HB", 0.001))
        reward = min(eff_gb * rate * node.challenge_score, _MAX_REWARD_HB)
        # Verifica saldo da pool NODE (não minta novo supply)
        _pool_node = _token_economics.POOL_ADDRESSES["NODE"]
        _pool_node_bal = token_service.get_balance(
            blocks_dir=EVENT_LEDGER.blocks_dir, address=_pool_node, token="CEDUCOIN"
        )
        if _pool_node_bal < reward:
            reward = 0.0
        if reward > 0:
            try:
                record_event(CapsulaEvent(
                    type='TOKEN_TRANSFER',
                    fingerprint='',
                    address='',
                    bid=0,
                    file_hash='',
                    timestamp=now_ts(),
                    meta={
                        'token': 'CEDUCOIN',
                        'from': _pool_node,
                        'to': node.address,
                        'amount': reward,
                        'reason': 'node_storage_reward',
                        'storage_gb': node.storage_gb,
                        'challenge_id': challenge_id,
                    },
                ))
            except Exception:
                pass

    event_type = 'STORAGE_CHALLENGE_PASSED' if passed else 'STORAGE_CHALLENGE_FAILED'
    try:
        record_event(CapsulaEvent(
            type=event_type,
            fingerprint='',
            address='',
            bid=0,
            file_hash='',
            timestamp=now_ts(),
            meta={
                'challenge_id': challenge_id,
                'node_id': node_id,
                'score_after': score_after,
                'suspended': suspended,
            },
        ))
    except Exception:
        pass

    if suspended and passed:
        msg = f"resposta correta, mas node suspenso até {suspended_until:.0f}"

    return {
        "ok": True,
        "passed": passed,
        "msg": msg,
        "reward": reward,
        "score_after": score_after,
        "suspended": suspended,
        "suspended_until": suspended_until if suspended else None,
    }


@app.get("/node/challenge/pending")
def node_challenge_pending(node_id: str) -> dict:
    """Lista challenges pendentes para um node."""
    node_id = str(node_id or "").strip()
    if not node_id:
        raise HTTPException(status_code=400, detail="node_id obrigatório")
    pending = _challenge_store.get_pending(node_id)
    result = [
        {
            "id": c.challenge_id,
            "shard_hash": c.shard_hash,
            "offset": c.offset,
            "length": c.length,
            "expires_at": c.expires_at,
        }
        for c in pending
    ]
    return {"node_id": node_id, "pending": result, "count": len(result)}


@app.get("/nodes")
def list_nodes(active_only: bool = True) -> dict:
    """Lista nodes registrados na rede. Informação pública, sem autenticação."""
    nodes = _node_tracker._tracker.active_nodes()
    result = [
        {
            "node_id": n.node_id,
            "url": n.url,
            "storage_gb": n.storage_gb,
            "version": n.version,
            "registered_at": n.registered_at,
            "last_heartbeat": n.last_heartbeat,
            "address": n.address,
            "challenge_score": n.challenge_score,
            "challenges_passed": n.challenges_passed,
            "challenges_failed": n.challenges_failed,
            "consecutive_failures": n.consecutive_failures,
            "suspended_until": n.suspended_until if n.suspended_until > 0 else None,
        }
        for n in nodes
    ]
    return {"nodes": result, "count": len(result)}


# ==========================================================
# Chat efêmero E2EE entre carteiras (chave de trancar da Capsula + AES-256-GCM)
# ==========================================================

import uuid as _uuid
from datetime import datetime as _dt, timezone as _tz

try:
    from capsula.crypto.chat_crypto import (
        semente_do_chat, publica_da_epoca, epoca_atual, encrypt_message, decrypt_message,
    )
    from capsula.services.ephemeral_chat import (
        get_chat_store, get_pubkey_registry, EphemeralMessage,
    )
    _CHAT_OK = True
except ImportError:
    _CHAT_OK = False


class _ChatPubkeyBody(BaseModel):
    mnemonic: str = ""
    passphrase: str = ""
    epoca: int = -1         # época da chave de trancar (muda a cada 7 dias)
    pubkey: str = ""        # chave de trancar da época, calculada no navegador
    assinatura: str = ""    # prova do cartão: assinatura do endereço sobre (endereço, época, pubkey)


class _ChatSendBody(BaseModel):
    mnemonic: str = ""
    passphrase: str = ""
    to_address: str = ""
    message: str = ""       # legado: texto claro, cifrado pelo nó (só no próprio nó)
    timestamp: str = ""     # assinado: horário do remetente, coberto pela prova
    encrypted: dict = {}    # assinado: cifrado no navegador, com a prova do remetente


class _ChatInboxBody(BaseModel):
    mnemonic: str = ""
    passphrase: str = ""


_CARTOES_CHAT: dict[str, dict] = {}


def _registrar_cartao(cartao: dict) -> bool:
    """Guarda o cartão, a não ser que já haja um de época mais nova (não volta para matriz velha)."""
    if not _chat_provas.cartao_substitui(cartao, _CARTOES_CHAT.get(cartao["address"])):
        return False
    _CARTOES_CHAT[cartao["address"]] = cartao
    get_pubkey_registry()[cartao["address"]] = cartao["pubkey"]
    return True


def _cartao_de(address: str, *, procurar_na_rede: bool = True) -> dict | None:
    cartao = _CARTOES_CHAT.get(address)
    if not cartao and procurar_na_rede:
        cartao = _chat_p2p.descobrir_pubkey(peers=_chat_peers(), address=address)
        if cartao:
            _registrar_cartao(cartao)
    return cartao


@app.post("/chat/pubkey/register")
async def chat_register_pubkey(request: Request, body: _ChatPubkeyBody):
    """Publica o cartão de chat: chave de trancar da época + prova de que é do endereço.

    Com requisição assinada, a chave vem pronta do navegador e o nó não vê
    segredo nenhum. No modo legado (seed no próprio nó), o nó deriva e assina.
    """
    if not _CHAT_OK:
        raise HTTPException(503, "Módulo de chat não disponível")
    try:
        w = _identidade(request, body.mnemonic, body.passphrase)
        if w.origem == "assinatura":
            cartao = {"address": w.address, "epoca": body.epoca, "pubkey": (body.pubkey or "").lower(),
                      "chave": w.chave_publica, "assinatura": (body.assinatura or "").lower()}
        else:
            m, p = _resolve_creds(request, body.mnemonic, body.passphrase)
            carteira = Wallet.from_seed(normalize_mnemonic(m), passphrase=p)
            epoca = epoca_atual()
            cartao = _chat_provas.assinar_cartao(
                carteira, epoca, publica_da_epoca(semente_do_chat(normalize_mnemonic(m), p), epoca))
        if not _chat_provas.epoca_valida(cartao["epoca"]) or len(cartao["pubkey"]) != _chat_provas.PUBKEY_HEX:
            raise HTTPException(400, "formato antigo de chave de chat: atualize a carteira (a chave de trancar mudou)")
        if abs(cartao["epoca"] - epoca_atual()) > 1:
            raise HTTPException(400, "a época da chave de chat não é a de agora: confira o relógio")
        if not _chat_provas.cartao_valido(cartao):
            raise HTTPException(400, "cartão de chat inválido: a chave não foi assinada por este endereço")
        _registrar_cartao(cartao)
        publicada_em = _chat_p2p.publicar_pubkey(peers=_chat_peers(), cartao=cartao)
        return {"ok": True, "address": w.address, "epoca": cartao["epoca"],
                "publicada_em_nos": publicada_em}
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(400, str(e))


@app.get("/chat/pubkey/{address}")
async def chat_get_pubkey(address: str, local: int = 0):
    """Cartão de chat de um endereço (chave de trancar da época + prova do dono).

    Quem vai cifrar precisa conferir a prova — a interface confere. Um nó que
    trocasse a chave pela dele não conseguiria forjar a assinatura do dono.
    `local=1` é usado pelos nós entre si: responde só o que tem, sem sair
    perguntando (evita que uma consulta vire uma cascata pela rede).
    """
    if not _CHAT_OK:
        raise HTTPException(503, "Módulo de chat não disponível")
    cartao = _cartao_de(address, procurar_na_rede=not local)
    if not cartao:
        raise HTTPException(404, "Chave pública não encontrada. O destinatário precisa abrir o chat uma vez.")
    return cartao


@app.post("/chat/send")
async def chat_send(request: Request, body: _ChatSendBody):
    """Entrega uma mensagem cifrada. Sem registro no ledger.

    Assinada: o navegador já cifrou e assinou; o nó só confere a prova do
    remetente e guarda a caixa fechada — nunca vê o texto.
    Legado (seed no próprio nó): o nó cifra e assina em nome do dono.
    """
    if not _CHAT_OK:
        raise HTTPException(503, "Módulo de chat não disponível")
    try:
        w = _identidade(request, body.mnemonic, body.passphrase)
        if not body.to_address:
            raise HTTPException(400, "to_address é obrigatório")

        if w.origem == "assinatura":
            enc = body.encrypted or {}
            timestamp = str(body.timestamp or "")
            try:
                quando = _dt.fromisoformat(timestamp.replace("Z", "+00:00"))
                atraso = abs((_dt.now(_tz.utc) - quando).total_seconds())
            except Exception:
                raise HTTPException(400, "timestamp inválido (use ISO 8601 com fuso)")
            if atraso > 600:
                raise HTTPException(400, "horário da mensagem muito diferente do nó: confira o relógio")
            bem_formado, motivo = _chat_provas.cifrado_bem_formado(enc)
            if not bem_formado:
                raise HTTPException(400, motivo)
            if not _chat_provas.remetente_valido(w.address, body.to_address, timestamp, enc):
                raise HTTPException(400, "a assinatura do remetente não confere")
            encrypted = {k: enc[k] for k in ("epoca", "token", "nonce", "ciphertext")}
            encrypted["remetente"] = {"chave": enc["remetente"]["chave"],
                                      "assinatura": enc["remetente"]["assinatura"]}
        else:
            if not body.message.strip():
                raise HTTPException(400, "message é obrigatório")
            if len(body.message) > 4096:
                raise HTTPException(400, "Mensagem muito longa (máx 4096 caracteres)")
            cartao = _cartao_de(body.to_address)
            if not cartao:
                raise HTTPException(404, "Destinatário não encontrado na rede. Peça para ele "
                                         "abrir o chat uma vez, para publicar a chave pública dele.")
            m, p = _resolve_creds(request, body.mnemonic, body.passphrase)
            carteira = Wallet.from_seed(normalize_mnemonic(m), passphrase=p)
            timestamp = _dt.now(_tz.utc).isoformat()
            encrypted = _chat_provas.assinar_remetente(
                carteira, body.to_address, timestamp,
                encrypt_message(body.message, cartao["pubkey"], cartao["epoca"]))

        # id determinístico: a mesma mensagem tem o mesmo id em todo nó, o que
        # permite deduplicar quando ela chega por dois caminhos
        msg_id = _chat_p2p.id_da_mensagem(
            from_address=w.address, to_address=body.to_address,
            timestamp=timestamp, encrypted=encrypted)

        msg = EphemeralMessage(id=msg_id, from_address=w.address, from_fingerprint=w.fingerprint,
                               timestamp=timestamp, encrypted=encrypted)
        store = get_chat_store()
        store.store(body.to_address, msg)

        await store.notify_ws(body.to_address, {
            "type": "new_message",
            "from_address": w.address,
            "from_fingerprint": w.fingerprint,
            "timestamp": msg.timestamp,
            "message_id": msg.id,
        })

        # deixa a caixa fechada também em outros nós: se este cair, ou se o
        # destinatário usar outro nó, a mensagem continua alcançável
        rep = _chat_p2p.replicar(peers=_chat_peers(), pacote={
            "id": msg_id,
            "to_address": body.to_address,
            "from_address": w.address,
            "from_fingerprint": w.fingerprint,
            "timestamp": timestamp,
            "encrypted": encrypted,
        })

        return {"ok": True, "message_id": msg.id, "to": body.to_address,
                "replicas": rep["replicas"]}
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(400, str(e))


@app.post("/chat/inbox")
async def chat_inbox(request: Request, body: _ChatInboxBody):
    """Lê a caixa de entrada.

    Assinada: devolve as mensagens AINDA CIFRADAS e NÃO apaga nada. O navegador
    abre, e confirma em /chat/confirmar só o que conseguiu abrir — antes o nó
    apagava na leitura, e uma mensagem que o navegador não abrisse se perdia.
    Legado (seed no próprio nó): o nó decifra, devolve o texto e confirma sozinho.
    Em ambos, `verificado` diz se a assinatura do remetente confere.
    """
    if not _CHAT_OK:
        raise HTTPException(503, "Módulo de chat não disponível")
    try:
        w = _identidade(request, body.mnemonic, body.passphrase)
        no_navegador = w.origem == "assinatura"
        priv = None
        m_seed = p_seed = None
        if not no_navegador:
            m_seed, p_seed = _resolve_creds(request, body.mnemonic, body.passphrase)
            priv = semente_do_chat(normalize_mnemonic(m_seed), p_seed)

        def _item(mid, de, fp, ts, enc, origem):
            item = {"id": mid, "from_address": de, "from_fingerprint": fp, "timestamp": ts,
                    "origem": origem,
                    "verificado": _chat_provas.remetente_valido(de, w.address, ts, enc)}
            if no_navegador:
                item["encrypted"] = enc
            else:
                item["text"] = decrypt_message(enc, priv)
            return item

        store = get_chat_store()
        messages = store.listar(w.address) if no_navegador else store.get_and_clear(w.address)

        result = []
        vistos: set[str] = set()
        for msg in messages:
            try:
                result.append(_item(msg.id, msg.from_address, msg.from_fingerprint,
                                    msg.timestamp, msg.encrypted, "local"))
                vistos.add(msg.id)
            except Exception:
                pass  # mensagem corrompida: ignora

        # Busca o que ficou em outros nós. A consulta é pelo BALDE do endereço
        # (prefixo de hash compartilhado por muitos), e o filtro fino é aqui:
        # o nó remoto não fica sabendo qual endereço do balde é o nosso.
        peers = _chat_peers()
        remotas_ids: list[str] = []
        if peers:
            try:
                for m in _chat_p2p.buscar_nos_peers(peers=peers, address=w.address):
                    mid = str(m.get("id") or "")
                    if not mid or mid in vistos:
                        continue
                    try:
                        result.append(_item(mid, m.get("from_address", ""), m.get("from_fingerprint", ""),
                                            m.get("timestamp", ""), m.get("encrypted") or {}, "rede"))
                    except Exception:
                        continue
                    vistos.add(mid)
                    remotas_ids.append(mid)
                # modo legado: o nó tem a seed e confirma em nome do dono.
                # No assinado, quem confirma é o navegador (/chat/confirmar).
                if not no_navegador and remotas_ids:
                    carteira = Wallet.from_seed(normalize_mnemonic(m_seed), passphrase=p_seed)
                    _chat_p2p.confirmar_recebimento(
                        peers=peers, address=w.address, ids=remotas_ids,
                        prova=_chat_provas.assinar_confirmacao(carteira, remotas_ids))
            except Exception:
                pass  # rede indisponível não pode impedir de ler o que é local

        result.sort(key=lambda m: str(m.get("timestamp") or ""))
        return {"messages": result, "count": len(result),
                "da_rede": len(remotas_ids), "cifradas": no_navegador,
                "a_confirmar": sorted(vistos) if no_navegador else []}
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(400, str(e))


@app.get("/node/peers")
def node_peers() -> dict:
    """Nós que ESTE nó conferiu recentemente. É assim que um nó ensina outros.

    Só entram endereços públicos que responderam nas últimas horas e estão na
    mesma rede. Nunca IPs de rede local nem peers que o operador pôs à mão
    apontando para dentro de casa.
    """
    return {"genesis": GENESIS["genesis"], "peers": REDE.peers.para_compartilhar()}


class NodeAnuncioIn(BaseModel):
    url: str


_ANUNCIOS_POR_IP: dict[str, list[float]] = {}


@app.post("/node/peers/anunciar")
def node_peers_anunciar(request: Request, body: NodeAnuncioIn) -> dict:
    """Outro nó avisa que existe. Só entra na lista depois de conferido.

    Limitado por IP: cada anúncio faz este nó abrir uma conexão, e sem limite
    isso viraria um jeito de usar o nó para bombardear terceiros.
    """
    import time as _time
    ip = _client_ip(request) or "?"
    agora = _time.time()
    recentes = [t for t in _ANUNCIOS_POR_IP.get(ip, []) if agora - t < 3600]
    if len(recentes) >= 10:
        raise HTTPException(429, "muitos anúncios deste endereço; tente mais tarde")
    _ANUNCIOS_POR_IP[ip] = recentes + [agora]

    if not GENESIS.get("compativel"):
        raise HTTPException(409, "este nó está numa chain antiga e não participa da rede")
    ok, msg = REDE.peers.receber_anuncio(body.url)
    if not ok:
        raise HTTPException(400, msg)
    return {"ok": True}


@app.get("/node/sync")
def node_sync(request: Request) -> dict:
    """Estado da rede deste nó: peers, altura, sincronização, divergências.

    O detalhe completo (lista de peers com endereços) só aparece para quem
    acessa do próprio computador: pode conter endereços que o operador pôs à mão.
    """
    st = REDE.status()
    ip = _client_ip(request)
    if ip not in ("127.0.0.1", "::1", "localhost"):
        st["peers"] = {k: v for k, v in st["peers"].items() if k != "detalhe"}
        st["peers"]["fontes_de_blocos"] = len(st["peers"]["fontes_de_blocos"])
        st["sincronizacao"] = {"peers_consultados": len(st["sincronizacao"])}
    return st


@app.get("/node/probe")
def node_probe(url: str) -> dict:
    """Tenta abrir conexão até a URL informada e responde se conseguiu.

    É como um nó descobre se está visível para os outros: ele pede a um peer
    que tente alcançá-lo DE FORA. Ninguém consegue responder isso sozinho.
    """
    import httpx

    from capsula.node.peers import endereco_publico, normalizar_url

    alvo = normalizar_url(url)
    if not alvo:
        raise HTTPException(400, "url inválida (use http(s)://host:porta)")
    # sem isto, qualquer pessoa usava o nó para testar endereços da rede
    # interna de quem o roda (roteador, banco de dados, outros PCs)
    if not endereco_publico(alvo):
        raise HTTPException(400, "só testo endereços públicos da internet")
    try:
        r = httpx.get(alvo + "/health", timeout=5.0, follow_redirects=False)
        return {"alcancavel": r.status_code == 200, "url": alvo,
                "detalhe": f"HTTP {r.status_code}"}
    except Exception as e:
        return {"alcancavel": False, "url": alvo, "detalhe": type(e).__name__}


@app.get("/node/visibilidade")
def node_visibilidade(porta: int = 0) -> dict:
    """Diz se este nó é CLIENTE (só usa) ou SERVIDOR (guarda e recebe créditos)."""
    from capsula.node.visibility import diagnostico

    if not porta:
        try:
            porta = int((os.environ.get("CAPSULA_SELF_URL", "") or "").rsplit(":", 1)[-1])
        except Exception:
            porta = 8000
    return diagnostico(porta=porta,
                       self_url=os.environ.get("CAPSULA_SELF_URL", ""),
                       peers=_chat_peers())


def _chat_peers() -> list[str]:
    """Nós com quem este nó troca mensagens.

    Mesma fonte usada para os shards (~/.capsula/node/peers.json ou
    CAPSULA_SHARD_PEERS), menos o próprio endereço para não falar sozinho.
    """
    try:
        from capsula.services.uploader import _load_shard_peers
        peers = _load_shard_peers()
    except Exception:
        return []
    eu = (os.environ.get("CAPSULA_SELF_URL", "") or "").rstrip("/")
    return [p for p in peers if p.rstrip("/") != eu]


# ---- rotas usadas pelos NÓS entre si (caixa postal P2P) ----
# Recebem/servem apenas pacotes CIFRADOS: este nó não lê nada e não sabe
# quem é quem. Por isso não exigem seed.

class _ChatRelayBody(BaseModel):
    id: str
    to_address: str
    from_address: str = ''
    from_fingerprint: str = ''
    timestamp: str = ''
    encrypted: dict = {}


class _ChatAckBody(BaseModel):
    address: str
    ids: list[str] = []
    prova: dict = {}        # {chave, ts, assinatura} do dono do endereço


class _ChatConfirmarBody(BaseModel):
    ids: list[str] = []
    prova: dict = {}


class _ChatPubkeyRelayBody(BaseModel):
    address: str
    epoca: int = -1
    pubkey: str
    chave: str = ""
    assinatura: str = ""


@app.post("/chat/relay")
def chat_relay(body: _ChatRelayBody) -> dict:
    """Guarda a caixa fechada de outro nó (store-and-forward)."""
    if not _CHAT_OK:
        raise HTTPException(503, "Módulo de chat não disponível")
    if not body.id or not body.to_address or not body.encrypted:
        raise HTTPException(400, "pacote incompleto")
    bem_formado, motivo = _chat_provas.cifrado_bem_formado(body.encrypted)
    if not bem_formado:
        raise HTTPException(400, motivo)
    # sem a assinatura do remetente, um nó inventaria mensagens "de" qualquer um
    if not _chat_provas.remetente_valido(body.from_address, body.to_address,
                                         body.timestamp, body.encrypted):
        raise HTTPException(400, "mensagem sem prova válida do remetente")

    store = get_chat_store()
    if store.ja_tem(body.to_address, body.id):
        return {"ok": True, "duplicada": True}   # já chegou por outro peer

    store.store(body.to_address, EphemeralMessage(
        id=body.id,
        from_address=body.from_address,
        from_fingerprint=body.from_fingerprint,
        timestamp=body.timestamp or _dt.now(_tz.utc).isoformat(),
        encrypted=body.encrypted,
    ))
    return {"ok": True, "duplicada": False}


@app.get("/chat/bucket/{bucket}")
def chat_bucket(bucket: str, limite: int = 200) -> dict:
    """Devolve as mensagens de um BALDE de endereços.

    Devolver o balde inteiro é intencional: quem pergunta filtra em casa, então
    este nó nunca sabe qual endereço do balde interessava — evita o vínculo
    IP↔carteira. O conteúdo segue cifrado de ponta a ponta.
    """
    if not _CHAT_OK:
        raise HTTPException(503, "Módulo de chat não disponível")
    msgs = get_chat_store().por_bucket(bucket, limite=min(int(limite), 500))
    return {"bucket": bucket, "mensagens": msgs, "count": len(msgs)}


@app.post("/chat/ack")
def chat_ack(body: _ChatAckBody) -> dict:
    """Destinatário confirmou o recebimento: pode apagar.

    Antes bastava mandar {address, ids}: qualquer pessoa apagava as mensagens
    que alguém ainda não tinha recebido. Agora a confirmação precisa ser assinada
    pelo dono do endereço, para exatamente esses ids, nos últimos 10 minutos.
    """
    if not _CHAT_OK:
        raise HTTPException(503, "Módulo de chat não disponível")
    ok, motivo = _chat_provas.confirmacao_valida(body.address, body.ids, body.prova)
    if not ok:
        raise HTTPException(401, "confirmação recusada: " + motivo)
    return {"ok": True, "apagadas": get_chat_store().apagar(body.address, body.ids)}


@app.post("/chat/confirmar")
def chat_confirmar(request: Request, body: _ChatConfirmarBody) -> dict:
    """O navegador abriu as mensagens: apaga aqui e avisa os outros nós.

    A requisição é assinada (identidade) e leva também a prova da confirmação,
    que é o que os outros nós conferem em /chat/ack.
    """
    if not _CHAT_OK:
        raise HTTPException(503, "Módulo de chat não disponível")
    w = _identidade(request)
    ok, motivo = _chat_provas.confirmacao_valida(w.address, body.ids, body.prova)
    if not ok:
        raise HTTPException(401, "confirmação recusada: " + motivo)
    apagadas = get_chat_store().apagar(w.address, body.ids)
    nos = _chat_p2p.confirmar_recebimento(peers=_chat_peers(), address=w.address,
                                          ids=body.ids, prova=body.prova)
    return {"ok": True, "apagadas_aqui": apagadas, "apagadas_na_rede": nos}


@app.post("/chat/pubkey/relay")
def chat_pubkey_relay(body: _ChatPubkeyRelayBody) -> dict:
    """Recebe de outro nó a chave pública de chat de um endereço.

    Só endereço + chave pública — nada de IP ou de localização.
    """
    if not _CHAT_OK:
        raise HTTPException(503, "Módulo de chat não disponível")
    cartao = {"address": body.address, "epoca": body.epoca, "pubkey": (body.pubkey or "").lower(),
              "chave": (body.chave or "").lower(), "assinatura": (body.assinatura or "").lower()}
    # sem prova, um nó trocaria a chave de alguém pela dele e leria as mensagens
    if not _chat_provas.cartao_valido(cartao):
        raise HTTPException(400, "cartão de chat sem prova válida do dono do endereço")
    if cartao["epoca"] > epoca_atual() + 1:
        raise HTTPException(400, "cartão de chat de uma época que ainda não chegou")
    return {"ok": True, "guardado": _registrar_cartao(cartao)}


@app.get("/chat/count/{address}")
async def chat_count(request: Request, address: str):
    """Conta mensagens pendentes sem apagar. Só para o dono do endereço.

    Sem assinatura, qualquer um acompanhava quantas mensagens um endereço estava
    recebendo — a mesma informação que o WebSocket protege.
    """
    if not _CHAT_OK:
        return {"count": 0}
    w = getattr(request.state, "capsula_identidade", None)
    if w is None:
        raise HTTPException(401, "assine a requisição: só o dono do endereço vê a contagem")
    if w.address != address:
        raise HTTPException(403, "só o dono do endereço vê a contagem")
    return {"count": get_chat_store().peek_count(address)}


_WS_TEMPO_PARA_ASSINAR = 10.0


@app.websocket("/chat/ws/{address}")
async def chat_websocket(websocket: WebSocket, address: str):
    """Notificações em tempo real de mensagens novas — só para o dono do endereço.

    Antes bastava abrir /chat/ws/<endereço> para receber cada aviso de mensagem
    nova daquele endereço, com quem mandou e quando. Agora:
      1. o nó manda {"type": "desafio", "desafio": <64 hex aleatórios>};
      2. o navegador responde {"type": "auth", "chave": ..., "assinatura": ...},
         assinando "capsula-chat-ws-v1\\n<endereço>\\n<desafio>" com a chave do endereço;
      3. só então a conexão entra na lista de avisos. Sem resposta válida em 10 s,
         o nó fecha com o código 4401.
    O navegador não deixa pôr cabeçalhos num WebSocket; por isso o desafio vai
    dentro da conexão. O desafio é novo a cada conexão: assinatura velha não serve.
    """
    import asyncio as _asyncio
    import secrets as _secrets

    await websocket.accept()
    if not _CHAT_OK:
        await websocket.close()
        return

    desafio = _secrets.token_hex(32)
    await websocket.send_json({"type": "desafio", "desafio": desafio, "formato": "capsula-chat-ws-v1"})
    try:
        bruto = await _asyncio.wait_for(websocket.receive_text(), timeout=_WS_TEMPO_PARA_ASSINAR)
        resposta = json.loads(bruto)
        autorizado = (isinstance(resposta, dict) and resposta.get("type") == "auth"
                      and _chat_provas.ws_valido(address, desafio, resposta.get("chave"), resposta.get("assinatura")))
    except WebSocketDisconnect:
        return
    except Exception:
        autorizado = False
    if not autorizado:
        await websocket.close(code=4401, reason="assinatura do dono do endereço necessária")
        return

    store = get_chat_store()
    store.register_ws(address, websocket)
    try:
        count = store.peek_count(address)
        await websocket.send_json({
            "type": "connected",
            "address": address,
            "pending": count,
        })
        while True:
            data = await websocket.receive_text()
            if data == "ping":
                await websocket.send_text("pong")
    except WebSocketDisconnect:
        pass
    finally:
        store.unregister_ws(address, websocket)


# ═══════════════════════════════════════════════════════════
# EXECUTION LAYER — Capsula WASM VM (Fase 2)
# ═══════════════════════════════════════════════════════════

def _get_executor():
    """Retorna instância singleton do Executor (lazy init)."""
    if not hasattr(_get_executor, "_instance"):
        try:
            from capsula.execution.executor import Executor
            from capsula.execution.gas_meter import DEFAULT_GAS_CONFIG
            storage_root = BASE_DIR / "execution"
            inst = Executor(storage_root=storage_root, gas_config=DEFAULT_GAS_CONFIG)
            try:
                st = EVENT_LEDGER.status()
                inst.block_height = st.get("head_index", 0) or 0
            except Exception:
                pass
            _get_executor._instance = inst
        except Exception as _exc:
            _get_executor._instance = None
            _get_executor._error = str(_exc)
    return _get_executor._instance


def _get_committee():
    """Retorna instância singleton do CommitteeCoordinator (lazy init)."""
    if not hasattr(_get_committee, "_instance"):
        try:
            from capsula.execution.committee import CommitteeCoordinator
            storage_root = BASE_DIR / "execution"
            _get_committee._instance = CommitteeCoordinator(storage_root)
        except Exception as _exc:
            _get_committee._instance = None
            _get_committee._error = str(_exc)
    return _get_committee._instance


class ExecDeployIn(BaseModel):
    mnemonic: str | None = None
    passphrase: str = ""
    wasm_hex: str                   # bytecode WASM em hexadecimal
    constructor_args: str = "{}"    # JSON ou hex de args do construtor
    gas_limit: int = 2_000_000
    nonce: int = 0


class ExecCallIn(BaseModel):
    mnemonic: str | None = None
    passphrase: str = ""
    contract_id: str
    input_data: str = "{}"          # JSON ou hex de dados de entrada
    gas_limit: int = 500_000
    value: int = 0
    nonce: int = 0


@app.post("/execution/deploy")
def execution_deploy(request: Request, body: ExecDeployIn) -> dict:
    """
    Deploy de contrato WASM na Execution Layer.
    wasm_hex: bytecode compilado em hexadecimal.
    Publica ExecutionProof assinado no Ledger.
    """
    ex = _get_executor()
    if ex is None:
        err = getattr(_get_executor, "_error", "wasmtime não instalado")
        raise HTTPException(status_code=501, detail=f"Execution Layer indisponível: {err}")
    try:
        from capsula.execution.types import DeployTx
        w = _identidade(request, body.mnemonic, body.passphrase)

        wasm_blob = bytes.fromhex(body.wasm_hex)
        constructor_args = body.constructor_args.encode()

        tx = DeployTx(
            from_address=w.address,
            wasm_blob=wasm_blob,
            constructor_args=constructor_args,
            gas_limit=body.gas_limit,
            nonce=body.nonce,
        )

        _charge_ledger_fee(w, "execution_deploy")

        result = ex.deploy(tx)

        # Cria ExecutionProof assinado pelo committee (sequencer central)
        committee = _get_committee()
        proof = None
        if committee is not None:
            proof = committee.build_proof(
                contract_id=result.contract_id,
                sender=w.address,
                input_data=constructor_args,
                nonce=body.nonce,
                old_state_root="",              # deploy: sem estado anterior
                new_state_root=result.state_root,
                gas_used=result.gas_used,
                gas_limit=result.gas_limit,
                success=result.success,
                events=[],
                output=b"",
                error=result.error,
            )

        # Publica no Ledger (independente de sucesso)
        record_event(CapsulaEvent(
            type="CONTRACT_EXEC_DEPLOYED",
            fingerprint=w.fingerprint,
            address=w.address,
            bid=None,
            file_hash=None,
            timestamp=now_ts(),
            meta={
                "route": "api:/execution/deploy",
                "contract_id": result.contract_id,
                "wasm_hash": result.wasm_hash,
                "gas_used": result.gas_used,
                "new_state_root": result.state_root,
                "success": result.success,
                "proof_hash": proof.proof_hash() if proof else None,
                "quorum_met": proof.quorum_met if proof else False,
                "committee_size": proof.committee_size if proof else 0,
                "error": result.error,
            },
        ))

        out = result.to_dict()
        if proof:
            out["proof"] = proof.to_dict()
        return out
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=400, detail=str(e))


@app.post("/execution/call")
def execution_call(request: Request, body: ExecCallIn) -> dict:
    """
    Chama um método de contrato WASM já deployado.
    Produz ExecutionProof assinado e publica CONTRACT_EXECUTION no Ledger.
    """
    ex = _get_executor()
    if ex is None:
        err = getattr(_get_executor, "_error", "wasmtime não instalado")
        raise HTTPException(status_code=501, detail=f"Execution Layer indisponível: {err}")
    try:
        from capsula.execution.types import ExecutionTx
        w = _identidade(request, body.mnemonic, body.passphrase)

        # sincroniza block_height
        try:
            st = EVENT_LEDGER.status()
            ex.block_height = st.get("head_index", ex.block_height) or ex.block_height
        except Exception:
            pass

        input_data = body.input_data.encode()

        # Captura old_state_root ANTES da execução
        old_state_root = ex.old_state_root(body.contract_id)

        tx = ExecutionTx(
            from_address=w.address,
            contract_id=body.contract_id,
            input_data=input_data,
            gas_limit=body.gas_limit,
            value=body.value,
            nonce=body.nonce,
        )

        _charge_ledger_fee(w, "execution_call")

        result = ex.call(tx)

        # Cria ExecutionProof assinado pelo committee
        committee = _get_committee()
        proof = None
        if committee is not None:
            proof = committee.build_proof(
                contract_id=body.contract_id,
                sender=w.address,
                input_data=input_data,
                nonce=body.nonce,
                old_state_root=old_state_root,
                new_state_root=result.state_root if result.success else old_state_root,
                gas_used=result.gas_used,
                gas_limit=result.gas_limit,
                success=result.success,
                events=result.events,
                output=result.output,
                error=result.error,
                revert_reason=result.revert_reason,
            )

        # Publica CONTRACT_EXECUTION no Ledger (evento principal de consenso)
        record_event(CapsulaEvent(
            type="CONTRACT_EXECUTION",
            fingerprint=w.fingerprint,
            address=w.address,
            bid=None,
            file_hash=None,
            timestamp=now_ts(),
            meta={
                "route": "api:/execution/call",
                "contract_id": body.contract_id,
                "tx_hash": proof.tx_hash if proof else None,
                "old_state_root": old_state_root,
                "new_state_root": result.state_root if result.success else old_state_root,
                "gas_used": result.gas_used,
                "success": result.success,
                "quorum_met": proof.quorum_met if proof else False,
                "committee_size": proof.committee_size if proof else 0,
                "proof_hash": proof.proof_hash() if proof else None,
                "error": result.error,
                "revert_reason": result.revert_reason,
            },
        ))

        out = result.to_dict()
        if proof:
            out["proof"] = proof.to_dict()
        return out
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=400, detail=str(e))


@app.get("/execution/state/{contract_id}")
def execution_state(contract_id: str) -> dict:
    """Retorna estado atual (KV snapshot + state_root) de um contrato WASM."""
    ex = _get_executor()
    if ex is None:
        err = getattr(_get_executor, "_error", "wasmtime não instalado")
        raise HTTPException(status_code=501, detail=f"Execution Layer indisponível: {err}")
    try:
        from capsula.execution.state import ContractStateDB
        meta = ex.registry.get_meta(contract_id)
        if not meta:
            raise HTTPException(status_code=404, detail=f"Contrato {contract_id!r} não encontrado")

        state_db = ContractStateDB(ex._root, contract_id)
        return {
            "ok": True,
            "contract_meta": meta.to_dict(),
            "state": state_db.to_dict(),
        }
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=400, detail=str(e))


@app.get("/execution/gas_estimate")
def execution_gas_estimate(
    contract_id: str,
    input_size: int = 64,
    tx_type: str = "call",
) -> dict:
    """Estimativa de gas para uma transação (call ou deploy)."""
    ex = _get_executor()
    if ex is None:
        # retorna estimativa padrão mesmo sem VM instalada
        return {
            "ok": True,
            "estimated_gas": 100_000 if tx_type == "call" else 500_000,
            "gas_price": 1,
            "estimated_fee": 0.1,
            "confidence": "low",
            "notes": "Execution Layer indisponível — estimativa padrão",
        }
    try:
        estimate = ex.estimate_gas(contract_id, input_size, tx_type)
        return {"ok": True, **estimate.to_dict()}
    except Exception as e:
        raise HTTPException(status_code=400, detail=str(e))


@app.get("/execution/status")
def execution_status() -> dict:
    """Status da Execution Layer: runtime WASM, contratos deployados, config de gas."""
    ex = _get_executor()
    if ex is None:
        err = getattr(_get_executor, "_error", "wasmtime não instalado")
        return {
            "status": "unavailable",
            "phase": "2-skeleton",
            "error": err,
            "install_hint": "pip3 install wasmtime --break-system-packages",
        }
    return {"ok": True, **ex.status()}


@app.get("/execution/committee/status")
def execution_committee_status() -> dict:
    """Status do Execution Committee: modo, quorum, node_id do sequencer."""
    c = _get_committee()
    if c is None:
        err = getattr(_get_committee, "_error", "committee indisponível")
        return {"status": "unavailable", "error": err}
    return {"ok": True, **c.status()}


@app.get("/execution/proofs/{contract_id}")
def execution_proofs(contract_id: str, limit: int = 20) -> dict:
    """Lista ExecutionProofs de um contrato (trilha de auditoria de execução)."""
    c = _get_committee()
    if c is None:
        raise HTTPException(status_code=501, detail="Committee indisponível")
    proofs = c.list_proofs(contract_id, limit=limit)
    return {"ok": True, "contract_id": contract_id, "count": len(proofs), "proofs": proofs}


@app.get("/execution/contracts")
def execution_contracts(
    deployer: str | None = None,
    active_only: bool = False,
    limit: int = 50,
    offset: int = 0,
) -> dict:
    """Lista contratos WASM deployados na Execution Layer."""
    ex = _get_executor()
    if ex is None:
        return {"ok": True, "contracts": [], "total": 0}
    contracts = ex.registry.list_contracts(
        deployer=deployer,
        active_only=active_only,
        limit=limit,
        offset=offset,
    )
    return {
        "ok": True,
        "total": ex.registry.total_count(),
        "count": len(contracts),
        "contracts": [c.to_dict() for c in contracts],
    }


# App de carteira para Android (versão de teste), servido pelo próprio nó.
# Fica fora da pasta do frontend: não entra no manifesto da interface.
BAIXAR_DIR = PKG_DIR / "baixar"


@app.get("/baixar/capsula-carteira.apk")
def baixar_app_android():
    p = BAIXAR_DIR / "capsula-carteira.apk"
    if not p.is_file():
        raise HTTPException(404, "o app não está disponível neste nó")
    return FileResponse(str(p), media_type="application/vnd.android.package-archive",
                        filename="capsula-carteira.apk", headers={"Cache-Control": "no-cache"})


# Frontend — montado por ÚLTIMO para não interceptar rotas da API
# StaticFiles com html=True captura qualquer path não resolvido;
# por isso deve vir depois de todos os @app.get/@app.post.
FRONTEND_DIR = PKG_DIR / "frontend"


class _FrontendSemCache(StaticFiles):
    """Serve o frontend forçando revalidação a cada carga.

    Sem isso o navegador aplica cache heurístico (não havia Cache-Control) e
    podia servir um app.js ANTIGO junto de um index.html novo. Essa mistura
    quebra a tela de formas silenciosas — foi o que travou o modal de criar
    conta: HTML já com o onclick, JS ainda sem a função que fecha o modal.

    `no-cache` não desliga o cache: o navegador guarda, mas revalida pelo
    ETag e recebe 304 quando nada mudou. Barato e sempre correto.
    """

    async def get_response(self, path: str, scope):
        resp = await super().get_response(path, scope)
        # vale para tudo do frontend: são poucos arquivos e a revalidação por
        # ETag custa um 304 vazio
        resp.headers["Cache-Control"] = "no-cache, must-revalidate"
        return resp


@app.get("/frontend/integrity")
def frontend_integrity() -> dict:
    """Confere se a interface servida por este nó é a oficial.

    Qualquer pessoa pode rodar um nó, e o nó serve a interface. Este endpoint
    deixa o usuário verificar que os arquivos não foram adulterados —
    comparando o hash com o publicado no repositório oficial.
    """
    from capsula.frontend_integrity import verificar
    return verificar(FRONTEND_DIR)


if FRONTEND_DIR.exists():
    # aviso na subida: um nó servindo interface adulterada é o pior cenário
    # possível (rouba seed), então isso não pode passar em silêncio
    try:
        from capsula.frontend_integrity import verificar as _verificar_frontend

        _r = _verificar_frontend(FRONTEND_DIR)
        _ass = _r.get("assinatura") or {}
        if _r.get("oficial"):
            print(f"[frontend] OFICIAL — assinado pelo projeto, hash "
                  f"{_r.get('hash_do_conjunto', '')[:16]}…")
        else:
            print("=" * 70)
            print("  ATENÇÃO: esta interface NÃO é um build oficial do Capsula.")
            if _r.get("ok") is False:
                print(f"  arquivos alterados: {_r.get('alterados') or '-'}")
                print(f"  faltando: {_r.get('faltando') or '-'} | extras: {_r.get('extras') or '-'}")
            if _ass.get("e_do_projeto") is False:
                print("  o manifesto foi assinado por OUTRA chave, não a do projeto")
            elif not _ass.get("assinado"):
                print("  o manifesto não está assinado — não dá para provar a origem")
            elif _ass.get("valida") is False:
                print("  a assinatura não confere com o conteúdo")
            print("  Se você não alterou nada, NÃO digite sua seed nesta interface.")
            print("=" * 70)
    except Exception:
        pass

    app.mount("/", _FrontendSemCache(directory=str(FRONTEND_DIR), html=True), name="frontend")
