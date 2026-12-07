"""
Capsula OS — Algoritmo de Replay do Filesystem
Protocol v1

Reconstrói o estado completo do filesystem de um owner a partir dos eventos
do ledger, com ou sem snapshot de partida.

Decisões arquiteturais aplicadas:
  - Ledger é a fonte de verdade absoluta.
  - Snapshot é acelerador (derivado, descartável).
  - Replay é função PURA: mesmo input → mesmo output, sem estado global.
  - Fail-fast: qualquer invariante violado → ReplayError imediato.
  - Owner fica INCONSISTENT se replay falhar; novas escritas são bloqueadas.
  - Rename/move altera hash da pasta, não do arquivo (nomes são metadado).
  - Estrutura baseada em IDs (inode-style); caminhos são reconstruídos dinamicamente.

Invariantes verificados:
  1. parent_id deve existir (exceto ROOT)
  2. Nenhum ID duplicado (pasta ou arquivo)
  3. Nenhum move cria ciclo na árvore
  4. Arquivo deletado não pode ser renomeado/movido antes de restaurado
  5. sequence deve ser estritamente crescente por owner
  6. prev_event_hash deve formar cadeia contínua
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, field
from enum import Enum
from typing import Dict, List, Optional

from .fs_events import (
    FsLedgerEvent,
    decrypt_payload,
    PRIVATE_EVENT_TYPES,
)

# ---------------------------------------------------------------------------
# Constantes
# ---------------------------------------------------------------------------

ROOT_ID = "ROOT"
GENESIS_HASH = "GENESIS"

# ---------------------------------------------------------------------------
# Estado interno do filesystem (árvore de nós)
# ---------------------------------------------------------------------------


class NodeType(str, Enum):
    FOLDER = "folder"
    FILE = "file"


@dataclass
class FolderNode:
    """Nó de pasta na árvore do filesystem."""

    folder_id: str
    parent_id: str          # folder_id pai | ROOT_ID
    name: str
    deleted: bool = False


@dataclass
class FileNode:
    """Nó de arquivo na árvore do filesystem."""

    file_id: str
    parent_id: str          # folder_id pai
    name: str
    mime: str
    size_bytes: int
    blob_cid: str           # ponteiro para storage
    file_key: str           # chave AES do blob, cifrada com master_key
    version: int
    crypto_version: int
    deleted: bool = False   # False = ativo | True = na lixeira


@dataclass
class FilesystemState:
    """
    Estado completo e reconstruído do filesystem de um owner.

    folders : dict[folder_id → FolderNode]
    files   : dict[file_id  → FileNode]
    trash   : set de file_ids marcados como deletados (não permanentes)

    Snapshots (bookkeeping):
    last_snapshot_cid     : CID do snapshot mais recente consolidado
    snapshot_covers_up_to : sequence até onde o snapshot cobre
    """

    owner_bid: str

    folders: Dict[str, FolderNode] = field(default_factory=dict)
    files: Dict[str, FileNode] = field(default_factory=dict)
    trash: set = field(default_factory=set)         # file_ids na lixeira

    # Cadeia de integridade
    last_sequence: int = -1
    last_event_hash: str = GENESIS_HASH

    # Snapshot bookkeeping
    last_snapshot_cid: Optional[str] = None
    snapshot_covers_up_to: int = -1

    # Status do owner
    status: str = "VALID"   # "VALID" | "INCONSISTENT"
    error: Optional[str] = None

    def is_valid(self) -> bool:
        return self.status == "VALID"

    def mark_inconsistent(self, reason: str) -> None:
        self.status = "INCONSISTENT"
        self.error = reason

    def active_files(self) -> List[FileNode]:
        """Arquivos ativos (não deletados, não na lixeira)."""
        return [f for f in self.files.values() if not f.deleted]

    def active_folders(self) -> List[FolderNode]:
        """Pastas ativas (não deletadas)."""
        return [fo for fo in self.folders.values() if not fo.deleted]

    def path_of(self, node_id: str) -> str:
        """Reconstrói caminho textual de um file_id ou folder_id (para UX)."""
        parts = []

        # Resolve se é arquivo ou pasta
        node = self.files.get(node_id) or self.folders.get(node_id)
        if node is None:
            return f"<unknown:{node_id}>"

        parts.append(node.name)
        current_parent = node.parent_id

        visited = set()
        while current_parent and current_parent != ROOT_ID:
            if current_parent in visited:
                return "<ciclo detectado>"
            visited.add(current_parent)
            parent_node = self.folders.get(current_parent)
            if parent_node is None:
                return f"<parent inválido:{current_parent}>"
            parts.append(parent_node.name)
            current_parent = parent_node.parent_id

        parts.reverse()
        return "/" + "/".join(parts)

    def to_tree(self) -> dict:
        """
        Serializa estado como árvore navegável (para UI/API).

        Retorna dict recursivo com pastas e arquivos.
        Nomes são visíveis; IDs ficam disponíveis para operações.
        """

        def build_folder(folder_id: str) -> dict:
            children_folders = [
                build_folder(f.folder_id)
                for f in self.active_folders()
                if f.parent_id == folder_id
            ]
            children_files = [
                {
                    "type": "file",
                    "file_id": f.file_id,
                    "name": f.name,
                    "mime": f.mime,
                    "size_bytes": f.size_bytes,
                    "blob_cid": f.blob_cid,
                    "version": f.version,
                }
                for f in self.active_files()
                if f.parent_id == folder_id
            ]
            folder = self.folders.get(folder_id)
            return {
                "type": "folder",
                "folder_id": folder_id,
                "name": folder.name if folder else folder_id,
                "children": sorted(children_folders + children_files, key=lambda x: x["name"]),
            }

        return {
            "owner_bid": self.owner_bid,
            "status": self.status,
            "root": build_folder(ROOT_ID),
            "trash": [
                {
                    "file_id": fid,
                    "name": self.files[fid].name,
                    "blob_cid": self.files[fid].blob_cid,
                }
                for fid in self.trash
                if fid in self.files
            ],
            "last_sequence": self.last_sequence,
            "last_snapshot_cid": self.last_snapshot_cid,
        }


# ---------------------------------------------------------------------------
# Erros
# ---------------------------------------------------------------------------


class ReplayError(Exception):
    """
    Erro fatal durante replay.
    Indica que o ledger está inconsistente para este owner.
    Novas operações de escrita devem ser bloqueadas até modo de reparação.
    """

    def __init__(self, reason: str, sequence: Optional[int] = None, event_id: Optional[str] = None):
        self.reason = reason
        self.sequence = sequence
        self.event_id = event_id
        super().__init__(self._fmt())

    def _fmt(self) -> str:
        parts = [f"ReplayError: {self.reason}"]
        if self.sequence is not None:
            parts.append(f"sequence={self.sequence}")
        if self.event_id is not None:
            parts.append(f"event_id={self.event_id[:16]}...")
        return " | ".join(parts)


# ---------------------------------------------------------------------------
# Motor de replay — funções puras de aplicação de evento
# ---------------------------------------------------------------------------


def _apply_folder_create(state: FilesystemState, p: dict, seq: int, eid: str) -> None:
    folder_id = p["folder_id"]
    parent_id = p["parent_id"]
    name = p["name"]

    if folder_id in state.folders or folder_id in state.files:
        raise ReplayError(f"ID duplicado: {folder_id}", seq, eid)

    if parent_id != ROOT_ID and parent_id not in state.folders:
        raise ReplayError(f"parent inexistente: {parent_id}", seq, eid)

    if parent_id != ROOT_ID and state.folders[parent_id].deleted:
        raise ReplayError(f"parent deletado: {parent_id}", seq, eid)

    state.folders[folder_id] = FolderNode(
        folder_id=folder_id,
        parent_id=parent_id,
        name=name,
    )


def _apply_folder_rename(state: FilesystemState, p: dict, seq: int, eid: str) -> None:
    folder_id = p["folder_id"]

    if folder_id not in state.folders:
        raise ReplayError(f"pasta inexistente: {folder_id}", seq, eid)

    if state.folders[folder_id].deleted:
        raise ReplayError(f"pasta deletada: {folder_id}", seq, eid)

    state.folders[folder_id].name = p["name"]


def _apply_folder_move(state: FilesystemState, p: dict, seq: int, eid: str) -> None:
    folder_id = p["folder_id"]
    new_parent_id = p["new_parent_id"]

    if folder_id not in state.folders:
        raise ReplayError(f"pasta inexistente: {folder_id}", seq, eid)

    if state.folders[folder_id].deleted:
        raise ReplayError(f"pasta deletada: {folder_id}", seq, eid)

    if new_parent_id != ROOT_ID and new_parent_id not in state.folders:
        raise ReplayError(f"novo parent inexistente: {new_parent_id}", seq, eid)

    # Detecta ciclo: new_parent não pode ser descendente de folder_id
    if _is_descendant(state, ancestor=folder_id, candidate=new_parent_id):
        raise ReplayError(
            f"move criaria ciclo: {folder_id} -> {new_parent_id}", seq, eid
        )

    state.folders[folder_id].parent_id = new_parent_id


def _apply_folder_delete(state: FilesystemState, p: dict, seq: int, eid: str) -> None:
    folder_id = p["folder_id"]
    recursive = p.get("recursive", True)

    if folder_id not in state.folders:
        raise ReplayError(f"pasta inexistente: {folder_id}", seq, eid)

    if state.folders[folder_id].deleted:
        raise ReplayError(f"pasta já deletada: {folder_id}", seq, eid)

    if not recursive:
        # Só deleta se vazia
        has_children = any(
            f.parent_id == folder_id and not f.deleted
            for f in list(state.folders.values()) + list(state.files.values())  # type: ignore[operator]
        )
        if has_children:
            raise ReplayError(
                f"pasta não vazia (recursive=false): {folder_id}", seq, eid
            )

    # Marca pasta e todos os descendentes como deletados
    _delete_subtree(state, folder_id)


def _apply_file_upload(state: FilesystemState, p: dict, seq: int, eid: str) -> None:
    file_id = p["file_id"]
    parent_id = p["parent_id"]

    if file_id in state.files or file_id in state.folders:
        raise ReplayError(f"ID duplicado: {file_id}", seq, eid)

    if parent_id != ROOT_ID and parent_id not in state.folders:
        raise ReplayError(f"parent inexistente: {parent_id}", seq, eid)

    if parent_id != ROOT_ID and state.folders[parent_id].deleted:
        raise ReplayError(f"parent deletado: {parent_id}", seq, eid)

    state.files[file_id] = FileNode(
        file_id=file_id,
        parent_id=parent_id,
        name=p["name"],
        mime=p["mime"],
        size_bytes=p["size_bytes"],
        blob_cid=p["blob_cid"],
        file_key=p["file_key"],
        version=p.get("version", 1),
        crypto_version=p.get("crypto_version", 1),
    )


def _apply_file_rename(state: FilesystemState, p: dict, seq: int, eid: str) -> None:
    file_id = p["file_id"]

    if file_id not in state.files:
        raise ReplayError(f"arquivo inexistente: {file_id}", seq, eid)

    node = state.files[file_id]
    if node.deleted and file_id not in state.trash:
        raise ReplayError(f"arquivo permanentemente deletado: {file_id}", seq, eid)

    node.name = p["name"]


def _apply_file_move(state: FilesystemState, p: dict, seq: int, eid: str) -> None:
    file_id = p["file_id"]
    new_parent_id = p["new_parent_id"]

    if file_id not in state.files:
        raise ReplayError(f"arquivo inexistente: {file_id}", seq, eid)

    node = state.files[file_id]
    if node.deleted and file_id not in state.trash:
        raise ReplayError(f"arquivo permanentemente deletado: {file_id}", seq, eid)

    if new_parent_id != ROOT_ID and new_parent_id not in state.folders:
        raise ReplayError(f"pasta de destino inexistente: {new_parent_id}", seq, eid)

    if new_parent_id != ROOT_ID and state.folders[new_parent_id].deleted:
        raise ReplayError(f"pasta de destino deletada: {new_parent_id}", seq, eid)

    node.parent_id = new_parent_id


def _apply_file_delete(state: FilesystemState, p: dict, seq: int, eid: str) -> None:
    file_id = p["file_id"]
    permanent = p.get("permanent", False)

    if file_id not in state.files:
        raise ReplayError(f"arquivo inexistente: {file_id}", seq, eid)

    node = state.files[file_id]

    if permanent:
        # Remoção definitiva — não pode ser restaurado
        node.deleted = True
        state.trash.discard(file_id)
    else:
        # Lixeira
        node.deleted = True
        state.trash.add(file_id)


def _apply_file_restore(state: FilesystemState, p: dict, seq: int, eid: str) -> None:
    file_id = p["file_id"]
    restore_to = p["restore_to"]

    if file_id not in state.files:
        raise ReplayError(f"arquivo inexistente: {file_id}", seq, eid)

    if file_id not in state.trash:
        raise ReplayError(
            f"arquivo não está na lixeira (pode ter sido deletado permanentemente): {file_id}",
            seq, eid
        )

    if restore_to != ROOT_ID and restore_to not in state.folders:
        raise ReplayError(f"pasta de restauração inexistente: {restore_to}", seq, eid)

    node = state.files[file_id]
    node.deleted = False
    node.parent_id = restore_to
    state.trash.discard(file_id)


def _apply_snapshot_update(state: FilesystemState, p: dict, seq: int, eid: str) -> None:
    # Snapshot não muda a árvore — apenas atualiza bookkeeping
    state.last_snapshot_cid = p["snapshot_cid"]
    state.snapshot_covers_up_to = p["covers_up_to"]


# ---------------------------------------------------------------------------
# Tabela de dispatch
# ---------------------------------------------------------------------------

_APPLY: dict = {
    "FS_FOLDER_CREATE":    _apply_folder_create,
    "FS_FOLDER_RENAME":    _apply_folder_rename,
    "FS_FOLDER_MOVE":      _apply_folder_move,
    "FS_FOLDER_DELETE":    _apply_folder_delete,
    "FS_FILE_UPLOAD":      _apply_file_upload,
    "FS_FILE_RENAME":      _apply_file_rename,
    "FS_FILE_MOVE":        _apply_file_move,
    "FS_FILE_DELETE":      _apply_file_delete,
    "FS_FILE_RESTORE":     _apply_file_restore,
    "FS_SNAPSHOT_UPDATE":  _apply_snapshot_update,
    # PUB_* não afeta filesystem privado — ignorados silenciosamente
    "PUB_FILE_PUBLISH":    None,
    "PUB_FILE_VERSION":    None,
    "PUB_FILE_UNPUBLISH":  None,
}

# ---------------------------------------------------------------------------
# Helpers internos
# ---------------------------------------------------------------------------


def _is_descendant(state: FilesystemState, ancestor: str, candidate: str) -> bool:
    """
    Retorna True se 'candidate' é descendente de 'ancestor'.
    Usado para detectar ciclos em FS_FOLDER_MOVE.
    """
    if candidate == ROOT_ID:
        return False
    if candidate == ancestor:
        return True

    visited: set[str] = set()
    current = candidate

    while current and current != ROOT_ID:
        if current in visited:
            return True  # ciclo já existente
        visited.add(current)
        node = state.folders.get(current)
        if node is None:
            return False
        if node.parent_id == ancestor:
            return True
        current = node.parent_id

    return False


def _delete_subtree(state: FilesystemState, folder_id: str) -> None:
    """Marca pasta e todos os descendentes (pastas + arquivos) como deletados."""
    state.folders[folder_id].deleted = True

    for child in state.folders.values():
        if child.parent_id == folder_id and not child.deleted:
            _delete_subtree(state, child.folder_id)

    for f in state.files.values():
        if f.parent_id == folder_id and not f.deleted:
            f.deleted = True
            state.trash.discard(f.file_id)


# ---------------------------------------------------------------------------
# Motor principal de replay
# ---------------------------------------------------------------------------


def replay(
    events: List[dict],
    master_key: bytes,
    owner_bid: str,
    initial_state: Optional[FilesystemState] = None,
    verify_chain: bool = True,
) -> FilesystemState:
    """
    Reconstrói o estado do filesystem aplicando eventos em ordem.

    Pode partir de zero (gênesis) ou de um snapshot pré-carregado.
    É uma função pura: não lê disco, não tem efeitos colaterais.

    Args:
        events        : lista de dicts de eventos (já filtrados para este owner,
                        ordenados por posição no ledger — bloco + posição)
        master_key    : 32 bytes para descriptografar payloads FS_*
        owner_bid     : endereço do owner (usado para validação)
        initial_state : estado inicial (snapshot). None = partir do gênesis
        verify_chain  : se True, verifica prev_event_hash e sequence (recomendado)

    Returns:
        FilesystemState com status="VALID" se tudo ok, ou
        FilesystemState com status="INCONSISTENT" se replay falhou.

    Nota:
        Esta função NUNCA lança exceção — encapsula erros em state.status.
        Para detectar falha: cheque state.is_valid() após o retorno.
    """

    state = initial_state or FilesystemState(owner_bid=owner_bid)

    # Filtra apenas eventos FS deste owner, em ordem de sequence crescente
    fs_events = [
        e for e in events
        if e.get("owner_bid") == owner_bid and e.get("event_type") in _APPLY
    ]

    # Ordena por sequence (best-effort — confia na ordem do ledger como desempate)
    fs_events.sort(key=lambda e: (e.get("sequence", 0), e.get("timestamp", 0)))

    # Se partindo de snapshot, pula eventos já consolidados
    start_after_seq = state.snapshot_covers_up_to
    if start_after_seq >= 0:
        fs_events = [e for e in fs_events if e.get("sequence", 0) > start_after_seq]

    for ev_dict in fs_events:
        event_type = ev_dict.get("event_type", "")
        event_id = ev_dict.get("event_id", "")
        seq = ev_dict.get("sequence", -1)

        try:
            # ---- 1. Valida integridade da cadeia ----
            if verify_chain:
                _verify_chain_link(state, ev_dict)

            # ---- 2. Descriptografa payload ----
            raw_payload = ev_dict.get("payload")
            if event_type in PRIVATE_EVENT_TYPES:
                if not isinstance(raw_payload, str):
                    raise ReplayError(
                        "payload privado deveria ser string base64", seq, event_id
                    )
                payload = decrypt_payload(raw_payload, master_key)
            else:
                if not isinstance(raw_payload, dict):
                    raise ReplayError(
                        "payload público deveria ser dict", seq, event_id
                    )
                payload = raw_payload

            # ---- 3. Aplica evento ----
            apply_fn = _APPLY.get(event_type)
            if apply_fn is not None:
                apply_fn(state, payload, seq, event_id)

            # ---- 4. Avança estado da cadeia ----
            state.last_sequence = seq
            state.last_event_hash = _compute_event_hash(ev_dict)

        except ReplayError as exc:
            state.mark_inconsistent(str(exc))
            return state

        except Exception as exc:
            state.mark_inconsistent(
                f"Erro inesperado ao aplicar evento seq={seq} type={event_type}: {exc}"
            )
            return state

    return state


def replay_from_ledger(
    ledger,          # FsEventLedger
    master_key: bytes,
    owner_bid: str,
    verify_chain: bool = True,
) -> FilesystemState:
    """
    Atalho: carrega todos os eventos do ledger e executa replay completo.

    Sempre parte do gênesis (sem snapshot) — garante reconstrução total.
    Use quando snapshot falhou ou para auditoria completa.

    Args:
        ledger      : instância de FsEventLedger
        master_key  : 32 bytes para descriptografar payloads FS_*
        owner_bid   : endereço do owner
        verify_chain: se True, verifica integridade da cadeia

    Returns:
        FilesystemState reconstruído.
    """
    all_events = ledger.iter_fs_events_by_owner(owner_bid, limit=100_000)

    # iter_fs_events_by_owner retorna mais recentes primeiro — invertemos
    all_events = list(reversed(all_events))

    return replay(
        events=all_events,
        master_key=master_key,
        owner_bid=owner_bid,
        initial_state=None,
        verify_chain=verify_chain,
    )


def replay_from_snapshot(
    snapshot_state: FilesystemState,
    ledger,
    master_key: bytes,
    owner_bid: str,
    verify_chain: bool = True,
) -> FilesystemState:
    """
    Replay incremental: parte de snapshot e aplica apenas eventos posteriores.

    Fluxo normal de login rápido:
      1. Carregar snapshot do storage
      2. Descriptografar snapshot → FilesystemState
      3. Chamar replay_from_snapshot()
      4. Estado pronto

    Args:
        snapshot_state : estado já carregado do snapshot (covers_up_to preenchido)
        ledger         : instância de FsEventLedger
        master_key     : 32 bytes para descriptografar payloads FS_*
        owner_bid      : endereço do owner
        verify_chain   : se True, verifica integridade da cadeia
    """
    all_events = ledger.iter_fs_events_by_owner(owner_bid, limit=100_000)
    all_events = list(reversed(all_events))

    return replay(
        events=all_events,
        master_key=master_key,
        owner_bid=owner_bid,
        initial_state=snapshot_state,
        verify_chain=verify_chain,
    )


# ---------------------------------------------------------------------------
# Helpers de validação de cadeia
# ---------------------------------------------------------------------------


def _verify_chain_link(state: FilesystemState, ev_dict: dict) -> None:
    """
    Verifica que o evento forma um elo válido na cadeia do owner.

    Regras:
      - sequence deve ser >= last_sequence + 1 (tolera gaps, nunca regressa)
      - prev_event_hash deve bater com state.last_event_hash
        (exceto para o primeiro evento, onde é GENESIS)
    """
    seq = ev_dict.get("sequence", -1)
    prev_hash = ev_dict.get("prev_event_hash", "")
    event_id = ev_dict.get("event_id", "")
    event_type = ev_dict.get("event_type", "")

    # sequence nunca regride
    if seq <= state.last_sequence and state.last_sequence >= 0:
        raise ReplayError(
            f"sequence regrediu: último={state.last_sequence}, recebido={seq}",
            seq, event_id,
        )

    # prev_event_hash deve bater
    expected_prev = state.last_event_hash
    if prev_hash != expected_prev:
        raise ReplayError(
            f"prev_event_hash inválido: esperado={expected_prev[:16]}... "
            f"recebido={prev_hash[:16] if prev_hash else 'vazio'}",
            seq, event_id,
        )


def _compute_event_hash(ev_dict: dict) -> str:
    """
    Recalcula o hash de um evento (campos canônicos, sem 'signature').
    Equivalente a FsLedgerEvent.compute_hash() mas opera sobre dict.
    """
    canonical_fields = {
        k: v for k, v in ev_dict.items()
        if k not in ("signature", "_block", "_pending")
    }
    canonical = json.dumps(canonical_fields, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


# ---------------------------------------------------------------------------
# Validação de invariantes pós-replay
# ---------------------------------------------------------------------------


def validate_state_invariants(state: FilesystemState) -> tuple[bool, list[str]]:
    """
    Verifica invariantes estruturais após replay.

    Retorna (ok, lista_de_erros).
    Útil para auditoria e modo de reparação.

    Invariantes verificados:
      1. Todo arquivo ativo tem parent válido e não deletado
      2. Toda pasta ativa tem parent válido e não deletado (exceto ROOT)
      3. Não existe ciclo na árvore de pastas
      4. Todos os file_ids na lixeira existem e estão marcados como deleted
      5. Nenhum ID está nos dois dicts simultaneamente (folder e file)
    """
    errors: list[str] = []

    # 1. IDs únicos (sem sobreposição folder/file)
    overlap = set(state.folders) & set(state.files)
    for oid in overlap:
        errors.append(f"ID existe como folder E file simultaneamente: {oid}")

    # 2. Arquivos ativos com parents válidos
    for f in state.active_files():
        if f.parent_id != ROOT_ID and f.parent_id not in state.folders:
            errors.append(f"arquivo {f.file_id} tem parent inexistente: {f.parent_id}")
        elif f.parent_id != ROOT_ID and state.folders[f.parent_id].deleted:
            errors.append(f"arquivo {f.file_id} tem parent deletado: {f.parent_id}")

    # 3. Pastas ativas com parents válidos
    for fo in state.active_folders():
        if fo.parent_id != ROOT_ID and fo.parent_id not in state.folders:
            errors.append(f"pasta {fo.folder_id} tem parent inexistente: {fo.parent_id}")
        elif fo.parent_id != ROOT_ID and state.folders[fo.parent_id].deleted:
            errors.append(f"pasta {fo.folder_id} tem parent deletado: {fo.parent_id}")

    # 4. Lixeira consistente
    for fid in state.trash:
        if fid not in state.files:
            errors.append(f"lixeira referencia file_id inexistente: {fid}")
        elif not state.files[fid].deleted:
            errors.append(f"lixeira tem arquivo não marcado como deleted: {fid}")

    # 5. Detecta ciclos na árvore de pastas
    for fo in state.active_folders():
        if fo.parent_id != ROOT_ID:
            if _is_descendant(state, ancestor=fo.folder_id, candidate=fo.parent_id):
                errors.append(f"ciclo detectado: pasta {fo.folder_id} é ancestral de si mesma")

    return len(errors) == 0, errors
