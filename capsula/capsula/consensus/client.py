from __future__ import annotations

import json
import time
from dataclasses import dataclass
from typing import Optional

import httpx

from capsula.consensus.node_registry import NodeInfo, get_nodes, get_self
from capsula.consensus.signing import sign_body


@dataclass
class Vote:
    node_id: str
    url: str
    ok: bool
    detail: str
    latency_ms: int


class ConsensusClient:
    """Cliente de consenso (soft)."""

    def __init__(self, timeout_seconds: float = 3.0):
        self.timeout_seconds = float(timeout_seconds)

    def collect_votes(self, block: dict) -> list[Vote]:
        nodes = get_nodes()
        self_node = get_self()

        # corpo canonical (json) para assinar
        body = json.dumps(block, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")
        sig = sign_body(body)

        votes: list[Vote] = []

        for n in nodes:
            if self_node.url and n.url.rstrip("/") == self_node.url.rstrip("/"):
                continue
            t0 = time.time()
            try:
                r = httpx.post(
                    n.url.rstrip("/") + "/consensus/validate-block",
                    content=body,
                    headers={
                        "Content-Type": "application/json",
                        "X-Capsula-Node-Id": self_node.node_id,
                        "X-Capsula-Signature": sig,
                    },
                    timeout=self.timeout_seconds,
                )
                dt = int((time.time() - t0) * 1000)
                if r.status_code == 200:
                    j = r.json()
                    ok = bool(j.get("valid"))
                    detail = str(j.get("detail") or "")
                    votes.append(Vote(node_id=n.node_id, url=n.url, ok=ok, detail=detail, latency_ms=dt))
                else:
                    votes.append(Vote(node_id=n.node_id, url=n.url, ok=False, detail=f"HTTP {r.status_code}", latency_ms=dt))
            except Exception as e:
                dt = int((time.time() - t0) * 1000)
                votes.append(Vote(node_id=n.node_id, url=n.url, ok=False, detail=str(e), latency_ms=dt))

        return votes
