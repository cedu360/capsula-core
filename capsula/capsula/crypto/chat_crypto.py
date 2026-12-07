"""
Cifra das mensagens entre carteiras Capsula.

Quem tranca é a chave de trancar da Capsula (crypto/capsula_tranca.py), com a matriz
trocando a cada época. Não há mais curva elíptica (X25519) aqui.

  - A semente das mensagens sai das 24 palavras: sha256("capsula_tranca_v1:" + seed BIP-39).
  - A cada época (7 dias) a semente dá uma matriz privada nova e uma chave pública nova.
  - Quem escreve tranca para a chave pública da época que está no cartão do destinatário:
    recebe um segredo de 16 bytes e um pacote (o "token").
  - O segredo passa pelo HKDF-SHA256 e vira a chave AES-256-GCM que cifra o texto.
  - O destinatário refaz a matriz da época escrita na mensagem, abre o token e decifra.

Formato exato em capsula/TRANCA.md. O mesmo existe em frontend/chaves.js.
ESTUDO: a chave de trancar não foi revisada por especialista. Rede de teste.
"""

import hashlib
import os
import time

from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.hkdf import HKDF
from mnemonic import Mnemonic

from capsula.crypto import capsula_tranca as _tranca

_DOMINIO = b"capsula_tranca_v1:"
_HKDF_INFO = b"CAPSULA_CHAT_AES_v2"


def semente_do_chat(mnemonic: str, passphrase: str = "") -> bytes:
    """Semente (32 bytes) de onde saem as matrizes de todas as épocas desta carteira."""
    seed = Mnemonic("english").to_seed(mnemonic.strip().lower(), passphrase)
    return hashlib.sha256(_DOMINIO + seed).digest()


def epoca_atual(agora: float | None = None) -> int:
    return _tranca.epoca_de(time.time() if agora is None else agora)


def publica_da_epoca(semente: bytes, epoca: int) -> str:
    """Chave pública de trancar (hex, 20.480 caracteres) desta carteira naquela época."""
    return _tranca.chave_da_epoca(semente, epoca).publica.hex()


def _chave_aes(segredo: bytes) -> bytes:
    return HKDF(algorithm=hashes.SHA256(), length=32, salt=None, info=_HKDF_INFO).derive(segredo)


def encrypt_message(message: str, pubkey_hex: str, epoca: int, *,
                    mu: bytes | None = None, nonce: bytes | None = None) -> dict:
    """Cifra para a chave pública de uma época.

    Devolve {epoca, token, nonce, ciphertext}: `token` é o pacote da chave de trancar (hex),
    `nonce` e `ciphertext` são do AES-256-GCM. `mu` e `nonce` fixos só nos testes.
    """
    segredo, pacote = _tranca.tranca(bytes.fromhex(pubkey_hex), mu)
    nonce = os.urandom(12) if nonce is None else nonce
    cifrado = AESGCM(_chave_aes(segredo)).encrypt(nonce, message.encode("utf-8"), None)
    return {"epoca": int(epoca), "token": pacote.hex(), "nonce": nonce.hex(), "ciphertext": cifrado.hex()}


def decrypt_message(encrypted: dict, semente: bytes) -> str:
    """Abre com a semente das mensagens do destinatário (refaz a matriz da época da mensagem)."""
    chave = _tranca.chave_da_epoca(semente, encrypted["epoca"])
    segredo = _tranca.abre(chave, bytes.fromhex(encrypted["token"]))
    claro = AESGCM(_chave_aes(segredo)).decrypt(
        bytes.fromhex(encrypted["nonce"]), bytes.fromhex(encrypted["ciphertext"]), None)
    return claro.decode("utf-8")
