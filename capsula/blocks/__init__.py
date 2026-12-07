#!/usr/bin/env python3
"""
📦 CAPSULA BLOCKS - Storage aglomerado e cego
Shards de múltiplos usuários em blocos públicos
"""

from .block import Block, ShardEntry
from .manager import BlockManager
from .node import CapsulaNode, Node

__all__ = [
    "Block",
    "ShardEntry",
    "BlockManager",
    "CapsulaNode",
    "Node",
]