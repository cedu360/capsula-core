"""
Capsula OS — Filesystem Ledger Events
Protocol v1

Decisões arquiteturais:
  - event_id        : 256-bit aleatório (nunca sequencial, nunca previsível)
  - file_id/folder_id: 128-bit aleatório estilo inode (não baseado em caminho)
  - sequence        : monotônico por owner (best-effort, tolerante a gaps)
  - prev_event_hash : cadeia por owner (mini-blockchain por identidade)
  - payload FS_*    : AES-256-GCM criptografado (nodes armazenam caixa preta)
  - payload PUB_*   : JSON plain (público por design)
  - crypto_version  : suporte a migração futura de KDF sem quebrar eventos existentes
"""

from __future__ import annotations

import base64
import hashlib
import json
import os
import secrets
import time
from dataclasses import asdict, dataclass, field
from typing import Any, Dict, Literal, Optional, Union

from cryptography.hazmat.primitives.ciphers.aead import AESGCM

# ---------------------------------------------------------------------------
# Tipos de evento
# ---------------------------------------------------------------------------

PrivateFsEventType = Literal[
    "FS_FOLDER_CREATE",
    "FS_FOLDER_RENAME",
    "FS_FOLDER_MOVE",
    "FS_FOLDER_DELETE",
    "FS_FILE_UPLOAD",
    "FS_FILE_RENAME",
    "FS_FILE_MOVE",
    "FS_FILE_DELETE",
    "FS_FILE_RESTORE",
    "FS_SNAPSHOT_UPDATE",
]

PublicFsEventType = Literal[
    "PUB_FILE_PUBLISH",
    "PUB_FILE_VERSION",
    "PUB_FILE_UNPUBLISH",
]

FsLedgerEventType = Union[PrivateFsEventType, PublicFsEventType]

# Conjunto para checagem rápida O(1)
PRIVATE_EVENT_TYPES: frozenset[str] = frozenset(
    [
        "FS_FOLDER_CREATE",
        "FS_FOLDER_RENAME",
        "FS_FOLDER_MOVE",
        "FS_FOLDER_DELETE",
        "FS_FILE_UPLOAD",
        "FS_FILE_RENAME",
        "FS_FILE_MOVE",
        "FS_FILE_DELETE",
        "FS_FILE_RESTORE",
        "FS_SNAPSHOT_UPDATE",
    ]
)

ALL_EVENT_TYPES: frozenset[str] = PRIVATE_EVENT_TYPES | frozenset(
    ["PUB_FILE_PUBLISH", "PUB_FILE_VERSION", "PUB_FILE_UNPUBLISH"]
)

# ---------------------------------------------------------------------------
# Geração de IDs
# ---------------------------------------------------------------------------


def new_id_128() -> str:
    """ID aleatório de 128 bits (hex). Usado para file_id e folder_id."""
    return secrets.token_hex(16)


def new_event_id() -> str:
    """ID aleatório de 256 bits (hex). Único por evento."""
    return secrets.token_hex(32)


def now_ms() -> int:
    """Timestamp Unix em milissegundos."""
    return int(time.time() * 1000)


# ---------------------------------------------------------------------------
# Payloads — Namespace Privado (FS_*)
# ---------------------------------------------------------------------------


@dataclass
class FolderCreatePayload:
    """Cria uma nova pasta."""

    folder_id: str    # new_id_128() — ID interno (não visível ao usuário)
    parent_id: str    # folder_id pai | "ROOT"
    name: str         # Nome da pasta (criptografado junto com o payload)


@dataclass
class FolderRenamePayload:
    """Renomeia uma pasta. Altera hash da pasta, não dos filhos."""

    folder_id: str
    name: str         # Novo nome


@dataclass
class FolderMovePayload:
    """Move pasta para outro pai. Altera hashes de origem e destino."""

    folder_id: str
    new_parent_id: str


@dataclass
class FolderDeletePayload:
    """Remove pasta."""

    folder_id: str
    recursive: bool = True  # Se False, só deleta se vazia


@dataclass
class FileUploadPayload:
    """
    Registra upload de arquivo.

    blob_cid  : hash do conteúdo no storage (content-addressable)
    file_key  : chave AES do blob, criptografada com master_key do owner
                (nunca sai do device em claro)
    """

    file_id: str           # new_id_128()
    parent_id: str         # folder_id
    name: str
    mime: str
    size_bytes: int
    blob_cid: str          # SHA-256 ou CID do conteúdo
    file_key: str          # AES key do blob, cifrada com master_key
    version: int = 1
    crypto_version: int = 1  # Versão do KDF usado — permite migração futura


