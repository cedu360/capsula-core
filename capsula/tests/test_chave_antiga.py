"""Chave do formato antigo (com contador) ou trocada: o nó não parte, e diz o que trocar.

    python -m pytest tests/test_chave_antiga.py
"""

import json
import os
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from capsula.consenso import autorizacao as A  # noqa: E402
from capsula.consenso import rede_propria as RP  # noqa: E402
from capsula.crypto.capsula_assinatura import ChaveInvalida, SigningKey  # noqa: E402

VARIAVEIS = ("CAPSULA_HOME", "CAPSULA_REDE_CONFIG", "CAPSULA_REDE_PROPRIA",
             "CAPSULA_VALIDADOR_CHAVE", "CAPSULA_OPERADOR_CHAVE")


@pytest.fixture
def ambiente(tmp_path, monkeypatch):
    for v in VARIAVEIS:
        monkeypatch.delenv(v, raising=False)
    monkeypatch.setenv("CAPSULA_HOME", str(tmp_path))
    monkeypatch.setenv("CAPSULA_REDE_PROPRIA", "1")
    return tmp_path


def test_de_texto_recusa_formato_antigo_com_motivo():
    with pytest.raises(ChaveInvalida, match="formato antigo"):
        SigningKey.de_texto("11" * 32 + ":3")
    with pytest.raises(ChaveInvalida, match="hexadecimal"):
        SigningKey.de_texto("zz" * 32)
    with pytest.raises(ChaveInvalida, match="32 bytes"):
        SigningKey.de_texto("11" * 16)
    sk = SigningKey.generate()
    assert SigningKey.de_texto(sk.texto()).verify_key.encode() == sk.verify_key.encode()


def test_primeira_partida_e_reinicio(ambiente):
    p1 = RP.preparar()
    for v in ("CAPSULA_VALIDADOR_CHAVE", "CAPSULA_OPERADOR_CHAVE", "CAPSULA_REDE_CONFIG"):
        os.environ.pop(v, None)
    assert RP.preparar() == p1


def test_chave_antiga_na_variavel_diz_o_que_trocar(ambiente, monkeypatch):
    monkeypatch.setenv("CAPSULA_OPERADOR_CHAVE", "22" * 32 + ":3")
    with pytest.raises(SystemExit) as e:
        RP.preparar()
    msg = str(e.value)
    assert "operador" in msg and "CAPSULA_OPERADOR_CHAVE" in msg and "CAPSULA_HOME" in msg


def test_chave_antiga_no_arquivo_diz_qual_arquivo(ambiente):
    (ambiente / "chaves").mkdir()
    (ambiente / "chaves" / "validador.txt").write_text("33" * 32 + ":3\n", encoding="utf-8")
    with pytest.raises(SystemExit) as e:
        RP.preparar()
    assert "validador.txt" in str(e.value)


def test_chave_trocada_nao_parte_com_rede_json_de_outra_rede(ambiente, monkeypatch):
    RP.preparar()
    for v in ("CAPSULA_VALIDADOR_CHAVE", "CAPSULA_OPERADOR_CHAVE", "CAPSULA_REDE_CONFIG"):
        os.environ.pop(v, None)
    # chave válida, mas não é a desta rede (ex.: chave antiga de 2 camadas, só hex, lida como nova)
    monkeypatch.setenv("CAPSULA_VALIDADOR_CHAVE", SigningKey.generate().texto())
    with pytest.raises(SystemExit) as e:
        RP.preparar()
    assert "não são as desta rede" in str(e.value)
    assert json.loads((ambiente / "rede.json").read_text())["validadores"]  # rede.json intacto


def test_operador_com_chave_antiga_nao_derruba_o_pedido(monkeypatch, capsys):
    monkeypatch.setenv("CAPSULA_OPERADOR_CHAVE", "44" * 32 + ":3")
    assert A._chave_do_operador("ab" * 32) is None
    assert "CAPSULA_OPERADOR_CHAVE não serve" in capsys.readouterr().out
