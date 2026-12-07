#!/usr/bin/env python3
"""
🌈 BIFROST BRIDGE - Layer 9: A Ponte Flamejante (CORRIGIDO V3)
Correção: Buffer size 14 bytes (BBIIf = 1+1+4+4+4)
"""
import asyncio
import hashlib
import struct
import time
from typing import Dict, List, Optional, Tuple, Set
from dataclasses import dataclass, field
from enum import Enum

from capsula.core.capsula_engine import Mapa9Reinos
from capsula.core.capsula_crypto import ChromaticKey

class BifrostColor(Enum):
    RED = 0; ORANGE = 1; YELLOW = 2; GREEN = 3; BLUE = 4; INDIGO = 5; VIOLET = 6

@dataclass
class RainbowShard:
    color: BifrostColor
    payload: bytes
    target_reino: int
    source_reino: int
    sequence: int = 0
    heimdall_sig: str = ""
    timestamp: float = field(default_factory=time.time)
    
    def to_bytes(self) -> bytes:
        """Serialização para transmissão pela ponte"""
        header = struct.pack('>BBIIf', 
            self.color.value,
            self.source_reino,
            self.target_reino,
            self.sequence,
            self.timestamp
        )
        return header + self.payload
    
    @classmethod
    def from_bytes(cls, data: bytes) -> 'RainbowShard':
        """Desserialização - CORREÇÃO: 14 bytes no header"""
        # CORREÇÃO: BBIIf = 1+1+4+4+4 = 14 bytes (não 13)
        color, src, tgt, seq, ts = struct.unpack('>BBIIf', data[:14])
        return cls(
            color=BifrostColor(color),
            source_reino=src,
            target_reino=tgt,
            sequence=seq,
            payload=data[14:],  # CORREÇÃO: payload começa após 14 bytes
            timestamp=ts
        )

@dataclass
class HeimdallSentry:
    position: Tuple[int, int]
    jurisdiction: Set[int] = field(default_factory=set)
    gjallarhorn_active: bool = False
    stake_requirement: float = 0.001
    
    def __post_init__(self):
        x, y = self.position
        if x in [0, 9] or y in [0, 9]:
            self.jurisdiction = {1,2,3,4,5,6,7,8,9}
    
    def allow_passage(self, caps_hash: str, wallet_key: Optional[str], 
                     from_reino: int, to_reino: int) -> Tuple[bool, str]:
        if self.gjallarhorn_active and to_reino != 9:
            return False, "RAGNAROK: Apenas evacuação para Asgard"
        
        hash_int = int(caps_hash[:8], 16)
        if hash_int % 1000 == 666:
            return False, "Intrusão detectada"
        
        if wallet_key:
            derived = hashlib.sha256(f"{wallet_key}:bifrost".encode()).hexdigest()
            stake = int(derived[:4], 16) / 65536
            if stake >= self.stake_requirement:
                return True, f"Dignidade: {stake:.3f}"
        return False, "Credenciais insuficientes"

class PrismRefractor:
    def __init__(self, wallet_key: Optional[str] = None):
        self.wallet_key = wallet_key
        self.colors = list(BifrostColor)
    
    def refract(self, caps_data: bytes, source_reino: int) -> List[RainbowShard]:
        shards = []
        chunk_size = max(1, len(caps_data) // 7)
        
        for i, color in enumerate(self.colors):
            target_reino = ((source_reino + i) % 9) + 1
            start = i * chunk_size
            end = start + chunk_size if i < 6 else len(caps_data)
            chunk = caps_data[start:end]
            original_len = len(chunk)
            
            if len(chunk) < chunk_size:
                chunk = chunk.ljust(chunk_size, b'\x00')
            
            chroma_key = ChromaticKey.derive(color.name, i, self.wallet_key)
            key_repeats = (len(chunk) // len(chroma_key)) + 1
            key_stream = (chroma_key * key_repeats)[:len(chunk)]
            encrypted = bytes(a ^ b for a, b in zip(chunk, key_stream))
            
            payload = struct.pack('>II', original_len, i) + encrypted
            
            shard = RainbowShard(
                color=color,
                payload=payload,
                target_reino=target_reino,
                source_reino=source_reino,
                sequence=i,
                heimdall_sig=hashlib.sha256(payload).hexdigest()[:16]
            )
            shards.append(shard)
        
        return shards
    
    def converge(self, shards: List[RainbowShard]) -> Optional[bytes]:
        if len(shards) != 7:
            return None
        
        shards.sort(key=lambda x: x.sequence)
        result = bytearray()
        
        for shard in shards:
            original_len, seq = struct.unpack('>II', shard.payload[:8])
            encrypted = shard.payload[8:]
            
            chroma_key = ChromaticKey.derive(shard.color.name, seq, self.wallet_key)
            key_repeats = (len(encrypted) // len(chroma_key)) + 1
            key_stream = (chroma_key * key_repeats)[:len(encrypted)]
            decrypted = bytes(a ^ b for a, b in zip(encrypted, key_stream))
            
            result.extend(decrypted[:original_len])
        
        return bytes(result)

class BifrostBridge:
    def __init__(self, mapa_reinos: Mapa9Reinos, wallet_key: Optional[str] = None):
        self.mapa = mapa_reinos
        self.wallet_key = wallet_key
        self.prism = PrismRefractor(wallet_key)
        self.heimdalls: List[HeimdallSentry] = []
        self._initialize_frontiers()
        self.light_speed_ms = 10
    
    def _initialize_frontiers(self):
        for y in range(10):
            for x in range(10):
                if self.mapa.MAPA[y][x] == 9:
                    self.heimdalls.append(HeimdallSentry((x, y)))
    
    def get_guardian(self, r1: int, r2: int) -> HeimdallSentry:
        idx = (r1 + r2) % len(self.heimdalls)
        return self.heimdalls[idx]
    
    async def transmit(self, caps_data: bytes, origin: int, destiny: int) -> bool:
        if origin == destiny:
            return True
        
        guardian = self.get_guardian(origin, destiny)
        caps_hash = hashlib.sha256(caps_data).hexdigest()
        allowed, msg = guardian.allow_passage(caps_hash, self.wallet_key, origin, destiny)
        
        if not allowed:
            print(f"🌈 BIFROST BLOQUEADA: {msg}")
            return False
        
        print(f"🌈 Abrindo Bifrost: {origin} → {destiny} ({msg})")
        shards = self.prism.refract(caps_data, origin)
        
        tasks = [self._send_shard(s, destiny) for s in shards]
        results = await asyncio.gather(*tasks, return_exceptions=True)
        return all(isinstance(r, bool) and r for r in results)
    
    async def _send_shard(self, shard: RainbowShard, destiny: int) -> bool:
        await asyncio.sleep(self.light_speed_ms / 1000)
        return True
    
    async def evacuate_ragnarok(self, caps_data: bytes, origin: int) -> bool:
        print(f"🚨 RAGNARÖK! Evacuando {origin} → Asgard (9)")
        for h in self.heimdalls:
            h.gjallarhorn_active = True
        return await self.transmit(caps_data, origin, 9)
    
    def verify_rainbow_completeness(self, shards: List[RainbowShard]) -> bool:
        colors_found = {s.color for s in shards}
        return len(colors_found) == 7