@dataclass
class FileRenamePayload:
    """Renomeia arquivo. Altera hash da pasta pai, não do arquivo."""

    file_id: str
    name: str


@dataclass
class FileMovePayload:
    """Move arquivo para outra pasta."""

    file_id: str
    new_parent_id: str


@dataclass
class FileDeletePayload:
    """Remove arquivo (lixeira ou permanente)."""

    file_id: str
    permanent: bool = False  # False = lixeira, True = remoção definitiva


@dataclass
class FileRestorePayload:
    """Restaura arquivo da lixeira."""

    file_id: str
    restore_to: str   # folder_id de destino


@dataclass
class SnapshotUpdatePayload:
    """
    Ponteiro para snapshot criptografado de um namespace.

    covers_up_to  : sequence do último evento consolidado neste snapshot.
                    Permite saber quais eventos já podem ser podados.
    prev_snapshot : snapshot_cid anterior (para histórico e fallback).
    """

    namespace: str         # ex: "files", "apps", "settings"
    snapshot_cid: str      # hash do blob do snapshot (criptografado)
    covers_up_to: int      # sequence do último evento incluído
    prev_snapshot: Optional[str] = None


# ---------------------------------------------------------------------------
# Payloads — Namespace Público (PUB_*)
# ---------------------------------------------------------------------------


@dataclass
class PubFilePublishPayload:
    """
    Publica arquivo privado como objeto público.
    Arquivo público é um NOVO objeto — o original privado permanece intacto.
    """

    pub_id: str        # new_id_128()
    blob_cid: str      # blob público (sem criptografia)
    title: str
    description: str
    mime: str
    size_bytes: int
    tags: list
    license: str       # ex: "CC-BY-4.0", "ALL-RIGHTS-RESERVED"
    version: int = 1


@dataclass
class PubFileVersionPayload:
    """Nova versão de arquivo público. Versão anterior permanece imutável."""

    pub_id: str
    blob_cid: str
    changelog: str
    version: int
    replaces_cid: str   # blob_cid da versão substituída


@dataclass
class PubFileUnpublishPayload:
    """Remove arquivo do índice público."""

    pub_id: str
    reason: str = ""


# ---------------------------------------------------------------------------
# Mapa tipo → dataclass de payload
# ---------------------------------------------------------------------------

PAYLOAD_CLASS: Dict[str, type] = {
    "FS_FOLDER_CREATE": FolderCreatePayload,
    "FS_FOLDER_RENAME": FolderRenamePayload,
    "FS_FOLDER_MOVE": FolderMovePayload,
    "FS_FOLDER_DELETE": FolderDeletePayload,
    "FS_FILE_UPLOAD": FileUploadPayload,
    "FS_FILE_RENAME": FileRenamePayload,
    "FS_FILE_MOVE": FileMovePayload,
    "FS_FILE_DELETE": FileDeletePayload,
    "FS_FILE_RESTORE": FileRestorePayload,
    "FS_SNAPSHOT_UPDATE": SnapshotUpdatePayload,
    "PUB_FILE_PUBLISH": PubFilePublishPayload,
    "PUB_FILE_VERSION": PubFileVersionPayload,
    "PUB_FILE_UNPUBLISH": PubFileUnpublishPayload,
}

# ---------------------------------------------------------------------------
# Criptografia de payload (AES-256-GCM)
# ---------------------------------------------------------------------------

_GCM_NONCE_SIZE = 12   # 96 bits — padrão recomendado para GCM
_GCM_TAG_SIZE = 16     # 128 bits — tag de autenticação


def derive_fs_master_key(seed: bytes) -> bytes:
    """
    Deriva a master key de 256 bits para eventos FS a partir da seed BIP-39.

    Usa SHA-256 com prefixo de domínio para separação de contexto.
    Isolada da htrfs_key existente no wallet.
    """
    return hashlib.sha256(b"capsula_fs_events_v1:" + seed).digest()


