"""Tríade Capsula: três pontas, três árvores, um centro. ESTUDO.

Ideia do Carlos: as três folhas que ficam com a pessoa são as três pontas de um
triângulo, as árvores de assinatura nascem delas e se encontram num ponto só, o
centro, que é o número público (vira o endereço CAPS).

Usa a assinatura da rede (capsula/crypto/capsula_assinatura.py, sem contador)
como peça pronta e só acrescenta o triângulo por cima: cada ramo é uma árvore de
assinatura inteira. Nada aqui muda o formato da assinatura comum.

Na rede, `conferir` é chamado por crypto/assinatura_dono.py: o centro ocupa o
lugar da chave pública (32 bytes), o endereço sai do centro pela mesma conta, e
a assinatura de tríade se distingue da comum pelo primeiro byte (VERSAO = 1; a
comum começa com n = 16, 24 ou 32). Formato em capsula/TRIADE.md.

Dois modos
  LADOS  (2 de 3)  cada árvore nasce de um LADO do triângulo, isto é, de duas
                   pontas juntas. Quaisquer duas pontas assinam. Uma assinatura
                   só, mais 132 bytes.
  PONTAS (3 de 3)  cada árvore nasce de uma ponta. As três assinam juntas. Três
                   assinaturas.

Peças (todas são SHAKE-256 com rótulo, como no resto da Capsula)
  ident          sal público da tríade, 32 bytes, sorteado na criação
  selo           a frase secreta opcional, esticada (muitas voltas de mistura)
  k[v]           segredo da ponta v = M("triade-ponta" | ident | v | ponta | selo)
  semente do ramo
      LADOS:     M("triade-lado" | ident | lado | k[i] | k[j])
      PONTAS:    M("triade-so"   | ident | v    | k[v])
  pub[r]         chave pública da assinatura da Capsula feita com essa semente
  c[r]           compromisso do ramo = M("triade-ramo" | ident | r | pub[r])
  centro         M("triade-centro" | modo | nível | tem_frase | ident | c0 | c1 | c2)

O que cada escolha evita
  - O centro entra na mensagem assinada. Uma assinatura de um ramo não vale
    para outro centro, nem para o ramo sozinho como se fosse carteira comum.
  - O centro guarda compromissos, não as chaves dos ramos. Ao assinar com um
    lado, os outros dois continuam sem aparecer.
  - O modo, o nível e "tem frase" entram no centro. Não dá para apresentar uma
    tríade de 3 como se fosse de 2, nem trocar o nível.

A ficha pública
  Quem tem só duas pontas não consegue recalcular o compromisso dos outros dois
  ramos. Por isso existe a ficha: ident + c0 + c1 + c2 (128 bytes, nada secreto).
  Ela acompanha cada papel, ou fica registrada em lugar público. Sem a ficha,
  duas pontas não assinam.

Limites, ditos com todas as letras
  - A força nunca passa a da assinatura de baixo. O triângulo não deixa a
    mistura mais difícil de quebrar. O que ele dá é depender de mais de um papel.
  - No modo PONTAS cada árvore depende de uma ponta só. Com pontas pequenas
    (8 palavras = 88 bits), cada ponta pode ser atacada em separado.
  - A frase só protege se for longa. As voltas de mistura atrasam cada tentativa,
    mas uma senha curta de poucos dígitos continua sendo testada rápido por
    quem já tem os papéis.
  - Depois de assinar com duas pontas porque a terceira sumiu, o certo é criar
    uma tríade nova e mandar tudo para ela. Este arquivo não faz isso sozinho.

ESTUDO: desenho e código sem revisão de especialista. Não usar para proteger
valor real.
"""

from __future__ import annotations

import hashlib
import hmac
import secrets
from dataclasses import dataclass
from typing import Optional, Sequence

from capsula.crypto import capsula_assinatura as A

VERSAO = 1
PONTAS = 1                  # 3 de 3: árvores nascem das pontas
LADOS = 2                   # 2 de 3: árvores nascem dos lados
PARES = ((0, 1), (1, 2), (2, 0))    # lado 0 = pontas 1 e 2, lado 1 = pontas 2 e 3, lado 2 = pontas 3 e 1
N = 32
VOLTAS_DA_FRASE = 1 << 20   # cerca de meio segundo por tentativa neste Python
MENOR_PONTA = 11            # bytes: 8 palavras guardam 88 bits

