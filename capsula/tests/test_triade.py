"""Tríade Capsula: três pontas, três árvores, um centro."""

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from capsula.crypto import capsula_assinatura as A  # noqa: E402
from capsula.crypto import triade as T  # noqa: E402

IDENT = bytes(range(32))
P = [b"ponta um " * 4, b"ponta dois " * 4, b"ponta tres " * 4]
MSG = b"capsula-tx-v1\nenviar 1 CEDUCOIN"
VOLTAS = 64     # nos testes a frase estica pouco, para não demorar


def cria(modo, frase="", pontas=P, ident=IDENT):
    return T.criar(pontas, modo=modo, frase=frase, nivel=A.RAPIDA, ident=ident, voltas=VOLTAS)


def test_quaisquer_duas_pontas_assinam_no_mesmo_centro():
    ficha = cria(T.LADOS)
    for a, b in ((0, 1), (1, 2), (2, 0)):
        s = T.assinar(ficha, {a: P[a], b: P[b]}, MSG, voltas=VOLTAS)
        assert len(s) == T.tamanho(T.LADOS, A.RAPIDA) == A.RAPIDA.tamanho + 132
        assert T.conferir(ficha.centro, MSG, s)
        assert not T.conferir(ficha.centro, MSG + b"!", s)
    assert ficha.endereco.startswith("CAPS") and len(ficha.endereco) == 44


def test_uma_ponta_sozinha_nao_assina():
    ficha = cria(T.LADOS)
    with pytest.raises(ValueError):
        T.assinar(ficha, {0: P[0]}, MSG, voltas=VOLTAS)


def test_ponta_errada_nao_fecha_com_o_centro():
    ficha = cria(T.LADOS)
    with pytest.raises(ValueError):
        T.assinar(ficha, {0: P[0], 1: b"papel de outra carteira " * 2}, MSG, voltas=VOLTAS)
    with pytest.raises(ValueError):      # ponta certa, lugar trocado
        T.assinar(ficha, {0: P[1], 1: P[0]}, MSG, voltas=VOLTAS)


def test_tres_pontas_assinam_juntas_e_duas_nao_bastam():
    ficha = cria(T.PONTAS)
    s = T.assinar(ficha, {0: P[0], 1: P[1], 2: P[2]}, MSG, voltas=VOLTAS)
    assert len(s) == T.tamanho(T.PONTAS, A.RAPIDA) == 3 * A.RAPIDA.tamanho + 132
    assert T.conferir(ficha.centro, MSG, s)
    with pytest.raises(ValueError):
        T.assinar(ficha, {0: P[0], 1: P[1]}, MSG, voltas=VOLTAS)


def test_frase_secreta_entra_em_tudo():
    ficha = cria(T.LADOS, frase="nove reinos no caminho de volta")
    assert ficha.centro != cria(T.LADOS).centro
    s = T.assinar(ficha, {1: P[1], 2: P[2]}, MSG, frase="nove  reinos no caminho de volta ", voltas=VOLTAS)
    assert T.conferir(ficha.centro, MSG, s)
    with pytest.raises(ValueError):
        T.assinar(ficha, {1: P[1], 2: P[2]}, MSG, frase="outra frase", voltas=VOLTAS)
    with pytest.raises(ValueError):
        T.assinar(ficha, {1: P[1], 2: P[2]}, MSG, voltas=VOLTAS)


def test_assinatura_de_um_ramo_nao_serve_em_outro_centro():
    """Enxerto: pegar a chave de um lado já usado e montar outro centro em volta dela."""
    ficha = cria(T.LADOS)
    s = T.assinar(ficha, {0: P[0], 1: P[1]}, MSG, voltas=VOLTAS)
    pub = s[36:68]
    falsos = (T._compromisso(IDENT, 0, pub), b"\x01" * 32, b"\x02" * 32)
    outro = T._centro(T.LADOS, A.RAPIDA, 0, IDENT, falsos)
    enxerto = s[:68] + falsos[1] + falsos[2] + s[132:]
    assert not T.conferir(outro, MSG, enxerto)
    # nem como carteira comum, direto na chave do lado
    assert not A.conferir(pub, MSG, s[132:])


