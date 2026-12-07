#!/usr/bin/env python3
"""
⚡ LAZY LOADER - Fase 4 Streaming
Cache LRU e carregamento sob demanda de shards
"""

import asyncio
from collections import OrderedDict
from typing import Optional, Dict
from .shard_locator import ShardLocator


class LazyLoader:
    """
    Gerencia cache de shards com política LRU (Least Recently Used).
    Carrega shards sob demanda via ShardLocator.
    """
    
    def __init__(self, locator: ShardLocator, max_cache_size: int = 50):
        """
        Args:
            locator: Instância de ShardLocator
            max_cache_size: Número máximo de shards em cache
        """
        self.locator = locator
        self.max_size = max_cache_size
        self.cache: OrderedDict[str, bytes] = OrderedDict()  # LRU cache
        self.lock = asyncio.Lock()  # Thread-safe para acessos concorrentes
    
    async def get_shard(self, shard_hash: str, preferred_peers=None) -> Optional[bytes]:
        """
        Obtém shard (do cache ou da rede).
        Thread-safe.
        """
        async with self.lock:
            # Verifica cache (LRU - move para o final = mais recente)
            if shard_hash in self.cache:
                self.cache.move_to_end(shard_hash)
                print(f"[LazyLoader] 💾 Cache hit: {shard_hash[:16]}...")
                return self.cache[shard_hash]
        
        # Não está em cache, busca na rede
        print(f"[LazyLoader] 🌐 Cache miss: {shard_hash[:16]}... (buscando na rede)")
        data = await self.locator.get_shard(shard_hash, preferred_peers)
        
        if data:
            async with self.lock:
                # Adiciona ao cache
                self.cache[shard_hash] = data
                self.cache.move_to_end(shard_hash)
                
                # Evita cache overflow (remove o mais antigo)
                if len(self.cache) > self.max_size:
                    removed = self.cache.popitem(last=False)
                    print(f"[LazyLoader] 🗑️ Removido do cache: {removed[0][:16]}...")
        
        return data
    
    def clear_cache(self):
        """Limpa cache"""
        self.cache.clear()
        print("[LazyLoader] 🧹 Cache limpo")
    
    def get_cache_stats(self) -> Dict:
        """Retorna estatísticas do cache"""
        return {
            "size": len(self.cache),
            "max_size": self.max_size,
            "hashes": list(self.cache.keys())
        }