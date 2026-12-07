#!/usr/bin/env python3
"""capsula.services.uploader

Upload MVP: cria um novo BID e salva shards + manifest no diretório de shards.

Por simplicidade e compatibilidade com seus BIDs atuais, este uploader usa
um formato legacy (shard_*.bin + manifest.json) compatível com capsula_bridge.py.

- Não depende de capsula.network package.
- Stateless: determina próximo BID lendo o filesystem.
"""

from __future__ import annotations

import hashlib
import json
import struct
import time
from dataclasses import dataclass
from enum import Enum
from pathlib import Path
from typing import Optional

from capsula.wallet.capsula_wallet import Wallet
from capsula.node.config import ledger_dir
from capsula.services.materializer import normalize_mnemonic
from capsula.services.file_index import check_file_exists, register_file
from capsula.services import cube_index
from capsula.services import registry
from capsula.services import shard_net


# ================================
# gerar merkle_root dos shards
# ================================

def _merkle_root(hashes):
    nodes = [bytes.fromhex(h) for h in hashes]

    if not nodes:
        return None

    while len(nodes) > 1:
        if len(nodes) % 2 == 1:
            nodes.append(nodes[-1])

        nodes = [
            hashlib.sha256(nodes[i] + nodes[i+1]).digest()
            for i in range(0, len(nodes), 2)
        ]

    return nodes[0].hex()

def _load_shard_peers() -> list[str]:
    # Fonte: ~/.capsula/node/peers.json (operador), peers ativos da rede e env CAPSULA_SHARD_PEERS
    import os, json
    from pathlib import Path
    peers: list[str] = []
    try:
        from capsula.node.config import peers_path
        p = peers_path()
        if p.exists():
            j = json.loads(p.read_text(encoding='utf-8'))
            if isinstance(j, list):
                peers.extend([str(x).rstrip('/') for x in j if str(x).strip()])
    except Exception:
        pass
    try:
        # peers descobertos pela rede e que responderam recentemente
        from capsula.node.peers import peers_ativos_salvos
        peers.extend(peers_ativos_salvos())
    except Exception:
        pass
    try:
        raw = os.environ.get('CAPSULA_SHARD_PEERS', '')
        if raw:
            peers.extend([x.strip().rstrip('/') for x in raw.split(',') if x.strip()])
    except Exception:
        pass
    # dedup preservando ordem
    out=[]
    seen=set()
    for x in peers:
        if x and x not in seen:
            seen.add(x)
            out.append(x)
    return out


REPLICATION_FACTOR = 3


class BifrostColor(Enum):
    RED = 0
    ORANGE = 1
    YELLOW = 2
    GREEN = 3
    BLUE = 4
    INDIGO = 5
    VIOLET = 6


@dataclass
class UploadedBid:
    bid: int
    bid_dir: str
    filename: str
    file_hash: str
    size_original: int
    fingerprint: str


def _next_bid(wallet_dir: Path) -> int:
    if not wallet_dir.exists():
        return 1
    max_bid = 0
    for p in wallet_dir.glob("bid_*"):
        if not p.is_dir():
            continue
        try:
            n = int(p.name.split("_")[1])
            if n > max_bid:
                max_bid = n
        except Exception:
            continue
    return max_bid + 1


