"""Conferir a assinatura do DONO de um endereço: carteira comum ou tríade.

O dono de um endereço CAPS tem uma "chave" pública de 32 bytes, e o endereço é
"CAPS" + 40 hex de sha256("capsula_endereco_v3:" + chave) (wallet/endereco.py).

  - carteira comum: a chave é a chave pública da assinatura da Capsula
    (crypto/capsula_assinatura.py);
  - tríade: a chave é o CENTRO da tríade (crypto/triade.py), que mistura as
    marcas das três árvores.

As duas assinaturas não se confundem pelo primeiro byte: a comum começa com o
tamanho n do nível (16, 24 ou 32) e a da tríade com a versão dela (1). Nenhuma
assinatura comum começa com 1, então a chain de antes continua valendo igual.

Só para os donos de endereço: pedidos, transações, cartão e mensagens do chat,
desafio de login e documentos. Validadores e operador continuam com a
assinatura comum (consenso/bft.py, consenso/autorizacao.conferir_autoridade).

ESTUDO: sem revisão de especialista. Rede de teste, moedas sem valor.
"""

from __future__ import annotations

from capsula.crypto import capsula_assinatura as A
from capsula.crypto import triade as T

PRIMEIRO_BYTE_DA_TRIADE = T.VERSAO


def eh_triade(assinatura: bytes) -> bool:
    return len(assinatura) > 0 and assinatura[0] == PRIMEIRO_BYTE_DA_TRIADE


def conferir_dono(chave: bytes, dados: bytes, assinatura: bytes) -> bool:
    """Verdadeiro só se `assinatura` de `dados` fecha na `chave` de 32 bytes."""
    try:
        chave, dados, assinatura = bytes(chave), bytes(dados), bytes(assinatura)
    except (TypeError, ValueError):
        return False
    if len(chave) != 32 or not assinatura:
        return False
    if eh_triade(assinatura):
        return T.conferir(chave, dados, assinatura)
    try:
        return A.conferir(chave, dados, assinatura)
    except Exception:
        return False


def conferir_dono_hex(chave_hex: str, dados: bytes, assinatura_hex: str) -> bool:
    try:
        return conferir_dono(bytes.fromhex(str(chave_hex)), dados, bytes.fromhex(str(assinatura_hex)))
    except (TypeError, ValueError):
        return False
