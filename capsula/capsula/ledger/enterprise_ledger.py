from pathlib import Path
import json
from .event_store import EnterpriseEventStore
from .block_builder import build_block


class EnterpriseLedger:

    def __init__(self, threshold=100):
        self.root = Path.home() / ".capsula/ledger/enterprise"
        self.blocks_dir = self.root / "blocks"
        self.blocks_dir.mkdir(parents=True, exist_ok=True)

        self.store = EnterpriseEventStore(self.root)
        self.threshold = threshold

    def record_event(self, event: dict):
        self.store.add_event(event)

        if len(self.store.get_events()) >= self.threshold:
            self.mine_block()

    def mine_block(self):
        events = self.store.get_events()
        if not events:
            return

        files = sorted(self.blocks_dir.glob("block_*.json"))
        index = len(files)

        prev_hash = "0"
        if files:
            last = json.loads(files[-1].read_text())
            prev_hash = last["hash"]

        block = build_block(index, events, prev_hash)

        path = self.blocks_dir / f"block_{index:08d}.json"
        path.write_text(json.dumps(block, indent=2))

        self.store.clear()