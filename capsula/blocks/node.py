#!/usr/bin/env python3
"""
🌐 CAPSULA NODE - Nó de storage cego
"""

import os
from pathlib import Path
from typing import Optional
from .manager import BlockManager


class CapsulaNode:
    def __init__(
        self,
        storage_path: str = "./storage",
        block_size: int = 1024 * 1024,
    ):
        self.node_id = os.urandom(4).hex()
        self.path = Path(storage_path)

        self.manager = BlockManager(
            storage_path=str(self.path / "blocks"),
            block_capacity=block_size,
        )

    def store_shard(self, data: bytes) -> dict:
        return self.manager.add_shard(data)

    def fetch_shard(self, shard_hash: str) -> Optional[bytes]:
        return self.manager.retrieve(shard_hash)

    def shutdown(self):
        if self.manager.current:
            self.manager._close_block()


Node = CapsulaNode