"""
Capsula OS — Gerenciador de Cadeia de Eventos por Owner
Protocol v1

Responsabilidades:
  - Manter sequence monotônico por owner
  - Manter prev_event_hash (último hash da cadeia)
  - Persistir estado com escrita atômica (write-then-rename)
  - Thread-safe

Formato do arquivo de estado:
  <chain_dir>/<owner_bid>.chain.json

Invariantes:
  - sequence nunca regride
  - prev_event_hash é sempre o hash do último evento aceito
  - Se arquivo de estado sumir → recomeça do zero (GENESIS)
  - Escrita atômica: nunca corrompe estado ao cair no meio
"""

from __future__ import annotations

import json
import os
import threading
from pathlib import Path
from typing import Optional

from .fs_events import (
    FsLedgerEvent,
    build_fs_event,
    validate_envelope,
    FsEventValidationError,
)

_GENESIS_HASH = "GENESIS"
_CHAIN_FILE_SUFFIX = ".chain.json"


# ---------------------------------------------------------------------------
# Estado persistido por owner
# ---------------------------------------------------------------------------


class OwnerChainState:
    """
    Estado da cadeia de eventos de um owner.

    Campos:
      sequence        : próximo sequence a ser usado (começa em 0)
      last_event_hash : hash do último evento aceito | "GENESIS"
      owner_bid       : endereço público do owner
    """

    __slots__ = ("owner_bid", "sequence", "last_event_hash")

    def __init__(self, owner_bid: str, sequence: int = 0, last_event_hash: str = _GENESIS_HASH):
        self.owner_bid = owner_bid
        self.sequence = sequence
        self.last_event_hash = last_event_hash

    def to_dict(self) -> dict:
        return {
            "owner_bid": self.owner_bid,
            "sequence": self.sequence,
            "last_event_hash": self.last_event_hash,
        }

    @classmethod
    def from_dict(cls, d: dict) -> "OwnerChainState":
        return cls(
            owner_bid=d["owner_bid"],
            sequence=d["sequence"],
            last_event_hash=d.get("last_event_hash", _GENESIS_HASH),
        )


# ---------------------------------------------------------------------------
# Gerenciador principal
# ---------------------------------------------------------------------------


