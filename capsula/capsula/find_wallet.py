#!/usr/bin/env python3
"""
🔍 CAPSULA WALLET FINDER - Encontra qual wallet corresponde ao fingerprint
"""

import sys
from pathlib import Path

script_dir = Path(__file__).parent.resolve()
project_root = script_dir.parent
sys.path.insert(0, str(project_root))
sys.path.insert(0, str(script_dir / "wallet"))

from capsula_wallet import Wallet

def find_all_wallets():
    """Procura por todas as wallets no projeto"""
    wallets = []
    search_paths = [
        project_root,           # mvp/capsula/
        project_root / "capsula", 
        Path.home(),
    ]
    
    for path in search_paths:
        if not path.exists():
            continue
        for pattern in ['*.wallet', 'wallet*.json', '*.seed', 'backup.*']:
            wallets.extend(path.glob(pattern))
    
    # Remove duplicados
    seen = set()
    unique = []
    for w in wallets:
        if w.name not in seen:
            seen.add(w.name)
            unique.append(w)
    return unique

def main():
    target_fp = "d05655fd"
    
    print("=" * 60)
    print("🔍 PROCURANDO WALLET COM FINGERPRINT:", target_fp)
    print("=" * 60)
    
    wallets = find_all_wallets()
    
    if not wallets:
        print("❌ Nenhuma wallet encontrada no sistema!")
        return
    
    print(f"\n📂 Testando {len(wallets)} wallet(s)...\n")
    
    found = None
    
    for i, wallet_path in enumerate(wallets, 1):
        try:
            print(f"{i}. Testando: {wallet_path.name} ({wallet_path.parent})")
            
            # Tenta carregar
            wallet = Wallet.load(str(wallet_path))
            fp = wallet.fingerprint
            
            print(f"   └─ Fingerprint: {fp}", end="")
            
            if fp.startswith(target_fp) or target_fp in fp:
                print(" ✅ MATCH!")
                found = wallet_path
            else:
                print(" ❌")
                
        except Exception as e:
            print(f"   └─ Erro: {e}")
    
    print("\n" + "=" * 60)
    
    if found:
        print("✅ WALLET ENCONTRADA!")
        print(f"   Arquivo: {found}")
        print(f"   Caminho: {found.absolute()}")
        print(f"\n💡 Para usar no download:")
        print(f"   python capsula_bridge.py download 9 --output ./file --bootstrap 127.0.0.1:9333 --wallet {found.relative_to(script_dir)}")
    else:
        print("❌ NENHUMA WALLET CORRESPONDE AO FINGERPRINT d05655fd")
        print("\n📋 Arquivos na pasta shards/wallet_d05655fd/ estão:")
        print("   🔒 TRANCADOS (irrecuperáveis sem a wallet correta)")
        print("\n💡 Soluções:")
        print("   1. Procurar backups da wallet d05655fd em outros lugares")
        print("   2. Verificar se há seed phrase (mnemonic) salva")
        print("   3. Os arquivos são perdidos permanentemente (segurança)")
        
        # Lista arquivos na pasta para provar que existem mas estão inacessíveis
        shards_dir = project_root / "shards" / f"wallet_{target_fp}"
        if shards_dir.exists():
            bids = [d.name for d in shards_dir.iterdir() if d.is_dir()]
            print(f"\n📦 Arquivos inacessíveis ({len(bids)}):")
            for bid in sorted(bids):
                print(f"   - {bid}: conteúdo criptografado")

if __name__ == "__main__":
    main()