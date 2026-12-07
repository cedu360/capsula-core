"""Provas do chat: quem publicou a chave e quem mandou a mensagem.

A cifra (chat_crypto.py) garante que só o destinatário lê. Faltavam duas coisas,
e as duas eram brechas para um nó malicioso:

1. CARTÃO DA CHAVE. A chave pública de trancar de um endereço circulava entre os
   nós sem prova. Um nó podia anunciar a PRÓPRIA chave no lugar da sua; quem te
   escrevesse cifraria para o nó, que leria tudo. Agora o anúncio é assinado pela
   assinatura da Capsula do endereço, e quem vai cifrar confere antes. O cartão
   leva o número da ÉPOCA: a chave de trancar muda a cada época (7 dias) e é a
   assinatura do endereço que amarra cada chave nova ao mesmo dono.

2. REMETENTE. O campo "from_address" era escrito pelo nó que recebeu o envio.
   Um nó podia inventar mensagens "de" qualquer pessoa. Agora o remetente assina
   a mensagem cifrada, e quem lê confere.

As duas conferências só são possíveis porque o endereço vem da chave pública
(wallet/endereco.py). O mesmo formato existe em frontend/chaves.js.
"""

from __future__ import annotations

import re
import time

from capsula.wallet.endereco import endereco_de_chave

from capsula.crypto import capsula_tranca as _tranca

MAX_CIFRADO_HEX = 2 * (4096 * 4 + 16)   # 4096 caracteres UTF-8 + tag do AES-GCM
PUBKEY_HEX = 2 * _tranca.TAM_PUBLICA    # 20.480: chave pública de trancar de uma época
TOKEN_HEX = 2 * _tranca.TAM_PACOTE      # 20.736: pacote da chave de trancar
_HEX = re.compile(r"^[0-9a-f]+$")


def epoca_valida(epoca) -> bool:
    return isinstance(epoca, int) and not isinstance(epoca, bool) and 0 <= epoca <= _tranca.EPOCA_MAXIMA


def mensagem_cartao(address: str, epoca: int, pubkey: str) -> bytes:
    return f"capsula-chat-chave-v2\n{address}\n{epoca}\n{pubkey.lower()}".encode("utf-8")


def mensagem_remetente(from_address: str, to_address: str, timestamp: str, cifrado: dict) -> bytes:
    return "\n".join([
        "capsula-chat-msg-v2", from_address, to_address, timestamp, str(cifrado.get("epoca", "")),
        str(cifrado.get("token", "")).lower(), str(cifrado.get("nonce", "")).lower(),
        str(cifrado.get("ciphertext", "")).lower(),
    ]).encode("utf-8")


def cifrado_bem_formado(cifrado: dict) -> tuple[bool, str]:
    """A caixa fechada tem o formato das mensagens de hoje? (o nó não abre, só mede)"""
    if not isinstance(cifrado, dict):
        return False, "mensagem cifrada incompleta"
    token, nonce, texto = (cifrado.get(k) for k in ("token", "nonce", "ciphertext"))
    if not all(isinstance(x, str) and x and _HEX.match(x) for x in (token, nonce, texto)):
        return False, "mensagem cifrada incompleta"
    if not epoca_valida(cifrado.get("epoca")) or len(token) != TOKEN_HEX:
        return False, "formato antigo de mensagem: atualize a carteira (a chave de trancar mudou)"
    if len(nonce) != 24 or len(texto) % 2:
        return False, "mensagem cifrada incompleta"
    if len(texto) > MAX_CIFRADO_HEX:
        return False, "Mensagem muito longa (máx 4096 caracteres)"
    return True, "ok"


def _confere(chave_hex: str, dados: bytes, assinatura_hex: str) -> bool:
    from capsula.crypto.capsula_assinatura import BadSignatureError
    from capsula.crypto.capsula_assinatura import VerifyKey
    try:
        VerifyKey(bytes.fromhex(chave_hex)).verify(dados, bytes.fromhex(assinatura_hex))
        return True
    except (BadSignatureError, ValueError, TypeError):
        return False


def _dono(chave_hex: str) -> str | None:
    try:
        return endereco_de_chave(chave_hex)[0]
    except (ValueError, TypeError):
        return None


# ---- confirmação de leitura (ack) ------------------------------------------
# Antes, /chat/ack apagava as mensagens pendentes de qualquer endereço para quem
# mandasse {address, ids}. Não dava para LER, mas dava para sumir com o que
# alguém ainda não tinha recebido. Agora só o dono do endereço confirma.

JANELA_CONFIRMACAO = 600
MAX_IDS_CONFIRMACAO = 500
_ID_MSG = re.compile(r"^[0-9a-f]{16,64}$")


def ids_validos(ids) -> bool:
    return (isinstance(ids, list) and 0 < len(ids) <= MAX_IDS_CONFIRMACAO
            and all(isinstance(i, str) and _ID_MSG.match(i) for i in ids))