_CAB = 4                    # versão, modo, ramo, tem_frase
_SEM_RAMO = 0xFF


def _M(rotulo: bytes, *partes: bytes, n: int = N) -> bytes:
    return hashlib.shake_256(bytes([len(rotulo)]) + rotulo + b"".join(partes)).digest(n)


def _medido(dados: bytes) -> bytes:
    """Tamanho na frente: duas entradas diferentes nunca viram os mesmos bytes."""
    return len(dados).to_bytes(4, "big") + dados


def endereco_do_centro(centro: bytes) -> str:
    """O mesmo cálculo de endereço das carteiras comuns, aplicado ao centro."""
    return "CAPS" + hashlib.sha256(b"capsula_endereco_v3:" + bytes(centro)).hexdigest()[:40]


def _selo(ident: bytes, frase: str, voltas: int) -> bytes:
    """A frase secreta, esticada. Sem frase, 32 zeros."""
    frase = " ".join(frase.split())
    if not frase:
        return bytes(N)
    x = _M(b"triade-frase", ident, _medido(frase.encode("utf-8")))
    pre = bytes([len(b"triade-volta")]) + b"triade-volta" + ident
    for _ in range(voltas):
        x = hashlib.shake_256(pre + x).digest(N)
    return x


def _segredo_da_ponta(ident: bytes, v: int, ponta: bytes, selo: bytes) -> bytes:
    return _M(b"triade-ponta", ident, bytes([v]), _medido(ponta), selo)


def _semente_do_ramo(modo: int, ident: bytes, ramo: int, k: Sequence[Optional[bytes]]) -> bytes:
    if modo == LADOS:
        i, j = PARES[ramo]
        return _M(b"triade-lado", ident, bytes([ramo]), k[i], k[j])
    return _M(b"triade-so", ident, bytes([ramo]), k[ramo])


def _compromisso(ident: bytes, ramo: int, pub: bytes) -> bytes:
    return _M(b"triade-ramo", ident, bytes([ramo]), pub)


def _centro(modo: int, nivel: A.Nivel, tem_frase: int, ident: bytes, c: Sequence[bytes]) -> bytes:
    return _M(b"triade-centro", bytes([modo]), nivel.cabecalho, bytes([tem_frase]), ident, c[0], c[1], c[2])


def _mensagem(modo: int, ramo: int, ident: bytes, centro: bytes, dados: bytes) -> bytes:
    """O que cada ramo assina de verdade: os dados amarrados ao centro e ao ramo."""
    return bytes([len(b"triade-msg")]) + b"triade-msg" + bytes([VERSAO, modo, ramo]) + ident + centro + dados


@dataclass(frozen=True)
class Ficha:
    """A parte pública da tríade. Pode ficar em qualquer lugar: não abre nada."""

    modo: int
    nivel: A.Nivel
    tem_frase: int
    ident: bytes
    compromissos: tuple

    @property
    def centro(self) -> bytes:
        return _centro(self.modo, self.nivel, self.tem_frase, self.ident, self.compromissos)

    @property
    def endereco(self) -> str:
        return endereco_do_centro(self.centro)

    def texto(self) -> str:
        corpo = bytes([VERSAO, self.modo, self.tem_frase]) + self.nivel.cabecalho + self.ident + b"".join(self.compromissos)
        return "CAPSULA-TRIADE-1:" + corpo.hex() + ":" + _M(b"triade-ficha", corpo, n=6).hex()

    @classmethod
    def de_texto(cls, texto: str) -> "Ficha":
        partes = texto.strip().split(":")
        if len(partes) != 3 or partes[0] != "CAPSULA-TRIADE-1":
            raise ValueError("isto não é uma ficha da tríade")
        try:
            corpo, conf = bytes.fromhex(partes[1]), bytes.fromhex(partes[2])
        except ValueError:
            raise ValueError("ficha da tríade ilegível") from None
        if len(corpo) != 8 + 4 * N or not hmac.compare_digest(conf, _M(b"triade-ficha", corpo, n=6)):
            raise ValueError("ficha da tríade com erro de leitura")
        nivel = A.NIVEIS.get(corpo[3:8])
        if corpo[0] != VERSAO or corpo[1] not in (PONTAS, LADOS) or corpo[2] not in (0, 1) or nivel is None:
            raise ValueError("ficha da tríade de um tipo desconhecido")
        r = corpo[8:]
        return cls(corpo[1], nivel, corpo[2], r[:N], (r[N:2 * N], r[2 * N:3 * N], r[3 * N:]))


