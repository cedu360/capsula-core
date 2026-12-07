"""Assinatura da Capsula, sem contador.

É a única assinatura da rede: usuários, operador e validadores. Não usa curva
elíptica nem reticulados. Depende só da mistura de mão única SHAKE-256.

A versão anterior gastava uma chave de uso único por assinatura e precisava
lembrar qual tinha sido a última (o contador da "vez"). Quem perdia o contador,
ou abria a mesma carteira em dois aparelhos, podia repetir uma vez, e repetir
uma vez permite forjar. Esta versão não guarda nada entre uma assinatura e outra.

Como funciona
  1. Correntes. Um número secreto misturado 15 vezes seguidas. Para assinar um
     algarismo de 0 a 15, o dono anda a corrente esse tanto; quem confere termina
     de andar e tem de chegar na ponta pública. Um conjunto de correntes assina
     UMA coisa só (uso único).
  2. Árvores de pais e filhos. As pontas de vários conjuntos de correntes são as
     folhas de uma árvore; o topo dela é assinado por um conjunto da árvore de
     cima, e assim por diante, em `d` camadas. No total são 2^h folhas (h = 66
     ou 68): ninguém percorre isso, só se calcula o caminho da folha usada.
  3. Sorteio. A folha de cada assinatura sai da própria mensagem (misturada com
     a semente). Não existe número para guardar.
  4. Floresta de poucas vezes. Como sorteio pode repetir, o que fica na folha de
     baixo não é de uso único: são `k` árvores pequenas de 2^a segredos, e a
     mensagem escolhe um segredo de cada. Repetir a mesma floresta algumas vezes
     não entrega o bastante para forjar.

É o desenho da família SPHINCS+ (padronizada pelo NIST como SLH-DSA), escrito com
os rótulos e a forma da Capsula. Os três níveis usam os mesmos números (n, h, d,
a, k) dos conjuntos "f" daquele padrão. NÃO é uma implementação do padrão: os
bytes são outros e uma assinatura daqui não confere lá, nem o contrário.

Formato da assinatura
    5 bytes   n, h, d, a, k           (o nível)
    n bytes   ident                   (público, sai da semente)
    n bytes   topo                    (topo da árvore mais alta)
    n bytes   R                       (o sorteio desta mensagem)
    k x (1 + a) x n                   floresta: o segredo escolhido e o caminho dele
    d x (2n + 3 + h/d) x n            por camada: as correntes e o caminho da folha

Chave pública (32 bytes, em todos os níveis)
    SHAKE-256( 0x08 "endereco" | n h d a k | ident | topo )

Assinar a mesma mensagem duas vezes dá a mesma assinatura.

Para trocar as chamadas sem reescrever cada lugar, este módulo oferece SigningKey,
VerifyKey e BadSignatureError com a mesma forma de uso que o código já tinha.

ESTUDO: desenho e código sem revisão de especialista. Não usar para proteger
valor real.
"""

from __future__ import annotations

import hashlib
import secrets
import struct
import threading
from dataclasses import dataclass
from typing import Optional

W = 16                      # cada corrente anda de 0 a 15
N_PUBLICA = 32              # a chave pública tem 32 bytes em todos os níveis
N_SEMENTE = 32
N = N_PUBLICA               # nome antigo, usado por quem só quer o tamanho da chave pública

_shake = hashlib.shake_256
_ENDER = struct.Struct(">BQBIII")       # camada, árvore, tipo, x, y, z  (22 bytes)

# tipos de endereço dentro das misturas
_T_CORRENTE, _T_PONTA, _T_PAI, _T_FSEGREDO, _T_FFOLHA, _T_FPAI, _T_FRAIZ = 0, 1, 2, 3, 4, 5, 6


@dataclass(frozen=True)
class Nivel:
    nome: str
    n: int                  # bytes de cada mistura
    h: int                  # altura total (2^h folhas)
    d: int                  # camadas de árvores
    a: int                  # altura de cada árvore da floresta
    k: int                  # árvores na floresta

    @property
    def hl(self) -> int:    # altura de cada árvore de uma camada
        return self.h // self.d

    @property
    def correntes(self) -> int:
        return 2 * self.n + 3

    @property
    def cabecalho(self) -> bytes:
        return bytes([self.n, self.h, self.d, self.a, self.k])

    @property
    def tamanho(self) -> int:
        """Bytes de uma assinatura deste nível."""
        return 5 + self.n * (3 + self.k * (self.a + 1) + self.d * (self.correntes + self.hl))


RAPIDA = Nivel("rapida", 16, 66, 22, 6, 33)     # 17.125 bytes
MEDIA = Nivel("media", 24, 66, 22, 8, 33)       # 35.717 bytes
FORTE = Nivel("forte", 32, 68, 17, 9, 35)       # 49.925 bytes

