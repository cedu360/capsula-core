"""
Executor — orquestra deploy e chamada de contratos WASM.

Fluxo de deploy:
  1. Valida bytecode (magic bytes WASM)
  2. Instancia ContractStateDB para o novo contract_id
  3. Executa constructor (se exportar 'capsula_init')
  4. Commit do estado inicial
  5. Registra no ContractRegistry
  6. Publica resultado no ledger (evento CONTRACT_EXEC_DEPLOYED)

Fluxo de call:
  1. Carrega bytecode do registry
  2. Carrega estado do contrato
  3. Executa capsula_main com gas_meter
  4. Se success: commit estado, publica eventos no ledger
  5. Se falha: rollback estado, publica evento CONTRACT_EXEC_REVERTED

Estado: isolado por contrato (cada contrato tem seu próprio KV-store).
"""

from __future__ import annotations

import time
from pathlib import Path

from .contract_registry import ContractRegistry
from .gas_meter import GasConfig, GasMeter, OutOfGasError, DEFAULT_GAS_CONFIG
from .state import ContractStateDB
from .types import (
    DeployResult,
    DeployTx,
    ExecutionResult,
    ExecutionTx,
    GasEstimate,
)
from .vm import RevertError, VMError, WasmVM

# Magic bytes do formato WASM: \0asm
_WASM_MAGIC = b"\x00asm"


class ExecutionError(Exception):
    """Erro de execução não relacionado a gas ou revert."""