def criar(pontas: Sequence[bytes], *, modo: int = LADOS, frase: str = "", nivel: Optional[A.Nivel] = None,
          ident: Optional[bytes] = None, voltas: int = VOLTAS_DA_FRASE) -> Ficha:
    """Monta a tríade a partir das três pontas e devolve a ficha pública."""
    nivel = nivel or A.PADRAO
    if modo not in (PONTAS, LADOS):
        raise ValueError("modo desconhecido")
    pontas = [bytes(p) for p in pontas]
    if len(pontas) != 3 or any(len(p) < MENOR_PONTA for p in pontas):
        raise ValueError("são três pontas, cada uma com pelo menos 11 bytes")
    if len(set(pontas)) != 3:
        raise ValueError("as três pontas precisam ser diferentes")
    ident = bytes(ident) if ident is not None else secrets.token_bytes(N)
    if len(ident) != N:
        raise ValueError("o ident da tríade tem 32 bytes")
    selo = _selo(ident, frase, voltas)
    k = [_segredo_da_ponta(ident, v, pontas[v], selo) for v in range(3)]
    c = tuple(_compromisso(ident, r, A.chave_de(_semente_do_ramo(modo, ident, r, k), nivel).publica) for r in range(3))
    return Ficha(modo, nivel, 1 if " ".join(frase.split()) else 0, ident, c)


def assinar(ficha: Ficha, pontas: dict, dados: bytes, *, frase: str = "", voltas: int = VOLTAS_DA_FRASE) -> bytes:
    """Assina `dados`. `pontas` é {0: ..., 1: ..., 2: ...} só com as que a pessoa tem em mãos."""
    if any(v not in (0, 1, 2) for v in pontas):
        raise ValueError("as pontas são a 0, a 1 e a 2")
    if ficha.tem_frase and not " ".join(frase.split()):
        raise ValueError("esta tríade pede a frase secreta")
    selo = _selo(ficha.ident, frase if ficha.tem_frase else "", voltas)
    k: list = [None, None, None]
    for v, ponta in pontas.items():
        k[v] = _segredo_da_ponta(ficha.ident, v, bytes(ponta), selo)
    centro = ficha.centro
    dados = bytes(dados)

    def ramo_pronto(r: int) -> A.Chave:
        chave = A.chave_de(_semente_do_ramo(ficha.modo, ficha.ident, r, k), ficha.nivel)
        if not hmac.compare_digest(_compromisso(ficha.ident, r, chave.publica), ficha.compromissos[r]):
            raise ValueError("ponta ou frase errada: não fecha com o centro desta tríade")
        return chave

    cab = bytes([VERSAO, ficha.modo])
    if ficha.modo == LADOS:
        lado = next((r for r, (i, j) in enumerate(PARES) if k[i] is not None and k[j] is not None), None)
        if lado is None:
            raise ValueError("são precisas duas pontas para assinar")
        chave = ramo_pronto(lado)
        outros = [ficha.compromissos[r] for r in range(3) if r != lado]
        return (cab + bytes([lado, ficha.tem_frase]) + ficha.ident + chave.publica + outros[0] + outros[1]
                + chave.assinar(_mensagem(LADOS, lado, ficha.ident, centro, dados)))
    if any(x is None for x in k):
        raise ValueError("este modo pede as três pontas")
    chaves = [ramo_pronto(r) for r in range(3)]
    return (cab + bytes([_SEM_RAMO, ficha.tem_frase]) + ficha.ident + b"".join(c.publica for c in chaves)
            + b"".join(c.assinar(_mensagem(PONTAS, r, ficha.ident, centro, dados)) for r, c in enumerate(chaves)))


