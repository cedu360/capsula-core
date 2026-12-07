"""Chave de trancar da Capsula (nível 640, sem blocos), para as mensagens entre carteiras.

É a mesma conta do estudo público (capsula-key: capsula_ref.py e docs/capsula.js), byte a
byte, mais a troca de matriz por ÉPOCA (capsula_v6): a semente da carteira não muda e, a
cada época, dela sai uma matriz privada nova e uma chave pública nova.

O que cada lado faz:
  - o dono publica a chave pública da época (10.240 bytes), assinada pelo endereço dele;
  - quem escreve sorteia 16 bytes, "tranca" para aquela chave e recebe um segredo de 16 bytes
    e um pacote de 10.368 bytes; o segredo vira a chave AES da mensagem;
  - o dono refaz a matriz da época a partir da semente, "abre" o pacote e chega no mesmo segredo.

Formato exato em capsula/TRANCA.md; respostas certas em tests/vetores_tranca.json.
O mesmo existe em frontend/chaves.js (navegador).

Escrito só com a biblioteca padrão (o nó não depende de numpy): as somas grandes usam
inteiros do Python como fileiras de casas de 32 bits.

ESTUDO: desenho e parâmetros sem revisão de especialista. A conta não é de tempo constante.
Rede de teste, moedas sem valor.
"""

from __future__ import annotations

import hashlib
import os
import sys
from array import array

N, NB, Q, LEN = 640, 8, 1 << 15, 16
TAM_PUBLICA = 2 * N * NB            # 10.240 bytes
TAM_PACOTE = 2 * (NB * N + NB * NB)  # 10.368 bytes
TAM_SEGREDO = LEN                   # 16 bytes

# T_RUIDO[i] = limite (em 2^15) abaixo do qual o tamanho do ruído é <= i (gaussiana de desvio 2,8)
T_RUIDO = (4643, 13363, 20579, 25843, 29227, 31145, 32103, 32525, 32688, 32744, 32761, 32766)

_dr = lambda n: 9 if n % 9 == 0 else n % 9
MAPA = bytes(_dr(i * j) for i in range(10) for j in range(10))   # o Mapa dos 9 Reinos, 10 x 10


def H(*partes: bytes, n: int) -> bytes:
    """SHAKE-256 das partes separadas por "|", com saída de n bytes."""
    return hashlib.shake_256(b"|".join(partes)).digest(n)


def _u16(dados: bytes) -> list[int]:
    a = array("H")
    a.frombytes(dados)
    if sys.byteorder == "little":
        a.byteswap()
    return a.tolist()


def _bytes16(valores) -> bytes:
    a = array("H", valores)
    if sys.byteorder == "little":
        a.byteswap()
    return a.tobytes()


def _fileira(valores) -> int:
    """Uma lista de números pequenos vira um inteiro só, uma casa de 32 bits por número."""
    a = array("I", valores)
    if sys.byteorder == "big":
        a.byteswap()
    return int.from_bytes(a.tobytes(), "little")


def _casas(inteiro: int, quantas: int) -> list[int]:
    a = array("I")
    a.frombytes(inteiro.to_bytes(4 * quantas, "little"))
    if sys.byteorder == "big":
        a.byteswap()
    return a.tolist()


_TABELA: tuple[list[int], list[int]] | None = None


def tabela() -> tuple[list[int], list[int]]:
    """A tabela pública A (640 x 640), igual para todos: sai do Mapa pelo SHAKE-256.

    Devolve as 640 linhas e as 640 colunas, cada uma já como fileira (inteiro).
    """
    global _TABELA
    if _TABELA is None:
        a = [x & (Q - 1) for x in _u16(hashlib.shake_256(b"capsula-ref-640" + MAPA).digest(2 * N * N))]
        linhas = [_fileira(a[i * N:(i + 1) * N]) for i in range(N)]
        colunas = [_fileira(a[k::N]) for k in range(N)]
        _TABELA = (linhas, colunas)
    return _TABELA


def ruido(etiqueta: bytes, semente: bytes, n: int) -> list[int]:
    """n números pequenos (de -12 a 12), tirados do SHAKE-256 pela tabela T_RUIDO."""
    saida = []
    for r in _u16(H(etiqueta, semente, n=2 * n)):
        t = r >> 1
        tam = 0
        for limite in T_RUIDO:
            if t > limite:
                tam += 1
        saida.append(-tam if r & 1 else tam)
    return saida


class ChaveDeAbrir:
    """A parte privada de uma época: a matriz S (640 x 8, de zeros e uns), o valor de recusa e a pública."""

    __slots__ = ("colunas", "recusa", "publica")

    def __init__(self, colunas: list[list[int]], recusa: bytes, publica: bytes):
        self.colunas = colunas      # para cada uma das 8 colunas de S, as linhas onde há 1
        self.recusa = recusa
        self.publica = publica


