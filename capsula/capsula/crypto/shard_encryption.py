#!/usr/bin/env python3
"""
🔐 Criptografia de Shards - Fase 5
AES-256-GCM com chaves derivadas da wallet (BIP-39)
"""

import os
import hashlib
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.kdf.pbkdf2 import PBKDF2HMAC


class ShardEncryption:
    """
    Criptografa/descriptografa shards individuais.
    Cada shard tem sua própria chave derivada do hash do conteúdo + seed da wallet.
    """
    
    SALT_PREFIX = b"CAPSULA_SHARD_v1"
    NONCE_SIZE = 12
    TAG_SIZE = 16
    
    @classmethod
    def derive_key(cls, wallet_seed: str, shard_hash: str) -> bytes:
        """
        Deriva chave AES-256 de 32 bytes a partir da seed da wallet + hash do shard.
        """
        # Combina seed da wallet com hash do shard para criar chave única por shard
        kdf = PBKDF2HMAC(
            algorithm=hashes.SHA256(),
            length=32,
            salt=cls.SALT_PREFIX + shard_hash.encode(),
            iterations=100000,
        )
        key = kdf.derive(wallet_seed.encode())
        return key
    
    @classmethod
    def encrypt_shard(cls, shard_data: bytes, wallet_seed: str, shard_hash: str) -> bytes:
        """
        Criptografa shard com AES-256-GCM.
        Retorna: [nonce(12)][ciphertext][tag(16)] concatenados
        """
        key = cls.derive_key(wallet_seed, shard_hash)
        aesgcm = AESGCM(key)
        nonce = os.urandom(cls.NONCE_SIZE)
        
        ciphertext = aesgcm.encrypt(nonce, shard_data, None)
        # ciphertext já inclui o tag no final (AESGCM do cryptography)
        return nonce + ciphertext
    
    @classmethod
    def decrypt_shard(cls, encrypted_data: bytes, wallet_seed: str, shard_hash: str) -> bytes:
        """
        Descriptografa shard.
        encrypted_data = nonce + ciphertext + tag
        """
        if len(encrypted_data) < cls.NONCE_SIZE + cls.TAG_SIZE:
            raise ValueError("Dados criptografados muito curtos")
        
        nonce = encrypted_data[:cls.NONCE_SIZE]
        ciphertext = encrypted_data[cls.NONCE_SIZE:]
        
        key = cls.derive_key(wallet_seed, shard_hash)
        aesgcm = AESGCM(key)
        
        try:
            plaintext = aesgcm.decrypt(nonce, ciphertext, None)
            return plaintext
        except Exception as e:
            raise PermissionError(f"Falha ao descriptografar shard - chave incorreta ou dados corrompidos: {e}")


class AccessControl:
    """
    Controle de Acesso para arquivos privados.
    Gerencia ACL (Access Control List) no manifesto.
    """
    
    PUBLIC = "public"
    PRIVATE = "private"
    
    def __init__(self, access_type: str = PUBLIC, owner_address: str = None, 
                 allowed_wallets: list = None):
        self.type = access_type
        self.owner = owner_address
        self.allowed_wallets = set(allowed_wallets or [])
        if owner_address:
            self.allowed_wallets.add(owner_address)  # Dono sempre tem acesso
    
    def can_access(self, wallet_address: str) -> bool:
        """Verifica se wallet tem permissão"""
        if self.type == self.PUBLIC:
            return True
        return wallet_address in self.allowed_wallets
    
    def to_dict(self) -> dict:
        return {
            "type": self.type,
            "owner": self.owner,
            "allowed_wallets": list(self.allowed_wallets)
        }
    
    @classmethod
    def from_dict(cls, data: dict) -> 'AccessControl':
        return cls(
            access_type=data.get("type", cls.PUBLIC),
            owner_address=data.get("owner"),
            allowed_wallets=data.get("allowed_wallets", [])
        )