"""Quem autorizou cada evento — e como qualquer nó confere isso depois.

O nó que recebe um pedido é quem escreve o evento. Sem prova anexada, os outros
nós só teriam a palavra dele. Três provas, cada uma para um caso:

  _prova  (req-v1)  a requisição assinada do usuário: chave, horário, nonce e o
          hash do corpo. Prova QUEM pediu, a QUAL rota e QUANDO. O corpo não vai
          para a chain (pode ter chave Pix, senha de certificado): só o hash.
          O nonce não pode se repetir na chain — isso fecha a repetição de uma
          operação em outro nó.

  _tx     (tx-v1)  para mexer em dinheiro. O navegador assina o débito exato:
          de, para, valor, token, com o mesmo nonce da requisição. Sem isto um nó
          de entrada malicioso pegaria o pedido "1 CEDU para X" e escreveria
          "1000 CEDU para mim" com a assinatura (válida) do pedido.

  _autoridade      assinatura do OPERADOR sobre o evento inteiro, para fatos que
          nenhum nó consegue verificar: Pix recebido, recompensa. (O airdrop
          tem regra própria em regras.py, que todo nó confere.)
          LIMITE CONHECIDO: os outros nós conferem QUEM assinou, não o fato.
          Antes de a rede ter nós de pessoas diferentes, isso precisa de uma
          regra que outro nó consiga repetir.

A taxa não entra na _tx: ela é um TOKEN_BURN que as regras só aceitam no valor
exato da tarifa da rota assinada na _prova (ver ASSINATURA.md, "O que as
assinaturas cobrem").

No nó do próprio usuário (seed local, legado), o nó tem a chave dele e assina
as provas em nome dele.
"""

from __future__ import annotations

import contextvars
import hashlib
import json
import os
import re
import secrets
import time
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation
from typing import Optional

from capsula.wallet.endereco import endereco_de_chave

_HEX = re.compile(r"^[0-9a-f]+$")
_ENDERECO_USUARIO = re.compile(r"^CAPS[0-9a-f]{40}$")
MICRO = 100_000_000          # 1 CEDU = 1e8 micro-unidades (inteiros: nada de soma de float)

_PROVA: contextvars.ContextVar[Optional[dict]] = contextvars.ContextVar("capsula_prova", default=None)
_TX: contextvars.ContextVar[Optional[dict]] = contextvars.ContextVar("capsula_tx", default=None)
_CARTEIRA: contextvars.ContextVar[object] = contextvars.ContextVar("capsula_carteira_local", default=None)


def eh_endereco_usuario(endereco: str) -> bool:
    return bool(_ENDERECO_USUARIO.match(str(endereco or "")))


def para_micro(valor) -> int:
    """Valor em CEDU (número ou texto) para micro-unidades inteiras, sem passar por float.

    Até 8 casas é exato. Mais que isso arredonda a metade para cima, como o
    Math.round do navegador (frontend/chaves.js) faz com valores positivos.
    """
    if isinstance(valor, bool):
        raise ValueError("valor inválido")
    try:
        d = Decimal(str(valor).strip())
    except InvalidOperation:
        raise ValueError(f"valor inválido: {valor!r}") from None
    if not d.is_finite():
        raise ValueError(f"valor inválido: {valor!r}")
    return int((d * MICRO).quantize(Decimal(1), rounding=ROUND_HALF_UP))


