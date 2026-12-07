#!/usr/bin/env python3
"""
Ledger completa - integra blocos, mempool e índice (Layers 2-5)
"""
import os
from typing import Optional
from .capsula_block import CapsBlock
from .capsula_mempool import Mempool
from .capsula_index import LedgerIndex

class CapsulaLedger:
    def __init__(self, blocks_dir: str = "./blocks"):
        self.blocks_dir = blocks_dir
        self.mempool = Mempool()
        self.index = LedgerIndex()
        self.current_block_id = 0
        self.last_hash = "0" * 64
        
        os.makedirs(blocks_dir, exist_ok=True)
        self._load_last_block()
    
    def _load_last_block(self):
        files = sorted([f for f in os.listdir(self.blocks_dir) if f.endswith('.block')])
        if files:
            last = files[-1]
            self.current_block_id = int(last.split('_')[1].split('.')[0])
            with open(os.path.join(self.blocks_dir, last), 'rb') as f:
                block = CapsBlock.deserialize(f.read())
                self.last_hash = block.hash
    
    def submit_caps(self, caps_hash: str, caps_data: bytes, reino: int) -> str:
        if self.mempool.add(caps_hash, caps_data, reino):
            return "mempool"
        return "duplicate"
    
    def mine_block(self, miner: str, force: bool = False) -> Optional[CapsBlock]:
        # `force=True` permite minerar mesmo com poucos bytes/eventos (uso: ledger de eventos).
        if not force:
            if not self.mempool.should_mine() and self.mempool.total_size < 1024:
                return None
        
        batch = self.mempool.get_batch()
        if not batch:
            return None
        
        block = CapsBlock(self.current_block_id + 1, self.last_hash)
        for caps_hash, caps_data, reino in batch:
            if not block.add_caps(caps_hash, caps_data, reino):
                break
        
        block.mine()
        
        filename = f"block_{block.header.index:08d}.block"
        with open(os.path.join(self.blocks_dir, filename), 'wb') as f:
            f.write(block.block_data)
        
        for entry in block.index_entries:
            self.index.add(entry.hash, block.header.index, entry.offset, entry.size, entry.reino)
        
        self.current_block_id = block.header.index
        self.last_hash = block.hash
        return block
    
    def retrieve_caps(self, caps_hash: str) -> Optional[bytes]:
        info = self.index.lookup(caps_hash)
        if not info:
            return None
        
        block_id, offset, size, reino = info
        filename = f"block_{block_id:08d}.block"
        filepath = os.path.join(self.blocks_dir, filename)
        
        if not os.path.exists(filepath):
            return None
        
        with open(filepath, 'rb') as f:
            block = CapsBlock.deserialize(f.read())
        
        for entry in block.index_entries:
            if entry.hash == caps_hash[:16]:
                start = entry.offset
                return block.payload[start:start + entry.size]
        return None