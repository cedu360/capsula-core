"""Endereço CAPS derivado da CHAVE PÚBLICA — não da seed.

Antes: endereço = "CAPS" + sha256(sha256(seed)). Nada ligava publicamente o
endereço a uma chave, então o único jeito de provar "sou o dono do CAPS…" era
entregar a seed ao servidor. Qualquer assinatura seria inútil: o servidor não
teria como saber de quem é a chave que assinou.

Agora: endereço = "CAPS" + 40 algarismos hex de sha256("capsula_endereco_v3:" + chave_publica).
A chave pública é a da assinatura da Capsula (crypto/capsula_assinatura.py), 32 bytes.
O endereço tem 160 bits (antes eram 80): na rede nova não há endereço antigo a manter.
Qualquer um confere, a partir da chave pública que veio junto da assinatura, se
ela pertence ao endereço. A seed fica no aparelho do dono.

O mesmo cálculo existe em JavaScript (frontend/chaves.js); um teste confere que
os dois chegam ao mesmo endereço.
"""

from __future__ import annotations

import hashlib

DOMINIO = b"capsula_endereco_v3:"


def endereco_de_chave(chave_publica: bytes | str) -> tuple[str, str]:
    """(endereço, fingerprint) de uma chave pública da Capsula, de 32 bytes."""
    if isinstance(chave_publica, str):
        chave_publica = bytes.fromhex(chave_publica)
    if len(chave_publica) != 32:
        raise ValueError("chave pública precisa ter 32 bytes")
    h = hashlib.sha256(DOMINIO + chave_publica).hexdigest()
    return "CAPS" + h[:40], h[:8]
