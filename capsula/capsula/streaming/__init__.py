#!/usr/bin/env python3
"""
🌊 CAPSULA STREAMING - Fases 4 e 5
"""

from .file_mapper import FileManifest, ShardInfo
from .shard_locator import ShardLocator
from .lazy_loader import LazyLoader
from .virtual_file import AsyncVirtualFile

# Fase 5 - Novos imports
from .accessible_file import (
    PublicFile, 
    PrivateFile, 
    AccessibleFile,
    CapsulaWallet,
    AccessControl
)
from ..crypto.shard_encryption import ShardEncryption
from ..crypto.manifest_signer import ManifestSigner
from .reactive_loader import ReactiveShardLoader
from .verified_streaming import VerifiedVirtualFile


__all__ = [
    # Fase 4
    'FileManifest',
    'ShardInfo',
    'ShardLocator',
    'LazyLoader',
    'AsyncVirtualFile',
    # Fase 5
    'PublicFile',
    'PrivateFile',
    'AccessibleFile',
    'CapsulaWallet',
    'AccessControl',
    'ShardEncryption',
    'ManifestSigner',
    'ReactiveShardLoader',
    'VerifiedVirtualFile'
]