#!/usr/bin/env python3
"""
📁 VIRTUAL FILE - Base para streaming
"""

try:
    from .file_mapper import FileManifest
except ImportError:
    from file_mapper import FileManifest

from typing import Any
from abc import ABC, abstractmethod


class AsyncVirtualFile(ABC):
    def __init__(self, manifest: FileManifest, loader: Any):
        self.manifest = manifest
        self.loader = loader
        self.position = 0
        self.closed = False
        self._cache: dict = {}
    
    async def seek(self, position: int) -> None:
        if position < 0:
            position = 0
        if position > self.manifest.total_size:
            position = self.manifest.total_size
        self.position = position
        print(f"[VirtualFile] ➡️  Seek para posição {position}")
    
    async def tell(self) -> int:
        return self.position
    
    @abstractmethod
    async def read(self, size: int = -1) -> bytes:
        pass
    
    def close(self) -> None:
        self.closed = True
        self._cache.clear()
    
    def __enter__(self):
        return self
    
    def __exit__(self, exc_type, exc_val, exc_tb):
        self.close()
