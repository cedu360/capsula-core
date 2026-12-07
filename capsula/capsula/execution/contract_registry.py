"""
Contract Registry — armazena bytecode WASM e metadados dos contratos deployados.

Layout em disco:
  ~/.capsula/execution/
    registry/
      <contract_id>/
        meta.json      — ContractMeta serializado
        bytecode.wasm  — blob WASM
"""

from __future__ import annotations

import json
import time
from pathlib import Path

from .types import ContractMeta


class ContractRegistry:
    """
    Repositório de contratos WASM deployados.
    Thread-safe para reads; writes devem ser serializados pelo Executor.
    """

    def __init__(self, storage_root: Path):
        self._root = storage_root / "registry"
        self._root.mkdir(parents=True, exist_ok=True)

    # ── deploy ────────────────────────────────────────────────────

    def register(
        self,
        contract_id: str,
        wasm_blob: bytes,
        wasm_hash: str,
        deployer: str,
        block_height: int,
        gas_used: int,
        state_root: str,
    ) -> ContractMeta:
        """Persiste bytecode + metadados. Levanta se já existir."""
        cdir = self._root / contract_id
        if cdir.exists():
            raise ValueError(f"Contrato {contract_id!r} já registrado.")

        cdir.mkdir(parents=True)

        meta = ContractMeta(
            contract_id=contract_id,
            wasm_hash=wasm_hash,
            deployer=deployer,
            deployed_at=time.time(),
            block_height=block_height,
            gas_used_deploy=gas_used,
            state_root=state_root,
        )

        (cdir / "bytecode.wasm").write_bytes(wasm_blob)
        (cdir / "meta.json").write_text(
            json.dumps(meta.to_dict(), indent=2), encoding="utf-8"
        )

        return meta

    # ── leitura ──────────────────────────────────────────────────

    def get_meta(self, contract_id: str) -> ContractMeta | None:
        fpath = self._root / contract_id / "meta.json"
        if not fpath.exists():
            return None
        d = json.loads(fpath.read_text(encoding="utf-8"))
        return ContractMeta(**d)

    def get_bytecode(self, contract_id: str) -> bytes | None:
        fpath = self._root / contract_id / "bytecode.wasm"
        if not fpath.exists():
            return None
        return fpath.read_bytes()

    def exists(self, contract_id: str) -> bool:
        return (self._root / contract_id / "meta.json").exists()

    # ── atualização de stats ───────────────────────────────────────

    def record_call(self, contract_id: str, gas_used: int, state_root: str) -> None:
        """Atualiza call_count, total_gas_used e state_root após execução."""
        meta = self.get_meta(contract_id)
        if not meta:
            return
        meta.call_count += 1
        meta.total_gas_used += gas_used
        meta.state_root = state_root
        fpath = self._root / contract_id / "meta.json"
        fpath.write_text(json.dumps(meta.to_dict(), indent=2), encoding="utf-8")

    def deactivate(self, contract_id: str) -> None:
        """Marca contrato como inativo (não pode mais ser chamado)."""
        meta = self.get_meta(contract_id)
        if not meta:
            return
        meta.is_active = False
        fpath = self._root / contract_id / "meta.json"
        fpath.write_text(json.dumps(meta.to_dict(), indent=2), encoding="utf-8")

    # ── listagem ──────────────────────────────────────────────────

    def list_contracts(
        self,
        deployer: str | None = None,
        active_only: bool = False,
        limit: int = 100,
        offset: int = 0,
    ) -> list[ContractMeta]:
        metas: list[ContractMeta] = []
        for cdir in sorted(self._root.iterdir(), reverse=True):
            if not cdir.is_dir():
                continue
            meta = self.get_meta(cdir.name)
            if not meta:
                continue
            if deployer and meta.deployer != deployer:
                continue
            if active_only and not meta.is_active:
                continue
            metas.append(meta)

        return metas[offset: offset + limit]

    def total_count(self) -> int:
        return sum(1 for d in self._root.iterdir() if d.is_dir())