class Executor:
    """
    Motor principal da Execution Layer.

    Parâmetros:
        storage_root  — Path base para estado + registry (default: ~/.capsula/execution)
        gas_config    — configuração de custo de gas (default: DEFAULT_GAS_CONFIG)
        block_height  — altura do bloco atual (atualizada pelo node)
    """

    def __init__(
        self,
        storage_root: Path | None = None,
        gas_config: GasConfig = DEFAULT_GAS_CONFIG,
        block_height: int = 0,
    ):
        if storage_root is None:
            from capsula.node.config import capsula_root
            storage_root = capsula_root() / "execution"
        storage_root.mkdir(parents=True, exist_ok=True)

        self._root = storage_root
        self._registry = ContractRegistry(storage_root)
        self._gas_config = gas_config
        self._block_height = block_height

    # ── propriedades ──────────────────────────────────────────────

    @property
    def block_height(self) -> int:
        return self._block_height

    @block_height.setter
    def block_height(self, value: int) -> None:
        self._block_height = value

    @property
    def registry(self) -> ContractRegistry:
        return self._registry

    # ── deploy ────────────────────────────────────────────────────

    def deploy(self, tx: DeployTx) -> DeployResult:
        """
        Faz deploy de um contrato WASM.
        Retorna DeployResult com success=True/False.
        """
        # 1. valida WASM magic bytes
        if not tx.wasm_blob[:4] == _WASM_MAGIC:
            return DeployResult(
                success=False,
                contract_id="",
                wasm_hash="",
                gas_used=0,
                gas_limit=tx.gas_limit,
                deployer=tx.from_address,
                block_height=self._block_height,
                state_root="",
                error="Bytecode inválido: não é um módulo WASM",
            )

        # 2. verifica duplicata
        if self._registry.exists(tx.contract_id):
            return DeployResult(
                success=False,
                contract_id=tx.contract_id,
                wasm_hash=tx.wasm_hash,
                gas_used=0,
                gas_limit=tx.gas_limit,
                deployer=tx.from_address,
                block_height=self._block_height,
                state_root="",
                error=f"Contrato {tx.contract_id!r} já existe",
            )

        gas = GasMeter(tx.gas_limit, self._gas_config)
        state_db = ContractStateDB(self._root, tx.contract_id)

        context = {
            "sender": tx.from_address,
            "block_height": self._block_height,
            "contract_id": tx.contract_id,
            "value": tx.value,
        }

        try:
            vm = WasmVM(tx.wasm_blob, gas, state_db, context)

            # executa constructor se existir
            try:
                vm.run(tx.constructor_args or b"{}")
            except (VMError, RevertError) as e:
                state_db.rollback()
                return DeployResult(
                    success=False,
                    contract_id=tx.contract_id,
                    wasm_hash=tx.wasm_hash,
                    gas_used=gas.gas_used,
                    gas_limit=tx.gas_limit,
                    deployer=tx.from_address,
                    block_height=self._block_height,
                    state_root="",
                    error=str(e),
                )

            state_root = state_db.commit()

            meta = self._registry.register(
                contract_id=tx.contract_id,
                wasm_blob=tx.wasm_blob,
                wasm_hash=tx.wasm_hash,
                deployer=tx.from_address,
                block_height=self._block_height,
                gas_used=gas.gas_used,
                state_root=state_root,
            )

            return DeployResult(
                success=True,
                contract_id=tx.contract_id,
                wasm_hash=tx.wasm_hash,
                gas_used=gas.gas_used,
                gas_limit=tx.gas_limit,
                deployer=tx.from_address,
                block_height=self._block_height,
                state_root=state_root,
            )

        except OutOfGasError as e:
            state_db.rollback()
            return DeployResult(
                success=False,
                contract_id=tx.contract_id,
                wasm_hash=tx.wasm_hash,
                gas_used=e.gas_used,
                gas_limit=tx.gas_limit,
                deployer=tx.from_address,
                block_height=self._block_height,
                state_root="",
                error=f"Out of gas durante deploy: {e}",
            )
        except Exception as e:
            state_db.rollback()
            return DeployResult(
                success=False,
                contract_id=tx.contract_id,
                wasm_hash=tx.wasm_hash,
                gas_used=gas.gas_used,
                gas_limit=tx.gas_limit,
                deployer=tx.from_address,
                block_height=self._block_height,
                state_root="",
                error=f"Erro interno: {e}",
            )

    # ── call ──────────────────────────────────────────────────────

    def old_state_root(self, contract_id: str) -> str:
        """Retorna state_root atual (antes de qualquer execução pendente)."""
        meta = self._registry.get_meta(contract_id)
        if meta:
            return meta.state_root
        # contrato ainda não tem estado persistido
        state_db = ContractStateDB(self._root, contract_id)
        return state_db.state_root

    def call(self, tx: ExecutionTx) -> ExecutionResult:
        """
        Executa chamada a um contrato WASM já deployado.
        Retorna ExecutionResult com success=True/False.
        """
        # verifica existência
        if not self._registry.exists(tx.contract_id):
            return ExecutionResult(
                success=False,
                contract_id=tx.contract_id,
                gas_used=0,
                gas_limit=tx.gas_limit,
                output=b"",
                events=[],
                state_root="",
                error=f"Contrato {tx.contract_id!r} não encontrado",
            )

        meta = self._registry.get_meta(tx.contract_id)
        if not meta or not meta.is_active:
            return ExecutionResult(
                success=False,
                contract_id=tx.contract_id,
                gas_used=0,
                gas_limit=tx.gas_limit,
                output=b"",
                events=[],
                state_root=meta.state_root if meta else "",
                error="Contrato inativo",
            )

        bytecode = self._registry.get_bytecode(tx.contract_id)
        if not bytecode:
            return ExecutionResult(
                success=False,
                contract_id=tx.contract_id,
                gas_used=0,
                gas_limit=tx.gas_limit,
                output=b"",
                events=[],
                state_root="",
                error="Bytecode não encontrado no registry",
            )

        gas = GasMeter(tx.gas_limit, self._gas_config)
        state_db = ContractStateDB(self._root, tx.contract_id)

        context = {
            "sender": tx.from_address,
            "block_height": self._block_height,
            "contract_id": tx.contract_id,
            "value": tx.value,
        }

        try:
            vm = WasmVM(bytecode, gas, state_db, context)
            output = vm.run(tx.input_data or b"{}")
            state_root = state_db.commit()

            self._registry.record_call(tx.contract_id, gas.gas_used, state_root)

            return ExecutionResult(
                success=True,
                contract_id=tx.contract_id,
                gas_used=gas.gas_used,
                gas_limit=tx.gas_limit,
                output=output,
                events=vm.events,
                state_root=state_root,
            )

        except OutOfGasError as e:
            state_db.rollback()
            return ExecutionResult(
                success=False,
                contract_id=tx.contract_id,
                gas_used=e.gas_used,
                gas_limit=tx.gas_limit,
                output=b"",
                events=[],
                state_root=meta.state_root,
                error="Out of gas",
                revert_reason=str(e),
            )

        except RevertError as e:
            state_db.rollback()
            return ExecutionResult(
                success=False,
                contract_id=tx.contract_id,
                gas_used=gas.gas_used,
                gas_limit=tx.gas_limit,
                output=b"",
                events=[],
                state_root=meta.state_root,
                error="Contrato revertido",
                revert_reason=e.reason,
            )

        except Exception as e:
            state_db.rollback()
            return ExecutionResult(
                success=False,
                contract_id=tx.contract_id,
                gas_used=gas.gas_used,
                gas_limit=tx.gas_limit,
                output=b"",
                events=[],
                state_root=meta.state_root,
                error=f"Erro interno: {e}",
            )

    # ── estimativa de gas ─────────────────────────────────────────

    def estimate_gas(
        self,
        contract_id: str,
        input_size: int = 64,
        tx_type: str = "call",
    ) -> GasEstimate:
        """
        Estimativa conservadora de gas baseada em heurísticas.
        Para estimativa precisa, execute com gas alto e observe gas_used.
        """
        if tx_type == "deploy":
            # deploy: base alto + proporcional ao bytecode
            meta = self._registry.get_meta(contract_id)
            if meta:
                # usa histórico de deploys similares
                base = max(50_000, meta.gas_used_deploy)
                confidence = "high"
            else:
                base = 500_000
                confidence = "low"
        else:
            # call: usa média histórica se disponível
            meta = self._registry.get_meta(contract_id)
            if meta and meta.call_count > 0:
                avg = meta.total_gas_used // meta.call_count
                base = int(avg * 1.2)   # 20% de margem
                confidence = "high" if meta.call_count >= 10 else "medium"
            else:
                base = 100_000
                confidence = "low"

        # adiciona custo de input
        base += input_size * self._gas_config.storage_write_per_byte

        fee = self._gas_config.fee_for(base)

        return GasEstimate(
            estimated_gas=base,
            gas_price=self._gas_config.gas_price_per_1k,
            estimated_fee=fee,
            confidence=confidence,
            notes=f"Estimativa {confidence} baseada em {'histórico' if confidence != 'low' else 'heurística padrão'}",
        )

    # ── status ────────────────────────────────────────────────────

    def status(self) -> dict:
        """Retorna status da Execution Layer."""
        total = self._registry.total_count()
        return {
            "status": "active",
            "phase": "2-skeleton",
            "block_height": self._block_height,
            "contracts_deployed": total,
            "storage_root": str(self._root),
            "gas_config": {
                "instr_cost": self._gas_config.instr_cost,
                "storage_read": self._gas_config.storage_read,
                "storage_write": self._gas_config.storage_write,
                "gas_price_per_1k": self._gas_config.gas_price_per_1k,
            },
            "wasm_runtime": _detect_wasm_runtime(),
        }


def _detect_wasm_runtime() -> str:
    try:
        import wasmtime
        return f"wasmtime {wasmtime.__version__}"
    except ImportError:
        pass
    try:
        import wasmer
        return "wasmer (disponível)"
    except ImportError:
        pass
    return "não instalado — execute: pip3 install wasmtime"