def encrypt_payload(payload_dict: dict, master_key: bytes) -> str:
    """
    Criptografa payload com AES-256-GCM.

    Retorna string base64(nonce || ciphertext_com_tag).
    Nonce é gerado aleatoriamente por chamada (nunca reutilizado).

    Args:
        payload_dict : payload como dict Python
        master_key   : 32 bytes derivados via derive_fs_master_key()

    Returns:
        String base64 transportável no campo 'payload' do envelope.
    """
    if len(master_key) != 32:
        raise ValueError("master_key deve ter exatamente 32 bytes (AES-256)")

    plaintext = json.dumps(payload_dict, sort_keys=True, separators=(",", ":")).encode("utf-8")
    nonce = os.urandom(_GCM_NONCE_SIZE)
    aesgcm = AESGCM(master_key)
    ciphertext = aesgcm.encrypt(nonce, plaintext, None)  # aad=None

    # Formato: base64(nonce || ciphertext_com_tag_GCM)
    blob = base64.b64encode(nonce + ciphertext).decode("ascii")
    return blob


def decrypt_payload(encrypted_str: str, master_key: bytes) -> dict:
    """
    Descriptografa payload AES-256-GCM.

    Args:
        encrypted_str : string base64 do campo 'payload'
        master_key    : 32 bytes derivados via derive_fs_master_key()

    Returns:
        Dict Python com o payload original.

    Raises:
        ValueError   : se autenticação falhar (payload adulterado)
        KeyError     : se master_key incorreta
    """
    if len(master_key) != 32:
        raise ValueError("master_key deve ter exatamente 32 bytes (AES-256)")

    blob = base64.b64decode(encrypted_str)
    nonce = blob[:_GCM_NONCE_SIZE]
    ciphertext = blob[_GCM_NONCE_SIZE:]

    aesgcm = AESGCM(master_key)
    try:
        plaintext = aesgcm.decrypt(nonce, ciphertext, None)
    except Exception as exc:
        raise ValueError(f"Falha ao descriptografar payload: {exc}") from exc

    return json.loads(plaintext.decode("utf-8"))


# ---------------------------------------------------------------------------
# Envelope do evento
# ---------------------------------------------------------------------------

_GENESIS_HASH = "GENESIS"


@dataclass
class FsLedgerEvent:
    """
    Envelope de evento do ledger de filesystem.

    Campos visíveis no ledger (nodes veem):
      event_id, event_type, schema_version, timestamp,
      owner_bid, sequence, prev_event_hash, signature

    Campo 'payload':
      - FS_* : string base64 criptografada (AES-256-GCM) — nodes são cegos
      - PUB_*: dict Python / JSON plain — público por design
    """

    event_id: str          # 256-bit random hex
    event_type: str        # FsLedgerEventType
    schema_version: str    # "1" (permite evolução sem quebrar parser)
    timestamp: int         # Unix ms
    owner_bid: str         # Endereço público do owner
    sequence: int          # Monotônico por owner (best-effort)
    prev_event_hash: str   # Hash do evento FS anterior deste owner | "GENESIS"
    payload: Any           # str (privado) | dict (público)
    signature: str = ""    # Assinatura do owner (preenchida após build)

    # ------------------------------------------------------------------ #

    def is_private(self) -> bool:
        return self.event_type in PRIVATE_EVENT_TYPES

    def canonical_fields(self) -> dict:
        """
        Campos incluídos no hash e na assinatura.
        'signature' é excluída para evitar auto-referência.
        """
        return {
            "event_id": self.event_id,
            "event_type": self.event_type,
            "schema_version": self.schema_version,
            "timestamp": self.timestamp,
            "owner_bid": self.owner_bid,
            "sequence": self.sequence,
            "prev_event_hash": self.prev_event_hash,
            "payload": self.payload,
        }

    def compute_hash(self) -> str:
        """SHA-256 dos campos canônicos (JSON com sort_keys)."""
        canonical = json.dumps(
            self.canonical_fields(), sort_keys=True, separators=(",", ":")
        )
        return hashlib.sha256(canonical.encode("utf-8")).hexdigest()

    def to_dict(self) -> dict:
        return {
            "event_id": self.event_id,
            "event_type": self.event_type,
            "schema_version": self.schema_version,
            "timestamp": self.timestamp,
            "owner_bid": self.owner_bid,
            "sequence": self.sequence,
            "prev_event_hash": self.prev_event_hash,
            "payload": self.payload,
            "signature": self.signature,
        }

    @classmethod
    def from_dict(cls, d: dict) -> "FsLedgerEvent":
        return cls(
            event_id=d["event_id"],
            event_type=d["event_type"],
            schema_version=d.get("schema_version", "1"),
            timestamp=d["timestamp"],
            owner_bid=d["owner_bid"],
            sequence=d["sequence"],
            prev_event_hash=d["prev_event_hash"],
            payload=d["payload"],
            signature=d.get("signature", ""),
        )


