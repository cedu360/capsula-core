#!/usr/bin/env python3
"""
🧱 BLOCK - Bloco individual da blockchain
Encadeamento: hash anterior + nonce + PoW + Merkle root
"""

import json
import hashlib
import time
from typing import List, Dict, Any, Optional
from dataclasses import dataclass, asdict


@dataclass
class ShardEntry:
    """Entrada individual de shard no bloco"""
    shard_hash: str
    data: bytes
    size: int
    timestamp: float
    
    def to_dict(self) -> Dict[str, Any]:
        return {
            "shard_hash": self.shard_hash,
            "data": self.data.hex(),
            "size": self.size,
            "timestamp": self.timestamp
        }
    
    @classmethod
    def from_dict(cls, d: Dict[str, Any]) -> 'ShardEntry':
        return cls(
            shard_hash=d['shard_hash'],
            data=bytes.fromhex(d['data']),
            size=d['size'],
            timestamp=d['timestamp']
        )


class Block:
    """
    Bloco da blockchain Capsula
    Similar ao Bitcoin: cabeçalho com hash anterior + Merkle root + Nonce
    """
    
    def __init__(
        self,
        index: int,
        previous_hash: str,
        capacity_bytes: int = 1024 * 1024,
        close_threshold: float = 0.95,
        timestamp: Optional[float] = None
    ):
        self.index = index
        self.previous_hash = previous_hash
        self.timestamp = timestamp or time.time()
        self.capacity = capacity_bytes
        self.threshold = close_threshold
        
        self.shards: List[ShardEntry] = []
        self.used_bytes = 0
        self.utilization = 0.0
        
        self.merkle_root = "0" * 64
        self.nonce = 0
        self.block_hash = "0" * 64
        self.is_closed = False
        
        # Recalcula Merkle inicial (vazio)
        self._update_merkle()
    
    def add_shard(self, data: bytes) -> Optional[str]:
        """Adiciona shard ao bloco. Retorna hash ou None se cheio."""
        if self.is_closed:
            return None
            
        if self.used_bytes + len(data) > self.capacity:
            return None
        
        shard_hash = hashlib.sha256(data).hexdigest()
        entry = ShardEntry(
            shard_hash=shard_hash,
            data=data,
            size=len(data),
            timestamp=time.time()
        )
        
        self.shards.append(entry)
        self.used_bytes += len(data)
        self.utilization = self.used_bytes / self.capacity
        
        # Atualiza Merkle root
        self._update_merkle()
        
        return shard_hash
    
    def _update_merkle(self):
        """Calcula Merkle root dos shards atuais"""
        if not self.shards:
            self.merkle_root = hashlib.sha256(b'').hexdigest()
            return
        
        # Hash de cada shard
        hashes = [s.shard_hash for s in self.shards]
        
        # Árvore de Merkle simples
        while len(hashes) > 1:
            if len(hashes) % 2 == 1:
                hashes.append(hashes[-1])  # Duplica último se ímpar
            
            new_hashes = []
            for i in range(0, len(hashes), 2):
                concat = hashes[i] + hashes[i+1]
                new_hashes.append(hashlib.sha256(concat.encode()).hexdigest())
            hashes = new_hashes
        
        self.merkle_root = hashes[0]
    
    def mine_nonce(self, difficulty: int = 4) -> str:
        """
        Mineração Proof of Work (leve)
        Encontra nonce onde hash começa com '0'*difficulty
        """
        target = "0" * difficulty
        nonce = 0
        
        # Header que será minerado
        base_header = f"{self.index}{self.previous_hash}{self.merkle_root}{int(self.timestamp)}"
        
        start_time = time.time()
        max_nonce = 10_000_000  # Limite de segurança
        
        while nonce < max_nonce:
            header = f"{base_header}{nonce}"
            block_hash = hashlib.sha256(header.encode()).hexdigest()
            
            if block_hash.startswith(target):
                self.nonce = nonce
                self.block_hash = block_hash
                self.is_closed = True
                elapsed = time.time() - start_time
                print(f"[Block #{self.index}] ⛏️  Minerado: {block_hash[:20]}... (nonce={nonce}, time={elapsed:.3f}s)")
                return block_hash
            
            nonce += 1
        
        # Se não achou no limite, usa o último hash (para testes)
        self.nonce = nonce
        self.block_hash = hashlib.sha256(f"{base_header}{nonce}".encode()).hexdigest()
        self.is_closed = True
        return self.block_hash
    
    def to_dict(self) -> Dict[str, Any]:
        """Serializa bloco para dict/JSON"""
        return {
            "index": self.index,
            "previous_hash": self.previous_hash,
            "timestamp": self.timestamp,
            "merkle_root": self.merkle_root,
            "nonce": self.nonce,
            "block_hash": self.block_hash,
            "is_closed": self.is_closed,
            "capacity": self.capacity,
            "used_bytes": self.used_bytes,
            "utilization": self.utilization,
            "shards": [s.to_dict() for s in self.shards]
        }
    
    @classmethod
    def from_dict(cls, d: Dict[str, Any]) -> 'Block':
        """Deserializa bloco de dict"""
        block = cls(
            index=d['index'],
            previous_hash=d['previous_hash'],
            capacity_bytes=d['capacity'],
            timestamp=d['timestamp'],
            close_threshold=d.get('utilization', 0.95)
        )
        block.merkle_root = d['merkle_root']
        block.nonce = d['nonce']
        block.block_hash = d['block_hash']
        block.is_closed = d['is_closed']
        block.used_bytes = d['used_bytes']
        block.utilization = d['utilization']
        block.shards = [ShardEntry.from_dict(s) for s in d['shards']]
        return block
    
    def __repr__(self):
        return f"Block(#{self.index}, hash={self.block_hash[:16]}..., prev={self.previous_hash[:16]}..., shards={len(self.shards)})"