def _find_materializable_bid_by_hash(shards_base: Path, file_hash: str):
    """Procura em shards_base um BID com esse file_hash que tenha shards (materializável).

    Retorna dict {fingerprint,bid,address,access_mode,reference} ou None.
    """
    fh = str(file_hash or '').strip().lower()
    if not fh:
        return None
    try:
        for wdir in sorted(Path(shards_base).glob('wallet_*')):
            if not wdir.is_dir():
                continue
            fp = wdir.name.replace('wallet_', '')
            for bdir in sorted(wdir.glob('bid_*')):
                if not bdir.is_dir():
                    continue
                mp = bdir / 'manifest.json'
                if not mp.exists():
                    continue
                try:
                    m = json.loads(mp.read_text(encoding='utf-8'))
                except Exception:
                    continue
                if str(m.get('file_hash') or '').strip().lower() != fh:
                    continue
                # materializável: 7 shards em algum formato
                if len(list(bdir.glob('*.shard'))) == 7 or len(list(bdir.glob('shard_*.bin'))) == 7:
                    # bid é o sufixo numérico
                    try:
                        bid_num = int(bdir.name.split('_')[1])
                    except Exception:
                        bid_num = None
                    return {
                        'fingerprint': fp,
                        'bid': bid_num,
                        'address': m.get('owner') or m.get('address') or '',
                        'access_mode': m.get('access_mode') or m.get('storage_mode'),
                        'reference': bool(m.get('reference')),
                    }
    except Exception:
        return None
    return None


def _derive_key(wallet_key: Optional[str], color_name: str, seq: int) -> bytes:
    # compatível com capsula_bridge.py (standalone): "COLOR:seq:wallet_key"
    base = f"{color_name}:{seq}:{wallet_key or 'public'}"
    return hashlib.sha256(base.encode()).digest()