# ---------------------------------------------------------------------------
# Builder — cria evento pronto para o ledger
# ---------------------------------------------------------------------------


def build_fs_event(
    event_type: str,
    payload_obj: Any,         # dataclass de payload (ex: FolderCreatePayload)
    owner_bid: str,
    sequence: int,
    prev_event_hash: str,
    master_key: Optional[bytes] = None,  # obrigatório para FS_*
) -> FsLedgerEvent:
    """
    Constrói um FsLedgerEvent completo.

    Para eventos FS_* (privados):
      - Serializa payload_obj para dict
      - Criptografa com AES-256-GCM usando master_key
      - Armazena como string base64 no campo payload

    Para eventos PUB_* (públicos):
      - Serializa payload_obj para dict plain
      - master_key não é necessária

    Args:
        event_type      : tipo do evento (FS_* ou PUB_*)
        payload_obj     : instância do dataclass de payload correspondente
        owner_bid       : endereço público do owner
        sequence        : próximo sequence da cadeia do owner
        prev_event_hash : hash do evento anterior | "GENESIS"
        master_key      : 32 bytes para criptografia (obrigatório em FS_*)

    Returns:
        FsLedgerEvent pronto (sem assinatura — adicione após se necessário)

    Raises:
        ValueError : tipo desconhecido, master_key ausente em FS_*, ou tipo incorreto
    """
    if event_type not in ALL_EVENT_TYPES:
        raise ValueError(f"Tipo de evento desconhecido: {event_type!r}")

    expected_class = PAYLOAD_CLASS.get(event_type)
    if expected_class and not isinstance(payload_obj, expected_class):
        raise TypeError(
            f"Payload incorreto para {event_type}: "
            f"esperado {expected_class.__name__}, recebido {type(payload_obj).__name__}"
        )

    payload_dict = asdict(payload_obj)
    is_private = event_type in PRIVATE_EVENT_TYPES

    if is_private:
        if master_key is None:
            raise ValueError(f"master_key obrigatória para evento privado {event_type!r}")
        payload_value: Any = encrypt_payload(payload_dict, master_key)
    else:
        payload_value = payload_dict

    return FsLedgerEvent(
        event_id=new_event_id(),
        event_type=event_type,
        schema_version="1",
        timestamp=now_ms(),
        owner_bid=owner_bid,
        sequence=sequence,
        prev_event_hash=prev_event_hash,
        payload=payload_value,
    )


# ---------------------------------------------------------------------------
# Validação de envelope (sem descriptografar payload)
# ---------------------------------------------------------------------------


class FsEventValidationError(Exception):
    """Erro de validação de evento do ledger."""


def validate_envelope(event: FsLedgerEvent) -> None:
    """
    Valida estrutura do envelope sem descriptografar o payload.

    Verifica:
      - event_type reconhecido
      - campos obrigatórios presentes
      - payload privado é string base64, público é dict
      - sequence >= 0
      - prev_event_hash não vazio

    Raises:
        FsEventValidationError : se qualquer invariante falhar
    """
    if event.event_type not in ALL_EVENT_TYPES:
        raise FsEventValidationError(f"Tipo desconhecido: {event.event_type!r}")

    if not event.event_id or len(event.event_id) != 64:
        raise FsEventValidationError("event_id deve ter 64 caracteres hex (256 bits)")

    if not event.owner_bid:
        raise FsEventValidationError("owner_bid não pode ser vazio")

    if event.sequence < 0:
        raise FsEventValidationError(f"sequence inválido: {event.sequence}")

    if not event.prev_event_hash:
        raise FsEventValidationError("prev_event_hash não pode ser vazio")

    if event.event_type in PRIVATE_EVENT_TYPES:
        if not isinstance(event.payload, str):
            raise FsEventValidationError(
                f"Evento privado {event.event_type!r} deve ter payload string (base64)"
            )
        # Testa se é base64 válido
        try:
            base64.b64decode(event.payload)
        except Exception:
            raise FsEventValidationError("payload não é base64 válido")
    else:
        if not isinstance(event.payload, dict):
            raise FsEventValidationError(
                f"Evento público {event.event_type!r} deve ter payload dict"
            )
