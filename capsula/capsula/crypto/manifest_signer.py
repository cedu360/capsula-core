#!/usr/bin/env python3
"""
✍️ Assinaturas Digitais de Manifestos - Fase 5
ECDSA para provar autoria e integridade do arquivo
"""

import json
import hashlib
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.exceptions import InvalidSignature


class ManifestSigner:
    """
    Assina manifestos usando ECDSA (curva secp256k1, mesma do Bitcoin).
    Permite verificar se o arquivo foi realmente publicado pelo dono da wallet.
    """
    
    CURVE = ec.SECP256K1()
    HASH_ALGO = hashes.SHA256()
    
    @classmethod
    def sign_manifest(cls, manifest_dict: dict, private_key_bytes: bytes) -> str:
        """
        Assina o manifesto e retorna assinatura em hex.
        """
        # Remove assinatura anterior se existir (para não circular)
        manifest_clean = {k: v for k, v in manifest_dict.items() if k != "signature"}
        message = json.dumps(manifest_clean, sort_keys=True).encode()
        
        # Carrega chave privada
        private_key = serialization.load_der_private_key(private_key_bytes, password=None)
        
        # Assina
        signature = private_key.sign(message, ec.ECDSA(cls.HASH_ALGO))
        return signature.hex()
    
    @classmethod
    def verify_manifest(cls, manifest_dict: dict, signature_hex: str, public_key_bytes: bytes) -> bool:
        """
        Verifica assinatura do manifesto.
        Retorna True se válida, False se inválida ou corrompida.
        """
        try:
            # Remove assinatura do dict para verificar
            manifest_clean = {k: v for k, v in manifest_dict.items() if k != "signature"}
            message = json.dumps(manifest_clean, sort_keys=True).encode()
            
            # Carrega chave pública
            public_key = serialization.load_der_public_key(public_key_bytes)
            
            # Verifica
            signature = bytes.fromhex(signature_hex)
            public_key.verify(signature, message, ec.ECDSA(cls.HASH_ALGO))
            return True
            
        except (InvalidSignature, Exception):
            return False
    
    @classmethod
    def get_wallet_address(cls, public_key_bytes: bytes) -> str:
        """
        Deriva endereço da wallet a partir da chave pública (simplificado).
        Na prática, seria hash160 + base58check (estilo Bitcoin).
        """
        # Simplificação: SHA256 da chave pública truncada
        return "0x" + hashlib.sha256(public_key_bytes).hexdigest()[:40]


# Função auxiliar para derivar chaves de assinatura da seed BIP-39
def derive_signing_keys(seed_phrase: str):
    """
    Deriva par de chaves ECDSA da seed BIP-39.
    Retorna: (private_key_bytes, public_key_bytes, address)
    """
    from cryptography.hazmat.primitives.asymmetric import ec
    from cryptography.hazmat.primitives import serialization
    
    # Usa seed para gerar chave determinística (simplificado)
    seed_hash = hashlib.sha256(seed_phrase.encode()).digest()
    
    private_key = ec.derive_private_key(
        int.from_bytes(seed_hash, 'big') % (2**256),
        ec.SECP256K1()
    )
    
    private_bytes = private_key.private_bytes(
        encoding=serialization.Encoding.DER,
        format=serialization.PrivateFormat.PKCS8,
        encryption_algorithm=serialization.NoEncryption()
    )
    
    public_bytes = private_key.public_key().public_bytes(
        encoding=serialization.Encoding.DER,
        format=serialization.PublicFormat.SubjectPublicKeyInfo
    )
    
    address = ManifestSigner.get_wallet_address(public_bytes)
    
    return private_bytes, public_bytes, address