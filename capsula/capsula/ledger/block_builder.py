import hashlib
import json
import time


def hash_data(data):
    return hashlib.sha256(json.dumps(data, sort_keys=True).encode()).hexdigest()


def build_block(index, events, prev_hash="0"):
    block = {
        "index": index,
        "timestamp": time.time(),
        "events": events,
        "prev_hash": prev_hash,
    }

    block["merkle_root"] = hash_data(events)
    block["hash"] = hash_data(block)

    return block