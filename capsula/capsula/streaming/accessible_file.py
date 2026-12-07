#!/usr/bin/env python3
"""
📄 Arquivos Públicos e Privados - Fase 5
Classes de alto nível para criação e acesso a arquivos com controle de permissões
"""

import hashlib
import json
from typing import Optional, List
from dataclasses import dataclass

from .file_mapper import FileManifest, ShardInfo
from ..crypto.shard_encryption import ShardEncryption, AccessControl
from ..crypto.manifest_signer import ManifestSigner, derive_signing_keys


@dataclass
class CapsulaWallet:
    """Representação simplificada de wallet para Fase 5"""
    seed_phrase: str
    address: str = None
    private_key: bytes = None
    public_key: bytes = None
    
    def __post_init__(self):
        if self.address is None:
            self.private_key, self.public_key, self.address = derive_signing_keys(self.seed_phrase)
    
    def has_permission(self, manifest: FileManifest) -> bool:
        """Verifica se esta wallet pode acessar o arquivo"""
        if not hasattr(manifest, 'access_control') or manifest.access_control is None:
            return True  # Público por padrão
        return manifest.access_control.can_access(self.address)


class AccessibleFile:
    """
    Base para arquivos com controle de acesso.
    """
    
    def __init__(self, manifest: FileManifest):
        self.manifest = manifest
    
    @property
    def is_public(self) -> bool:
        if not hasattr(self.manifest, 'access_control'):
            return True
        return self.manifest.access_control.type == AccessControl.PUBLIC
    
    @property
    def is_private(self) -> bool:
        return not self.is_public


class PublicFile(AccessibleFile):
    """
    Arquivo Público: Qualquer um pode baixar e ler.
    Shards armazenados em texto puro (ou levemente ofuscados).
    """
    
    @classmethod
    def create(cls, data: bytes, filename: str, wallet: CapsulaWallet) -> 'PublicFile':
        """
        Cria arquivo público assinado pelo dono.
        """
        # Cria manifesto normal
        file_hash = hashlib.sha256(data).hexdigest()
        manifest = FileManifest.create_from_data(data, file_hash, filename)
        
        # Adiciona controle de acesso (público)
        manifest.access_control = AccessControl(
            access_type=AccessControl.PUBLIC,
            owner_address=wallet.address
        )
        
        # Adiciona informações de assinatura
        manifest.owner_address = wallet.address
        manifest.public_key = wallet.public_key.hex()
        
        # Assina manifesto
        manifest_dict = json.loads(manifest.to_json())
        manifest.signature = ManifestSigner.sign_manifest(manifest_dict, wallet.private_key)
        
        return cls(manifest)
    
    def get_shard_data(self, shard_index: int, raw_data: bytes) -> bytes:
        """
        Para arquivos públicos, retorna dados sem criptografia.
        """
        return raw_data


class PrivateFile(AccessibleFile):
    """
    Arquivo Privado: Somente wallets autorizadas podem descriptografar.
    Shards armazenados criptografados com AES-256-GCM.
    """
    
    @classmethod
    def create(cls, data: bytes, filename: str, owner_wallet: CapsulaWallet,
               allowed_wallets: Optional[List[str]] = None) -> 'PrivateFile':
        """
        Cria arquivo privado, criptografado e com ACL.
        
        Args:
            data: Conteúdo do arquivo
            filename: Nome do arquivo
            owner_wallet: Wallet do dono (quem cria)
            allowed_wallets: Lista de endereços autorizados (além do dono)
        """
        # Cria manifesto base
        file_hash = hashlib.sha256(data).hexdigest()
        manifest = FileManifest.create_from_data(data, file_hash, filename)
        
        # Configura ACL
        allowed = set(allowed_wallets or [])
        manifest.access_control = AccessControl(
            access_type=AccessControl.PRIVATE,
            owner_address=owner_wallet.address,
            allowed_wallets=list(allowed)
        )
        
        manifest.owner_address = owner_wallet.address
        manifest.public_key = owner_wallet.public_key.hex()
        
        # Assina manifesto (prova de autoria)
        manifest_dict = json.loads(manifest.to_json())
        manifest.signature = ManifestSigner.sign_manifest(manifest_dict, owner_wallet.private_key)
        
        return cls(manifest)
    
    def encrypt_shard(self, shard_data: bytes, shard_hash: str, owner_seed: str) -> bytes:
        """
        Criptografa shard antes de enviar para a rede.
        """
        return ShardEncryption.encrypt_shard(shard_data, owner_seed, shard_hash)
    
    def decrypt_shard(self, encrypted_data: bytes, shard_hash: str, user_seed: str) -> bytes:
        """
        Descriptografa shard (só funciona se usuário tiver chave correta).
        """
        return ShardEncryption.decrypt_shard(encrypted_data, user_seed, shard_hash)
    
    def verify_access(self, wallet: CapsulaWallet) -> bool:
        """Verifica se wallet pode acessar este arquivo privado"""
        return self.manifest.access_control.can_access(wallet.address)
    
    def verify_signature(self) -> bool:
        """Verifica se manifesto foi assinado pelo dono e não foi adulterado"""
        if not hasattr(self.manifest, 'signature') or not self.manifest.signature:
            return False
        
        manifest_dict = json.loads(self.manifest.to_json())
        public_key = bytes.fromhex(self.manifest.public_key)
        
        return ManifestSigner.verify_manifest(manifest_dict, self.manifest.signature, public_key)


# Monkey-patch para FileManifest suportar novos campos (compatibilidade)
def _extend_file_manifest():
    """
    Adiciona campos de Fase 5 ao FileManifest existente
    sem quebrar código antigo.
    """
    original_init = FileManifest.__init__
    
    def new_init(self, *args, **kwargs):
        original_init(self, *args, **kwargs)
        # Adiciona campos da Fase 5 com valores padrão
        self.access_control = None
        self.owner_address = None
        self.public_key = None
        self.signature = None
    
    FileManifest.__init__ = new_init
    
    # Modifica to_json para incluir novos campos se existirem
    original_to_json = FileManifest.to_json
    
    def new_to_json(self):
        data = json.loads(original_to_json(self))
        if hasattr(self, 'access_control') and self.access_control:
            data['access_control'] = self.access_control.to_dict()
        if hasattr(self, 'owner_address') and self.owner_address:
            data['owner_address'] = self.owner_address
        if hasattr(self, 'public_key') and self.public_key:
            data['public_key'] = self.public_key
        if hasattr(self, 'signature') and self.signature:
            data['signature'] = self.signature
        return json.dumps(data, indent=2)
    
    FileManifest.to_json = new_to_json
    
    # Modifica from_json para restaurar campos da Fase 5
    original_from_json = FileManifest.from_json
    
    @classmethod
    def new_from_json(cls, json_str):
        manifest = original_from_json(json_str)
        data = json.loads(json_str)
        
        if 'access_control' in data:
            manifest.access_control = AccessControl.from_dict(data['access_control'])
        if 'owner_address' in data:
            manifest.owner_address = data['owner_address']
        if 'public_key' in data:
            manifest.public_key = data['public_key']
        if 'signature' in data:
            manifest.signature = data['signature']
        
        return manifest
    
    FileManifest.from_json = new_from_json


# Aplica extensões
_extend_file_manifest()