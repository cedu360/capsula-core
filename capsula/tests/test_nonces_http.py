"""Nonces das requisições assinadas: sobrevivem a reinício e respeitam a chain.

    python -m pytest tests/test_nonces_http.py
"""
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from capsula.auth.requisicao_assinada import JANELA_SEGUNDOS, Nonces  # noqa: E402


def test_nonce_usado_continua_usado_depois_de_reiniciar(tmp_path):
    arq = tmp_path / "nonces_http.log"
    agora = time.time()
    a = Nonces(arquivo=arq)
    assert a.consumir("chave", "n1", agora)
    assert not a.consumir("chave", "n1", agora)
    b = Nonces(arquivo=arq)                       # o nó reiniciou
    assert not b.consumir("chave", "n1", agora + 1)
    assert b.consumir("chave", "n2", agora + 1)


def test_arquivo_nao_cresce_com_nonces_vencidos(tmp_path):
    arq = tmp_path / "nonces_http.log"
    velho = time.time() - 3 * JANELA_SEGUNDOS
    arq.write_text(f"{velho:.3f} chave:velho\nlixo\n", encoding="utf-8")
    Nonces(arquivo=arq)
    assert "velho" not in arq.read_text(encoding="utf-8")


def test_nonce_que_ja_esta_na_chain_e_recusado():
    na_chain = {("chave", "feito-em-outro-no")}
    n = Nonces(na_chain=lambda c, x: (c, x) in na_chain)
    assert not n.consumir("chave", "feito-em-outro-no", time.time())
    assert n.consumir("chave", "novo", time.time())
