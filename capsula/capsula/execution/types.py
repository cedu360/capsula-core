"""
Tipos de dados da Execution Layer.

Decisão arquitetural: estado isolado por contrato (A).
  - Cada contrato tem seu próprio KV-store.
  - Contratos não compartilham estado global.
  - Escalável horizontalmente por sharding de contract_id.
"""

from __future__ import annotations

import hashlib
import json
import time
from dataclasses import dataclass, field
from typing import Any


# ─── Transações ────────────────────────────────────────────────────

@dataclass
class DeployTx:
    """Transação de deploy de contrato WASM."""
    from_address: str           # endereço do deployer (CAPS...)
    wasm_blob: bytes            # bytecode .wasm compilado
    constructor_args: bytes     # args serializados (JSON bytes ou ABI)
    gas_limit: int = 2_000_000  # gas máximo para deploy
    value: int = 0              # CEDUCOIN enviados ao construtor (opcional)
    nonce: int = 0              # anti-replay

    @property
    def wasm_hash(self) -> str:
        return hashlib.sha256(self.wasm_blob).hexdigest()

    @property
    def contract_id(self) -> str:
        """ID determinístico: sha256(deployer + wasm_hash + nonce)."""
        payload = f"{self.from_address}:{self.wasm_hash}:{self.nonce}"
        return "EXEC_" + hashlib.sha256(payload.encode()).hexdigest()[:32]


@dataclass
class ExecutionTx:
    """Transação de chamada de contrato já deployado."""
    from_address: str           # endereço do chamador
    contract_id: str            # ID do contrato alvo
    input_data: bytes           # dados de entrada (método + args serializados)
    gas_limit: int = 500_000    # gas máximo para execução
    value: int = 0              # CEDUCOIN transferidos ao contrato
    nonce: int = 0              # anti-replay


# ─── Resultados ────────────────────────────────────────────────────

@dataclass
class ExecutionResult:
    """Resultado de execução de um contrato."""
    success: bool
    contract_id: str
    gas_used: int
    gas_limit: int
    output: bytes               # dados de retorno (JSON bytes ou vazio)
    events: list[dict]          # eventos emitidos pelo contrato
    state_root: str             # merkle root do estado pós-execução
    error: str | None = None    # mensagem de erro se success=False
    revert_reason: str | None = None

    @property
    def gas_remaining(self) -> int:
        return max(0, self.gas_limit - self.gas_used)

    def to_dict(self) -> dict:
        return {
            "success": self.success,
            "contract_id": self.contract_id,
            "gas_used": self.gas_used,
            "gas_limit": self.gas_limit,
            "gas_remaining": self.gas_remaining,
            "output": self.output.hex() if self.output else "",
            "events": self.events,
            "state_root": self.state_root,
            "error": self.error,
            "revert_reason": self.revert_reason,
        }


@dataclass
class DeployResult:
    """Resultado de deploy de contrato."""
    success: bool
    contract_id: str
    wasm_hash: str
    gas_used: int
    gas_limit: int
    deployer: str
    block_height: int
    state_root: str
    error: str | None = None

    def to_dict(self) -> dict:
        return {
            "success": self.success,
            "contract_id": self.contract_id,
            "wasm_hash": self.wasm_hash,
            "gas_used": self.gas_used,
            "gas_limit": self.gas_limit,
            "gas_remaining": max(0, self.gas_limit - self.gas_used),
            "deployer": self.deployer,
            "block_height": self.block_height,
            "state_root": self.state_root,
            "error": self.error,
        }


@dataclass
class GasEstimate:
    """Estimativa de gas para uma transação."""
    estimated_gas: int
    gas_price: int              # créditos CEDUCOIN por 1000 gas
    estimated_fee: float        # custo total estimado em CEDUCOIN
    confidence: str             # "low" | "medium" | "high"
    notes: str = ""

    def to_dict(self) -> dict:
        return {
            "estimated_gas": self.estimated_gas,
            "gas_price": self.gas_price,
            "estimated_fee": self.estimated_fee,
            "confidence": self.confidence,
            "notes": self.notes,
        }


@dataclass
class ContractMeta:
    """Metadados de um contrato deployado."""
    contract_id: str
    wasm_hash: str
    deployer: str
    deployed_at: float          # unix timestamp
    block_height: int
    gas_used_deploy: int
    state_root: str
    call_count: int = 0
    total_gas_used: int = 0
    is_active: bool = True

    def to_dict(self) -> dict:
        return {
            "contract_id": self.contract_id,
            "wasm_hash": self.wasm_hash,
            "deployer": self.deployer,
            "deployed_at": self.deployed_at,
            "block_height": self.block_height,
            "gas_used_deploy": self.gas_used_deploy,
            "state_root": self.state_root,
            "call_count": self.call_count,
            "total_gas_used": self.total_gas_used,
            "is_active": self.is_active,
        }
