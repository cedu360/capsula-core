#!/usr/bin/env python3
"""
👑 Nodes dos 9 Reinos (Layer 6) - Guardiões do Storage
"""
import os
import hashlib
import time
import random
from pathlib import Path
from typing import Dict, Optional, List

class ReinoNode:
    def __init__(self, reino_id: int, api_url: str = "http://localhost:8000"):
        if not 1 <= reino_id <= 9:
            raise ValueError("Reino deve ser 1-9")
        
        self.reino_id = reino_id
        self.espelho_id = 10 - reino_id if reino_id != 5 else 5
        self.api_url = api_url
        self.storage_dir = Path(f"./reino_{reino_id}_storage")
        self.storage_dir.mkdir(exist_ok=True)
        self.blocks: Dict[int, Path] = {}
        self.challenges_passed = 0
        self.earnings = 0.0
    
    def store_block(self, block_id: int, block_data: bytes) -> bool:
        filepath = self.storage_dir / f"block_{block_id:08d}.dat"
        with open(filepath, 'wb') as f:
            f.write(block_data)
        self.blocks[block_id] = filepath
        print(f"👑 Reino {self.reino_id}: Bloco {block_id} armazenado")
        return True
    
    def store_shard(self, block_id: int, shard_data: bytes, is_parity: bool = False):
        suffix = "parity" if is_parity else "data"
        filepath = self.storage_dir / f"block_{block_id:08d}_{suffix}.shard"
        with open(filepath, 'wb') as f:
            f.write(shard_data)
        self.blocks[block_id] = filepath
    
    def challenge(self, block_id: int, byte_position: int) -> Optional[dict]:
        if block_id not in self.blocks:
            return None
        
        filepath = self.blocks[block_id]
        if not filepath.exists():
            return None
        
        with open(filepath, 'rb') as f:
            f.seek(byte_position)
            byte_val = f.read(1)
            if not byte_val:
                return None
            
            proof = hashlib.sha256(
                f"{byte_val.hex()}:{byte_position}:{self.reino_id}".encode()
            ).hexdigest()
            
            return {
                "reino": self.reino_id,
                "block_id": block_id,
                "byte": byte_val.hex(),
                "position": byte_position,
                "proof": proof[:16]
            }
    
    def run(self):
        print(f"👑 NODE REINO {self.reino_id} INICIADO")
        print(f"   Espelho: {self.espelho_id}")
        print(f"   Storage: {self.storage_dir}")
        
        while True:
            time.sleep(30)
            if self.blocks:
                block_id = random.choice(list(self.blocks.keys()))
                pos = random.randint(0, 1000)
                challenge = self.challenge(block_id, pos)
                if challenge:
                    self.challenges_passed += 1
                    print(f"   ✅ Desafio respondido: Bloco {block_id}, Pos {pos}")