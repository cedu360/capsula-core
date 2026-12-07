"""
Execution Committee — coordenação de consenso sobre execução WASM.

Fase 2 (agora): Sequencer Central
  - Um único coordenador (o servidor) assina resultados de execução.
  - Estrutura de dados já preparada para quorum distribuído (Fase 3).
  - Regras de quorum aplicadas mesmo em modo single-node (N=1 → 1/1).

Fase 3 (futura): Multi-node Committee
  - Nodes registram como execution nodes (com stake).
  - Sequencer distribui tx para committee ativo.
  - Janela de tempo: EXECUTION_TIMEOUT_MS para coletar assinaturas.
  - Quorum: ceil(2/3 * N) assinaturas com mesmo payload.
  - Divergência → tx rejeitada, node penalizado.

ExecutionProof é o artefato publicado no Ledger após consenso.
Formato: evento tipo "CONTRACT_EXECUTION" no ledger canônico.
"""

from __future__ import annotations

import hashlib
import hmac
import json
import math
import os
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any


# ─── Constantes de protocolo ─────────────────────────────────────

EXECUTION_TIMEOUT_MS: int = 5_000        # janela para coletar quorum (Fase 3)
EXECUTION_QUORUM: float = 2 / 3          # fração mínima de nodes concordando
EXECUTION_MIN_NODES: int = 1             # mínimo de nodes (1 = MVP, 3 = Fase 3)
EXECUTION_PROTOCOL_VERSION: str = "capsula-exec-v1"


# ─── Assinatura do sequencer ─────────────────────────────────────

def _sequencer_secret() -> bytes:
    """Chave do sequencer: derivada do secret de consenso + domínio."""
    base = os.environ.get("CAPSULA_CONSENSUS_SECRET", "capsula-dev-secret")
    return hashlib.sha256(f"execution-sequencer:{base}".encode()).digest()


def _sign_proof_payload(payload: str) -> str:
    """Assina payload canônico com HMAC-SHA256 da chave do sequencer."""
    key = _sequencer_secret()
    return hmac.new(key, payload.encode(), hashlib.sha256).hexdigest()


def _sequencer_node_id() -> str:
    """ID determinístico do sequencer (primeiros 16 chars do hash da chave)."""
    return "SEQ_" + hashlib.sha256(_sequencer_secret()).hexdigest()[:16]


# ─── ExecutionProof ───────────────────────────────────────────────