class FsEventChain:
    """
    Gerenciador de cadeia de eventos para um owner específico.

    Responsável por:
      1. Fornecer sequence e prev_event_hash para novos eventos
      2. Atualizar estado após evento aceito no ledger
      3. Persistir estado de forma atômica (nunca corrompe)
      4. Thread-safety via lock interno

    Uso típico:

        chain = FsEventChain(owner_bid="CAPS123...", chain_dir="/path/chains")

        # Constrói evento
        event = chain.build(
            event_type="FS_FOLDER_CREATE",
            payload_obj=FolderCreatePayload(...),
            master_key=master_key_bytes,
        )

        # Após aceitar no ledger:
        chain.commit(event)
    """

    def __init__(self, owner_bid: str, chain_dir: str):
        """
        Args:
            owner_bid  : endereço público do owner (usado como nome de arquivo)
            chain_dir  : diretório onde os arquivos .chain.json são persistidos
        """
        self.owner_bid = owner_bid
        self.chain_dir = Path(chain_dir)
        self.chain_dir.mkdir(parents=True, exist_ok=True)

        self._lock = threading.Lock()
        self._state = self._load_state()

    # ------------------------------------------------------------------ #
    # Persistência
    # ------------------------------------------------------------------ #

    def _state_path(self) -> Path:
        # Sanitiza owner_bid para nome de arquivo seguro
        safe = self.owner_bid.replace("/", "_").replace("\\", "_")
        return self.chain_dir / f"{safe}{_CHAIN_FILE_SUFFIX}"

    def _load_state(self) -> OwnerChainState:
        """Carrega estado do disco. Se não existir, inicia do zero."""
        path = self._state_path()
        if path.exists():
            try:
                data = json.loads(path.read_text(encoding="utf-8"))
                return OwnerChainState.from_dict(data)
            except Exception:
                # Arquivo corrompido — começa do zero (safe default)
                pass
        return OwnerChainState(owner_bid=self.owner_bid)

    def _save_state(self, state: OwnerChainState) -> None:
        """
        Persiste estado com escrita atômica.

        Escreve em arquivo .tmp e depois renomeia — nunca corrompe
        o arquivo de estado mesmo se o processo cair no meio.
        """
        path = self._state_path()
        tmp_path = path.with_suffix(".tmp")
        tmp_path.write_text(
            json.dumps(state.to_dict(), indent=2, ensure_ascii=False),
            encoding="utf-8",
        )
        # os.replace é atômico em sistemas POSIX
        os.replace(str(tmp_path), str(path))

    # ------------------------------------------------------------------ #
    # Interface pública
    # ------------------------------------------------------------------ #

    @property
    def current_sequence(self) -> int:
        """Sequence que será usado no PRÓXIMO evento (não incrementa)."""
        with self._lock:
            return self._state.sequence

    @property
    def last_event_hash(self) -> str:
        """Hash do último evento aceito. "GENESIS" se nenhum ainda."""
        with self._lock:
            return self._state.last_event_hash

    def build(
        self,
        event_type: str,
        payload_obj: object,
        master_key: Optional[bytes] = None,
    ) -> FsLedgerEvent:
        """
        Constrói um evento com sequence e prev_event_hash corretos.

        NÃO avança o estado — apenas prepara o evento.
        Use commit() após confirmar que o evento foi aceito no ledger.

        Args:
            event_type  : tipo do evento (FS_* ou PUB_*)
            payload_obj : dataclass de payload correspondente ao tipo
            master_key  : 32 bytes para criptografia (obrigatório em FS_*)

        Returns:
            FsLedgerEvent pronto para ser adicionado ao ledger
        """
        with self._lock:
            seq = self._state.sequence
            prev_hash = self._state.last_event_hash

        event = build_fs_event(
            event_type=event_type,
            payload_obj=payload_obj,
            owner_bid=self.owner_bid,
            sequence=seq,
            prev_event_hash=prev_hash,
            master_key=master_key,
        )
        return event

    def commit(self, event: FsLedgerEvent) -> None:
        """
        Registra evento como aceito e avança o estado da cadeia.

        Deve ser chamado SOMENTE após o evento ser aceito no ledger.
        Chama validate_envelope() antes de persistir.

        Args:
            event : evento aceito pelo ledger

        Raises:
            FsEventValidationError : se envelope inválido
            ValueError             : se event.owner_bid não bate com este chain
            ValueError             : se sequence não corresponde ao esperado
        """
        if event.owner_bid != self.owner_bid:
            raise ValueError(
                f"owner_bid do evento ({event.owner_bid!r}) "
                f"não corresponde a este chain ({self.owner_bid!r})"
            )

        validate_envelope(event)

        with self._lock:
            if event.sequence != self._state.sequence:
                raise ValueError(
                    f"Sequence fora de ordem: esperado {self._state.sequence}, "
                    f"recebido {event.sequence}"
                )

            event_hash = event.compute_hash()
            new_state = OwnerChainState(
                owner_bid=self.owner_bid,
                sequence=self._state.sequence + 1,
                last_event_hash=event_hash,
            )
            self._save_state(new_state)
            self._state = new_state

    def reset_to_genesis(self) -> None:
        """
        Reseta cadeia para estado inicial.

        Usado pelo Modo de Reparação quando owner fica INCONSISTENT
        e replay completo desde o gênesis reconstrói estado limpo.

        ATENÇÃO: não apaga eventos do ledger — apenas reseta ponteiros locais.
        """
        with self._lock:
            fresh = OwnerChainState(owner_bid=self.owner_bid)
            self._save_state(fresh)
            self._state = fresh

    def state_summary(self) -> dict:
        """Retorna resumo do estado atual (sem dados sensíveis)."""
        with self._lock:
            return {
                "owner_bid": self._state.owner_bid,
                "sequence": self._state.sequence,
                "last_event_hash": self._state.last_event_hash,
                "is_genesis": self._state.last_event_hash == _GENESIS_HASH,
            }


# ---------------------------------------------------------------------------
# Registry — múltiplos owners no mesmo processo
# ---------------------------------------------------------------------------


class FsEventChainRegistry:
    """
    Gerencia FsEventChain para múltiplos owners.

    Mantém instâncias em cache para evitar I/O redundante.
    Thread-safe para acesso concorrente.

    Uso:

        registry = FsEventChainRegistry(chain_dir="/path/chains")
        chain = registry.get("CAPS123...")
        event = chain.build(...)
        chain.commit(event)
    """

    def __init__(self, chain_dir: str):
        self.chain_dir = chain_dir
        self._chains: dict[str, FsEventChain] = {}
        self._lock = threading.Lock()

    def get(self, owner_bid: str) -> FsEventChain:
        """
        Retorna (ou cria) FsEventChain para o owner_bid.
        Instâncias são cacheadas em memória.
        """
        with self._lock:
            if owner_bid not in self._chains:
                self._chains[owner_bid] = FsEventChain(
                    owner_bid=owner_bid,
                    chain_dir=self.chain_dir,
                )
            return self._chains[owner_bid]

    def invalidate(self, owner_bid: str) -> None:
        """Remove chain do cache (força reload do disco na próxima chamada)."""
        with self._lock:
            self._chains.pop(owner_bid, None)

    def all_summaries(self) -> list[dict]:
        """Retorna resumo de todos os chains em cache."""
        with self._lock:
            chains = list(self._chains.values())
        return [c.state_summary() for c in chains]
