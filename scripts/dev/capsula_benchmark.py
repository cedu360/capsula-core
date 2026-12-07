#!/usr/bin/env python3
"""
🧪 CAPSULA CORE - Test Suite Completa (Raiz)
Testa: Engine → Bifrost → ZSTD → Wallet → Recover
"""
# --- bootstrap: permite rodar de qualquer lugar (o pacote vive em <repo>/capsula) ---
import sys as _sys, pathlib as _p
_sys.path.insert(0, str(_p.Path(__file__).resolve().parents[2] / 'capsula'))
# --- fim do bootstrap ---


import os
import sys
import hashlib
import tempfile
import shutil
from pathlib import Path

# Adiciona o pacote capsula ao path
sys.path.insert(0, str(Path(__file__).parent))

def print_section(title):
    print(f"\n{'='*60}")
    print(f" {title}")
    print('='*60)

def print_ok(msg):
    print(f"✅ {msg}")

def print_fail(msg):
    print(f"❌ {msg}")

def print_info(msg):
    print(f"ℹ️  {msg}")

def test_imports():
    """Testa se todos os módulos importam corretamente"""
    print_section("1️⃣  TESTE DE IMPORTS")
    try:
        from capsula.core.capsula_engine import CapsulaEngine, Mapa9Reinos
        from capsula.network.capsula_bifrost import PrismRefractor, RainbowShard, BifrostColor
        from capsula.transport import zstd_codec
        from capsula.client.capsula_cli import CapsulaClient
        print_ok("Todos os módulos importados com sucesso")
        return True
    except Exception as e:
        print_fail(f"Erro de import: {e}")
        return False

def test_engine_public():
    """Testa compressão/descompressão pública"""
    print_section("2️⃣  ENGINE PÚBLICO (Sem Wallet)")
    
    from capsula.core.capsula_engine import CapsulaEngine
    
    original_data = b"TESTE CAPSULA ENGINE " * 100
    temp_dir = tempfile.mkdtemp()
    
    try:
        input_file = os.path.join(temp_dir, "input.txt")
        caps_file = os.path.join(temp_dir, "compressed.caps")
        output_file = os.path.join(temp_dir, "output.txt")
        
        with open(input_file, "wb") as f:
            f.write(original_data)
        
        engine = CapsulaEngine()
        ok, msg = engine.compress(input_file, caps_file)
        if not ok:
            print_fail(f"Compressão falhou: {msg}")
            return False
        
        compressed_size = os.path.getsize(caps_file)
        original_size = len(original_data)
        ratio = (1 - compressed_size/original_size) * 100
        print_info(f"Compressão: {original_size}B → {compressed_size}B ({ratio:.1f}% redução)")
        
        ok, msg = engine.decompress(caps_file, output_file)
        if not ok:
            print_fail(f"Descompressão falhou: {msg}")
            return False
        
        with open(output_file, "rb") as f:
            recovered = f.read()
        
        if recovered == original_data:
            print_ok("Engine público: Compressão/Descompressão perfeita")
            return True
        else:
            print_fail("Dados não batem!")
            return False
            
    finally:
        shutil.rmtree(temp_dir)

def test_wallet_creation():
    """Testa criação de carteira"""
    print_section("3️⃣  WALLET / HTRFS")
    
    from capsula.client.capsula_cli import CapsulaClient
    
    temp_dir = tempfile.mkdtemp()
    wallet_path = os.path.join(temp_dir, "test_wallet.json")
    
    try:
        client = CapsulaClient(wallet_path=wallet_path)
        if os.path.exists(wallet_path):
            print_ok(f"Carteira criada: {client.wallet.address[:20]}...")
            return True
        else:
            print_fail("Arquivo de carteira não criado")
            return False
    finally:
        shutil.rmtree(temp_dir)