def mensagem_confirmacao(address: str, ts: str, ids: list[str]) -> bytes:
    return "\n".join(["capsula-chat-ack-v1", address, str(ts), ",".join(sorted(set(ids)))]).encode("utf-8")


def confirmacao_valida(address: str, ids: list[str], prova: dict, *, agora: float | None = None) -> tuple[bool, str]:
    """A confirmação foi assinada pelo dono do endereço, para estes ids, há pouco?"""
    if not ids_validos(ids):
        return False, f"ids inválidos (até {MAX_IDS_CONFIRMACAO}, em hex)"
    prova = prova if isinstance(prova, dict) else {}
    chave, ts, assinatura = (str(prova.get(k) or "") for k in ("chave", "ts", "assinatura"))
    if _dono(chave) != address:
        return False, "a prova não é do dono deste endereço"
    try:
        atraso = abs((time.time() if agora is None else agora) - int(ts))
    except ValueError:
        return False, "horário da prova inválido"
    if atraso > JANELA_CONFIRMACAO:
        return False, "prova de confirmação vencida"
    if not _confere(chave, mensagem_confirmacao(address, ts, ids), assinatura):
        return False, "assinatura da confirmação não confere"
    return True, "ok"


# ---- conexão em tempo real (WebSocket) ----------------------------------------
# Antes, qualquer pessoa abria /chat/ws/<endereço de outra pessoa> e recebia, na
# hora, cada aviso de mensagem nova — com o endereço de quem mandou. Não dava para
# ler o conteúdo, mas dava para ver quem conversa com quem e quando.
# Agora o nó manda um desafio aleatório e só avisa depois que o dono assina.

_DESAFIO = re.compile(r"^[0-9a-f]{64}$")


def mensagem_ws(address: str, desafio: str) -> bytes:
    return "\n".join(["capsula-chat-ws-v1", address, desafio]).encode("utf-8")


def ws_valido(address: str, desafio: str, chave: str, assinatura: str) -> bool:
    if not _DESAFIO.match(str(desafio or "")) or _dono(str(chave or "")) != address:
        return False
    return _confere(str(chave), mensagem_ws(address, desafio), str(assinatura or ""))


def assinar_confirmacao(wallet, ids: list[str], ts: str | None = None) -> dict:
    """Modo local legado: o nó do dono assina a confirmação por ele."""
    ts = str(int(time.time())) if ts is None else str(ts)
    sk = wallet._auth_signing_key()
    return {"chave": wallet.auth_public_key, "ts": ts,
            "assinatura": sk.sign(mensagem_confirmacao(wallet.address, ts, ids)).signature.hex()}


def cartao_valido(cartao: dict) -> bool:
    """O cartão é do endereço que diz ser, e a chave de trancar da época foi publicada por ele."""
    if not isinstance(cartao, dict) or not epoca_valida(cartao.get("epoca")):
        return False
    address, pub, chave, assinatura = (str(cartao.get(k) or "") for k in
                                       ("address", "pubkey", "chave", "assinatura"))
    if len(pub) != PUBKEY_HEX or not _HEX.match(pub) or _dono(chave) != address:
        return False
    if not _tranca.publica_valida(bytes.fromhex(pub)):
        return False
    return _confere(chave, mensagem_cartao(address, cartao["epoca"], pub), assinatura)


def cartao_substitui(novo: dict, guardado: dict | None) -> bool:
    """Um cartão só troca o que já está guardado se for da mesma época ou de uma mais nova.

    Sem isso, quem guardou um cartão antigo (assinado de verdade) poderia reapresentá-lo
    e fazer a rede voltar a trancar para uma matriz velha.
    """
    return not guardado or int(novo["epoca"]) >= int(guardado.get("epoca", -1))


def remetente_valido(from_address: str, to_address: str, timestamp: str, cifrado: dict) -> bool:
    rem = (cifrado or {}).get("remetente") or {}
    chave, assinatura = str(rem.get("chave") or ""), str(rem.get("assinatura") or "")
    if _dono(chave) != from_address:
        return False
    return _confere(chave, mensagem_remetente(from_address, to_address, timestamp, cifrado), assinatura)


def assinar_cartao(wallet, epoca: int, pubkey: str) -> dict:
    """Usado quando o próprio nó do dono tem a seed (modo local legado)."""
    sk = wallet._auth_signing_key()
    return {"address": wallet.address, "epoca": int(epoca), "pubkey": pubkey.lower(),
            "chave": wallet.auth_public_key,
            "assinatura": sk.sign(mensagem_cartao(wallet.address, int(epoca), pubkey)).signature.hex()}


def assinar_remetente(wallet, to_address: str, timestamp: str, cifrado: dict) -> dict:
    sk = wallet._auth_signing_key()
    dados = mensagem_remetente(wallet.address, to_address, timestamp, cifrado)
    return {**cifrado, "remetente": {"chave": wallet.auth_public_key,
                                     "assinatura": sk.sign(dados).signature.hex()}}