def _canonico(obj) -> bytes:
    return json.dumps(obj, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")


def id_evento(ev: dict) -> str:
    return hashlib.sha256(_canonico(ev)).hexdigest()


def _confere(chave_hex: str, dados: bytes, assinatura_hex: str) -> bool:
    """Assinatura comum da Capsula (operador)."""
    from capsula.crypto.capsula_assinatura import conferir
    try:
        return conferir(bytes.fromhex(chave_hex), dados, bytes.fromhex(assinatura_hex))
    except (ValueError, TypeError):
        return False


def _confere_dono(chave_hex: str, dados: bytes, assinatura_hex: str) -> bool:
    """Dono de endereço: carteira comum ou tríade (crypto/assinatura_dono.py)."""
    from capsula.crypto.assinatura_dono import conferir_dono_hex
    return conferir_dono_hex(chave_hex, dados, assinatura_hex)


# ---------------------------------------------------------------------------
# Mensagens assinadas
# ---------------------------------------------------------------------------

def mensagem_requisicao(metodo: str, caminho: str, ts: str, nonce: str, corpo_sha256: str) -> bytes:
    # igual a auth/requisicao_assinada.mensagem, mas a partir do hash do corpo
    return "\n".join(["capsula-req-v1", metodo.upper(), caminho, ts, nonce, corpo_sha256]).encode("utf-8")


def mensagem_tx(de: str, nonce: str, para: str, valor: int, token: str) -> bytes:
    return "\n".join(["capsula-tx-v1", de, nonce, para, str(int(valor)), token]).encode("utf-8")


def mensagem_autoridade(ev: dict) -> bytes:
    sem = json.loads(json.dumps(ev))
    (sem.get("meta") or {}).pop("_autoridade", None)
    return b"capsula-autoridade-v1\n" + hashlib.sha256(_canonico(sem)).hexdigest().encode()


# ---------------------------------------------------------------------------
# Conferência (usada pelas regras em todo nó)
# ---------------------------------------------------------------------------

def conferir_prova(prova) -> tuple[Optional[str], str]:
    """Endereço de quem assinou a requisição, ou (None, motivo)."""
    if not isinstance(prova, dict) or prova.get("tipo") != "req-v1":
        return None, "evento sem prova de quem pediu"
    campos = {k: str(prova.get(k) or "") for k in ("chave", "ts", "nonce", "assinatura", "metodo", "caminho", "corpo_sha256")}
    if len(campos["chave"]) != 64 or len(campos["nonce"]) < 32 or not _HEX.match(campos["nonce"]):
        return None, "prova mal formada"
    try:
        endereco = endereco_de_chave(campos["chave"])[0]
    except ValueError:
        return None, "chave da prova inválida"
    dados = mensagem_requisicao(campos["metodo"], campos["caminho"], campos["ts"], campos["nonce"], campos["corpo_sha256"])
    if not _confere_dono(campos["chave"], dados, campos["assinatura"]):
        return None, "assinatura da prova não confere"
    return endereco, "ok"


def conferir_tx(tx, prova) -> tuple[bool, str]:
    if not isinstance(tx, dict):
        return False, "débito sem transação assinada"
    try:
        valor = int(tx.get("valor"))
    except (TypeError, ValueError):
        return False, "valor da transação inválido"
    de, para, token = str(tx.get("de") or ""), str(tx.get("para") or ""), str(tx.get("token") or "")
    if valor <= 0 or not de or not para or not token:
        return False, "transação incompleta"
    if str(tx.get("nonce") or "") != str(prova.get("nonce") or ""):
        return False, "transação não é desta requisição (nonce diferente)"
    if str(tx.get("chave") or "") != str(prova.get("chave") or ""):
        return False, "transação assinada por outra chave"
    if not _confere_dono(str(tx.get("chave")), mensagem_tx(de, str(tx["nonce"]), para, valor, token), str(tx.get("assinatura") or "")):
        return False, "assinatura da transação não confere"
    return True, "ok"


def conferir_autoridade(ev: dict, operador: str) -> bool:
    a = (ev.get("meta") or {}).get("_autoridade") or {}
    if not operador or str(a.get("chave") or "") != operador:
        return False
    return _confere(operador, mensagem_autoridade(ev), str(a.get("assinatura") or ""))


# ---------------------------------------------------------------------------
# Captura (no nó que atende o pedido)
# ---------------------------------------------------------------------------

def definir_requisicao(prova: dict, tx: Optional[dict]):
    """Chamado pelo AssinaturaMiddleware; devolve os tokens para restaurar depois."""
    return _PROVA.set(prova), _TX.set(tx)


def restaurar_requisicao(tokens) -> None:
    _PROVA.reset(tokens[0])
    _TX.reset(tokens[1])


def definir_carteira_local(wallet) -> None:
    """Pedido com seed no próprio nó: o nó assina as provas em nome do dono."""
    _CARTEIRA.set(wallet)


def _assinar_com(wallet, dados: bytes) -> str:
    return wallet._auth_signing_key().sign(dados).signature.hex()


def _prova_local(wallet, caminho: str) -> dict:
    ts, nonce, corpo = str(int(time.time())), secrets.token_hex(16), hashlib.sha256(b"").hexdigest()
    return {"tipo": "req-v1", "chave": wallet.auth_public_key, "ts": ts, "nonce": nonce,
            "metodo": "LOCAL", "caminho": caminho, "corpo_sha256": corpo,
            "assinatura": _assinar_com(wallet, mensagem_requisicao("LOCAL", caminho, ts, nonce, corpo))}


def prova_atual() -> Optional[dict]:
    """A prova do pedido em andamento (assinada pelo navegador ou pela seed local)."""
    prova = _PROVA.get()
    carteira = _CARTEIRA.get()
    if prova is None and carteira is not None:
        prova = _prova_local(carteira, "fs")
        _PROVA.set(prova)
    return prova


def _chave_do_operador(operador_publico: str):
    bruto = os.environ.get("CAPSULA_OPERADOR_CHAVE", "").strip()
    if not bruto or not operador_publico:
        return None
    from capsula.crypto.capsula_assinatura import SigningKey
    try:
        sk = SigningKey.de_texto(bruto)
    except ValueError as e:
        # Não derruba o pedido: o evento segue sem a assinatura do operador e as
        # regras o recusam se ele precisava dela. O aviso diz o que trocar.
        _avisar_uma_vez("CAPSULA_OPERADOR_CHAVE não serve (" + str(e) + "); eventos do operador ficam sem assinatura")
        return None
    return sk if sk.verify_key.encode().hex() == operador_publico else None


_AVISOS: set = set()


def _avisar_uma_vez(texto: str) -> None:
    if texto not in _AVISOS:
        _AVISOS.add(texto)
        print("[autorização] " + texto, flush=True)


def anexar(event, *, operador_publico: str = "") -> None:
    """Anexa as provas ao evento ANTES de ele ir para a fila (muda o meta no lugar)."""
    meta = event.meta if isinstance(event.meta, dict) else {}
    event.meta = meta
    prova = _PROVA.get()
    carteira = _CARTEIRA.get()
    tipo = str(event.type)

    if prova is None and carteira is not None:
        # uma prova por pedido: vários eventos do mesmo pedido compartilham o nonce
        prova = _prova_local(carteira, str(meta.get("route") or tipo))
        _PROVA.set(prova)
    if prova is not None:
        meta["_prova"] = prova
        endereco = endereco_de_chave(prova["chave"])[0]
        debito_do_dono = tipo in ("TOKEN_TRANSFER", "TOKEN_BURN") and str(meta.get("from") or "") == endereco
        if debito_do_dono:
            tx = _TX.get()
            if tx is None and carteira is not None:
                para = str(meta.get("to") or "-") if tipo == "TOKEN_TRANSFER" else "-"
                valor = para_micro(meta.get("amount") or 0)
                token = str(meta.get("token") or "CEDUCOIN")
                tx = {"de": endereco, "para": para, "valor": valor, "token": token,
                      "nonce": prova["nonce"], "chave": prova["chave"],
                      "assinatura": _assinar_com(carteira, mensagem_tx(endereco, prova["nonce"], para, valor, token))}
            if tx is not None:
                meta["_tx"] = tx

    sk = _chave_do_operador(operador_publico)
    if sk is not None:
        ev_dict = json.loads(event.to_canonical_json_bytes())
        meta["_autoridade"] = {"chave": operador_publico,
                               "assinatura": sk.sign(mensagem_autoridade(ev_dict)).signature.hex()}
