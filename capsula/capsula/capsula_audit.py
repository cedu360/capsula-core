#!/usr/bin/env python3
"""
🧪 CAPSULA BENCHMARK SUITE
Executa testes automáticos de compressão, entropia e reversibilidade
"""

import os
import subprocess
import hashlib
import time
import tempfile
import json

CAPSULA_CMD = ["python", "-m", "capsula.client.capsula_cli"]
AUDIT_CMD = ["python", "capsula_audit.py"]

TESTS = {
    "texto_repetido": lambda p: os.system(
        f'yes "capsula funcionando perfeitamente" | head -n 5000 > {p}'
    ),
    "texto_variado": lambda p: os.system(
        f'yes "Capsula {time.time()}" | head -n 5000 > {p}'
    ),
    "codigo_fonte": lambda p: os.system(
        f'cp capsula/core/capsula_engine.py {p}'
    ),
    "binario_random": lambda p: os.system(
        f'head -c 200000 /dev/urandom > {p}'
    ),
}

def sha256(path):
    h = hashlib.sha256()
    with open(path, 'rb') as f:
        h.update(f.read())
    return h.hexdigest()

def run(cmd):
    return subprocess.run(cmd, capture_output=True, text=True).stdout.strip()

def benchmark():
    print("="*70)
    print("🧪 CAPSULA BENCHMARK AUTOMÁTICO")
    print("="*70)

    results = {}

    for name, generator in TESTS.items():
        print(f"\n▶ Teste: {name}")
        with tempfile.TemporaryDirectory() as tmp:
            src = os.path.join(tmp, "input.bin")
            generator(src)

            h_src = sha256(src)
            size_src = os.path.getsize(src)

            # Compressão
            out = run(CAPSULA_CMD + ["compress", src])
            caps_files = [f for f in os.listdir(os.getcwd()) if f.endswith(".caps")]
            caps = max(caps_files, key=os.path.getctime)

            size_caps = os.path.getsize(caps)
            ratio = size_src / size_caps if size_caps else 0

            # Auditoria
            audit = run(AUDIT_CMD + [caps])

            # Descompressão
            restored = os.path.join(tmp, "restored.bin")
            run(CAPSULA_CMD + ["decompress", caps, "-o", restored])
            h_restored = sha256(restored)

            ok = (h_src == h_restored)

            results[name] = {
                "original_size": size_src,
                "caps_size": size_caps,
                "ratio": round(ratio, 2),
                "reversible": ok,
                "audit": audit
            }

            print(f"   📦 {size_src:,} → {size_caps:,}  ({ratio:.2f}x)")
            print(f"   🔁 Reversível: {'OK' if ok else 'FALHA'}")

    print("\n" + "="*70)
    print("📊 RESUMO FINAL")
    print("="*70)

    for name, r in results.items():
        print(f"\n{name.upper()}")
        print(f"  Compressão: {r['ratio']}x")
        print(f"  Reversível: {r['reversible']}")
        print("  Auditoria:")
        for line in r["audit"].splitlines():
            print("   ", line)

    with open("capsula_benchmark_report.json", "w") as f:
        json.dump(results, f, indent=2)

    print("\n📁 Relatório salvo em capsula_benchmark_report.json")

if __name__ == "__main__":
    benchmark()