def da_semente(semente: bytes) -> ChaveDeAbrir:
    """Da semente (32 bytes) saem a matriz privada S e a chave pública B = A·S + ruído."""
    if len(semente) != 32:
        raise ValueError("a semente tem 32 bytes")
    _, colunas_a = tabela()
    bits = H(b"matriz", semente, n=N * NB // 8)
    colunas_s = [[k for k in range(N) if (bits[(k * NB + j) >> 3] >> (7 - ((k * NB + j) & 7))) & 1]
                 for j in range(NB)]
    e = ruido(b"e", semente, N * NB)
    b = [0] * (N * NB)
    for j in range(NB):
        soma = sum(colunas_a[k] for k in colunas_s[j])
        b[j::NB] = [(v + e[i * NB + j]) % Q for i, v in enumerate(_casas(soma, N))]
    return ChaveDeAbrir(colunas_s, H(b"recusa", semente, n=LEN), _bytes16(b))


def publica_valida(publica: bytes) -> bool:
    """Tamanho certo e todo número abaixo de 32.768 (uma só forma de escrever cada chave)."""
    return len(publica) == TAM_PUBLICA and not any(publica[i] & 0x80 for i in range(0, TAM_PUBLICA, 2))


def digital(publica: bytes) -> bytes:
    """Impressão digital da chave pública (32 bytes)."""
    return H(b"digital", publica, n=32)


def _monta(publica: bytes, mu: bytes) -> tuple[bytes, bytes]:
    linhas_a, _ = tabela()
    b = _u16(publica)
    g = H(b"g", digital(publica), mu, n=32 + LEN)
    sem, k = g[:32], g[32:]
    s1 = ruido(b"s1", sem, NB * N)
    e1 = ruido(b"e1", sem, NB * N)
    e2 = ruido(b"e2", sem, NB * NB)
    numero = int.from_bytes(mu, "big")
    c1: list[int] = []
    c2: list[int] = []
    for i in range(NB):
        linha = s1[i * N:(i + 1) * N]
        mais = menos = 0
        for x, s in enumerate(linha):
            if s > 0:
                mais += s * linhas_a[x]
            elif s < 0:
                menos += (-s) * linhas_a[x]
        c1.extend((p - m + e1[i * N + j]) % Q
                  for j, (p, m) in enumerate(zip(_casas(mais, N), _casas(menos, N))))
        for j in range(NB):
            soma = sum(s * b[x * NB + j] for x, s in enumerate(linha) if s)
            m = (numero >> (2 * (i * NB + j))) & 3
            c2.append((soma + e2[i * NB + j] + m * (Q >> 2)) % Q)
    return _bytes16(c1) + _bytes16(c2), k


def tranca(publica: bytes, mu: bytes | None = None) -> tuple[bytes, bytes]:
    """Tranca para uma chave pública. Devolve (segredo de 16 bytes, pacote de 10.368 bytes).

    `mu` são os 16 bytes sorteados; só os testes passam um valor fixo.
    """
    if not publica_valida(publica):
        raise ValueError("chave pública de trancar inválida")
    mu = os.urandom(LEN) if mu is None else mu
    if len(mu) != LEN:
        raise ValueError("mu tem 16 bytes")
    c, k = _monta(publica, mu)
    return H(b"ss", c, k, n=LEN), c


def abre(chave: ChaveDeAbrir, pacote: bytes) -> bytes:
    """Abre um pacote. Se o pacote foi mexido, devolve um segredo que não serve para nada."""
    if len(pacote) != TAM_PACOTE:
        raise ValueError("pacote de tamanho errado")
    v = _u16(pacote)
    numero = 0
    for i in range(NB):
        linha = v[i * N:(i + 1) * N]
        for j in range(NB):
            acc = v[NB * N + i * NB + j] - sum(linha[x] for x in chave.colunas[j])
            m = (((acc % Q) + (Q >> 3)) >> 13) & 3
            numero |= m << (2 * (i * NB + j))
    c2, k = _monta(chave.publica, numero.to_bytes(LEN, "big"))
    return H(b"ss", pacote, k if c2 == pacote else chave.recusa, n=LEN)


# ---------------------------------------------------------------------------
# Épocas: a matriz muda, a semente não
# ---------------------------------------------------------------------------

SEGUNDOS_DA_EPOCA = 7 * 24 * 3600
EPOCA_MAXIMA = 2 ** 31 - 1


def epoca_de(unix: float) -> int:
    """Número da época de um horário (segundos desde 1970, em UTC). Uma época dura 7 dias."""
    return int(unix) // SEGUNDOS_DA_EPOCA


def semente_da_epoca(semente: bytes, epoca: int) -> bytes:
    """Mistura de mão única (semente, número da época): a semente da matriz daquela época."""
    if not isinstance(epoca, int) or isinstance(epoca, bool) or not 0 <= epoca <= EPOCA_MAXIMA:
        raise ValueError("época inválida")
    return H(b"epoca", semente, b"%d" % epoca, n=32)


def chave_da_epoca(semente: bytes, epoca: int) -> ChaveDeAbrir:
    return da_semente(semente_da_epoca(semente, epoca))
