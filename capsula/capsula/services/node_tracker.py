"""capsula.services.node_tracker

Registry em memória de nodes ativos na rede Capsula.
Nodes expiram automaticamente se não enviarem heartbeat dentro de NODE_TTL_S segundos.
"""

from __future__ import annotations

import os
import time
import threading
from dataclasses import dataclass, field


NODE_TTL_S        = int(os.environ.get("CAPSULA_NODE_TTL_S", 300))        # 5 minutos
SUSPEND_FAILS     = int(os.environ.get("CAPSULA_NODE_SUSPEND_FAILS", 3))  # falhas consecutivas para suspender
SUSPEND_DURATION  = int(os.environ.get("CAPSULA_NODE_SUSPEND_S", 86400))  # 24 horas


@dataclass
class TrackedNode:
    node_id: str
    url: str            # ex: "https://meunode.com" ou "http://192.168.1.10:8001"
    storage_gb: float   # capacidade declarada
    version: str        # versão do software
    registered_at: float
    last_heartbeat: float
    address: str = ""   # endereço CEDUCOIN do operador do node
    # Proof-of-Storage
    challenge_score: float = 1.0        # 0.0–1.0; multiplicador do reward
    challenges_passed: int = 0
    challenges_failed: int = 0
    consecutive_failures: int = 0       # falhas seguidas sem passar; zera ao passar
    last_passed_at: float = 0.0         # timestamp da última prova aprovada
    last_challenge_at: float = 0.0      # timestamp do último challenge emitido
    suspended_until: float = 0.0        # timestamp até quando está suspenso (0 = livre)


class NodeTracker:
    def __init__(self) -> None:
        self._nodes: dict[str, TrackedNode] = {}
        self._lock = threading.Lock()

    def register(
        self,
        node_id: str,
        url: str,
        storage_gb: float,
        version: str,
        address: str = "",
    ) -> TrackedNode:
        now = time.time()
        with self._lock:
            node = TrackedNode(
                node_id=node_id,
                url=url,
                storage_gb=storage_gb,
                version=version,
                registered_at=now,
                last_heartbeat=now,
                address=str(address or "").strip(),
            )
            self._nodes[node_id] = node
        return node

    def get_node(self, node_id: str) -> "TrackedNode | None":
        """Retorna o node pelo ID ou None se não encontrado."""
        with self._lock:
            return self._nodes.get(node_id)

    def heartbeat(self, node_id: str) -> bool:
        """Atualiza last_heartbeat. Retorna False se o node não estiver registrado."""
        with self._lock:
            node = self._nodes.get(node_id)
            if node is None:
                return False
            node.last_heartbeat = time.time()
        return True

    def active_nodes(self) -> list[TrackedNode]:
        """Retorna nodes ativos e remove expirados (TTL automático)."""
        cutoff = time.time() - NODE_TTL_S
        with self._lock:
            expired = [nid for nid, n in self._nodes.items() if n.last_heartbeat < cutoff]
            for nid in expired:
                del self._nodes[nid]
            return list(self._nodes.values())

    def remove(self, node_id: str) -> None:
        with self._lock:
            self._nodes.pop(node_id, None)

    def is_suspended(self, node_id: str) -> bool:
        """Retorna True se o node está suspenso no momento."""
        with self._lock:
            node = self._nodes.get(node_id)
            if node is None:
                return False
            return node.suspended_until > time.time()

    def update_challenge_result(self, node_id: str, passed: bool) -> None:
        """Atualiza score e consecutive_failures; suspende após SUSPEND_FAILS falhas seguidas."""
        with self._lock:
            node = self._nodes.get(node_id)
            if node is None:
                return
            if passed:
                node.challenge_score = min(1.0, node.challenge_score + 0.2)
                node.challenges_passed += 1
                node.consecutive_failures = 0
                node.last_passed_at = time.time()
            else:
                node.challenge_score = max(0.0, node.challenge_score - 0.3)
                node.challenges_failed += 1
                node.consecutive_failures += 1
                if node.consecutive_failures >= SUSPEND_FAILS:
                    node.suspended_until = time.time() + SUSPEND_DURATION


# Singleton de módulo
_tracker = NodeTracker()
