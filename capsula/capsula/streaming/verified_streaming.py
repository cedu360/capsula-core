#!/usr/bin/env python3
"""
✅ VERIFIED VIRTUAL FILE - Fase 6
"""

import hashlib
import asyncio
from typing import Optional, Dict

try:
    from capsula.streaming.virtual_file import AsyncVirtualFile
    from capsula.streaming.reactive_loader import ReactiveShardLoader
    from capsula.streaming.file_mapper import FileManifest
except ImportError:
    from virtual_file import AsyncVirtualFile
    from reactive_loader import ReactiveShardLoader
    from file_mapper import FileManifest


class VerifiedVirtualFile(AsyncVirtualFile):
    def __init__(self, manifest: FileManifest, loader: ReactiveShardLoader, 
                 wallet_seed: Optional[str] = None):
        super().__init__(manifest, loader)
        self.loader = loader
        self.wallet_seed = wallet_seed
        
        if hasattr(loader, 'set_manifest'):
            loader.set_manifest(manifest)
        
        self.verified_shards: Dict[int, bool] = {}
        self.corruption_detected = False
        self.stats = {
            "bytes_verified": 0,
            "shards_verified": 0,
            "shards_corrupted": 0,
            "cache_hits": 0,
            "cache_misses": 0
        }
    
    async def read(self, size: int = -1) -> bytes:
        if self.closed:
            raise IOError("Arquivo fechado")
        
        if size == 0:
            return b""
        
        remaining = self.manifest.total_size - self.position
        if remaining <= 0:
            return b""
        
        if size == -1 or size > remaining:
            size = remaining
        
        result = bytearray()
        bytes_to_read = size
        
        while bytes_to_read > 0:
            shard_info = self.manifest.get_shard_at_offset(self.position)
            if not shard_info:
                break
            
            if shard_info.index not in self.verified_shards:
                data = await self._get_verified_shard(shard_info)
                if data is None:
                    raise IOError(f"Shard {shard_info.index} corrompido ou indisponível")
            else:
                data = await self.loader.get_shard(
                    shard_info.shard_hash,
                    shard_index=shard_info.index,
                    current_offset=shard_info.offset
                )
                self.stats["cache_hits"] += 1
            
            offset_in_shard = self.position - shard_info.offset
            bytes_in_shard = shard_info.size - offset_in_shard
            read_from_shard = min(bytes_to_read, bytes_in_shard)
            
            chunk = data[offset_in_shard:offset_in_shard + read_from_shard]
            result.extend(chunk)
            
            self.position += len(chunk)
            bytes_to_read -= len(chunk)
            self.stats["bytes_verified"] += len(chunk)
        
        return bytes(result)
    
    async def _get_verified_shard(self, shard_info) -> Optional[bytes]:
        data = await self.loader.get_shard(
            shard_info.shard_hash,
            shard_index=shard_info.index,
            current_offset=shard_info.offset
        )
        
        if not data:
            return None
        
        actual_hash = hashlib.sha256(data).hexdigest()
        expected_hash = shard_info.shard_hash
        
        if actual_hash != expected_hash:
            print(f"[VerifiedVirtualFile] ❌ CORRUPÇÃO DETECTADA!")
            print(f"   Shard: {shard_info.index}")
            self.corruption_detected = True
            self.stats["shards_corrupted"] += 1
            return None
        
        self.verified_shards[shard_info.index] = True
        self.stats["shards_verified"] += 1
        self.stats["cache_misses"] += 1
        
        return data
    
    async def verify_and_reconstruct(self, output_path: str) -> bool:
        print(f"[VerifiedVirtualFile] 🔄 Reconstruindo...")
        print(f"   Destino: {output_path}")
        
        await self.seek(0)
        
        try:
            with open(output_path, 'wb') as f:
                bytes_written = 0
                
                while bytes_written < self.manifest.total_size:
                    chunk = await self.read(65536)
                    if not chunk:
                        break
                    
                    f.write(chunk)
                    bytes_written += len(chunk)
                    
                    if bytes_written % (1024*1024) == 0:
                        progress = (bytes_written / self.manifest.total_size) * 100
                        print(f"   Progresso: {progress:.1f}%")
            
            actual_hash = self._calculate_file_hash(output_path)
            expected_hash = self.manifest.file_hash
            
            if actual_hash == expected_hash:
                print(f"✅ INTEGRIDADE VERIFICADA!")
                return True
            else:
                print(f"❌ FALHA DE INTEGRIDADE!")
                return False
                
        except Exception as e:
            print(f"[VerifiedVirtualFile] ❌ Erro: {e}")
            import traceback
            traceback.print_exc()
            return False
    
    def _calculate_file_hash(self, file_path: str) -> str:
        sha256 = hashlib.sha256()
        with open(file_path, 'rb') as f:
            while chunk := f.read(8192):
                sha256.update(chunk)
        return sha256.hexdigest()
    
    def get_stats(self):
        return self.stats