def test_nao_troca_o_modo_nem_mexe_em_nenhum_pedaco():
    ficha = cria(T.LADOS)
    s = T.assinar(ficha, {0: P[0], 1: P[1]}, MSG, voltas=VOLTAS)
    for lugar in (0, 1, 2, 3, 4, 40, 70, 100, 131, 132, 140, len(s) - 1):
        mexida = bytearray(s)
        mexida[lugar] ^= 1
        assert not T.conferir(ficha.centro, MSG, bytes(mexida)), lugar
    assert not T.conferir(ficha.centro, MSG, s[:-1])
    assert not T.conferir(ficha.centro, MSG, s + b"\0")
    assert not T.conferir(cria(T.PONTAS).centro, MSG, s)
    assert not T.conferir(cria(T.LADOS, ident=bytes(32)).centro, MSG, s)


def test_ficha_vai_e_volta_e_acusa_erro_de_leitura():
    ficha = cria(T.LADOS, frase="uma frase")
    texto = ficha.texto()
    assert T.Ficha.de_texto(texto) == ficha
    i = len("CAPSULA-TRIADE-1:") + 30
    estragada = texto[:i] + ("0" if texto[i] != "0" else "1") + texto[i + 1:]
    with pytest.raises(ValueError):
        T.Ficha.de_texto(estragada)


def test_24_palavras_viram_tres_pontas():
    palavras = " ".join(f"word{i:02d}" for i in range(24))
    pontas = T.pontas_de_24_palavras(palavras)
    assert [len(p.split()) for p in pontas] == [8, 8, 8]
    ficha = cria(T.LADOS, pontas=pontas)
    s = T.assinar(ficha, {2: pontas[2], 0: pontas[0]}, MSG, voltas=VOLTAS)
    assert T.conferir(ficha.centro, MSG, s)
    with pytest.raises(ValueError):
        T.pontas_de_24_palavras("so tres palavras")


def test_no_nivel_da_rede():
    ficha = T.criar(P, modo=T.LADOS, ident=IDENT, voltas=VOLTAS)
    s = T.assinar(ficha, {0: P[0], 2: P[2]}, MSG, voltas=VOLTAS)
    assert len(s) == 49925 + 132 == T.tamanho(T.LADOS)
    assert T.conferir(ficha.centro, MSG, s)
    assert T.tamanho(T.PONTAS) == 3 * 49925 + 132


def test_das_24_palavras_saem_as_pontas_e_sempre_a_mesma_triade():
    from mnemonic import Mnemonic

    m = Mnemonic("english")
    palavras = m.to_mnemonic(bytes(range(32)))
    seed = m.to_seed(palavras, "")
    pontas = T.pontas_da_seed(seed)
    assert len(set(pontas)) == 3 and all(len(p) == 32 for p in pontas)
    a, b = T.criar_da_seed(seed, nivel=A.RAPIDA), T.criar_da_seed(seed, nivel=A.RAPIDA)
    assert a.centro == b.centro and a.endereco == b.endereco and a.modo == T.LADOS and a.tem_frase == 0
    assert a.ident == T.ident_das_pontas(pontas)
    # outra senha extra, outra seed, outra tríade
    assert T.criar_da_seed(m.to_seed(palavras, "x"), nivel=A.RAPIDA).centro != a.centro
    # a assinatura da carteira fecha no centro e é do lado 0
    s = T.assinar_da_seed(seed, MSG, nivel=A.RAPIDA)
    assert s[:4] == bytes([T.VERSAO, T.LADOS, T.LADO_QUE_ASSINA, 0]) and T.conferir(a.centro, MSG, s)
    assert not T.conferir(a.centro, MSG + b"!", s)
    # qualquer outro lado também fecha no mesmo centro
    for lado, (i, j) in enumerate(T.PARES):
        assert T.conferir(a.centro, MSG, T.assinar(a, {i: pontas[i], j: pontas[j]}, MSG))
