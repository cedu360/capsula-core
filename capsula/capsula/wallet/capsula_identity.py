#!/usr/bin/env python3
"""
Gerenciamento de identidades múltiplas (sub-reinos pessoais)
"""
from typing import Dict

class IdentityManager:
    def __init__(self):
        self.identities: Dict[str, 'Wallet'] = {}
    
    def create_identity(self, name: str):
        from .capsula_wallet import Wallet
        w = Wallet()
        self.identities[name] = w
        return w
    
    def get_htrfs_key(self, name: str) -> str:
        if name in self.identities:
            return self.identities[name].htrfs_key
        return None