"""Carteira nova tem 24 palavras (256 bits) em todo lugar, e a mesma frase dá o mesmo endereço.

O navegador (frontend/chaves.js) e os apps já criavam com 24 palavras; o Python
criava com 12. Aqui se confere o padrão do Python e um vetor de 24 palavras que
o app Android e o iOS também conferem (vetores_carteira.json da PR 2).

    python -m pytest tests/test_carteira_24_palavras.py
"""

import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

import pytest

RAIZ = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAIZ))
os.environ.setdefault("CAPSULA_HOME", tempfile.mkdtemp(prefix="capsula_24_"))

from mnemonic import Mnemonic  # noqa: E402

from capsula.wallet.capsula_wallet import FORCA_PADRAO, Wallet  # noqa: E402

VETOR = json.loads((Path(__file__).with_name("vetores_carteira_24.json")).read_text(encoding="utf-8"))
HARNESS = Path(__file__).with_name("chaves_harness.mjs")
NODE = shutil.which("node")


def test_carteira_nova_tem_24_palavras():
    assert FORCA_PADRAO == 256
    m = Mnemonic("english")
    for _ in range(5):
        w = Wallet()
        assert len(w.mnemonic.split()) == 24 and m.check(w.mnemonic)
        assert len(m.to_entropy(w.mnemonic)) == 32


def test_frase_de_12_palavras_ainda_entra():
    frase = "abandon " * 11 + "about"
    w = Wallet(mnemonic=frase.strip())
    assert len(w.mnemonic.split()) == 12 and w.address.startswith("CAPS")


def test_vetor_de_24_palavras_no_python():
    w = Wallet(mnemonic=VETOR["frase"])
    assert w.seed.hex() == VETOR["seed"]
    assert w._auth_seed.hex() == VETOR["semente_assinatura"]
    assert w._auth_seed == hashlib.sha256(b"capsula_auth_v1:" + w.seed).digest()
    assert w.auth_public_key == VETOR["publica"]
    assert w.address == VETOR["endereco"]


@pytest.mark.skipif(NODE is None, reason="node não instalado")
def test_vetor_de_24_palavras_no_navegador():
    passos = [{"op": "abrir", "frase": VETOR["frase"], "senha": ""}, {"op": "gerar"}]
    r = subprocess.run([NODE, str(HARNESS)], input=json.dumps(passos), capture_output=True,
                       text=True, encoding="utf-8", timeout=120)
    abrir, gerar = json.loads(r.stdout)
    assert abrir["ok"], abrir
    assert (abrir["chave"], abrir["endereco"]) == (VETOR["publica"], VETOR["endereco"])
    assert gerar["ok"] and len(gerar["frase"].split()) == 24
