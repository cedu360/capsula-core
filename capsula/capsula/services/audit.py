# capsula/services/audit.py

import json
import time
from pathlib import Path

from capsula.node.config import capsula_root

AUDIT_DIR = capsula_root() / "audit"
BID_AUDIT_DIR = AUDIT_DIR / "bids"

AUDIT_DIR.mkdir(parents=True, exist_ok=True)
BID_AUDIT_DIR.mkdir(parents=True, exist_ok=True)


def _timestamp():
    return int(time.time())


def log_system_event(event: str, data: dict):
    """Log global do sistema."""
    entry = {
        "timestamp": _timestamp(),
        "event": event,
        "data": data
    }

    with open(AUDIT_DIR / "system.log", "a") as f:
        f.write(json.dumps(entry) + "\n")


def log_bid_event(bid: int, event: str, data: dict):
    """Log específico por BID."""
    entry = {
        "timestamp": _timestamp(),
        "event": event,
        "data": data
    }

    bid_file = BID_AUDIT_DIR / f"bid_{bid:06d}.log"

    with open(bid_file, "a") as f:
        f.write(json.dumps(entry) + "\n")


def read_bid_history(bid: int):
    """Retorna histórico do BID."""
    bid_file = BID_AUDIT_DIR / f"bid_{bid:06d}.log"

    if not bid_file.exists():
        return []

    events = []
    with open(bid_file) as f:
        for line in f:
            events.append(json.loads(line))

    return events