#!/usr/bin/env python3
"""
📁 FILE MAPPER - Fase 4 Streaming
Mapeia arquivo em shards e gerencia metadados
"""

import json
import hashlib
from dataclasses import dataclass, asdict
from typing import List, Optional, Dict


@dataclass
class ShardInfo:
    """Metadados de um shard"""
    index: int           # Índice do shard (0, 1, 2...)
    shard_hash: str      # Hash SHA256 do conteúdo
    offset: int          # Posição no arquivo original (bytes)
    size: int            # Tamanho deste shard (bytes)
    # Opcional: lista de peers que têm este shard
    peer_locations: List[str] = None
    
    def to_dict(self):
        return asdict(self)
    
    @classmethod
    def from_dict(cls, data):
        return cls(**data)


class FileManifest:
    """Manifesto completo de um arquivo distribuído"""
    
    def __init__(self, file_hash: str, filename: str, total_size: int, 
                 shard_size: int, shards: List[ShardInfo]):
        self.file_hash = file_hash      # Hash do arquivo completo
        self.filename = filename        # Nome original
        self.total_size = total_size    # Tamanho total em bytes
        self.shard_size = shard_size    # Tamanho padrão de cada shard
        self.shards = shards            # Lista de ShardInfo
        
        # Índice para busca rápida por offset
        self._build_index()
    
    def _build_index(self):
        """Constrói índice de offset -> shard para busca O(1)"""
        self._offset_index = {}
        for shard in self.shards:
            # Mapeia range de offsets deste shard
            self._offset_index[shard.offset] = shard
    
    def get_shard_at_offset(self, offset: int) -> Optional[ShardInfo]:
        """
        Retorna qual shard contém o byte no offset especificado.
        
        Args:
            offset: Posição no arquivo (0-based)
            
        Returns:
            ShardInfo ou None se offset inválido
        """
        if offset < 0 or offset >= self.total_size:
            return None
        
        # Busca binária ou linear (shards são ordenados por offset)
        for shard in self.shards:
            if shard.offset <= offset < (shard.offset + shard.size):
                return shard
        
        return None
    
    def get_shard_by_index(self, index: int) -> Optional[ShardInfo]:
        """Retorna shard pelo índice numérico"""
        if 0 <= index < len(self.shards):
            return self.shards[index]
        return None
    
    def get_peers_for_shard(self, index: int) -> List[str]:
        """Retorna lista de node_ids que têm este shard"""
        shard = self.get_shard_by_index(index)
        if shard and shard.peer_locations:
            return shard.peer_locations
        return []
    
    def to_json(self) -> str:
        """Serializa para JSON"""
        data = {
            "file_hash": self.file_hash,
            "filename": self.filename,
            "total_size": self.total_size,
            "shard_size": self.shard_size,
            "shards": [s.to_dict() for s in self.shards],
            "version": "1.0"
        }
        return json.dumps(data, indent=2)
    
    @classmethod
    def from_json(cls, json_str: str) -> 'FileManifest':
        """Deserializa de JSON"""
        data = json.loads(json_str)
        shards = [ShardInfo.from_dict(s) for s in data["shards"]]
        return cls(
            file_hash=data["file_hash"],
            filename=data["filename"],
            total_size=data["total_size"],
            shard_size=data["shard_size"],
            shards=shards
        )
    
    @classmethod
    def create_from_data(cls, data: bytes, file_hash: str = None, 
                        filename: str = "unknown", shard_size: int = 65536) -> 'FileManifest':
        """
        Cria manifesto a partir de dados brutos (bytes).
        
        Args:
            data: Conteúdo do arquivo
            file_hash: Hash do arquivo (se None, calcula SHA256)
            filename: Nome do arquivo
            shard_size: Tamanho de cada shard (padrão 64KB)
            
        Returns:
            FileManifest configurado
        """
        if file_hash is None:
            file_hash = hashlib.sha256(data).hexdigest()
        
        total_size = len(data)
        shards = []
        
        # Divide em shards
        for i in range(0, total_size, shard_size):
            chunk = data[i:i+shard_size]
            shard_hash = hashlib.sha256(chunk).hexdigest()
            
            shard = ShardInfo(
                index=len(shards),
                shard_hash=shard_hash,
                offset=i,
                size=len(chunk),
                peer_locations=[]  # Será preenchido pela rede
            )
            shards.append(shard)
        
        return cls(
            file_hash=file_hash,
            filename=filename,
            total_size=total_size,
            shard_size=shard_size,
            shards=shards
        )
    
    def __repr__(self):
        return f"FileManifest({self.filename}, {self.total_size} bytes, {len(self.shards)} shards)"


# Alias para compatibilidade
FileMapper = FileManifest