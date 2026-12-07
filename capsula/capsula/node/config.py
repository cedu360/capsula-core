from __future__ import annotations

import json
import os
import time
import uuid
from dataclasses import dataclass
from pathlib import Path
from typing import Any


def capsula_root() -> Path:
    # CAPSULA_HOME permite rodar vários nós na mesma máquina sem que um
    # escreva na identidade e na lista de peers do outro
    base = os.environ.get("CAPSULA_HOME") or (Path.home() / ".capsula")
    p = Path(base).expanduser().resolve()
    p.mkdir(parents=True, exist_ok=True)
    return p


def ledger_dir() -> Path:
    return Path(os.environ.get("CAPSULA_LEDGER_DIR") or (capsula_root() / "ledger")).expanduser().resolve()


def node_dir() -> Path:
    p = capsula_root() / "node"
    p.mkdir(parents=True, exist_ok=True)
    return p


def node_identity_path() -> Path:
    return node_dir() / "node.json"


def peers_path() -> Path:
    return node_dir() / "peers.json"


def load_peers() -> list[str]:
    p = peers_path()
    if not p.exists():
        p.write_text(json.dumps([], indent=2), encoding="utf-8")
        return []
    try:
        data = json.loads(p.read_text(encoding="utf-8"))
        if isinstance(data, list):
            return [str(x).rstrip("/") for x in data if str(x).strip()]
    except Exception:
        pass
    return []


def save_peers(peers: list[str]) -> None:
    peers = [str(x).rstrip("/") for x in peers if str(x).strip()]
    peers_path().write_text(json.dumps(peers, indent=2), encoding="utf-8")


@dataclass
class NodeIdentity:
    node_id: str
    created_at: float


def load_or_create_identity() -> NodeIdentity:
    p = node_identity_path()
    if p.exists():
        try:
            j = json.loads(p.read_text(encoding="utf-8"))
            return NodeIdentity(node_id=str(j.get("node_id")), created_at=float(j.get("created_at") or 0))
        except Exception:
            pass

    ident = NodeIdentity(node_id=str(uuid.uuid4()), created_at=time.time())
    p.write_text(json.dumps({"node_id": ident.node_id, "created_at": ident.created_at}, indent=2), encoding="utf-8")
    return ident
