"""
Capsula Ledger System

Armazenamento distribuído com compressão HTRFS,
Identity-Bound Storage e arquitetura dos 9 Reinos.
"""

__version__ = "13.1"
__author__ = "Carlos Eduardo Siqueira"

# Exposição controlada do núcleo
from .core.capsula_engine import CapsulaEngine, Mapa9Reinos

__all__ = [
    "CapsulaEngine",
    "Mapa9Reinos",
]