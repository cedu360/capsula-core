#!/usr/bin/env python3
"""
HTRFS v4.1 - MAPA ZSTD COMPRESSÃO
2MB dados → 6.5MB mapa → ZSTD → ?
"""
# --- bootstrap: permite rodar de qualquer lugar (o pacote vive em <repo>/capsula) ---
import sys as _sys, pathlib as _p
_sys.path.insert(0, str(_p.Path(__file__).resolve().parents[2] / 'capsula'))
# --- fim do bootstrap ---


import hashlib
import pickle
import zstandard as zstd
import os

class HTRFS_v4_Zstd:
    def __init__(self, master_key: str):
        self.key = hashlib.sha256(master_key.encode()).digest()
    
    def store_mega_file(self, data):
        perspectives = {}
        for i in range(0, len(data), 8):
            chunk = data[i:i+8]
            path_id = i // 8
            f_rot = path_id % 4
            u_rot = (path_id // 4) % 4
            rotation = path_id // 16
            path = f"F{f_rot}-U{u_rot}_R{rotation}"
            
            path_key = hashlib.sha256(path.encode()).digest()[:8]
            encrypted = bytes(a ^ b for a, b in zip(chunk, path_key))
            perspectives[path] = encrypted
        return perspectives, len(data)
    
    def compress_map(self, perspectives):
        """ZSTD no mapa - Nível 3 (padrão)"""
        mapa_raw = pickle.dumps(perspectives)
        mapa_zstd = zstd.compress(mapa_raw, level=3)
        return mapa_zstd
    
    def decompress_map(self, mapa_zstd):
        """Recupera mapa do ZSTD"""
        mapa_raw = zstd.decompress(mapa_zstd)
        return pickle.loads(mapa_raw)
    
    def retrieve_mega_file(self, perspectives):
        full_data = b''
        sorted_paths = sorted(perspectives.keys(), key=lambda p: int(p.split('R')[1]))
        for path in sorted_paths:
            chunk = perspectives[path]
            path_key = hashlib.sha256(path.encode()).digest()[:8]
            decrypted = bytes(a ^ b for a, b in zip(chunk, path_key))
            full_data += decrypted[:8]
        return full_data

def teste_zstd_mapa():
    print("🔬 HTRFS v4.1 - ZSTD MAPA 2MB")
    print("=" * 80)
    
    cubo = HTRFS_v4_Zstd("HTRFS-CAPSULA-2026")
    
    # 2MB dados (seu teste real)
    dados_2mb = b"HTRFS_TESTE_2MB_" * 262144  # 2.097.152 bytes
    print(f"📦 ARQUIVO: {len(dados_2mb)/1024/1024:.1f} MB")
    
    # 1. GERAR MAPA ORIGINAL (6.5MB)
    perspectives, _ = cubo.store_mega_file(dados_2mb)
    mapa_raw = pickle.dumps(perspectives)
    print(f"📊 MAPA BRUTO: {len(mapa_raw)/1024/1024:.1f} MB")
    
    # 2. COMPRIMIR ZSTD
    mapa_zstd = cubo.compress_map(perspectives)
    compressao_ratio = len(mapa_raw) / len(mapa_zstd)
    
    # 3. SALVAR ARQUIVOS REAIS
    with open("mapa_raw_2mb.htrfs", "wb") as f:
        f.write(mapa_raw)
    with open("mapa_zstd_2mb.htrfs", "wb") as f:
        f.write(mapa_zstd)
    
    # 4. VALIDAR RECUPERAÇÃO
    perspectives_rec = cubo.decompress_map(mapa_zstd)
    recovered = cubo.retrieve_mega_file(perspectives_rec)
    status = "✅ 100% OK" if recovered == dados_2mb else "❌ ERRO"
    
    print(f"\n🎯 RESULTADO ZSTD:")
    print(f"   Mapa bruto:     {len(mapa_raw)/1024/1024:.1f} MB")
    print(f"   Mapa ZSTD:      {len(mapa_zstd)/1024/1024:.1f} MB")
    print(f"   Compressão:     {compressao_ratio:.1f}x ({compressao_ratio*100:.0f}%)")
    print(f"   Hardware:       512 bits")
    print(f"   TOTAL HTRFS:    {len(mapa_zstd)/1024/1024 + 0.0005:.1f} MB")
    print(f"   Status:         {status}")
    print(f"\n💾 Arquivos salvos:")
    print(f"   mapa_raw_2mb.htrfs:    {os.path.getsize('mapa_raw_2mb.htrfs')/1024/1024:.1f} MB")
    print(f"   mapa_zstd_2mb.htrfs:   {os.path.getsize('mapa_zstd_2mb.htrfs')/1024/1024:.1f} MB")

if __name__ == "__main__":
    teste_zstd_mapa()