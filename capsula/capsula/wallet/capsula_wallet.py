#!/usr/bin/env python3
"""
💼 Carteira Capsula com BIP-39 Oficial (mnemonic)
Requer: pip install mnemonic
"""
import json
import hashlib
import os
from typing import Optional

try:
    from mnemonic import Mnemonic
except ImportError:
    print("❌ Instale: pip install mnemonic")
    raise

FORCA_PADRAO = 256   # bits de entropia de uma carteira nova (24 palavras)


class Wallet:
    def __init__(self, mnemonic: Optional[str] = None, passphrase: str = "", 
                 load_from_file: bool = False):
        """
        Inicializa carteira BIP-39 padrão.
        
        Args:
            mnemonic: 24 palavras (12 ainda entram, para carteiras de teste
                antigas). Se None, gera uma nova com 24 palavras.
            passphrase: Senha extra (13ª palavra opcional)
            load_from_file: Flag para indicar carregamento de arquivo
        """
        self.mnemo = Mnemonic("english")
        self.passphrase = passphrase
        
        if mnemonic is None:
            # 256 bits = 24 palavras: o mesmo que o navegador (chaves.js, gerar())
            # e os apps. 12 palavras (128 bits) só se aceitam na importação.
            self.mnemonic = self.mnemo.generate(strength=FORCA_PADRAO)
            self._is_new = True
        else:
            # Valida se é mnemonic válido
            mnemonic = mnemonic.strip().lower()
            if not self.mnemo.check(mnemonic):
                raise ValueError("Mnemonic inválido (checksum falhou)")
            self.mnemonic = mnemonic
            self._is_new = False
            
        # Derivação BIP-39 oficial: PBKDF2-HMAC-SHA512 (2048 iterações)
        self.seed = self.mnemo.to_seed(self.mnemonic, passphrase)
        
        # LEGADO (ver LEGADO.md): private_key/public_hash NÃO são a chave de
        # assinatura (essa é _auth_seed, abaixo). Ficam porque código antigo lê.
        self.private_key = hashlib.sha256(self.seed).hexdigest()
        self.public_hash = hashlib.sha256(self.private_key.encode()).hexdigest()

        # Chave que cifra arquivos (HTRFS), em uso. Também não é a de assinatura.
        self.htrfs_key = hashlib.sha256(
            b"capsula_htrfs_v1:" + self.seed
        ).hexdigest()

        # Chave de AUTENTICAÇÃO (assinatura da Capsula), domínio separado do HTRFS.
        # Assina as requisições no navegador: a seed nunca sai do cliente.
        self._auth_seed = hashlib.sha256(b"capsula_auth_v1:" + self.seed).digest()

        # O endereço vem da chave PÚBLICA de autenticação (ver wallet/endereco.py):
        # é o que permite a um nó conferir uma assinatura sem conhecer a seed.
        from capsula.wallet.endereco import endereco_de_chave
        self.address, self.fingerprint = endereco_de_chave(bytes.fromhex(self.auth_public_key))

        self.bid_counter = 0

    # ------------------------------------------------------------------
    # Autenticação challenge-response (seed nunca sai do dispositivo)
    # ------------------------------------------------------------------

    def _auth_signing_key(self):
        # assinatura da Capsula sem contador: a mesma semente assina em qualquer lugar
        from capsula.crypto.capsula_assinatura import SigningKey
        return SigningKey(self._auth_seed)

    @property
    def auth_public_key(self) -> str:
        """Chave pública de autenticação (hex). Pode ser publicada."""
        return self._auth_signing_key().verify_key.encode().hex()

    def sign_auth_challenge(self, challenge: str) -> str:
        """Assina um desafio do servidor. Retorna assinatura hex."""
        return self._auth_signing_key().sign(challenge.encode("utf-8")).signature.hex()

    def get_next_bid(self) -> int:
        """Incrementa e retorna próximo BID"""
        self.bid_counter += 1
        return self.bid_counter
    
    def get_bid_path(self, bid: int) -> str:
        """Path para shards de um BID específico"""
        return f"shards/wallet_{self.fingerprint}/bid_{bid:06d}"
    
    def get_shards_base_path(self) -> str:
        """Path base da carteira"""
        return f"shards/wallet_{self.fingerprint}"
    
    def save(self, path: str = "wallet.json"):
        """Salva carteira (mnemonic + metadados)"""
        data = {
            "mnemonic": self.mnemonic,
            "passphrase": bool(self.passphrase),  # Só indica se tem, não salva a senha!
            "address": self.address,
            "fingerprint": self.fingerprint,
            "bid_counter": self.bid_counter,
            "version": "bip39-v1",
            "word_count": len(self.mnemonic.split())
        }
        with open(path, 'w') as f:
            json.dump(data, f, indent=2)
            
        # Também salva arquivo .seed para backup explícito
        seed_path = path.replace('.json', '.seed')
        with open(seed_path, 'w') as f:
            f.write(f"# CAPSULA BIP-39 SEED\n")
            f.write(f"# NUNCA COMPARTILHE ESTAS PALAVRAS\n")
            f.write(f"# Data: {__import__('datetime').datetime.now().isoformat()}\n")
            f.write(f"# Endereço: {self.address}\n\n")
            f.write(self.mnemonic + "\n")
            
        return seed_path
    
    @classmethod
    def load(cls, path: str = "wallet.json") -> 'Wallet':
        """Carrega carteira de arquivo"""
        with open(path) as f:
            data = json.load(f)
            
        if "mnemonic" not in data:
            raise ValueError("Arquivo antigo (pré-BIP39). Use recover-seed para migrar.")
            
        # Recria com mesma seed
        w = cls(mnemonic=data["mnemonic"])
        w.bid_counter = data.get("bid_counter", 0)
        w.fingerprint = data.get("fingerprint", w.fingerprint)
        return w
    
    @classmethod
    def from_seed(cls, mnemonic: str, passphrase: str = "") -> 'Wallet':
        """Recupera carteira a partir das palavras (BIP-39 universal)"""
        return cls(mnemonic=mnemonic, passphrase=passphrase)
    
    def validate_seed(self) -> bool:
        """Valida checksum das palavras"""
        return self.mnemo.check(self.mnemonic)
    
    def get_seed_words(self) -> list:
        """Retorna lista das palavras"""
        return self.mnemonic.split()


