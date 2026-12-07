#!/usr/bin/env python3
"""
Verificação de propriedade (CORRIGIDO - Path robusto)
"""
import sys
import os

# CORREÇÃO: Path absoluto robusto
current_dir = os.path.dirname(os.path.abspath(__file__))
parent_dir = os.path.dirname(current_dir)
sys.path.insert(0, parent_dir)

from core.capsula_cm_engine import CapsulaCMEngine

def verify_ownership(capfile: str, wallet_key: str = None) -> bool:
    try:
        with open(capfile, 'rb') as f:
            data = f.read()
        
        if len(data) < 4:
            print("❌ Arquivo muito pequeno")
            return False
            
        engine = CapsulaCMEngine(wallet_key)
        return engine.verify_ownership(data)
    except Exception as e:
        print(f"❌ Erro: {e}")
        return False

if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser()
    parser.add_argument('file')
    parser.add_argument('--key', help='Chave para verificação')
    args = parser.parse_args()
    
    result = verify_ownership(args.file, args.key)
    print("✅ É proprietário (chave compatível)" if result else "❌ Não é proprietário ou arquivo não é privado")