"""
Capsula Core
Motor HTRFS + Cubo Reativo + Mapa 9 Reinos

Este pacote contém apenas o núcleo lógico do sistema.
Sem I/O, sem CLI, sem rede.
"""

from .capsula_engine import CapsulaEngine, Mapa9Reinos
from .reactive_cube import ReactiveCube

from .capsula_formats import MagicBytes, BlockFormat
from .capsula_crypto import ChromaticKey, IdentityDerivation

__all__ = [
    'CapsulaEngine',
    'ReactiveCube',
    'Mapa9Reinos',
    'MagicBytes',
    'BlockFormat',
    'ChromaticKey',
    'IdentityDerivation',
]