#!/usr/bin/env python3
"""
Mempool - Sala de espera das transações (Layer 2)
"""
from typing import Dict, List, Tuple
from .capsula_block import CapsBlock

class Mempool:
    def __init__(self):
        self.caps: Dict[str, Tuple[bytes, int]] = {}
        self.total_size = 0
    
    def add(self, caps_hash: str, caps_data: bytes, reino: int) -> bool:
        if caps_hash in self.caps:
            return False
        self.caps[caps_hash] = (caps_data, reino)
        self.total_size += len(caps_data)
        return True
    
    def get_batch(self, max_size: int = CapsBlock.TARGET_SIZE) -> List[Tuple[str, bytes, int]]:
        batch = []
        current_size = 0
        
        for h, (data, reino) in list(self.caps.items()):
            if current_size + len(data) > max_size:
                break
            batch.append((h, data, reino))
            current_size += len(data)
            del self.caps[h]
        
        self.total_size -= current_size
        return batch
    
    def should_mine(self, min_time: int = 600) -> bool:
        if self.total_size >= CapsBlock.TARGET_SIZE * 0.8:
            return True
        return len(self.caps) > 0 and self.total_size > 1024