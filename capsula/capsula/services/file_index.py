"""
capsula.services.file_index

Index global de hashes de arquivos.
Permite deduplicação e rastreabilidade.
"""

import json
from pathlib import Path

from capsula.node.config import capsula_root

INDEX_PATH = capsula_root() / "index" / "file_hash_index.json"


def _load():
    if not INDEX_PATH.exists():
        return {}

    try:
        return json.loads(INDEX_PATH.read_text())
    except:
        return {}


def _save(data):
    INDEX_PATH.parent.mkdir(parents=True, exist_ok=True)
    INDEX_PATH.write_text(json.dumps(data, indent=2))


def check_file_exists(file_hash: str):
    """
    Retorna info se arquivo já existe.
    """
    data = _load()
    return data.get(file_hash)


def register_file(file_hash: str, bid: int, wallet: str):
    """
    Registra arquivo novo ou cópia.
    """
    data = _load()

    if file_hash not in data:
        data[file_hash] = {
            "original_bid": bid,
            "wallet": wallet,
            "copies": []
        }
    else:
        data[file_hash]["copies"].append(bid)

    _save(data)