#!/usr/bin/env python3
"""
🧪 CAPSULA CORE - Test Suite v4 (Direct File Load)
Carrega Wallet diretamente de capsula/wallet/capsula_wallet.py
"""
# --- bootstrap: permite rodar de qualquer lugar (o pacote vive em <repo>/capsula) ---
import sys as _sys, pathlib as _p
_sys.path.insert(0, str(_p.Path(__file__).resolve().parents[2] / 'capsula'))
# --- fim do bootstrap ---


import os
import sys
import tempfile
import shutil
import importlib.util
from pathlib import Path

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

def load_wallet_from_file():
    """Carrega a classe Wallet diretamente do arquivo físico"""
    possible_paths = [
        "capsula/wallet/capsula_wallet.py",
        "wallet/capsula_wallet.py", 
        "./capsula/wallet/capsula_wallet.py",
        "./wallet/capsula_wallet.py",
    ]
    
    wallet_file = None
    for path in possible_paths:
        if os.path.exists(path):
            wallet_file = path
            break
    
    if not wallet_file:
        return None
    
    try:
        spec = importlib.util.spec_from_file_location("capsula_wallet", wallet_file)
        module = importlib.util.module_from_spec(spec)
        sys.modules["capsula_wallet"] = module
        spec.loader.exec_module(module)
        return module.Wallet if hasattr(module, 'Wallet') else None
    except:
        return None

def test_wallet():
    """Testa Wallet BIP-39"""
    print_section("3️⃣  WALLET BIP-39")
    
    temp_dir = tempfile.mkdtemp()
    wallet_path = os.path.join(temp_dir, "test_wallet.json")
    
    try:
        Wallet = load_wallet_from_file()
        
        if not Wallet:
            print_fail("Arquivo capsula_wallet.py não encontrado ou inválido")
            return False
        
        w = Wallet(mnemonic=None)
        print_info(f"Endereço: {w.address}")
        print_info(f"Fingerprint: {w.fingerprint}")
        
        if hasattr(w, 'htrfs_key'):
            print_info(f"HTRFS: {w.htrfs_key[:16]}...")
        
        w.save(wallet_path)
        w2 = Wallet.load(wallet_path)
        
        if w2.address == w.address:
            print_ok("Wallet BIP-39: OK")
            return True
        else:
            print_fail("Load falhou")
            return False
            
    except Exception as e:
        print_fail(f"Erro: {e}")
        return False
    finally:
        shutil.rmtree(temp_dir)

# [Inclua aqui as outras funções de teste que já funcionavam: test_engine_public, test_engine_private, test_bifrost_pipeline, test_mapa_reinos, test_cubo_reativo - são as mesmas do script anterior]

def test_engine_public():
    print_section("1️⃣  ENGINE PÚBLICO")
    from capsula.core.capsula_engine import CapsulaEngine
    temp_dir = tempfile.mkdtemp()
    try:
        input_file = os.path.join(temp_dir, "teste.txt")
        output_file = os.path.join(temp_dir, "teste.caps")
        original = b"TESTE PUBLICO " * 100
        with open(input_file, "wb") as f:
            f.write(original)
        engine = CapsulaEngine(wallet_private_key=None)
        ok, msg, file_hash, caps_data, salt, history = engine.compress(input_file, output_file, use_identity=False)
        if not ok:
            print_fail(f"Compressão falhou: {msg}")
            return False
        print_info(f"Compressão: {msg}")
        recover_file = os.path.join(temp_dir, "recuperado.txt")
        ok, msg = engine.decompress(caps_data, recover_file)
        with open(recover_file, "rb") as f:
            recovered = f.read()
        if recovered == original:
            print_ok("Engine Público: OK")
            return True
        else:
            print_fail("Dados não batem")
            return False
    except Exception as e:
        print_fail(f"Erro: {e}")
        return False
    finally:
        shutil.rmtree(temp_dir)

def test_engine_private():
    print_section("2️⃣  ENGINE PRIVADO (HTRFS)")
    from capsula.core.capsula_engine import CapsulaEngine
    temp_dir = tempfile.mkdtemp()
    try:
        input_file = os.path.join(temp_dir, "privado.txt")
        original = b"DADOS PRIVADOS " * 100
        with open(input_file, "wb") as f:
            f.write(original)
        fake_wallet_key = "chave_teste_123456"
        engine = CapsulaEngine(wallet_private_key=fake_wallet_key)
        ok, msg, file_hash, caps_data, salt_hex, history = engine.compress(input_file, None, use_identity=True)
        if not ok:
            print_fail(f"Compressão falhou: {msg}")
            return False
        print_info(f"Compressão: {msg}")
        recover_file = os.path.join(temp_dir, "recuperado.txt")
        ok, msg = engine.decompress(caps_data, recover_file)
        with open(recover_file, "rb") as f:
            recovered = f.read()
        if recovered == original:
            print_ok("Engine Privado: OK")
            return True
        else:
            print_fail("Dados não batem")
            return False
    except Exception as e:
        print_fail(f"Erro: {e}")
        return False
    finally:
        shutil.rmtree(temp_dir)

