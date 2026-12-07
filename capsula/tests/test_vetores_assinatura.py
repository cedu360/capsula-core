"""A assinatura da Capsula dá sempre o mesmo resultado: Python, JavaScript e o arquivo de vetores.

tests/vetores_assinatura.json é o que uma implementação nova (o app, outra linguagem)
usa para saber se acertou. Se este teste falhar sem ninguém ter mudado o desenho de
propósito, alguma implementação saiu do lugar, e carteiras deixariam de conferir.
"""
import json
import shutil
import subprocess
import sys
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAIZ))

from tests.gera_vetores_assinatura import gerar  # noqa: E402

ARQUIVO = Path(__file__).with_name("vetores_assinatura.json")


def test_python_refaz_os_vetores():
    assert gerar() == json.loads(ARQUIVO.read_text(encoding="utf-8")), "o Python não bate mais com os vetores gravados"
    print("  OK Python refaz os vetores: chaves públicas, endereços e 13 assinaturas iguais, nos 3 níveis")


def test_javascript_refaz_os_vetores():
    node = shutil.which("node")
    if node is None:
        print("  PULADO: node não instalado")
        return
    r = subprocess.run([node, str(Path(__file__).with_name("vetores_harness.mjs"))], capture_output=True, text=True, timeout=300)
    assert r.stdout, r.stderr
    d = json.loads(r.stdout)
    assert d["erros"] == [] and d["assinaturas"] == 13, d
    print("  OK JavaScript (frontend/chaves.js) refaz as mesmas 13 assinaturas, byte a byte")


if __name__ == "__main__":
    print("=== vetores da assinatura ===")
    for nome, fn in list(globals().items()):
        if nome.startswith("test_") and callable(fn):
            fn()
    print("\nTODOS OS TESTES PASSARAM")