# Só estes níveis conferem. A chave pública amarra o nível: uma chave criada num
# nível não aceita assinatura de outro.
NIVEIS = {x.cabecalho: x for x in (RAPIDA, MEDIA, FORTE)}
NIVEIS_POR_NOME = {x.nome: x for x in NIVEIS.values()}

PADRAO = FORTE              # o nível das carteiras, do operador e dos validadores da rede


def _ender(camada: int, arvore: int, tipo: int, x: int = 0, y: int = 0, z: int = 0) -> bytes:
    return _ENDER.pack(camada, arvore, tipo, x, y, z)


def _rot(rotulo: bytes) -> bytes:
    return bytes([len(rotulo)]) + rotulo


def _passos(dados: bytes) -> list[int]:
    """2n algarismos de 0 a 15 mais a soma de conferência (impede aumentar os passos)."""
    d = [v for b in dados for v in (b >> 4, b & 15)]
    falta = sum(W - 1 - v for v in d)
    return d + [(falta >> 8) & 15, (falta >> 4) & 15, falta & 15]


def _publica(nivel: Nivel, ident: bytes, topo: bytes) -> bytes:
    return _shake(_rot(b"endereco") + nivel.cabecalho + ident + topo).digest(N_PUBLICA)


class _Misturas:
    """As misturas públicas de uma chave: todas levam o identificador dela."""

    def __init__(self, nivel: Nivel, ident: bytes):
        self.nivel, self.ident, self.n = nivel, ident, nivel.n
        self._corrente = _rot(b"corrente") + ident
        self._pre = {r: _rot(r) + ident for r in (b"ponta", b"pai", b"ffolha", b"fpai", b"fraiz")}

    def H(self, rotulo: bytes, ender: bytes, *partes: bytes) -> bytes:
        return _shake(self._pre[rotulo] + ender + b"".join(partes)).digest(self.n)

    def andar(self, valor: bytes, de: int, passos: int, camada: int, arvore: int, folha: int, i: int) -> bytes:
        pre, n = self._corrente, self.n
        for j in range(de, de + passos):
            valor = _shake(pre + _ENDER.pack(camada, arvore, _T_CORRENTE, folha, i, j) + valor).digest(n)
        return valor

    def sortear(self, R: bytes, topo: bytes, dados: bytes) -> tuple[list[int], int, int]:
        """Da mensagem saem: um segredo de cada árvore da floresta, a árvore e a folha."""
        p = self.nivel
        bits_f = p.k * p.a
        bytes_f = (bits_f + 7) // 8
        md = _shake(_rot(b"msg") + p.cabecalho + R + self.ident + topo + dados).digest(bytes_f + (p.h + 7) // 8)
        numero = int.from_bytes(md[:bytes_f], "big") >> ((-bits_f) % 8)
        indices = [(numero >> (p.a * (p.k - 1 - t))) & ((1 << p.a) - 1) for t in range(p.k)]
        lugar = int.from_bytes(md[bytes_f:], "big") & ((1 << p.h) - 1)
        return indices, lugar >> p.hl, lugar & ((1 << p.hl) - 1)


class Chave:
    """Chave de assinatura: a semente de 32 bytes e o nível. Não guarda mais nada."""

    _ARVORES_GUARDADAS = 512

    def __init__(self, semente: bytes, nivel: Optional[Nivel] = None):
        if len(semente) != N_SEMENTE:
            raise ValueError("a semente da assinatura precisa ter 32 bytes")
        self.nivel = p = nivel or PADRAO
        if p.cabecalho not in NIVEIS:
            raise ValueError("nível de assinatura desconhecido")
        self.semente = bytes(semente)
        self.ident = _shake(_rot(b"id") + self.semente).digest(p.n)
        self._m = _Misturas(p, self.ident)
        self._segredo = _rot(b"segredo") + self.ident
        self._fsegredo = _rot(b"fsegredo") + self.ident
        self._folhas: dict = {}                 # (camada, árvore) -> folhas: as de cima se repetem
        self._lock = threading.Lock()
        self.topo = self._arvore(p.d - 1, 0, None)[0]
        self.publica = _publica(p, self.ident, self.topo)

    # ---------------------------------------------------------------- correntes
    def _seg(self, camada: int, arvore: int, folha: int, i: int) -> bytes:
        return _shake(self._segredo + _ENDER.pack(camada, arvore, _T_CORRENTE, folha, i, 0) + self.semente).digest(self.nivel.n)

    def _folha(self, camada: int, arvore: int, folha: int) -> bytes:
        m = self._m
        pontas = [m.andar(self._seg(camada, arvore, folha, i), 0, W - 1, camada, arvore, folha, i)
                  for i in range(self.nivel.correntes)]
        return m.H(b"ponta", _ender(camada, arvore, _T_PONTA, folha), *pontas)

    # ---------------------------------------------------------------- árvores
    def _arvore(self, camada: int, arvore: int, folha: Optional[int]) -> tuple[bytes, list[bytes]]:
        """Topo de uma árvore de pais e filhos e, se pedido, o caminho de uma folha."""
        p, m = self.nivel, self._m
        with self._lock:
            nivel = self._folhas.get((camada, arvore))
        if nivel is None:
            nivel = [self._folha(camada, arvore, f) for f in range(1 << p.hl)]
            if camada >= p.d - 3:               # só as três camadas de cima voltam a ser usadas
                with self._lock:
                    if len(self._folhas) >= self._ARVORES_GUARDADAS:
                        self._folhas.clear()
                    self._folhas[(camada, arvore)] = nivel
        caminho, idx = [], folha
        for altura in range(p.hl):
            if idx is not None:
                caminho.append(nivel[idx ^ 1])
                idx >>= 1
            nivel = [m.H(b"pai", _ender(camada, arvore, _T_PAI, altura, i), nivel[2 * i], nivel[2 * i + 1])
                     for i in range(len(nivel) // 2)]
        return nivel[0], caminho

    # ---------------------------------------------------------------- floresta
    def _floresta(self, indices: list[int], arvore: int, folha: int) -> tuple[list[bytes], bytes]:
        p, m, n, pedacos, raizes = self.nivel, self._m, self.nivel.n, [], []
        for t, escolhido in enumerate(indices):
            segredos = [_shake(self._fsegredo + _ENDER.pack(0, arvore, _T_FSEGREDO, folha, t, i) + self.semente).digest(n)
                        for i in range(1 << p.a)]
            nivel = [m.H(b"ffolha", _ender(0, arvore, _T_FFOLHA, folha, t, i), s) for i, s in enumerate(segredos)]
            pedacos.append(segredos[escolhido])
            i = escolhido
            for altura in range(p.a):
                pedacos.append(nivel[i ^ 1])
                i >>= 1
                nivel = [m.H(b"fpai", _ender(0, arvore, _T_FPAI, folha, t * 64 + altura, j), nivel[2 * j], nivel[2 * j + 1])
                         for j in range(len(nivel) // 2)]
            raizes.append(nivel[0])
        return pedacos, m.H(b"fraiz", _ender(0, arvore, _T_FRAIZ, folha), *raizes)

    # ---------------------------------------------------------------- assinar
    def assinar(self, dados: bytes) -> bytes:
        p, m = self.nivel, self._m
        dados = bytes(dados)
        R = _shake(_rot(b"sorteio") + self.semente + self.ident + dados).digest(p.n)
        indices, arvore, folha = m.sortear(R, self.topo, dados)
        pedacos, raiz = self._floresta(indices, arvore, folha)
        partes = [p.cabecalho, self.ident, self.topo, R, *pedacos]
        for camada in range(p.d):
            passos = _passos(raiz)
            partes += [m.andar(self._seg(camada, arvore, folha, i), 0, passos[i], camada, arvore, folha, i)
                       for i in range(p.correntes)]
            raiz, caminho = self._arvore(camada, arvore, folha)
            partes += caminho
            folha, arvore = arvore & ((1 << p.hl) - 1), arvore >> p.hl
        return b"".join(partes)


def nivel_da_assinatura(assinatura: bytes) -> Optional[Nivel]:
    return NIVEIS.get(bytes(assinatura[:5]))


def tamanho_da_assinatura(nivel: Optional[Nivel] = None) -> int:
    return (nivel or PADRAO).tamanho


def conferir(publica: bytes, dados: bytes, assinatura: bytes) -> bool:
    """Verdadeiro só se `assinatura` foi feita por quem tem a semente de `publica`."""
    try:
        publica, dados, assinatura = bytes(publica), bytes(dados), bytes(assinatura)
        p = NIVEIS.get(assinatura[:5])
        if p is None or len(publica) != N_PUBLICA or len(assinatura) != p.tamanho:
            return False
        n, pos = p.n, 5

        def ler() -> bytes:
            nonlocal pos
            pos += n
            return assinatura[pos - n:pos]

        ident, topo = ler(), ler()
        if _publica(p, ident, topo) != publica:
            return False
        m = _Misturas(p, ident)
        R = ler()
        indices, arvore, folha = m.sortear(R, topo, dados)
        raizes = []
        for t, idx in enumerate(indices):
            no = m.H(b"ffolha", _ender(0, arvore, _T_FFOLHA, folha, t, idx), ler())
            for altura in range(p.a):
                irmao = ler()
                par = (no, irmao) if idx % 2 == 0 else (irmao, no)
                idx >>= 1
                no = m.H(b"fpai", _ender(0, arvore, _T_FPAI, folha, t * 64 + altura, idx), *par)
            raizes.append(no)
        raiz = m.H(b"fraiz", _ender(0, arvore, _T_FRAIZ, folha), *raizes)
        for camada in range(p.d):
            passos = _passos(raiz)
            pontas = [m.andar(ler(), passos[i], W - 1 - passos[i], camada, arvore, folha, i) for i in range(p.correntes)]
            no, idx = m.H(b"ponta", _ender(camada, arvore, _T_PONTA, folha), *pontas), folha
            for altura in range(p.hl):
                irmao = ler()
                par = (no, irmao) if idx % 2 == 0 else (irmao, no)
                idx >>= 1
                no = m.H(b"pai", _ender(camada, arvore, _T_PAI, altura, idx), *par)
            raiz = no
            folha, arvore = arvore & ((1 << p.hl) - 1), arvore >> p.hl
        return pos == len(assinatura) and raiz == topo
    except Exception:
        return False


# ---------------------------------------------------------------------------
# Uma chave aberta por semente no processo: o topo custa para calcular
# ---------------------------------------------------------------------------

_CHAVES: dict = {}
_CHAVES_LOCK = threading.Lock()


def chave_de(semente: bytes, nivel: Optional[Nivel] = None) -> Chave:
    nivel = nivel or PADRAO
    k = (bytes(semente), nivel.cabecalho)
    with _CHAVES_LOCK:
        c = _CHAVES.get(k)
    if c is None:
        c = Chave(semente, nivel)
        with _CHAVES_LOCK:
            if len(_CHAVES) >= 256:
                _CHAVES.clear()
            c = _CHAVES.setdefault(k, c)
    return c


# ---------------------------------------------------------------------------
# Mesma forma de uso que o código tinha com o Ed25519
# ---------------------------------------------------------------------------

class BadSignatureError(Exception):
    pass


class _Assinado:
    def __init__(self, assinatura: bytes):
        self.signature = assinatura


class VerifyKey:
    def __init__(self, chave: bytes):
        chave = bytes(chave)
        if len(chave) != N_PUBLICA:
            raise ValueError("chave pública precisa ter 32 bytes")
        self._chave = chave

    def encode(self) -> bytes:
        return self._chave

    def __bytes__(self) -> bytes:
        return self._chave

    def verify(self, dados: bytes, assinatura: bytes) -> bytes:
        if not conferir(self._chave, dados, bytes(assinatura)):
            raise BadSignatureError("assinatura não confere")
        return dados


class ChaveInvalida(ValueError):
    """Texto de chave privada que esta assinatura não aceita (formato antigo, nível desconhecido, tamanho errado)."""


class SigningKey:
    """Chave privada. O texto dela é a semente em hex; ':media' ou ':rapida' no fim se não for o nível da rede."""

    def __init__(self, semente: bytes, *, nivel: Optional[Nivel] = None):
        self._chave = chave_de(bytes(semente), nivel)
        self.verify_key = VerifyKey(self._chave.publica)

    @classmethod
    def generate(cls, *, nivel: Optional[Nivel] = None) -> "SigningKey":
        return cls(secrets.token_bytes(N_SEMENTE), nivel=nivel)

    @classmethod
    def de_texto(cls, texto: str) -> "SigningKey":
        """Lê o texto de `texto()`. Levanta ChaveInvalida (um ValueError) com o motivo.

        Não existe migração da chave antiga (com contador): ela não vira uma chave
        desta assinatura. Quem tiver uma gera outra com SigningKey.generate().
        """
        hexa, _, nome = str(texto).strip().partition(":")
        if nome and nome not in NIVEIS_POR_NOME:
            raise ChaveInvalida(
                "chave do formato antigo (com contador) ou de nível desconhecido: "
                "a rede usa a assinatura sem contador e precisa de chaves novas")
        try:
            semente = bytes.fromhex(hexa)
        except ValueError:
            raise ChaveInvalida("chave privada não é hexadecimal") from None
        if len(semente) != N_SEMENTE:
            raise ChaveInvalida(f"chave privada precisa ter {N_SEMENTE} bytes ({2 * N_SEMENTE} hex), veio com {len(semente)}")
        return cls(semente, nivel=NIVEIS_POR_NOME[nome] if nome else None)

    def texto(self) -> str:
        c = self._chave
        return c.semente.hex() + ("" if c.nivel == PADRAO else ":" + c.nivel.nome)

    def encode(self) -> bytes:
        return self._chave.semente

    def __bytes__(self) -> bytes:
        return self._chave.semente

    @property
    def nivel(self) -> Nivel:
        return self._chave.nivel

    def sign(self, dados: bytes) -> _Assinado:
        return _Assinado(self._chave.assinar(bytes(dados)))
