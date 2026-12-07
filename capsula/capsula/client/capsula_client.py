#!/usr/bin/env python3
"""
Cliente - Aceita path da carteira como parâmetro
"""
import os

from capsula.core.capsula_cm_engine import CapsulaCMEngine
from capsula.storage.capsula_ledger import CapsulaLedger
from capsula.wallet.capsula_wallet import Wallet

class CapsulaClient:
    def __init__(self, wallet_path: str = 'wallet.json'):
        self.wallet_path = wallet_path
        self.wallet = None
        self.engine = None
        self.ledger = CapsulaLedger()
        
        if wallet_path and os.path.exists(wallet_path):
            self._load_wallet()
    
    def _load_wallet(self):
        """Carrega carteira especificada no construtor"""
        self.wallet = Wallet.load(self.wallet_path)
        print(f"💼 Carteira: {self.wallet.address[:20]}... ({os.path.basename(self.wallet_path)})")
    
    def compress_file(self, filepath: str, private: bool = False):
        """Compacta arquivo com tratamento de erros detalhado"""
        if not os.path.exists(filepath):
            return False, f"Arquivo não encontrado: {os.path.abspath(filepath)}"
        
        key = self.wallet.htrfs_key if (private and self.wallet) else None
        self.engine = CapsulaCMEngine(key)

        ok, msg, h, data, salt, _moves = self.engine.compress(filepath, use_identity=private
)
        
        if ok:
            ext = "capx" if private else "caps"
            fname = f"{h[:8]}.{ext}"
            with open(fname, 'wb') as f:
                f.write(data)
            abs_path = os.path.abspath(fname)
            return True, f"{msg}\n   💾 Salvo: {abs_path}"
        return False, msg
    
    def decompress_file(self, capfile: str, output: str):
        """Descompacta com verificação de identidade"""
        if not os.path.exists(capfile):
            return False, f"Arquivo não encontrado: {os.path.abspath(capfile)}"
        
        with open(capfile, 'rb') as f:
            data = f.read()
        
        is_private = data[:4] in (b'CAPX', b'CCX1')

        if is_private and not self.wallet:
            print("⚠️  AVISO: Arquivo é privado mas nenhuma carteira carregada")
            print("   Tentativa de descompressão provavelmente resultará em lixo...")

        key = self.wallet.htrfs_key if (is_private and self.wallet) else None
        self.engine = CapsulaCMEngine(key)

        return self.engine.decompress(data, output)