def upload_bytes(
    *,
    mnemonic: str,
    passphrase: str,
    shards_base: Path,
    filename: str,
    data: bytes,
    is_public: bool = False,   # ⭐ NOVO
) -> tuple[UploadedBid, dict]:

    """Cria BID com 7 shards cromáticos + manifest.json + deduplicação."""

    # ============================
    # WALLET
    # ============================

    w = Wallet.from_seed(normalize_mnemonic(mnemonic), passphrase=passphrase)

    wallet_dir = shards_base / f"wallet_{w.fingerprint}"
    wallet_dir.mkdir(parents=True, exist_ok=True)

    bid = _next_bid(wallet_dir)
    bid_dir = wallet_dir / f"bid_{bid:06d}"
    bid_dir.mkdir(parents=True, exist_ok=True)

    file_hash = hashlib.sha256(data).hexdigest()
    size_original = len(data)

    # ============================
    # DEDUPLICAÇÃO GLOBAL
    # ============================

    # Mesmo ledger que o nó usa (CAPSULA_LEDGER_DIR); ler outro diretório faria a
    # checagem de duplicidade não enxergar os registros deste nó
    ledger_root = ledger_dir()

    reg = None
    try:
        reg = registry.lookup_file_hash(ledger_root=ledger_root, file_hash=file_hash)
    except Exception:
        reg = None

    # IMPORTANTE: registry/pending pode conter registros sem shards locais (upload abortado, etc).
    # Só tratamos como duplicado se houver um BID materializável com esse hash.
    if reg and reg.get('exists') and reg.get('source') == 'pending':
        cand = _find_materializable_bid_by_hash(shards_base, file_hash)
        if cand:
            reg = {**reg, 'original': cand}
        else:
            reg = None

    existing = (reg if (reg and reg.get('exists')) else None) or cube_index.get_record(file_hash) or check_file_exists(file_hash)

    dedup_origin_original = None
    if existing:
        origin_original = None
        try:
            if isinstance(existing, dict):
                origin_original = existing.get("original") or existing.get("original_owner")
        except Exception:
            pass

        dedup_origin_original = origin_original

        # PUBLIC: só pode virar referência se o ORIGINAL também for público.
        # Se o original for private, outra wallet não consegue materializar por referência.
        if is_public:
            origin_mode = None
            try:
                if isinstance(origin_original, dict):
                    origin_mode = (origin_original.get('access_mode') or origin_original.get('storage_mode'))
            except Exception:
                pass

            # Se original não for public, não criamos referência (vira cópia com shards, mas mantendo access_mode=public).
            if str(origin_mode or '').strip().lower() != 'public':
                print("⚠ Arquivo já existe, mas original não é public — criando cópia com shards (public)")
            else:
                print("⚠ Arquivo já existe (public) — criando referência")

                # Resolve origem (pode ser outra wallet). Preferimos dados do registry/ledger.
                orig_fp = None
                orig_bid = None
                orig_addr = None
                try:
                    if isinstance(origin_original, dict):
                        orig_fp = origin_original.get("fingerprint")
                        orig_bid = origin_original.get("bid")
                        orig_addr = origin_original.get("address")
                except Exception:
                    pass

                manifest = {
                    "filename": filename,
                    "file_hash": file_hash,

                    # ⭐ REFERÊNCIA AO ORIGINAL (global)
                    "reference": True,
                    "storage_mode": "reference",
                    "access": "owner_only",
                    "participants": [{"address": w.address, "role": "owner"}],
                    "owner": w.address,
                    "fingerprint": w.fingerprint,
                    "bid": bid,
                    "version": "3.1-duplicate",

                    # Origem/cadeia (para auditoria)
                    "origin": {
                        "type": "copy",
                        "original_hash": file_hash,
                        "original": origin_original,
                    },

                    "timestamp": time.time(),
                    "dedup_detected": True,
                    "access_mode": "public",
                }

            # Compat antigo: duplicate_of funciona só dentro da mesma wallet
            if orig_fp and str(orig_fp) == str(w.fingerprint) and orig_bid:
                manifest["duplicate_of"] = int(orig_bid)
                manifest["logical_parent"] = int(orig_bid)
            elif orig_fp and orig_bid:
                # Cross-wallet: materializer já suporta origin_wallet/origin_bid
                manifest["origin_wallet"] = str(orig_fp)
                manifest["origin_bid"] = int(orig_bid)
                if orig_addr:
                    manifest["source_wallet"] = str(orig_addr)

            (bid_dir / "manifest.json").write_text(
                json.dumps(manifest, indent=2),
                encoding="utf-8"
            )

            register_file(file_hash, bid, w.address)

            return (
                UploadedBid(
                    bid=bid,
                    bid_dir=str(bid_dir),
                    filename=filename,
                    file_hash=file_hash,
                    size_original=size_original,
                    fingerprint=w.fingerprint,
                ),
                manifest
            )

        # PRIVATE: não pode virar reference-only. Continuamos fluxo normal (cria shards),
        # mas carregamos a origem no manifest final para prova jurídica.
        print("⚠ Arquivo já existe (private) — criando cópia com shards + anotando origem")

    # ============================
    # PROCESSAMENTO NORMAL (SHARDS)
    # ============================

    source_reino = int(w.fingerprint[:2], 16) % 9 + 1

    # ⭐ Reed-Solomon: gera N=7 chunks, qualquer K=4 reconstroem o arquivo
    from capsula.storage.erasure import rs_encode, encoding_meta, N as _EC_N, K as _EC_K
    rs_chunks = rs_encode(data)   # lista de N chunks do mesmo tamanho

    shards_manifest = []
    colors = list(BifrostColor)

    peers = _load_shard_peers()
    storage_nodes: dict[str, list[str]] = {}

    for i, color in enumerate(colors):
        target_reino = ((source_reino + i) % 9) + 1

        # chunk RS já tem tamanho uniforme (dados ou paridade)
        chunk = rs_chunks[i]
        original_len = len(chunk)   # todos do mesmo tamanho após RS

        # ⭐ define base da criptografia
        # PUBLIC: chave determinística derivada do address (não-secreta)
        # PRIVATE: chave secreta derivada da seed (htrfs_key)
        base_key = (hashlib.sha256(w.address.encode()).hexdigest() if is_public else w.htrfs_key)

        chroma_key = _derive_key(base_key, color.name, i)
        
        key_stream = (chroma_key * ((len(chunk) // 32) + 1))[: len(chunk)]
        encrypted = bytes(a ^ b for a, b in zip(chunk, key_stream))

        payload = struct.pack(">II", original_len, i) + encrypted
        header = struct.pack(">BBIIf", color.value, source_reino, target_reino, i, 0.0)

        shard_bytes = header + payload
        shard_hash = hashlib.sha256(shard_bytes).hexdigest()

        shard_filename = f"shard_{color.name}_{i:02d}_{shard_hash[:8]}.bin"

        # Salva no pack (nova estrutura — sem arquivos .bin individuais)
        from capsula.storage.pack_store import get_pack_store as _get_pack_store
        _pack = _get_pack_store(shards_base.parent / "node_storage")
        _pack.store_shard(shard_hash, shard_bytes)

        # Distribuição voluntária (best-effort): replica cada shard em até 3 peers
        try:
            targets = peers[:REPLICATION_FACTOR] if peers else []
            # round-robin simples por sequência
            if targets and len(peers) > REPLICATION_FACTOR:
                off = i % len(peers)
                targets = (peers[off:] + peers[:off])[:REPLICATION_FACTOR]
            ok_peers = []
            for peer in targets:
                if shard_net.store_shard(peer=peer, shard_hash=shard_hash, payload=shard_bytes, meta={
                    "fingerprint": w.fingerprint,
                    "bid": bid,
                    "color": color.name,
                    "sequence": i,
                    "filename": shard_filename,
                }):
                    ok_peers.append(peer)
                    # Peer confirmou o shard → registra no índice de replicação
                    _pack.confirm_peer_copy(shard_hash, peer)
            if ok_peers:
                storage_nodes[color.name] = ok_peers
        except Exception:
            pass

        shards_manifest.append({
            "hash": shard_hash,
            "color": color.name,
            "sequence": i,
            "target_reino": target_reino,
            "filename": shard_filename,
            "size": len(shard_bytes),
        })

    # ============================
    # MERKLE ROOT
    # ============================

    shard_hashes = [s["hash"] for s in shards_manifest]
    merkle_root = _merkle_root(shard_hashes)

    # ============================
    # MANIFEST COMPLETO
    # ============================

    origin_meta = None
    if dedup_origin_original is not None:
        origin_meta = {
            "type": "copy",
            "original_hash": file_hash,
            "original": dedup_origin_original,
        }

    manifest = {
        "filename": filename,

        # ⭐ CASO / PROCESSO
        "case_id": f"CASE-{bid}",
        "case_title": f"Processo BID {bid}",
        "participants": [{"address": w.address, "role": "owner"}],

        "file_hash": file_hash,
        "merkle_root": merkle_root,
        "signatures": [],
        "size_original": size_original,
        "shards_count": 7,
        "shards": shards_manifest,
        "storage_nodes": storage_nodes,

        "bifrost": {
            "source_reino": source_reino,
            "prism_version": "2.0",
            "colors": [s["color"] for s in shards_manifest],
        },

        # ⭐ Reed-Solomon: qualquer K de N shards reconstroem o arquivo
        "erasure": encoding_meta(),

        "owner": w.address,
        "fingerprint": w.fingerprint,
        "bid": bid,
        "version": "3.0-bifrost",
        "access_mode": "public" if is_public else "private",
        "timestamp": time.time(),

        # Dedup jurídico: mesmo criando shards (private), registramos a origem detectada.
        **({"origin": origin_meta, "dedup_detected": True} if origin_meta else {}),
    }

    (bid_dir / "manifest.json").write_text(
        json.dumps(manifest, indent=2),
        encoding="utf-8"
    )

    # registra hash global (dedup futura)
    register_file(file_hash, bid, w.address)


    # ============================
    # RETORNO PADRÃO CAPSULA
    # ============================

    return (
        UploadedBid(
            bid=bid,
            bid_dir=str(bid_dir),
            filename=filename,
            file_hash=file_hash,
            size_original=size_original,
            fingerprint=w.fingerprint,
        ),
        manifest
    )