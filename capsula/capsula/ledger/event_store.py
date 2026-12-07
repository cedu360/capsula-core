from pathlib import Path
import json
import time


class EnterpriseEventStore:
    """
    Guarda TODOS eventos antes de virarem bloco.
    (mempool persistente)
    """

    def __init__(self, root=None):
        self.root = Path(root or Path.home() / ".capsula/ledger/enterprise")
        self.root.mkdir(parents=True, exist_ok=True)

        self.mempool_file = self.root / "mempool.json"

        if not self.mempool_file.exists():
            self._save([])

    def _load(self):
        return json.loads(self.mempool_file.read_text())

    def _save(self, data):
        self.mempool_file.write_text(json.dumps(data, indent=2))

    def add_event(self, event: dict):
        events = self._load()
        event["ts"] = time.time()
        events.append(event)
        self._save(events)

    def get_events(self):
        return self._load()

    def clear(self):
        self._save([])