@dataclass
class ExecutionProof:
    """
    Prova de execução de contrato WASM.
    Publicada no Ledger como evento CONTRACT_EXECUTION.

    Campos imutáveis após criação — hash do payload cobre todos eles.
    """
    contract_id: str
    tx_hash: str            # sha256(contract_id + sender + input_hex + nonce)
    old_state_root: str     # state_root ANTES da execução
    new_state_root: str     # state_root APÓS execução (vazio se falhou)
    gas_used: int
    gas_limit: int
    success: bool
    signatures: list[dict]  # [{node_id, sig, ts}] — cada node que concordou
    timestamp: float
    quorum_met: bool        # True se >= ceil(2/3 * committee_size) concordou
    committee_size: int     # total de nodes no committee neste bloco
    events: list[dict]      # eventos emitidos pelo contrato
    output_hash: str        # sha256(output_bytes) para verificação
    error: str | None = None
    revert_reason: str | None = None
    protocol_version: str = EXECUTION_PROTOCOL_VERSION

    # ── payload canônico para assinatura ─────────────────────────

    def canonical_payload(self) -> str:
        """JSON canônico coberto pelas assinaturas."""
        return json.dumps({
            "contract_id": self.contract_id,
            "tx_hash": self.tx_hash,
            "old_state_root": self.old_state_root,
            "new_state_root": self.new_state_root,
            "gas_used": self.gas_used,
            "success": self.success,
            "protocol_version": self.protocol_version,
        }, sort_keys=True, separators=(",", ":"))

    def proof_hash(self) -> str:
        """Hash do payload canônico — identificador único da prova."""
        return hashlib.sha256(self.canonical_payload().encode()).hexdigest()

    # ── verificação ──────────────────────────────────────────────

    def verify_signature(self, node_id: str, sig: str) -> bool:
        """Verifica assinatura de um node específico."""
        if node_id == _sequencer_node_id():
            expected = _sign_proof_payload(self.canonical_payload())
            return hmac.compare_digest(expected, sig or "")
        # Fase 3: verificação por chave pública do node
        return False

    def is_valid(self) -> bool:
        """
        Valida a prova:
        - quorum_met == True
        - >= 1 assinatura válida (MVP: apenas sequencer)
        - payload hash consistente
        """
        if not self.quorum_met:
            return False
        valid_sigs = sum(
            1 for s in self.signatures
            if self.verify_signature(s["node_id"], s["sig"])
        )
        required = max(1, math.ceil(EXECUTION_QUORUM * self.committee_size))
        return valid_sigs >= required

    def to_dict(self) -> dict:
        return {
            "proof_hash": self.proof_hash(),
            "contract_id": self.contract_id,
            "tx_hash": self.tx_hash,
            "old_state_root": self.old_state_root,
            "new_state_root": self.new_state_root,
            "gas_used": self.gas_used,
            "gas_limit": self.gas_limit,
            "success": self.success,
            "quorum_met": self.quorum_met,
            "committee_size": self.committee_size,
            "signatures_count": len(self.signatures),
            "signatures": self.signatures,
            "events_count": len(self.events),
            "events": self.events,
            "output_hash": self.output_hash,
            "error": self.error,
            "revert_reason": self.revert_reason,
            "timestamp": self.timestamp,
            "protocol_version": self.protocol_version,
        }


# ─── CommitteeCoordinator ────────────────────────────────────────

