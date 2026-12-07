"""A chave de trancar da Capsula dá sempre o mesmo resultado: Python, JavaScript e o arquivo de vetores.

tests/vetores_tranca.json é o que uma implementação nova (o app, outra linguagem) usa para
saber se acertou. Se este teste falhar sem ninguém ter mudado o formato de propósito, alguma
implementação saiu do lugar, e as carteiras deixariam de abrir as mensagens umas das outras.
"""
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAIZ))

from capsula.crypto import capsula_tranca as T  # noqa: E402
from tests.gera_vetores_tranca import gerar  # noqa: E402

ARQUIVO = Path(__file__).with_name("vetores_tranca.json")


def test_python_refaz_os_vetores():
    assert gerar() == json.loads(ARQUIVO.read_text(encoding="utf-8")), "o Python não bate mais com os vetores gravados"
    print("  OK Python refaz os vetores: tabela, chaves, pacotes, épocas, carteiras e a mensagem")


# de capsula-key/vetor_de_teste.json (repositório público): semente 00..1f, mu 64..73
DIGITAL_PUBLICA = "0c16da1bbaf553efd428a389e62d275130bf2ca91f2c7640fa0137536353fac4"
NUMERO_FINAL_PUBLICO = 5468130146735489757478323850139672604028887486875719791978994865520017406660
SEGREDO_PUBLICO = "93a4ab77fbee917ea2d313a43ea262aa"
PACOTE_PUBLICO = "5674ce9e2fa85e86b81215977cfb1213"      # SHAKE-256("teste|" + pacote, 16 bytes)


def test_mesma_conta_do_estudo_publico():
    """A chave de trancar daqui é a do estudo publicado: os números de lá saem iguais aqui."""
    ch = T.da_semente(bytes(range(32)))
    segredo, pacote = T.tranca(ch.publica, bytes(range(100, 116)))
    assert T.digital(ch.publica).hex() == DIGITAL_PUBLICA
    assert int.from_bytes(T.digital(ch.publica), "big") == NUMERO_FINAL_PUBLICO
    assert segredo.hex() == SEGREDO_PUBLICO and T.H(b"teste", pacote, n=16).hex() == PACOTE_PUBLICO
    print("  OK é a mesma conta do estudo público (capsula-key): número final, pacote e segredo iguais")


def test_abre_o_que_tranca_e_recusa_o_que_foi_mexido():
    for _ in range(25):
        ch = T.da_semente(os.urandom(32))
        segredo, pacote = T.tranca(ch.publica)
        assert T.abre(ch, pacote) == segredo
        outra = T.da_semente(os.urandom(32))
        assert T.abre(outra, pacote) != segredo, "abriu com a matriz de outra pessoa"
        mexido = bytearray(pacote)
        mexido[os.urandom(1)[0]] ^= 1
        assert T.abre(ch, bytes(mexido)) != segredo, "pacote mexido deu o mesmo segredo"
    sem = os.urandom(32)
    a, b = T.chave_da_epoca(sem, 10), T.chave_da_epoca(sem, 11)
    segredo, pacote = T.tranca(a.publica)
    assert a.publica != b.publica and T.abre(a, pacote) == segredo and T.abre(b, pacote) != segredo
    ruim = bytearray(a.publica)
    ruim[0] |= 0x80
    assert not T.publica_valida(bytes(ruim)) and not T.publica_valida(a.publica[:-2])
    print("  OK 25 chaves sorteadas: abre o que tranca; outra matriz, outra época ou pacote mexido não abrem")


def test_javascript_refaz_os_vetores():
    node = shutil.which("node")
    if node is None:
        print("  PULADO: node não instalado")
        return
    r = subprocess.run([node, str(Path(__file__).with_name("vetores_tranca_harness.mjs"))],
                       capture_output=True, text=True, timeout=300)
    assert r.stdout, r.stderr
    d = json.loads(r.stdout)
    assert d["erros"] == [] and d["chaves"] == 4, d
    print("  OK JavaScript (frontend/chaves.js) refaz as mesmas chaves, pacotes e segredos, byte a byte")


if __name__ == "__main__":
    print("=== vetores da chave de trancar ===")
    for nome, fn in list(globals().items()):
        if nome.startswith("test_") and callable(fn):
            fn()
    print("\nTODOS OS TESTES PASSARAM")
