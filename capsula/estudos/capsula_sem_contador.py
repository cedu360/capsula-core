"""ESTUDO: assinatura da Capsula sem contador ("sem talão").

Hoje a assinatura da Capsula (crypto/capsula_assinatura.py) gasta uma folha por
assinatura e precisa lembrar qual foi a última: é o contador da "vez". Quem perde
o contador, ou usa a mesma carteira em dois aparelhos, pode repetir uma folha, e
repetir uma folha permite forjar.

Este estudo troca o contador por sorteio, com as mesmas peças (correntes de hash e
árvores de pais e filhos, só SHAKE-256):

  1. A árvore fica enorme: 2^63 folhas ou mais, em camadas. Ninguém percorre isso;
     só se calcula o caminho da folha usada.
  2. A folha de cada assinatura é SORTEADA a partir da própria mensagem. Não existe
     número para guardar.
  3. Como sorteio pode repetir, a folha de baixo não é de uso único: é uma
     "floresta" de poucas vezes (k árvores pequenas; a mensagem escolhe uma folha de
     cada). Repetir a mesma floresta algumas vezes não entrega o segredo.

É o desenho da família SPHINCS+ (padronizada como SLH-DSA), escrito aqui com os
rótulos e a forma da Capsula. É ESTUDO: sem revisão de especialista, sem garantia.

    python estudos/capsula_sem_contador.py
"""

from __future__ import annotations

import hashlib
import secrets
import struct
import time
from dataclasses import dataclass

W = 16                      # cada corrente anda de 0 a 15
CONTADOR_DE_HASHES = [0]


@dataclass(frozen=True)
class Parametros:
    nome: str
    n: int                  # bytes de cada hash
    h: int                  # altura total da hiperárvore (2^h florestas)
    d: int                  # camadas
    a: int                  # altura de cada árvore da floresta
    k: int                  # árvores na floresta

    @property
    def hl(self) -> int:    # altura de cada árvore de uma camada
        return self.h // self.d

    @property
    def correntes(self) -> int:
        return 2 * self.n + 3

    @property
    def assinatura(self) -> int:
        return self.n * (1 + self.k * (self.a + 1) + self.d * (self.correntes + self.hl))

    @property
    def cabecalho(self) -> bytes:
        return bytes([self.n, self.h, self.d, self.a, self.k])


PEQUENA = Parametros("pequena (n=16)", 16, 63, 7, 12, 14)
RAPIDA = Parametros("rápida (n=16)", 16, 66, 22, 6, 33)
MEDIA = Parametros("pequena (n=24)", 24, 63, 7, 14, 17)
GRANDE = Parametros("pequena (n=32)", 32, 64, 8, 14, 22)


def _ender(camada: int, arvore: int, tipo: int, x: int = 0, y: int = 0, z: int = 0) -> bytes:
    return struct.pack(">BQBIII", camada, arvore, tipo, x, y, z)


