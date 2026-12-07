#!/usr/bin/env python3
"""
Inspector de arquivos (CORREÇÃO - Path robusto)
"""
import struct
import sys
import os

current_dir = os.path.dirname(os.path.abspath(__file__))
parent_dir = os.path.dirname(current_dir)
sys.path.insert(0, parent_dir)

def inspect(file_path: str):
    if not os.path.exists(file_path):
        print(f"❌ Arquivo não encontrado: {file_path}")
        return
        
    with open(file_path, 'rb') as f:
        data = f.read()
    
    if len(data) < 4:
        print("❌ Arquivo muito pequeno")
        return
    
    magic = data[:4]
    print(f"Magic: {magic}")
    print(f"Tamanho total: {len(data)} bytes")
    
    if magic == b'CAPS':
        print("Tipo: Público (CAPS)")
    elif magic == b'CAPX':
        print("Tipo: Identity-Bound Privado (CAPX)")
        if len(data) >= 33:
            print(f"Salt: {data[17:33].hex()}")
    elif magic == b'SHARD':
        print("Tipo: Fragmento Bifrost")
        try:
            from network.capsula_bifrost import RainbowShard
            shard = RainbowShard.from_bytes(data)
            print(f"   Cor: {shard.color.name}")
            print(f"   Origem: Reino {shard.source_reino}")
            print(f"   Destino: Reino {shard.target_reino}")
        except Exception as e:
            print(f"   Erro ao ler shard: {e}")
    elif magic == b'BLOCK':
        print("Tipo: Bloco da ledger")
        try:
            from storage.capsula_block import CapsBlock
            block = CapsBlock.deserialize(data)
            print(f"   Índice: {block.header.index}")
            print(f"   Hash: {block.hash[:16]}...")
            print(f"   Entradas: {len(block.index_entries)}")
        except Exception as e:
            print(f"   Erro ao ler bloco: {e}")
    else:
        print("Tipo: Desconhecido")

if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser()
    parser.add_argument('file')
    args = parser.parse_args()
    inspect(args.file)