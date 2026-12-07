"""
🌉 NetworkedReactiveLoader - Integração Fase 6 (Streaming) + Fase 7 (Rede)
Busca shards localmente ou na rede P2P via FullNode
"""

import asyncio
import hashlib
from typing import Optional, Dict
from pathlib import Path

# Assumindo que FullNode v16.1 está disponível
try:
    from ..network.full_node_v6 import FullNode, NodeConfig, NodeMode
except ImportError:
    import sys
    sys.path.append(str(Path(__file__).parent.parent))
    from network.full_node_v6 import FullNode, NodeConfig, NodeMode


class NetworkedReactiveLoader:
    """
    Loader híbrido: tenta local, depois rede, depois Bifrost (fallback futuro)
    """
    
    def __init__(self, node: FullNode, cache_dir: str = ".capsula/cache"):
        self.node = node
        self.cache_dir = Path(cache_dir)
        self.cache_dir.mkdir(parents=True, exist_ok=True)
        self.local_cache: Dict[str, bytes] = {}
        
        # Registra callback no node para receber shards da rede
        self.pending_fetches: Dict[str, asyncio.Future] = {}
        self.node.streaming_callbacks['sharddata'] = self._on_shard_received
        self.node.streaming_callbacks['shardnotfound'] = self._on_shard_notfound
    
    def _on_shard_received(self, shard_hash: str, data: bytes):
        """Callback quando shard chega da rede"""
        if shard_hash in self.pending_fetches:
            if not self.pending_fetches[shard_hash].done():
                self.pending_fetches[shard_hash].set_result(data)
    
    def _on_shard_notfound(self, shard_hash: str):
        """Callback quando shard não existe na rede"""
        if shard_hash in self.pending_fetches:
            if not self.pending_fetches[shard_hash].done():
                self.pending_fetches[shard_hash].set_exception(
                    FileNotFoundError(f"Shard {shard_hash[:16]}... não encontrado na rede")
                )
    
    async def get_shard(self, shard_hash: str, timeout: float = 30.0) -> bytes:
        """
        Pipeline de busca:
        1. Memória local
        2. Disco cache
        3. Rede P2P (FullNode)
        4. Exception (não encontrado)
        """
        # 1. Memória
        if shard_hash in self.local_cache:
            return self.local_cache[shard_hash]
        
        # 2. Disco
        cache_file = self.cache_dir / f"{shard_hash}.shard"
        if cache_file.exists():
            with open(cache_file, 'rb') as f:
                data = f.read()
            self.local_cache[shard_hash] = data
            return data
        
        # 3. Rede P2P (Fase 7)
        print(f"  📡 Buscando {shard_hash[:16]}... na rede...")
        
        future = asyncio.get_event_loop().create_future()
        self.pending_fetches[shard_hash] = future
        
        # Dispara busca na rede
        network_data = await self.node.fetch_shard_from_network(shard_hash)
        
        if network_data:
            # Valida integridade
            if hashlib.sha256(network_data).hexdigest() == shard_hash:
                # Salva em cache
                self.local_cache[shard_hash] = network_data
                with open(cache_file, 'wb') as f:
                    f.write(network_data)
                return network_data
            else:
                raise ValueError("Integridade do shard violada (hash mismatch)")
        
        raise FileNotFoundError(f"Shard {shard_hash[:16]}... não disponível na rede")
    
    async def stream_file(self, manifest: dict, output_path: str):
        """
        Reconstrói arquivo completo a partir do manifesto (lista de shards)
        """
        shards = manifest.get('shards', [])
        total = len(shards)
        
        print(f"  📦 Reconstruindo arquivo ({total} shards)...")
        
        with open(output_path, 'wb') as outfile:
            for i, shard_info in enumerate(shards):
                shard_hash = shard_info['hash']
                try:
                    data = await self.get_shard(shard_hash)
                    outfile.write(data)
                    print(f"    ✅ Shard {i+1}/{total} OK")
                except Exception as e:
                    print(f"    ❌ Shard {i+1}/{total} FALHOU: {e}")
                    raise
        
        # Verifica hash final do arquivo
        with open(output_path, 'rb') as f:
            file_hash = hashlib.sha256(f.read()).hexdigest()
        
        if file_hash != manifest.get('file_hash'):
            raise ValueError("Arquivo final corrompido (hash mismatch)")
        
        print(f"  🎉 Arquivo reconstruído: {output_path}")
        return output_path