def test_bifrost_private():
    """Testa pipeline completo: Engine + Bifrost + ZSTD + Recover"""
    print_section("4️⃣  PIPELINE PRIVADO (Engine → Bifrost → ZSTD)")
    
    from capsula.core.capsula_engine import CapsulaEngine
    from capsula.network.capsula_bifrost import PrismRefractor
    from capsula.transport import zstd_codec
    from capsula.client.capsula_cli import CapsulaClient
    from capsula.tools.capsula_recover import recover_from_shards
    import json
    
    temp_dir = tempfile.mkdtemp()
    wallet_path = os.path.join(temp_dir, "wallet.json")
    bid_path = os.path.join(temp_dir, "shards", "wallet_test", "bid_000001")
    
    try:
        client = CapsulaClient(wallet_path=wallet_path)
        original_data = b"DADOS SECRETOS BIFROST " * 500
        input_file = os.path.join(temp_dir, "secret.txt")
        
        with open(input_file, "wb") as f:
            f.write(original_data)
        
        # 1. Compressão Engine
        engine = CapsulaEngine(client.wallet.htrfs_key)
        ok, _ = engine.compress(input_file, os.path.join(temp_dir, "temp.caps"))
        if not ok:
            print_fail("Falha na compressão engine")
            return False
        
        with open(os.path.join(temp_dir, "temp.caps"), "rb") as f:
            caps_data = f.read()
        
        # 2. ZSTD
        compressed = zstd_codec.compress(caps_data)
        print_info(f"ZSTD: {len(caps_data)}B → {len(compressed)}B")
        
        # 3. Bifrost
        os.makedirs(bid_path, exist_ok=True)
        prism = PrismRefractor(client.wallet.htrfs_key)
        shards = prism.refract(compressed, source_reino=1)
        
        for i, shard in enumerate(shards):
            shard_file = os.path.join(bid_path, f"shard_{i:03d}.shard")
            with open(shard_file, "wb") as f:
                f.write(shard.to_bytes())
        
        manifest = {
            "filename": "secret.txt",
            "bid": "000001",
            "transport": "zstd",
            "shard_count": 7
        }
        with open(os.path.join(bid_path, "manifest.json"), "w") as f:
            json.dump(manifest, f)
        
        print_info(f"Shards criados: {bid_path}")
        
        # 4. Recover
        output_file = os.path.join(temp_dir, "recovered.txt")
        recover_from_shards(bid_path, output_file, client.wallet.htrfs_key)
        
        # 5. Verificação
        with open(output_file, "rb") as f:
            final_data = f.read()
        
        if final_data == original_data:
            print_ok("Pipeline privado: Reversão 100% perfeita")
            return True
        else:
            print_fail("Dados recuperados não batem!")
            return False
            
    except Exception as e:
        print_fail(f"Erro no pipeline: {e}")
        import traceback
        traceback.print_exc()
        return False
    finally:
        shutil.rmtree(temp_dir)

def test_prism_converge_diverge():
    """Teste unitário do Prism"""
    print_section("5️⃣  PRISM REFRACTOR (Unitário)")
    
    from capsula.network.capsula_bifrost import PrismRefractor
    
    try:
        original = b"TESTE PRISM " * 100
        prism = PrismRefractor(wallet_key="test_key_123")
        
        shards = prism.refract(original, source_reino=3)
        if len(shards) != 7:
            print_fail(f"Esperado 7 shards, got {len(shards)}")
            return False
        
        recovered = prism.converge(shards)
        if recovered != original:
            print_fail("Converge/Diverge falhou")
            return False
        
        print_ok("Prism: 7 shards → convergência perfeita")
        return True
        
    except Exception as e:
        print_fail(f"Erro no Prism: {e}")
        return False

def test_colors_completeness():
    """Verifica se todos os 7 arco-íris estão presentes"""
    print_section("6️⃣  INTEGRIDADE BIFROST (7 Cores)")
    
    from capsula.network.capsula_bifrost import BifrostColor, PrismRefractor
    
    data = b"RAINBOW TEST " * 50
    prism = PrismRefractor()
    shards = prism.refract(data, 1)
    
    colors = [s.color for s in shards]
    expected = list(BifrostColor)
    
    if set(colors) == set(expected):
        print_ok("Todas as 7 cores do Bifrost presentes")
        return True
    else:
        print_fail("Cores faltando!")
        return False

def main():
    print("\n" + "="*60)
    print("🧪 CAPSULA CORE - Suite de Testes Completa")
    print("="*60)
    
    tests = [
        ("Imports", test_imports),
        ("Engine Público", test_engine_public),
        ("Wallet/HTRFS", test_wallet_creation),
        ("Pipeline Privado", test_bifrost_private),
        ("Prism Unitário", test_prism_converge_diverge),
        ("Integridade Cores", test_colors_completeness),
    ]
    
    results = []
    for name, test_func in tests:
        try:
            result = test_func()
            results.append((name, result))
        except Exception as e:
            print_fail(f"EXCEÇÃO em {name}: {e}")
            results.append((name, False))
    
    # Relatório final
    print("\n" + "="*60)
    print("📊 RELATÓRIO FINAL")
    print("="*60)
    
    passed = sum(1 for _, r in results if r)
    total = len(results)
    
    for name, result in results:
        status = "✅ PASS" if result else "❌ FAIL"
        print(f"{status} - {name}")
    
    print("="*60)
    if passed == total:
        print(f"🎉 TODOS OS {total} TESTES PASSARAM!")
        print("Sistema pronto para produção.")
        return 0
    else:
        print(f"⚠️  {passed}/{total} testes passaram")
        return 1

if __name__ == "__main__":
    sys.exit(main())