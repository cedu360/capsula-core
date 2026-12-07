"""
Assinatura de consenso — Ed25519 POR NÓ (sem segredo compartilhado).

Antes: HMAC com um CAPSULA_CONSENSUS_SECRET único para todos os nós — qualquer
nó (ou quem vazasse o segredo) podia forjar o voto de qualquer outro.

Agora: cada nó tem seu PRÓPRIO par de chaves Ed25519.
  - assina com a sua chave PRIVADA (CAPSULA_NODE_PRIVKEY, secreta, só nele)
  - os outros verificam com a chave PÚBLICA dele (registrada em CAPSULA_CONSENSUS_NODES)
Ninguém consegue forjar o voto de outro nó. É o primeiro degrau real de "trustless".

Gerar as chaves de um nó (rode uma vez):
    python -m capsula.consensus.signing
"""
from __future__ import annotations

import os

from cryptography.hazmat.primitives.asymmetric.ed25519 import (
    Ed25519PrivateKey,
    Ed25519PublicKey,
)
from cryptography.hazmat.primitives import serialization
from cryptography.exceptions import InvalidSignature


class ConsensusAuthError(Exception):
    pass


# ------------------------------------------------------------------
# geração de chaves (uma vez por nó)
# ------------------------------------------------------------------
def generate_keypair() -> tuple[str, str]:
    """Retorna (priv_hex, pub_hex). Guarde priv_hex em CAPSULA_NODE_PRIVKEY (segredo
    LOCAL do nó); publique pub_hex no registro (CAPSULA_CONSENSUS_NODES)."""
    priv = Ed25519PrivateKey.generate()
    priv_hex = priv.private_bytes(
        serialization.Encoding.Raw,
        serialization.PrivateFormat.Raw,
        serialization.NoEncryption(),
    ).hex()
    pub_hex = priv.public_key().public_bytes(
        serialization.Encoding.Raw,
        serialization.PublicFormat.Raw,
    ).hex()
    return priv_hex, pub_hex


# ------------------------------------------------------------------
# assinar (com a chave privada DESTE nó)
# ------------------------------------------------------------------
def _load_self_private() -> Ed25519PrivateKey:
    s = os.environ.get("CAPSULA_NODE_PRIVKEY", "").strip()
    if not s:
        raise ConsensusAuthError(
            "CAPSULA_NODE_PRIVKEY não definido (chave privada Ed25519 deste nó). "
            "Gere com: python -m capsula.consensus.signing"
        )
    try:
        return Ed25519PrivateKey.from_private_bytes(bytes.fromhex(s))
    except Exception as e:
        raise ConsensusAuthError(f"CAPSULA_NODE_PRIVKEY inválida: {e}")


def sign_body(body: bytes) -> str:
    """Assina o corpo com a chave privada deste nó. Retorna a assinatura em hex."""
    return _load_self_private().sign(body).hex()


def self_public_key_hex() -> str:
    """Chave pública deste nó (pra registrar/anunciar)."""
    pub = _load_self_private().public_key()
    return pub.public_bytes(
        serialization.Encoding.Raw, serialization.PublicFormat.Raw
    ).hex()


# ------------------------------------------------------------------
# verificar (com a chave PÚBLICA do nó que assinou)
# ------------------------------------------------------------------
def verify_body(body: bytes, sig_hex: str, pubkey_hex: str) -> bool:
    """True se `sig_hex` for uma assinatura válida de `body` feita pela chave
    privada correspondente a `pubkey_hex`. Sem segredo compartilhado."""
    try:
        if not pubkey_hex or not sig_hex:
            return False
        pub = Ed25519PublicKey.from_public_bytes(bytes.fromhex(pubkey_hex.strip()))
        pub.verify(bytes.fromhex(sig_hex.strip()), body)
        return True
    except (InvalidSignature, ValueError, Exception):
        return False


if __name__ == "__main__":
    priv, pub = generate_keypair()
    print("=== novo par de chaves de nó (Ed25519) ===")
    print("\n1) coloque a PRIVADA no ambiente DESTE nó (nunca compartilhe):")
    print(f"   CAPSULA_NODE_PRIVKEY={priv}")
    print("\n2) publique a PÚBLICA no registro (todos os nós), no formato")
    print("   CAPSULA_CONSENSUS_NODES=\"<id>=<url>|<pubkey>\":")
    print(f"   pubkey = {pub}")
