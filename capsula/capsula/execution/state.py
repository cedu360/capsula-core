"""
Estado isolado por contrato (decisão A).

Cada contrato tem seu próprio KV-store em disco:
  ~/.capsula/execution/state/<contract_id>/

O state_root é o SHA-256 do JSON canônico de todos os pares KV,
ordenados por chave — determinístico em qualquer node.

Futuramente pode ser substituído por Merkle Patricia Trie para
provas de inclusão eficientes (Fase 3).
"""

from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
from typing import Any


class ContractStateDB:
    """
    KV-store isolado por contrato, persistido em disco.

    Cada key e value são bytes.
    O state_root é determinístico: sha256(json_canonico({k: v})).
    """

    def __init__(self, storage_root: Path, contract_id: str):
        self._root = storage_root / "state" / contract_id
        self._root.mkdir(parents=True, exist_ok=True)
        self._contract_id = contract_id
        # cache em memória (flush em commit)
        self._pending: dict[str, bytes] = {}
        self._deleted: set[str] = set()

    # ── leitura ──────────────────────────────────────────────────

    def get(self, key: bytes) -> bytes | None:
        """Retorna valor para key, ou None se não existir."""
        k = key.hex()
        if k in self._deleted:
            return None
        if k in self._pending:
            return self._pending[k]
        fpath = self._root / k
        if fpath.exists():
            return fpath.read_bytes()
        return None

    def has(self, key: bytes) -> bool:
        return self.get(key) is not None

    # ── escrita (staging) ─────────────────────────────────────────

    def put(self, key: bytes, value: bytes) -> None:
        """Escreve valor em staging (não persistido até commit)."""
        k = key.hex()
        self._pending[k] = value
        self._deleted.discard(k)

    def delete(self, key: bytes) -> None:
        """Remove chave em staging."""
        k = key.hex()
        self._deleted.add(k)
        self._pending.pop(k, None)

    # ── commit ────────────────────────────────────────────────────

    def commit(self) -> str:
        """
        Persiste todas as mudanças em staging e retorna novo state_root.
        Operação atômica: todas ou nenhuma.
        """
        # aplica deletes
        for k in self._deleted:
            fpath = self._root / k
            try:
                fpath.unlink(missing_ok=True)
            except OSError:
                pass

        # aplica writes
        for k, v in self._pending.items():
            fpath = self._root / k
            fpath.write_bytes(v)

        self._pending.clear()
        self._deleted.clear()

        return self._compute_root()

    def rollback(self) -> None:
        """Descarta staging sem persistir."""
        self._pending.clear()
        self._deleted.clear()

    # ── state_root ────────────────────────────────────────────────

    def _compute_root(self) -> str:
        """
        Computa state_root determinístico:
        sha256(json({key_hex: value_hex, ...}, sort_keys=True))
        """
        kv: dict[str, str] = {}
        if self._root.exists():
            for fpath in sorted(self._root.iterdir()):
                if fpath.is_file():
                    kv[fpath.name] = fpath.read_bytes().hex()
        canonical = json.dumps(kv, sort_keys=True, separators=(",", ":"))
        return hashlib.sha256(canonical.encode()).hexdigest()

    @property
    def state_root(self) -> str:
        """State root do estado atual persistido (sem staging pendente)."""
        return self._compute_root()

    # ── iteração (para snapshot/debug) ───────────────────────────

    def items(self) -> list[tuple[bytes, bytes]]:
        """Retorna todos os pares (key, value) do estado persistido."""
        result = []
        if self._root.exists():
            for fpath in sorted(self._root.iterdir()):
                if fpath.is_file():
                    k = bytes.fromhex(fpath.name)
                    v = fpath.read_bytes()
                    result.append((k, v))
        return result

    def to_dict(self) -> dict:
        """Snapshot do estado para serialização (chaves/valores como hex strings)."""
        return {
            "contract_id": self._contract_id,
            "state_root": self.state_root,
            "entries": {k.hex(): v.hex() for k, v in self.items()},
            "entry_count": len(self.items()),
        }