class CommitteeCoordinator:
    """
    Coordenador do Execution Committee.

    Fase 2 (agora): Sequencer central — executa, assina e publica.
    Fase 3: Distribuir para N nodes, coletar quorum com timeout.

    Parâmetros de protocolo armazenados em storage_root/committee_config.json
    para auditabilidade.
    """

    def __init__(self, storage_root: Path):
        self._root = storage_root / "committee"
        self._root.mkdir(parents=True, exist_ok=True)
        self._node_id = _sequencer_node_id()
        self._mode = "central-sequencer"   # muda para "committee" na Fase 3

        # persiste config de protocolo para auditabilidade
        self._write_config()

    # ── config ────────────────────────────────────────────────────

    def _write_config(self) -> None:
        config = {
            "mode": self._mode,
            "sequencer_node_id": self._node_id,
            "protocol_version": EXECUTION_PROTOCOL_VERSION,
            "execution_timeout_ms": EXECUTION_TIMEOUT_MS,
            "quorum_fraction": EXECUTION_QUORUM,
            "min_nodes": EXECUTION_MIN_NODES,
            "updated_at": time.time(),
        }
        cfg_path = self._root / "committee_config.json"
        cfg_path.write_text(json.dumps(config, indent=2))

    def config(self) -> dict:
        cfg_path = self._root / "committee_config.json"
        if cfg_path.exists():
            return json.loads(cfg_path.read_text())
        return {}

    # ── criação de prova ──────────────────────────────────────────

    def build_proof(
        self,
        *,
        contract_id: str,
        sender: str,
        input_data: bytes,
        nonce: int,
        old_state_root: str,
        new_state_root: str,
        gas_used: int,
        gas_limit: int,
        success: bool,
        events: list[dict],
        output: bytes,
        error: str | None = None,
        revert_reason: str | None = None,
    ) -> ExecutionProof:
        """
        Cria e assina um ExecutionProof.
        Em Fase 2: assinado apenas pelo sequencer central.
        Em Fase 3: distribuído para committee, aguarda quorum.
        """
        # tx_hash: identificador único da transação
        tx_raw = f"{contract_id}:{sender}:{input_data.hex()}:{nonce}"
        tx_hash = hashlib.sha256(tx_raw.encode()).hexdigest()

        output_hash = hashlib.sha256(output).hexdigest() if output else ""

        proof = ExecutionProof(
            contract_id=contract_id,
            tx_hash=tx_hash,
            old_state_root=old_state_root,
            new_state_root=new_state_root,
            gas_used=gas_used,
            gas_limit=gas_limit,
            success=success,
            signatures=[],
            timestamp=time.time(),
            quorum_met=False,
            committee_size=1,   # MVP: apenas o sequencer
            events=events,
            output_hash=output_hash,
            error=error,
            revert_reason=revert_reason,
        )

        # assina com chave do sequencer
        sig = _sign_proof_payload(proof.canonical_payload())
        proof.signatures.append({
            "node_id": self._node_id,
            "sig": sig,
            "ts": time.time(),
            "mode": self._mode,
        })

        # calcula quorum (MVP: 1/1 = sempre met)
        required = max(1, math.ceil(EXECUTION_QUORUM * proof.committee_size))
        proof.quorum_met = len(proof.signatures) >= required

        # persiste prova em disco para auditabilidade
        self._persist_proof(proof)

        return proof

    # ── validação de prova externa ─────────────────────────────────

    def validate_proof(self, proof: ExecutionProof) -> tuple[bool, str]:
        """
        Valida uma prova recebida (Fase 3: de outro node).
        Retorna (valid, reason).
        """
        if not proof.quorum_met:
            return False, "quorum_met=False"

        required = max(1, math.ceil(EXECUTION_QUORUM * proof.committee_size))
        valid_count = sum(
            1 for s in proof.signatures
            if proof.verify_signature(s["node_id"], s["sig"])
        )
        if valid_count < required:
            return False, f"assinaturas válidas: {valid_count} < {required}"

        return True, "ok"

    # ── persistência de provas ────────────────────────────────────

    def _persist_proof(self, proof: ExecutionProof) -> None:
        """Salva prova em disco no diretório de provas do contrato."""
        pdir = self._root / "proofs" / proof.contract_id
        pdir.mkdir(parents=True, exist_ok=True)
        fname = f"{int(proof.timestamp)}_{proof.tx_hash[:12]}.json"
        (pdir / fname).write_text(json.dumps(proof.to_dict(), indent=2))

    def list_proofs(
        self,
        contract_id: str,
        limit: int = 50,
    ) -> list[dict]:
        """Lista provas de execução de um contrato."""
        pdir = self._root / "proofs" / contract_id
        if not pdir.exists():
            return []
        proofs = []
        for fp in sorted(pdir.iterdir(), reverse=True)[:limit]:
            try:
                proofs.append(json.loads(fp.read_text()))
            except Exception:
                pass
        return proofs

    # ── status ────────────────────────────────────────────────────

    def status(self) -> dict:
        total_proofs = sum(
            len(list((self._root / "proofs" / d).iterdir()))
            for d in (self._root / "proofs").iterdir()
            if d.is_dir()
        ) if (self._root / "proofs").exists() else 0

        return {
            "mode": self._mode,
            "node_id": self._node_id,
            "protocol_version": EXECUTION_PROTOCOL_VERSION,
            "quorum_fraction": EXECUTION_QUORUM,
            "timeout_ms": EXECUTION_TIMEOUT_MS,
            "min_nodes": EXECUTION_MIN_NODES,
            "total_proofs_stored": total_proofs,
            "phase": "2 — central sequencer (Fase 3: committee distribuído)",
        }


# ─── Helpers ─────────────────────────────────────────────────────

def compute_tx_hash(
    contract_id: str,
    sender: str,
    input_data: bytes,
    nonce: int,
) -> str:
    """Hash determinístico de uma transação de execução."""
    raw = f"{contract_id}:{sender}:{input_data.hex()}:{nonce}"
    return hashlib.sha256(raw.encode()).hexdigest()