class SessionManager:
    """
    Gerencia sessão ativa entre comandos CLI (persistência em arquivo)
    """
    SESSION_FILE = ".capsula_session"
    
    @classmethod
    def get_active_wallet(cls) -> Optional[str]:
        """Retorna path da carteira ativa"""
        if os.path.exists(cls.SESSION_FILE):
            with open(cls.SESSION_FILE) as f:
                path = f.read().strip()
                if os.path.exists(path):
                    return path
                else:
                    # Arquivo foi deletado, limpa sessão
                    cls.clear_session()
        return None
    
    @classmethod
    def set_active_wallet(cls, wallet_path: str):
        """Define carteira ativa (persiste entre comandos)"""
        abs_path = os.path.abspath(wallet_path)
        with open(cls.SESSION_FILE, 'w') as f:
            f.write(abs_path)
        # Define também variável de ambiente para subprocessos
        os.environ["CAPSULA_WALLET"] = abs_path
    
    @classmethod
    def clear_session(cls):
        """Logout - remove sessão"""
        if os.path.exists(cls.SESSION_FILE):
            os.remove(cls.SESSION_FILE)
        if "CAPSULA_WALLET" in os.environ:
            del os.environ["CAPSULA_WALLET"]
    
    @classmethod
    def require_wallet(cls, wallet_arg: Optional[str] = None) -> str:
        """
        Determina qual carteira usar:
        1. Argumento --wallet explícito
        2. Variável de ambiente CAPSULA_WALLET
        3. Arquivo de sessão salvo
        4. Padrão wallet.json se existir
        5. Erro se não encontrar
        """
        # 1. Argumento CLI tem prioridade máxima
        if wallet_arg:
            if not os.path.exists(wallet_arg):
                raise FileNotFoundError(f"Carteira não encontrada: {wallet_arg}")
            cls.set_active_wallet(wallet_arg)
            return wallet_arg
            
        # 2. Variável de ambiente (para scripts/automação)
        env_wallet = os.environ.get("CAPSULA_WALLET")
        if env_wallet and os.path.exists(env_wallet):
            return env_wallet
            
        # 3. Sessão salva em arquivo
        session = cls.get_active_wallet()
        if session:
            return session
            
        # 4. Padrão
        if os.path.exists("wallet.json"):
            return "wallet.json"
            
        # 5. Falha
        raise RuntimeError(
            "Nenhuma carteira ativa.\n"
            "Use: capsula login <arquivo>  ou  export CAPSULA_WALLET=<arquivo>\n"
            "Ou: capsula create / capsula recover-seed"
        )