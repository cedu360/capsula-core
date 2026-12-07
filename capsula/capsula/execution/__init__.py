"""
Capsula Execution Layer — Fase 2

Arquitetura modular L1 + Rollup:
  - Layer 1: Data/Ledger (imutável, leve)
  - Layer 2: Execution (WASM sandbox, estado isolado por contrato)

Estado: cada contrato tem KV-store próprio isolado.
Gas:    cobrado por instrução + operação de storage.
VM:     wasmtime (determinístico, sem float, sem relógio, sem rede).
"""

from .types import (
    ExecutionTx,
    DeployTx,
    ExecutionResult,
    DeployResult,
    GasEstimate,
    ContractMeta,
)
from .gas_meter import GasMeter, GasConfig
from .state import ContractStateDB
from .contract_registry import ContractRegistry
from .executor import Executor
from .committee import (
    ExecutionProof,
    CommitteeCoordinator,
    compute_tx_hash,
    EXECUTION_TIMEOUT_MS,
    EXECUTION_QUORUM,
    EXECUTION_MIN_NODES,
)

__all__ = [
    "ExecutionTx",
    "DeployTx",
    "ExecutionResult",
    "DeployResult",
    "GasEstimate",
    "ContractMeta",
    "GasMeter",
    "GasConfig",
    "ContractStateDB",
    "ContractRegistry",
    "Executor",
    "ExecutionProof",
    "CommitteeCoordinator",
    "compute_tx_hash",
    "EXECUTION_TIMEOUT_MS",
    "EXECUTION_QUORUM",
    "EXECUTION_MIN_NODES",
]
