#!/usr/bin/env python3
"""
🔍 SHARD LOCATOR - Fase 4 Streaming
Localiza e recupera shards da rede P2P usando padrão Future
"""

import asyncio
import json
from typing import Optional, Dict, List
from ..network.full_node import FullNode, PeerConnection


class ShardLocator:
    """
    Responsável por encontrar e baixar shards da rede.
    Usa padrão Future para evitar conflito com message_loop.
    """
    
    def __init__(self, node: FullNode):
        self.node = node
        self.pending_requests: Dict[str, asyncio.Future] = {}
        
        # Hook no processamento de mensagens do nó
        self._original_process = node._process_message
        node._process_message = self._wrapped_process_message
    
    async def _wrapped_process_message(self, peer: PeerConnection, msg: dict):
        """Intercepta sharddata para resolver Futures pendentes"""
        cmd = msg.get("cmd")
        
        if cmd == "sharddata":
            shard_hash = msg.get("shard_hash")
            if shard_hash in self.pending_requests:
                future = self.pending_requests.pop(shard_hash)
                if not future.done():
                    data = bytes.fromhex(msg.get("data", ""))
                    future.set_result(data)
                    print(f"[{self.node.node_id}] 📥 Shard {shard_hash[:16]}... recebido ({len(data)} bytes)")
                    return  # Não propaga para cima
        
        # Chama processador original
        await self._original_process(peer, msg)
    
    async def get_shard(self, shard_hash: str, preferred_peers: Optional[List[str]] = None, 
                       timeout: float = 10.0) -> Optional[bytes]:
        """
        Baixa shard da rede de forma assíncrona.
        
        Args:
            shard_hash: Hash do shard desejado
            preferred_peers: Lista de node_ids prioritários (opcional)
            timeout: Tempo máximo de espera
            
        Returns:
            bytes do shard ou None se falhar
        """
        # 1. Verifica cache local do nó
        local_data = self.node.block_manager.retrieve(shard_hash)
        if local_data:
            print(f"[{self.node.node_id}] 💾 Shard {shard_hash[:16]}... em cache local")
            return local_data
        
        # 2. Encontra peers que têm o shard
        peers_with_shard = []
        
        if preferred_peers:
            # Usa peers preferenciais se disponíveis
            for peer_id in preferred_peers:
                if peer_id in self.node.shard_locations.get(shard_hash, []):
                    # Encontra conexão ativa com este peer
                    for addr, peer in self.node.peers.items():
                        if peer.node_id == peer_id:
                            peers_with_shard.append(peer)
                            break
        
        # Se não achou preferenciais, tenta qualquer peer conectado
        if not peers_with_shard:
            for addr, peer in self.node.peers.items():
                peers_with_shard.append(peer)
        
        if not peers_with_shard:
            print(f"[{self.node.node_id}] ❌ Nenhum peer disponível para {shard_hash[:16]}...")
            return None
        
        print(f"[{self.node.node_id}] 🔍 Buscando shard {shard_hash[:16]}...")
        print(f"    Peers tentados: {[p.node_id for p in peers_with_shard]}")
        
        # 3. Tenta cada peer até conseguir
        for peer in peers_with_shard:
            try:
                # Cria Future para aguardar resposta
                future = asyncio.Future()
                self.pending_requests[shard_hash] = future
                
                # Envia pedido
                request = {
                    "cmd": "getshard",
                    "shard_hash": shard_hash
                }
                await peer.conn.write_message(json.dumps(request).encode())
                print(f"[{self.node.node_id}]    📤 Pedido enviado para {peer.node_id}")
                
                # Aguarda resposta (message_loop vai preencher o future)
                data = await asyncio.wait_for(future, timeout=timeout)
                
                if data:
                    print(f"[{self.node.node_id}]    ✅ Recebido de {peer.node_id}: {len(data)} bytes")
                    return data
                    
            except asyncio.TimeoutError:
                print(f"[{self.node.node_id}]    ⏱️ Timeout com {peer.node_id}")
                self.pending_requests.pop(shard_hash, None)
                continue
            except Exception as e:
                print(f"[{self.node.node_id}]    ❌ Erro com {peer.node_id}: {e}")
                self.pending_requests.pop(shard_hash, None)
                continue
        
        print(f"[{self.node.node_id}] ❌ Falha ao obter shard de todos os peers")
        return None