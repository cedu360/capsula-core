from __future__ import annotations

import json
import time
from dataclasses import dataclass, asdict
from typing import Any, Literal, Optional


EventType = Literal[
    "UPLOAD",
    "MATERIALIZE",
    "DELETE",
    "TRANSFER",
    "LEGAL_CONTRACT_DEPLOY",
]


@dataclass
class CapsulaEvent:
    """Evento leve (metadata) para ledger.

    Observações:
    - NÃO contém shards nem bytes do arquivo.
    - `file_hash` é o SHA-256 do arquivo original (ou do artefato final, conforme manifesto).
    - `event_hash` identifica a transação/evento (sha256 do JSON canonicalizado).
    """

    type: EventType
    fingerprint: str
    address: str
    bid: int
    file_hash: str
    timestamp: float

    # extras
    filename: Optional[str] = None
    size_original: Optional[int] = None
    meta: Optional[dict[str, Any]] = None

    # preenchido pelo ledger
    event_hash: Optional[str] = None

    def to_canonical_json_bytes(self) -> bytes:
        d = asdict(self)
        # event_hash não entra no hash (para não auto-referenciar)
        d.pop("event_hash", None)
        # canonical json: sort_keys + separators
        s = json.dumps(d, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
        return s.encode("utf-8")


def now_ts() -> float:
    return time.time()
