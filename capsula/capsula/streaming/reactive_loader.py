#!/usr/bin/env python3
"""
🎯 ReactiveShardLoader - Fase 6
Integração segura: Cubo Preditivo + FullNode P2P
Garantia: Nunca entrega shard fora da ordem do manifesto
"""

import asyncio
import hashlib
from typing import Optional, Dict, List, Set
from collections import OrderedDict

from capsula.core.reactive_cube import ReactiveCube
from capsula.network.full_node import FullNode


class ReactiveShardLoader:
    """
    Loader assíncrono com pre-fetch preditivo via Cubo.
    
    IMPORTANTE: O cubo aqui é apenas para OTIMIZAÇÃO DE REDE (qual shard 
    buscar antes). A ordem de entrega ao VirtualFile segue estritamente 
    o manifesto, nunca a predição do cubo.
    """
    
    def __init__(self, node: FullNode, cube_seed: bytes, max_cache: int = 20):
        self.node = node
        self.cube = ReactiveCube(cube_seed)
        self.max_cache = max_cache
        
        # Cache LRU: hash -> bytes
        self.cache: OrderedDict[str, bytes] = OrderedDict()
        
        # Pre-fetch em background
        self.prefetch_queue: asyncio.Queue = asyncio.Queue()
        self.pending_fetches: Dict[str, asyncio.Future] = {}
        
        # Estatísticas
        self.stats = {
            "predictions_made": 0,
            "predictions_hit": 0,
            "predictions_miss": 0,
            "total_shards_served": 0,
            "cache_hits": 0,
            "network_fetches": 0,
            "cube_moves": 0
        }
        
        # Inicia worker de pre-fetch
        self._prefetch_task = asyncio.create_task(self._prefetch_worker())
        
        # Registra handlers no FullNode
        self._register_handlers()
    
    def _register_handlers(self):
        """Registra handlers para respostas de shard no FullNode"""
        # O FullNode precisa chamar nossos callbacks quando receber sharddata
        if not hasattr(self.node, 'streaming_callbacks'):
            self.node.streaming_callbacks = {}
        
        self.node.streaming_callbacks['sharddata'] = self._on_shard_received
        self.node.streaming_callbacks['shardnotfound'] = self._on_shard_notfound
    
    async def _on_shard_received(self, shard_hash: str, data: bytes):
        """Callback quando shard chega via rede"""
        if shard_hash in self.pending_fetches:
            future = self.pending_fetches.pop(shard_hash)
            if not future.done():
                future.set_result(data)
        
        # Adiciona ao cache se há espaço
        if len(self.cache) < self.max_cache:
            self.cache[shard_hash] = data
            self.cache.move_to_end(shard_hash)
    
    async def _on_shard_notfound(self, shard_hash: str):
        """Callback quando shard não existe"""
        if shard_hash in self.pending_fetches:
            future = self.pending_fetches.pop(shard_hash)
            if not future.done():
                future.set_exception(FileNotFoundError(f"Shard {shard_hash[:20]} not found"))
    
    async def get_shard(self, shard_hash: str, shard_index: int, 
                       current_offset: int) -> Optional[bytes]:
        """
        Busca shard com pre-fetch preditivo.
        
        Args:
            shard_hash: Hash do shard solicitado (fonte da verdade)
            shard_index: Índice no manifesto (para o cubo)
            current_offset: Offset no arquivo (para estatísticas)
        """
        self.stats["total_shards_served"] += 1
        
        # 1. Verifica cache
        if shard_hash in self.cache:
            self.stats["cache_hits"] += 1
            self.cache.move_to_end(shard_hash)
            return self.cache[shard_hash]
        
        # 2. Busca na rede (síncrono - bloqueia até ter o shard)
        self.stats["network_fetches"] += 1
        data = await self._fetch_from_network(shard_hash)
        
        if data is None:
            return None
        
        # Adiciona ao cache
        self._add_to_cache(shard_hash, data)
        
        # 3. ATUALIZA CUBO E DISPARA PRE-FETCH (não bloqueante)
        # O cubo avança baseado no índice que ACABAMOS de servir
        self._update_cube_and_prefetch(shard_index, shard_hash)
        
        return data
    
    async def _fetch_from_network(self, shard_hash: str, timeout: float = 10.0) -> Optional[bytes]:
        """Busca shard nos peers com timeout"""
        future = asyncio.get_event_loop().create_future()
        self.pending_fetches[shard_hash] = future
        
        # Pede para todos os peers conhecidos
        peers = list(self.node.peers.keys())
        if not peers:
            print(f"[ReactiveLoader] ⚠️  Sem peers conectados")
            return None
        
        request = {
            "cmd": "getshard",
            "shard_hash": shard_hash  # Formato correto do protocolo
        }
        
        for peer_addr in peers:
            try:
                await self.node._send_message(peer_addr, request)
            except Exception as e:
                print(f"[ReactiveLoader] Erro ao pedir para {peer_addr}: {e}")
        
        try:
            data = await asyncio.wait_for(future, timeout=timeout)
            return data
        except asyncio.TimeoutError:
            print(f"[ReactiveLoader] ⏱️  Timeout em {shard_hash[:20]}...")
            self.pending_fetches.pop(shard_hash, None)
            return None
        except Exception as e:
            print(f"[ReactiveLoader] ❌ Erro: {e}")
            return None
    
    def _update_cube_and_prefetch(self, current_index: int, current_hash: str):
        """
        Atualiza estado do cubo e dispara pre-fetch do próximo shard provável.
        
        Lógica: O cubo "aprende" com o índice atual e prediz o próximo.
        """
        # Calcula movimento baseado no índice atual (mesma lógica do Engine)
        move = self._index_to_move(current_index)
        
        # Executa movimento no cubo
        self.cube.rotate(move)
        self.stats["cube_moves"] += 1
        
        # Prediz próximo índice baseado no estado do cubo
        predicted_index = self._predict_next_index(current_index)
        
        if predicted_index is not None:
            self.stats["predictions_made"] += 1
            # Dispara pre-fetch em background (não espera)
            asyncio.create_task(self._prefetch_shard(predicted_index))
    
    def _index_to_move(self, index: int) -> str:
        """Mapeia índice de shard para movimento do cubo (compatível com Engine)"""
        # Usa mesma lógica do Engine para consistência
        t = index * 1103515245 + 12345  # LCG para distribuição
        axis = t % 3
        intensity = (t >> 2) % 3
        side = (t >> 4) % 2
        
        moves = ['R', 'L', 'U', 'D', 'F', 'B']
        move = moves[axis * 2 + side]
        
        if intensity == 1:
            move += '2'
        elif intensity == 2:
            move += "'"
        
        return move
    
    def _predict_next_index(self, current_index: int) -> Optional[int]:
        """
        Usa estado do cubo para predizer próximo índice de shard.
        
        Retorna índice predito ou None se não há predição.
        """
        # Lógica: Hash do estado do cubo mapeado para próximo índice
        state_hash = self.cube.get_state_hash()
        state_int = int.from_bytes(state_hash[:4], 'big')
        
        # Prediz próximo como current + 1 + (state_int % 3) 
        # (tende a sequencial mas permite saltos baseados no cubo)
        predicted = current_index + 1 + (state_int % 3)
        
        # Limita a um range razoável (não prediz muito longe)
        if predicted > current_index + 5:
            return None
            
        return predicted
    
    async def _prefetch_shard(self, shard_index: int):
        """Pre-fetch em background - não bloqueia, falha silenciosamente"""
        # Aqui precisaríamos do manifesto para saber o hash do shard predito
        # Isso será feito via callback ou referência ao manifesto
        pass
    
    async def _prefetch_worker(self):
        """Worker que processa fila de pre-fetch"""
        while True:
            try:
                shard_hash = await self.prefetch_queue.get()
                if shard_hash not in self.cache and shard_hash not in self.pending_fetches:
                    await self._fetch_from_network(shard_hash, timeout=5.0)
            except Exception as e:
                print(f"[ReactiveLoader] Erro no prefetch worker: {e}")
            await asyncio.sleep(0.01)  # Evita busy loop
    
    def _add_to_cache(self, shard_hash: str, data: bytes):
        """Adiciona ao cache LRU"""
        if len(self.cache) >= self.max_cache:
            self.cache.popitem(last=False)  # Remove mais antigo
        
        self.cache[shard_hash] = data
        self.cache.move_to_end(shard_hash)
    
    def get_stats(self) -> dict:
        """Retorna estatísticas de uso do cubo"""
        hit_rate = 0
        if self.stats["predictions_made"] > 0:
            hit_rate = (self.stats["predictions_hit"] / self.stats["predictions_made"]) * 100
        
        return {
            **self.stats,
            "hit_rate_percent": round(hit_rate, 2),
            "cache_size": len(self.cache),
            "cube_state_hash": self.cube.get_state_hash().hex()[:16]
        }
    
    def close(self):
        """Limpa recursos"""
        if self._prefetch_task:
            self._prefetch_task.cancel()