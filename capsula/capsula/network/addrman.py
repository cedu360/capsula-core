#!/usr/bin/env python3
"""
👥 ADDRMAN - Gerenciamento de peers (estilo Bitcoin)
"""

import json
import random
import time
from pathlib import Path
from typing import List, Tuple, Optional
from dataclasses import dataclass, asdict


@dataclass
class PeerInfo:
    addr: Tuple[str, int]
    last_seen: float
    attempts: int = 0
    is_good: bool = True
    services: int = 1


class AddrMan:
    def __init__(self, data_dir: str, max_peers: int = 1000):
        self.data_dir = Path(data_dir)
        self.data_dir.mkdir(parents=True, exist_ok=True)
        self.max_peers = max_peers
        self.new_peers: List[PeerInfo] = []
        self.tried_peers: List[PeerInfo] = []
        self.banned: set = set()
        self._load()
    
    def _load(self):
        f = self.data_dir / "peers.json"
        if f.exists():
            try:
                with open(f) as fp:
                    data = json.load(fp)
                    self.new_peers = [PeerInfo(**p) for p in data.get("new", [])]
                    self.tried_peers = [PeerInfo(**p) for p in data.get("tried", [])]
                    self.banned = set(tuple(b) for b in data.get("banned", []))
            except:
                pass
    
    def save(self):
        with open(self.data_dir / "peers.json", "w") as f:
            json.dump({
                "new": [asdict(p) for p in self.new_peers],
                "tried": [asdict(p) for p in self.tried_peers],
                "banned": list(self.banned)
            }, f, indent=2)
    
    def add_peer(self, addr: Tuple[str, int], source: str = "manual") -> bool:
        if addr in self.banned:
            return False
        
        all_peers = self.new_peers + self.tried_peers
        if any(p.addr == addr for p in all_peers):
            return False
        
        peer = PeerInfo(addr=addr, last_seen=time.time())
        
        if source in ["dns", "bootstrap"] and random.random() < 0.1:
            self.tried_peers.append(peer)
        else:
            self.new_peers.append(peer)
        
        if len(self.new_peers) + len(self.tried_peers) > self.max_peers:
            self._evict_worst()
        
        return True
    
    def get_peers_to_try(self, count: int = 8) -> List[Tuple[str, int]]:
        candidates = []
        tried_count = int(count * 0.7)
        new_count = count - tried_count
        
        good_tried = [p for p in self.tried_peers if p.is_good]
        good_new = [p for p in self.new_peers if p.attempts < 3]
        
        if good_tried:
            candidates.extend(random.sample(good_tried, min(tried_count, len(good_tried))))
        if good_new:
            candidates.extend(random.sample(good_new, min(new_count, len(good_new))))
        
        return [p.addr for p in candidates]
    
    def mark_good(self, addr: Tuple[str, int]):
        for p in self.new_peers:
            if p.addr == addr:
                self.new_peers.remove(p)
                p.is_good = True
                p.attempts = 0
                self.tried_peers.append(p)
                return
        
        for p in self.tried_peers:
            if p.addr == addr:
                p.last_seen = time.time()
                p.is_good = True
                return
    
    def mark_attempt(self, addr: Tuple[str, int], success: bool):
        for lst in [self.new_peers, self.tried_peers]:
            for p in lst:
                if p.addr == addr:
                    if success:
                        p.attempts = 0
                        p.last_seen = time.time()
                    else:
                        p.attempts += 1
                        if p.attempts > 10:
                            p.is_good = False
                    return
    
    def ban_peer(self, addr: Tuple[str, int]):
        self.banned.add(addr)
        self.new_peers = [p for p in self.new_peers if p.addr != addr]
        self.tried_peers = [p for p in self.tried_peers if p.addr != addr]
    
    def _evict_worst(self):
        if self.new_peers:
            worst = min(self.new_peers, key=lambda p: (p.last_seen, -p.attempts))
            self.new_peers.remove(worst)