def test_bifrost_pipeline():
    print_section("4️⃣  BIFROST PIPELINE")
    from capsula.core.capsula_engine import CapsulaEngine
    from capsula.network.capsula_bifrost import PrismRefractor, RainbowShard
    from capsula.transport import zstd_codec
    import json
    temp_dir = tempfile.mkdtemp()
    try:
        original = b"TESTE BIFROST " * 200
        wallet_key = "test_key_bifrost"
        engine = CapsulaEngine(wallet_key)
        input_file = os.path.join(temp_dir, "input.txt")
        with open(input_file, "wb") as f:
            f.write(original)
        ok, msg, file_hash, caps_data, salt, history = engine.compress(input_file, None, use_identity=True)
        compressed = zstd_codec.compress(caps_data)
        print_info(f"ZSTD: {len(caps_data)} → {len(compressed)} bytes")
        prism = PrismRefractor(wallet_key)
        shards = prism.refract(compressed, source_reino=1)
        bid_path = os.path.join(temp_dir, "bid_000001")
        os.makedirs(bid_path, exist_ok=True)
        for i, shard in enumerate(shards):
            with open(os.path.join(bid_path, f"shard_{i:03d}.shard"), "wb") as f:
                f.write(shard.to_bytes())
        with open(os.path.join(bid_path, "manifest.json"), "w") as f:
            json.dump({"transport": "zstd", "bid": "000001"}, f)
        loaded_shards = []
        for i in range(7):
            with open(os.path.join(bid_path, f"shard_{i:03d}.shard"), "rb") as f:
                loaded_shards.append(RainbowShard.from_bytes(f.read()))
        payload = prism.converge(loaded_shards)
        caps_recovered = zstd_codec.decompress(payload)
        output_file = os.path.join(temp_dir, "output.txt")
        ok, msg = engine.decompress(caps_recovered, output_file)
        with open(output_file, "rb") as f:
            final = f.read()
        if final == original:
            print_ok("Bifrost Pipeline: OK")
            return True
        else:
            print_fail("Dados não batem")
            return False
    except Exception as e:
        print_fail(f"Erro: {e}")
        import traceback
        traceback.print_exc()
        return False
    finally:
        shutil.rmtree(temp_dir)

def test_mapa_reinos():
    print_section("5️⃣  MAPA 9 REINOS")
    from capsula.core.capsula_engine import Mapa9Reinos
    mapa = Mapa9Reinos()
    reinos = set()
    for y in range(10):
        for x in range(10):
            reinos.add(mapa.MAPA[y][x])
    if len(reinos) == 9:
        print_ok(f"Mapa: {len(reinos)} reinos OK")
        return True
    else:
        print_fail(f"Mapa incompleto: {len(reinos)}")
        return False

def test_cubo_reativo():
    print_section("6️⃣  CUBO REATIVO")
    try:
        from capsula.core.reactive_cube import ReactiveCube
        cube = ReactiveCube(b"seedtest")
        initial = cube.get_state_hash()
        for move in ["R", "U", "F"]:
            cube.rotate(move)
        final = cube.get_state_hash()
        if initial != final:
            print_ok("Cubo Reativo: OK")
            return True
        else:
            print_fail("Cubo estático")
            return False
    except Exception as e:
        print_fail(f"Erro: {e}")
        return False

def main():
    print("\n" + "="*60)
    print("🧪 CAPSULA CORE - Test Suite v4 (Direct File Load)")
    print("="*60)
    
    tests = [
        ("Engine Público", test_engine_public),
        ("Engine Privado", test_engine_private),
        ("Wallet BIP-39", test_wallet),
        ("Bifrost Pipeline", test_bifrost_pipeline),
        ("Mapa 9 Reinos", test_mapa_reinos),
        ("Cubo Reativo", test_cubo_reativo),
    ]
    
    results = []
    for name, test_func in tests:
        try:
            result = test_func()
            results.append((name, result))
        except Exception as e:
            print_fail(f"EXCEÇÃO em {name}: {e}")
            results.append((name, False))
    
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
        print(f"🎉 {passed}/{total} TESTES PASSARAM!")
        print("🚀 Sistema 100% operacional")
        return 0
    else:
        print(f"⚠️  {passed}/{total} testes passaram")
        return 1

if __name__ == "__main__":
    sys.exit(main())