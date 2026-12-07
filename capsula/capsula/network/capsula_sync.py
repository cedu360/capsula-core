#!/usr/bin/env python3
"""
Protocolo de sincronização entre reinos (Ratatoskr)
"""
import asyncio
from typing import List

class SyncProtocol:
    """Protocolo gossip para sincronização de blocos entre nodes"""
    
    async def sync_blocks(self, node, target_reinos: List[int]):
        """Sincroniza blocos pendentes com outros reinos"""
        pass
    
    async def announce_block(self, block_data: bytes, origin_reino: int):
        """Anuncia novo bloco para a rede"""
        pass