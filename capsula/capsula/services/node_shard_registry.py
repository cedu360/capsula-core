"""capsula.services.node_shard_registry

Registry de qual shard foi enviado para qual node.
Fonte primária da verdade para o sistema de Proof-of-Storage.

A API registra automaticamente quando distribui shards para peers;
o heartbeat do node declara seus shards e o sistema compara.
"""

from __future__ import annotations

import json
import random
import threading
from pathlib import Path

from capsula.node.config import capsula_root


BASE_DIR = capsula_root()
REGISTRY_FILE = BASE_DIR / "node_shard_registry.json"


class NodeShardRegistry:
    def __init__(self) -> None:
        self._lock = threading.Lock()
        BASE_DIR.mkdir(parents=True, exist_ok=True)
        # dict[node_id, set[shard_hash]]
        self._registry: dict[str, set[str]] = {}
        self._load()

    def _load(self) -> None:
        if not REGISTRY_FILE.exists():
            return
        try:
            raw = json.loads(REGISTRY_FILE.read_text(encoding="utf-8"))
            for node_id, shards in raw.items():
                self._registry[node_id] = set(shards)
        except Exception:
            pass

    def _save(self) -> None:
        tmp = REGISTRY_FILE.with_suffix(".tmp")
        data = {nid: list(shards) for nid, shards in self._registry.items()}
        tmp.write_text(json.dumps(data, indent=2), encoding="utf-8")
        tmp.replace(REGISTRY_FILE)

    def register_shard(self, node_id: str, shard_hash: str) -> None:
        """Registra que a API enviou shard_hash para node_id."""
        with self._lock:
            self._registry.setdefault(node_id, set()).add(shard_hash)
            self._save()

    def get_expected(self, node_id: str) -> set[str]:
        """Retorna o conjunto de shards que a API sabe ter enviado para o node."""
        with self._lock:
            return set(self._registry.get(node_id, set()))

    def compare(self, node_id: str, declared: list[str]) -> dict:
        """
        Compara shards esperados (registry) vs declarados (heartbeat).

        Returns:
            expected_count: quantos shards a API enviou
            declared_count: quantos o node declarou no heartbeat
            missing_count: API enviou mas node não declarou (prioridade para challenge)
            extra_count: node declarou mas API não enviou (suspeito)
            coverage_pct: percentual de cobertura (0-100)
            missing: lista de shard_hashes ausentes
        """
        expected = self.get_expected(node_id)
        declared_set = set(declared)
        missing = expected - declared_set       # API enviou, node não declarou
        extra = declared_set - expected         # node declarou, API não enviou

        if not expected:
            coverage_pct = 100.0
        else:
            coverage_pct = (len(declared_set & expected) / len(expected)) * 100.0

        return {
            "expected_count": len(expected),
            "declared_count": len(declared_set),
            "missing_count": len(missing),
            "extra_count": len(extra),
            "coverage_pct": round(coverage_pct, 1),
            "missing": list(missing),
        }

    def pick_challenge_shard(self, node_id: str, declared: list[str] | None = None) -> str | None:
        """
        Escolhe um shard para challenge.
        Prioriza shards 'missing' (API enviou mas node não declarou);
        se não houver missing, escolhe aleatório do conjunto esperado.
        """
        expected = self.get_expected(node_id)
        if not expected:
            return None

        if declared is not None:
            declared_set = set(declared)
            missing = expected - declared_set
            if missing:
                return random.choice(list(missing))

        return random.choice(list(expected))


# ---------------------------------------------------------------------------
# Singleton
# ---------------------------------------------------------------------------

_registry: NodeShardRegistry | None = None
_registry_lock = threading.Lock()


def get_node_shard_registry() -> NodeShardRegistry:
    global _registry
    if _registry is None:
        with _registry_lock:
            if _registry is None:
                _registry = NodeShardRegistry()
    return _registry