def conferir(centro: bytes, dados: bytes, assinatura: bytes) -> bool:
    """Verdadeiro só se a assinatura fecha no `centro`. Só usa o que é público."""
    try:
        centro, dados, s = bytes(centro), bytes(dados), bytes(assinatura)
        if len(centro) != N or len(s) < _CAB + 4 * N + 5:
            return False
        versao, modo, ramo, tem_frase = s[0], s[1], s[2], s[3]
        if versao != VERSAO or tem_frase not in (0, 1):
            return False
        ident, resto = s[_CAB:_CAB + N], s[_CAB + N:]
        if modo == LADOS:
            if ramo not in (0, 1, 2):
                return False
            pub, outros, sig = resto[:N], [resto[N:2 * N], resto[2 * N:3 * N]], resto[3 * N:]
            nivel = A.nivel_da_assinatura(sig)
            if nivel is None or len(sig) != nivel.tamanho:
                return False
            c = outros[:]
            c.insert(ramo, _compromisso(ident, ramo, pub))
            if not hmac.compare_digest(_centro(modo, nivel, tem_frase, ident, c), centro):
                return False
            return A.conferir(pub, _mensagem(LADOS, ramo, ident, centro, dados), sig)
        if modo == PONTAS:
            if ramo != _SEM_RAMO:
                return False
            pubs, sigs = [resto[r * N:(r + 1) * N] for r in range(3)], resto[3 * N:]
            nivel = A.nivel_da_assinatura(sigs)
            if nivel is None or len(sigs) != 3 * nivel.tamanho:
                return False
            c = [_compromisso(ident, r, pubs[r]) for r in range(3)]
            if not hmac.compare_digest(_centro(modo, nivel, tem_frase, ident, c), centro):
                return False
            t = nivel.tamanho
            return all(A.conferir(pubs[r], _mensagem(PONTAS, r, ident, centro, dados), sigs[r * t:(r + 1) * t])
                       for r in range(3))
        return False
    except Exception:
        return False


def tamanho(modo: int, nivel: Optional[A.Nivel] = None) -> int:
    t = (nivel or A.PADRAO).tamanho
    return _CAB + 4 * N + (t if modo == LADOS else 3 * t)


def pontas_de_24_palavras(palavras: str) -> list:
    """24 palavras viram três pontas de 8 palavras, na ordem em que foram escritas."""
    p = palavras.lower().split()
    if len(p) != 24:
        raise ValueError("são 24 palavras")
    return [" ".join(p[i:i + 8]).encode("utf-8") for i in (0, 8, 16)]


# --- Das 24 palavras às três pontas ----------------------------------------------------------
#
# A carteira da rede é só as 24 palavras. Delas (da seed do BIP-39) saem as três pontas, de
# 32 bytes cada, e das pontas sai o ident. Nada é sorteado: as mesmas palavras dão sempre o
# mesmo centro e o mesmo endereço. Qualquer par de pontas guarda 512 bits tirados de uma seed
# de 256 bits de sorte, então nenhum lado do triângulo é mais fraco que as 24 palavras.

def pontas_da_seed(seed: bytes) -> list:
    """Da seed do BIP-39 (64 bytes) saem as três pontas, de 32 bytes cada."""
    seed = bytes(seed)
    if len(seed) < 32:
        raise ValueError("seed curta demais")
    base = hashlib.sha256(b"capsula_triade_v1:" + seed).digest()
    return [_M(b"triade-origem", base, bytes([v])) for v in range(3)]


def ident_das_pontas(pontas: Sequence[bytes]) -> bytes:
    """O ident sai das três pontas juntas, na ordem 0, 1, 2. Não revela nenhuma delas."""
    pontas = [bytes(p) for p in pontas]
    if len(pontas) != 3:
        raise ValueError("são três pontas")
    return _M(b"triade-ident", *[_medido(p) for p in pontas])


def criar_da_seed(seed: bytes, *, modo: int = LADOS, nivel: Optional[A.Nivel] = None) -> Ficha:
    """A tríade de uma carteira: pontas e ident saem da seed, sem frase. A rede usa o modo lados."""
    pontas = pontas_da_seed(seed)
    return criar(pontas, modo=modo, nivel=nivel, ident=ident_das_pontas(pontas))


LADO_QUE_ASSINA = 0     # a carteira tem as três pontas; assina sempre com o lado 0 (pontas 0 e 1)


def assinar_da_seed(seed: bytes, dados: bytes, *, nivel: Optional[A.Nivel] = None) -> bytes:
    """A assinatura que a carteira faz: modo lados, lado 0."""
    pontas = pontas_da_seed(seed)
    ficha = criar(pontas, modo=LADOS, nivel=nivel, ident=ident_das_pontas(pontas))
    i, j = PARES[LADO_QUE_ASSINA]
    return assinar(ficha, {i: pontas[i], j: pontas[j]}, dados)
