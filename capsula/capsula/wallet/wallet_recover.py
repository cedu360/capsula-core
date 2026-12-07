#!/usr/bin/env python3
"""
🔐 CAPSULA WALLET RECOVER - Recupera wallet das 24 palavras (12 de carteira antiga também) e baixa arquivos
"""

import sys
from pathlib import Path

script_dir = Path(__file__).parent.resolve()
project_root = script_dir.parent
sys.path.insert(0, str(project_root))
sys.path.insert(0, str(script_dir / "wallet"))

import asyncio
import json
import hashlib
import getpass
from mnemonic import Mnemonic
from bip32 import BIP32
import click

# Importa classes da wallet
from capsula_wallet import Wallet, SessionManager


def recover_wallet_from_mnemonic(words: str, password: str = "") -> Wallet:
    """
    Recria uma wallet a partir das 24 palavras BIP-39 (ou 12, carteira antiga)
    """
    print("🔐 Recuperando wallet das palavras mnemônicas...")
    
    # Valida mnemonic
    words = words.strip().lower()
    m = Mnemonic("english")
    if not m.check(words):
        raise ValueError("Palavras inválidas ou checksum incorreto!")
    
    # Gera seed (BIP-39)
    seed = m.to_seed(words, password=password)
    
    # Deriva chaves (BIP-32) - mesma lógica do capsula_wallet
    bip32 = BIP32.from_seed(seed)
    
    # Derivação: m/44'/0'/0'/0/0 (padrão BIP-44)
    private_key = bip32.get_privkey_from_path("m/44'/0'/0'/0/0")
    public_key = bip32.get_pubkey_from_path("m/44'/0'/0'/0/0")
    
    # Cria objeto Wallet manualmente
    wallet = Wallet.__new__(Wallet)
    wallet.mnemonic = words
    wallet.seed = seed.hex()
    wallet.private_key = private_key.hex()
    wallet.public_key = public_key.hex()
    wallet.address = f"CAPS{hashlib.sha256(public_key).hexdigest()[:20].upper()}"
    wallet.fingerprint = hashlib.sha256(public_key).hexdigest()[:8]
    wallet.bid_counter = 0
    
    print(f"✅ Wallet recuperada!")
    print(f"   Fingerprint: {wallet.fingerprint}")
    print(f"   Endereço: {wallet.address}")
    
    return wallet


@click.group()
def cli():
    """🔐 Recuperação de Wallet Capsula"""
    pass


@cli.command()
def recover():
    """🔄 Recupera wallet das 24 palavras (12 de carteira antiga também)"""
    print("=" * 60)
    print("🔐 RECUPERAÇÃO DE WALLET CAPSULA")
    print("=" * 60)
    print("\nDigite as 24 palavras separadas por espaço (12, se a carteira for antiga):")
    
    try:
        words = input("> ").strip()
        
        if len(words.split()) not in (12, 24):
            print("❌ Erro: a frase tem 24 palavras (ou 12, em carteira antiga)!")
            return
        
        # Pergunta senha opcional (BIP-39 passphrase)
        print("\nSenha adicional (BIP-39 passphrase) - deixe em branco se não tiver:")
        password = getpass.getpass("> ")
        
        # Recupera
        wallet = recover_wallet_from_mnemonic(words, password)
        
        # Confirma fingerprint
        print(f"\n⚠️  Confirmação: A wallet gerada tem fingerprint {wallet.fingerprint}")
        print(f"   Isso corresponde aos arquivos em shards/wallet_{wallet.fingerprint}/?")
        confirm = input("Continuar e salvar? (s/n): ").lower()
        
        if confirm != 's':
            print("❌ Cancelado")
            return
        
        # Salva wallet
        filename = f"wallet_{wallet.fingerprint}.json"
        filepath = project_root / filename
        
        # Cria estrutura igual ao Wallet.save()
        data = {
            "mnemonic": wallet.mnemonic,
            "seed": wallet.seed,
            "private_key": wallet.private_key,
            "public_key": wallet.public_key,
            "address": wallet.address,
            "fingerprint": wallet.fingerprint,
            "bid_counter": 0,
            "version": "1.0"
        }
        
        with open(filepath, 'w') as f:
            json.dump(data, f, indent=2)
        
        print(f"\n✅ Wallet salva em: {filepath}")
        print(f"\n💡 Agora você pode usar:")
        print(f"   python capsula_bridge.py list --wallet ./{filename}")
        print(f"   python capsula_bridge.py download 9 --output ./file --wallet ./{filename} --bootstrap ...")
        
    except Exception as e:
        print(f"\n❌ Erro: {e}")
        import traceback
        traceback.print_exc()


@cli.command()
@click.argument('bid')
@click.option('--words', prompt="Digite as 24 palavras (ou 12)", help="Palavras mnemônicas")
@click.option('--output', '-o', required=True, help="Arquivo de saída")
@click.option('--bootstrap', '-b', default='127.0.0.1:9333', help="Peer bootstrap")
def download_bid(bid, words, output, bootstrap):
    """⬇️  Download direto usando as palavras (sem salvar wallet)"""
    try:
        # Recupera wallet temporária
        wallet = recover_wallet_from_mnemonic(words)
        
        # Importa e usa o CapsulaNodeWithWallet do script anterior
        sys.path.insert(0, str(script_dir))
        from capsula_bridge import CapsulaNodeWithWallet
        
        async def _dl():
            node = CapsulaNodeWithWallet(wallet_path=None, mode="light", port=9335)
            # Injeção manual da wallet recuperada
            node.wallet = wallet
            node.wallet_fp = wallet.fingerprint
            
            ip, p = bootstrap.split(':')
            await node.start(bootstrap_peers=[(ip, int(p))])
            
            try:
                await node.download_file(bid, output)
            finally:
                node.stop()
        
        asyncio.run(_dl())
        
    except Exception as e:
        print(f"\n❌ Erro: {e}")


if __name__ == '__main__':
    cli()