"""
Camada de rede e comunicação entre reinos
"""

from .capsula_node import ReinoNode
from .capsula_bifrost import BifrostBridge, RainbowShard, HeimdallSentry
from .capsula_sync import SyncProtocol

# 🔹 Full Node P2P (novo, opcional)
from .full_node import FullNode, PeerConnection

# Alias para compatibilidade
Peer = PeerConnection

__all__ = [
    'ReinoNode',
    'BifrostBridge',
    'RainbowShard',
    'HeimdallSentry',
    'SyncProtocol',
    'FullNode',
    'Peer'  # Agora funciona!
]