#!/usr/bin/env python3
"""
Primitivos criptográficos e derivação de chaves
"""
import hashlib
import secrets
from typing import Optional

class IdentityDerivation:
    """Derivação de identidade para HTRFS Identity-Bound"""
    
    @staticmethod
    def derive_htrfs_key(private_key: str) -> str:
        """Deriva chave específica para HTRFS (não expõe PK crua)"""
        return hashlib.sha256(f"htrfs:{private_key}".encode()).hexdigest()
    
    @staticmethod
    def derive_wallet_seed(private_key: str, block_idx: int, file_salt: bytes) -> bytes:
        """Seed determinística para o cubo mágico"""
        material = f"{private_key}:{block_idx}:{file_salt.hex()}"
        return hashlib.sha256(material.encode()).digest()
    
    @staticmethod
    def derive_address(public_key_hash: str) -> str:
        """Gera endereço CAPS"""
        return "CAPS" + public_key_hash[:20]

class ChromaticKey:
    """Chaves cromáticas para Bifrost (Prisma)"""
    
    @staticmethod
    def derive(color_name: str, sequence: int, wallet_key: Optional[str] = None) -> bytes:
        """Deriva chave para cada cor do espectro"""
        base = f"bifrost:{color_name}:{sequence}"
        if wallet_key:
            base += f":{wallet_key}"
        return hashlib.sha256(base.encode()).digest()
    
    @staticmethod
    def bifrost_salt(origin: int, destiny: int) -> bytes:
        """Salt único para travessia da ponte"""
        return hashlib.sha256(f"bifrost_bridge:{origin}:{destiny}:{secrets.token_hex(8)}".encode()).digest()[:16]