class Capsula:
    def __init__(self, p: Parametros, semente: bytes):
        self.p = p
        self.semente = semente
        self.ident = self._bruto(b"id", semente)
        self.topo = self._raiz_da_arvore(p.d - 1, 0)[0]

    # ---- hash ----
    def _bruto(self, rotulo: bytes, *partes: bytes, tamanho: int | None = None) -> bytes:
        CONTADOR_DE_HASHES[0] += 1
        return hashlib.shake_256(bytes([len(rotulo)]) + rotulo + b"".join(partes)).digest(tamanho or self.p.n)

    def H(self, rotulo: bytes, ender: bytes, *partes: bytes) -> bytes:
        return self._bruto(rotulo, self.ident, ender, *partes)

    def _segredo(self, rotulo: bytes, ender: bytes) -> bytes:
        return self._bruto(rotulo, self.ident, ender, self.semente)

    # ---- correntes (uso único) ----
    def _andar(self, valor: bytes, de: int, passos: int, camada: int, arvore: int, folha: int, i: int) -> bytes:
        for j in range(de, de + passos):
            valor = self.H(b"corrente", _ender(camada, arvore, 0, folha, i, j), valor)
        return valor

    def _passos(self, dados: bytes) -> list[int]:
        nibs = [x for b in dados for x in (b >> 4, b & 15)]
        soma = sum(W - 1 - x for x in nibs)
        return nibs + [(soma >> 8) & 15, (soma >> 4) & 15, soma & 15]

    def _folha(self, camada: int, arvore: int, folha: int) -> bytes:
        pontas = [self._andar(self._segredo(b"segredo", _ender(camada, arvore, 0, folha, i)), 0, W - 1,
                              camada, arvore, folha, i) for i in range(self.p.correntes)]
        return self.H(b"ponta", _ender(camada, arvore, 1, folha), *pontas)

    def _raiz_da_arvore(self, camada: int, arvore: int, folha: int | None = None):
        """Raiz de uma árvore de pais e filhos e, se pedido, o caminho de uma folha."""
        nivel = [self._folha(camada, arvore, f) for f in range(1 << self.p.hl)]
        caminho, idx = [], folha
        for altura in range(self.p.hl):
            if idx is not None:
                caminho.append(nivel[idx ^ 1])
                idx >>= 1
            nivel = [self.H(b"pai", _ender(camada, arvore, 2, altura, i), nivel[2 * i], nivel[2 * i + 1])
                     for i in range(len(nivel) // 2)]
        return nivel[0], caminho

    # ---- floresta (poucas vezes) ----
    def _floresta_assinar(self, indices: list[int], arvore: int, folha: int):
        p, pedacos, raizes = self.p, [], []
        for t, idx in enumerate(indices):
            segredos = [self._segredo(b"fsegredo", _ender(0, arvore, 3, folha, t, i)) for i in range(1 << p.a)]
            nivel = [self.H(b"ffolha", _ender(0, arvore, 4, folha, t, i), s) for i, s in enumerate(segredos)]
            pedacos.append(segredos[idx])
            i = idx
            for altura in range(p.a):
                pedacos.append(nivel[i ^ 1])
                i >>= 1
                nivel = [self.H(b"fpai", _ender(0, arvore, 5, folha, t * 64 + altura, j), nivel[2 * j], nivel[2 * j + 1])
                         for j in range(len(nivel) // 2)]
            raizes.append(nivel[0])
        return pedacos, self.H(b"fraiz", _ender(0, arvore, 6, folha), *raizes)

    # ---- mensagem -> sorteio ----
    def _sortear(self, R: bytes, publica_topo: bytes, dados: bytes):
        p = self.p
        bits_f = p.k * p.a
        total = (bits_f + 7) // 8 + (p.h + 7) // 8
        md = self._bruto(b"msg", p.cabecalho, R, self.ident, publica_topo, dados, tamanho=total)
        numero = int.from_bytes(md[: (bits_f + 7) // 8], "big") >> ((-bits_f) % 8)
        indices = [(numero >> (p.a * (p.k - 1 - t))) & ((1 << p.a) - 1) for t in range(p.k)]
        lugar = int.from_bytes(md[(bits_f + 7) // 8:], "big") & ((1 << p.h) - 1)
        return indices, lugar >> p.hl, lugar & ((1 << p.hl) - 1)

    def assinar(self, dados: bytes) -> bytes:
        p = self.p
        R = self._bruto(b"sorteio", self.semente, self.ident, dados)      # sem contador: sai da mensagem
        indices, arvore, folha = self._sortear(R, self.topo, dados)
        pedacos, raiz = self._floresta_assinar(indices, arvore, folha)
        partes = [p.cabecalho, self.ident, self.topo, R, *pedacos]
        for camada in range(p.d):
            passos = self._passos(raiz)
            partes += [self._andar(self._segredo(b"segredo", _ender(camada, arvore, 0, folha, i)), 0, passos[i],
                                   camada, arvore, folha, i) for i in range(p.correntes)]
            raiz, caminho = self._raiz_da_arvore(camada, arvore, folha)
            partes += caminho
            folha, arvore = arvore & ((1 << p.hl) - 1), arvore >> p.hl
        return b"".join(partes)

    def publica(self) -> bytes:
        return endereco_publico(self.p, self.ident, self.topo)


def endereco_publico(p: Parametros, ident: bytes, topo: bytes) -> bytes:
    """Chave pública de 32 bytes, como na Capsula de hoje."""
    return hashlib.shake_256(bytes([8]) + b"endereco" + p.cabecalho + ident + topo).digest(32)


class _Conferente(Capsula):
    """Só confere: não tem semente."""

    def __init__(self, p: Parametros, ident: bytes):
        self.p, self.ident, self.semente, self.topo = p, ident, b"", b""


def conferir(publica: bytes, dados: bytes, assinatura: bytes) -> bool:
    if len(assinatura) < 5:
        return False
    n, h, d, a, k = assinatura[:5]
    if n not in (16, 24, 32) or d == 0 or h % d or not (1 <= a <= 20) or not (1 <= k <= 64) or h > 72:
        return False
    p = Parametros("", n, h, d, a, k)
    if len(assinatura) != 5 + 2 * n + p.assinatura:
        return False
    pos = 5
    def ler() -> bytes:
        nonlocal pos
        pos += n
        return assinatura[pos - n: pos]
    ident, topo = ler(), ler()
    if endereco_publico(p, ident, topo) != publica:
        return False
    c = _Conferente(p, ident)
    R = ler()
    indices, arvore, folha = c._sortear(R, topo, dados)
    raizes = []
    for t, idx in enumerate(indices):
        no = c.H(b"ffolha", _ender(0, arvore, 4, folha, t, idx), ler())
        for altura in range(p.a):
            irmao = ler()
            par = (no, irmao) if idx % 2 == 0 else (irmao, no)
            idx >>= 1
            no = c.H(b"fpai", _ender(0, arvore, 5, folha, t * 64 + altura, idx), *par)
        raizes.append(no)
    raiz = c.H(b"fraiz", _ender(0, arvore, 6, folha), *raizes)
    for camada in range(p.d):
        passos = c._passos(raiz)
        pontas = [c._andar(ler(), passos[i], W - 1 - passos[i], camada, arvore, folha, i) for i in range(p.correntes)]
        no, idx = c.H(b"ponta", _ender(camada, arvore, 1, folha), *pontas), folha
        for altura in range(p.hl):
            irmao = ler()
            par = (no, irmao) if idx % 2 == 0 else (irmao, no)
            idx >>= 1
            no = c.H(b"pai", _ender(camada, arvore, 2, altura, idx), *par)
        raiz = no
        folha, arvore = arvore & ((1 << p.hl) - 1), arvore >> p.hl
    return raiz == topo


def _medir(p: Parametros, rapido: bool) -> dict:
    t0 = time.time(); CONTADOR_DE_HASHES[0] = 0
    c = Capsula(p, secrets.token_bytes(32))
    t_abrir, h_abrir = time.time() - t0, CONTADOR_DE_HASHES[0]
    msg = b"capsula-tx-v1\nCAPSa\nnonce\nCAPSb\n100000000\nCEDUCOIN"
    t0 = time.time(); CONTADOR_DE_HASHES[0] = 0
    s = c.assinar(msg)
    t_assinar, h_assinar = time.time() - t0, CONTADOR_DE_HASHES[0]
    t0 = time.time(); CONTADOR_DE_HASHES[0] = 0
    ok = conferir(c.publica(), msg, s)
    t_conferir, h_conferir = time.time() - t0, CONTADOR_DE_HASHES[0]
    assert ok, "assinatura verdadeira tem de conferir"
    assert c.assinar(msg) == s, "mesma mensagem, mesma assinatura (não há contador)"
    assert not conferir(c.publica(), msg + b"!", s), "mensagem trocada tem de falhar"
    falhas = 0
    posicoes = [5, len(s) // 3, len(s) // 2, len(s) - 1] if rapido else range(0, len(s), max(1, len(s) // 40))
    for i in posicoes:
        ruim = bytearray(s); ruim[i] ^= 1
        falhas += not conferir(c.publica(), msg, bytes(ruim))
    assert falhas == len(list(posicoes)), "assinatura estragada tem de falhar"
    outra = Capsula(p, secrets.token_bytes(32))
    assert not conferir(outra.publica(), msg, s), "chave de outra pessoa tem de falhar"
    return {"nome": p.nome, "bytes": len(s), "abrir_s": t_abrir, "abrir_hashes": h_abrir, "assinar_s": t_assinar,
            "assinar_hashes": h_assinar, "conferir_s": t_conferir, "conferir_hashes": h_conferir,
            "limite": f"2^{p.h} florestas"}


if __name__ == "__main__":
    import sys
    quais = [RAPIDA, PEQUENA, MEDIA, GRANDE] if "--todas" in sys.argv else [RAPIDA, PEQUENA]
    print("ESTUDO: Capsula sem contador. Tamanho inclui 5 bytes de parâmetros + ident + topo.\n")
    print(f"{'opção':<18}{'assinatura':>12}{'abrir':>9}{'assinar':>10}{'hashes p/ assinar':>20}{'conferir':>10}")
    for p in quais:
        r = _medir(p, rapido=True)
        print(f"{r['nome']:<18}{r['bytes']:>10} B{r['abrir_s']:>8.2f}s{r['assinar_s']:>9.2f}s{r['assinar_hashes']:>20,}"
              f"{r['conferir_s']:>9.3f}s".replace(",", "."))
    print("\nTodas: assinatura verdadeira confere; mensagem trocada, assinatura estragada e chave alheia falham;")
    print("assinar a mesma mensagem duas vezes dá a mesma assinatura, sem guardar nada entre uma e outra.")
