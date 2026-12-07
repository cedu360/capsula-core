#!/usr/bin/env python3
"""
Blocos CAPS estruturados (CORRIGIDO - Unicode)
"""
import struct
import hashlib
import time
from dataclasses import dataclass, field
from typing import List, Tuple

@dataclass
class BlockHeader:
    index: int
    timestamp: float
    previous_hash: str
    nonce: int = 0
    difficulty: int = 3

@dataclass
class CapsEntry:
    hash: str  # Agora armazenamos hex string (32 chars) ao invés de bytes
    offset: int
    size: int
    timestamp: float
    reino: int

class CapsBlock:
    MAGIC = b'BLOCK'
    TARGET_SIZE = 4 * 1024 * 1024
    
    def __init__(self, index: int, previous_hash: str):
        self.header = BlockHeader(index, time.time(), previous_hash)
        self.caps_list: List[Tuple[str, bytes]] = []
        self.index_entries: List[CapsEntry] = []
        self.hash = ""
        self.block_data = b''
        self.payload = b''
    
    def add_caps(self, caps_hash: str, caps_data: bytes, reino: int) -> bool:
        current_size = sum(len(c[1]) for c in self.caps_list)
        if current_size + len(caps_data) > self.TARGET_SIZE:
            return False
        
        entry = CapsEntry(
            hash=caps_hash[:32],  # HEX string (64 chars -> 32 bytes efetivos no hash)
            offset=current_size,
            size=len(caps_data),
            timestamp=time.time(),
            reino=reino
        )
        self.index_entries.append(entry)
        self.caps_list.append((caps_hash, caps_data))
        return True
    
    def finalize(self):
        index_data = struct.pack('>H', len(self.index_entries))
        for entry in self.index_entries:
            # CORREÇÃO: Usar 32s para hex string (32 chars) ao invés de 16s bytes raw
            index_data += struct.pack('>32sQIB',
                entry.hash.encode('utf-8'),  # Agora é seguro, é hex
                entry.offset,
                entry.size,
                entry.reino
            )
        
        payload_parts = [data for _, data in self.caps_list]
        self.payload = b''.join(payload_parts)
        
        header = struct.pack('>IQ32s',
            self.header.index,
            int(self.header.timestamp),
            self.header.previous_hash.encode()
        )
        self.block_data = self.MAGIC + header + struct.pack('>I', self.header.nonce) + index_data + self.payload
        self.hash = hashlib.sha256(self.block_data).hexdigest()
    
    def mine(self, difficulty: int = 3):
        target = "0" * difficulty
        while not self.hash.startswith(target):
            self.header.nonce += 1
            header = struct.pack('>IQ32sI',
                self.header.index,
                int(self.header.timestamp),
                self.header.previous_hash.encode(),
                self.header.nonce
            )
            temp = self.MAGIC + header + self.payload
            self.hash = hashlib.sha256(temp).hexdigest()
        self.finalize()
    
    @classmethod
    def deserialize(cls, data: bytes) -> 'CapsBlock':
        if data[:5] != cls.MAGIC:
            raise ValueError("Magic inválido")
        
        offset = 5
        idx, ts, prev = struct.unpack('>IQ32s', data[offset:offset+44])
        offset += 44
        nonce = struct.unpack('>I', data[offset:offset+4])[0]
        offset += 4
        
        block = cls(idx, prev.decode().strip('\x00'))
        block.header.timestamp = ts
        block.header.nonce = nonce
        
        count = struct.unpack('>H', data[offset:offset+2])[0]
        offset += 2
        
        entries = []
        for _ in range(count):
            # CORREÇÃO: 32s para acomodar hex string
            h, off, size, reino = struct.unpack('>32sQIB', data[offset:offset+45])
            entries.append(CapsEntry(hash=h.decode('utf-8'), offset=off, size=size, timestamp=0, reino=reino))
            offset += 45
        
        block.index_entries = entries
        payload_start = offset
        for entry in entries:
            entry_data = data[payload_start + entry.offset : payload_start + entry.offset + entry.size]
            block.caps_list.append((entry.hash, entry_data))
        
        block.payload = data[payload_start:]
        block.hash = hashlib.sha256(data).hexdigest()
        return block