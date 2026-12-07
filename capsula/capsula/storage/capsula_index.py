#!/usr/bin/env python3
"""Índice Global (filesystem-only).

Este módulo substitui a versão anterior baseada em SQLite.

Objetivo: permitir lookup rápido (best-effort) de `hash -> (block_id, offset, size, reino)`
sem qualquer banco de dados.

Persistência:
- Um único arquivo JSON no disco (append/overwrite) é suficiente para o MVP.
- Se o arquivo não existir/corromper, é possível reconstruir lendo a chain.

Formato do JSON (exemplo):
{
  "version": 1,
  "updated_at": 1730000000.0,
  "items": {
    "abcd...": [12, 4096, 123, 2]
  }
}

Observação:
- Este índice não é crítico para integridade: a chain continua sendo a fonte de verdade.
"""

from __future__ import annotations

import json
import os
import time
from typing import Optional, Tuple


class LedgerIndex:
    def __init__(self, path: str = "ledger_index.json"):
        self.path = path
        self._items: dict[str, tuple[int, int, int, int]] = {}
        self._load()

    def _load(self) -> None:
        try:
            if not os.path.exists(self.path):
                return
            data = json.loads(open(self.path, "r", encoding="utf-8").read())
            items = data.get("items", {}) or {}
            out: dict[str, tuple[int, int, int, int]] = {}
            for k, v in items.items():
                if not isinstance(k, str) or not isinstance(v, list) or len(v) != 4:
                    continue
                try:
                    out[k[:32]] = (int(v[0]), int(v[1]), int(v[2]), int(v[3]))
                except Exception:
                    continue
            self._items = out
        except Exception:
            # se quebrar, começa vazio (pode rebuild)
            self._items = {}

    def _save(self) -> None:
        try:
            d = {
                "version": 1,
                "updated_at": time.time(),
                "items": {k: list(v) for k, v in self._items.items()},
            }
            # cria dir se necessário
            pdir = os.path.dirname(os.path.abspath(self.path))
            if pdir and not os.path.exists(pdir):
                os.makedirs(pdir, exist_ok=True)
            with open(self.path, "w", encoding="utf-8") as f:
                json.dump(d, f, ensure_ascii=False, indent=2)
        except Exception:
            pass

    def add(self, caps_hash: str, block_id: int, offset: int, size: int, reino: int):
        self._items[caps_hash[:32]] = (int(block_id), int(offset), int(size), int(reino))
        self._save()

    def lookup(self, caps_hash: str) -> Optional[Tuple[int, int, int, int]]:
        return self._items.get(caps_hash[:32])

    def rebuild_from_chain(self, chain_dir: str = "./blocks"):
        print("Reconstruindo índice da chain (filesystem-only)...")
        from .capsula_block import CapsBlock

        self._items = {}
        files = sorted([f for f in os.listdir(chain_dir) if f.endswith('.block')])
        for fname in files:
            block_id = int(fname.split('_')[1].split('.')[0])
            with open(os.path.join(chain_dir, fname), 'rb') as f:
                block = CapsBlock.deserialize(f.read())
            for entry in block.index_entries:
                self.add(entry.hash, block_id, entry.offset, entry.size, entry.reino)
        self._save()
        print(f"Índice reconstruído: {len(files)} blocos")
