# capsula/network/sync_manager.py
"""
Gerenciamento de sincronização de blockchain (Fase 2 gap + Fase 3)
"""
import asyncio
import json
from typing import List, Dict, Optional, Callable, Tuple  # <-- ADICIONAR Tuple AQUI
from pathlib import Path

class SyncManager:
    # ... resto do código permanece igual
    """
    Gerencia sincronização de blocos entre nós
    - Download de blocos históricos
    - Verificação de consistência
    - Reconciliação de forks
    """
    def __init__(self, block_manager, validator, addrman):
        self.block_manager = block_manager
        self.validator = validator
        self.addrman = addrman
        self.is_syncing = False
        self.sync_progress = 0.0
    
    async def sync_with_peer(self, peer_addr: Tuple[str, int], 
                            request_blocks_func: Callable) -> bool:
        """
        Sincroniza blockchain completa com peer
        request_blocks_func: callback para requisitar blocos via P2P
        """
        self.is_syncing = True
        try:
            # 1. Pega altura do peer
            peer_height = await request_blocks_func(peer_addr, method="getheight")
            local_height = self.block_manager.get_height()
            
            if peer_height <= local_height:
                self.is_syncing = False
                return True  # Já está atualizado
            
            # 2. Download em batches
            batch_size = 100
            for start in range(local_height + 1, peer_height + 1, batch_size):
                end = min(start + batch_size - 1, peer_height)
                blocks = await request_blocks_func(peer_addr, method="getblocks", 
                                                  start=start, end=end)
                
                if not blocks:
                    continue
                
                # 3. Valida e aplica cada bloco
                for block in blocks:
                    valid, msg = self.validator.validate_block(
                        block, 
                        self.block_manager.get_last_block()
                    )
                    if valid:
                        self.block_manager.add_external_block(block)
                    else:
                        print(f"Bloco inválido rejeitado: {msg}")
                        return False
                
                self.sync_progress = (end / peer_height) * 100
                print(f"Sync: {self.sync_progress:.1f}% ({end}/{peer_height})")
            
            return True
            
        finally:
            self.is_syncing = False
    
    def get_sync_status(self) -> Dict:
        return {
            "syncing": self.is_syncing,
            "progress": self.sync_progress,
            "current_height": self.block_manager.get_height()
        }