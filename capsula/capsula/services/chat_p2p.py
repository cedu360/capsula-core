"""Chat P2P: entrega de mensagens entre nós, sem servidor central.

O chat já era cifrado ponta a ponta (chave de trancar em chat_crypto), mas a mensagem
ficava só no nó de quem enviou. Se o destinatário usasse outro nó, nunca
recebia — e todo mundo apontando para o mesmo nó recriava o ponto central
que a arquitetura quer eliminar.

Modelo: CAIXA POSTAL (store-and-forward)

    Alice cifra para a chave pública de Bob
        └─ deixa a caixa fechada em vários nós (replicação)
    Bob, ao abrir o app, PERGUNTA aos nós dele: "tem algo para mim?"
        └─ baixa, abre com a própria chave e apaga do nó

Ninguém precisa saber onde Bob está: ele vai buscar, não é encontrado.
O nó que guarda não sabe quem é nem consegue ler — é só um pacote cifrado.

PRIVACIDADE: buscar por endereço exato entregaria ao nó a ligação
"este IP está buscando as mensagens de CAPS84bc…" — exatamente o vínculo
endereço↔IP que o sistema não pode ter. Por isso a busca é por BUCKET: o
endereço é reduzido a um prefixo curto, compartilhado por muitos endereços.
O nó devolve o balde inteiro e quem recebe filtra em casa. É k-anonimato:
o nó sabe o balde, não a pessoa.

Limite honesto: o nó ainda vê o IP de quem pergunta e o balde perguntado.
Anonimato de rede de verdade exigiria Tor/mixnet — fora do escopo aqui.
"""

from __future__ import annotations

import hashlib
from typing import Any, Iterable

import httpx

# Tamanho do balde em caracteres hex do hash do endereço.
# 2 chars = 256 baldes. Com N usuários, cada balde tem ~N/256 endereços:
# quanto mais gente na rede, mais gente escondida junto no mesmo balde.
BUCKET_CHARS = 2

TIMEOUT = 6.0
MAX_PEERS_REPLICA = 5      # em quantos nós a mensagem é deixada
MAX_MSGS_POR_BUSCA = 200


def bucket_de(address: str) -> str:
    """Balde do endereço: prefixo do SHA-256 (não reversível)."""
    return hashlib.sha256(str(address or "").encode("utf-8")).hexdigest()[:BUCKET_CHARS]


def id_da_mensagem(*, from_address: str, to_address: str, timestamp: str,
                   encrypted: dict) -> str:
    """ID determinístico: o mesmo conteúdo gera o mesmo id em qualquer nó.

    É o que permite deduplicar quando a mesma mensagem chega por dois peers.
    """
    base = "|".join([
        str(from_address), str(to_address), str(timestamp),
        str(encrypted.get("token", "")), str(encrypted.get("nonce", "")),
        str(encrypted.get("ciphertext", "")),
    ])
    return hashlib.sha256(base.encode("utf-8")).hexdigest()[:32]


# ---------------------------------------------------------------------------
# Envio: replica a caixa fechada nos peers
# ---------------------------------------------------------------------------

def replicar(*, peers: Iterable[str], pacote: dict[str, Any],
             max_peers: int = MAX_PEERS_REPLICA) -> dict[str, Any]:
    """Entrega o pacote cifrado a vários nós. Falha em um não impede os outros."""
    entregues, falhas = [], []
    for peer in list(peers)[:max_peers]:
        base = str(peer).rstrip("/")
        try:
            r = httpx.post(base + "/chat/relay", json=pacote, timeout=TIMEOUT)
            (entregues if r.status_code == 200 else falhas).append(base)
        except Exception:
            falhas.append(base)
    return {"entregues": entregues, "falhas": falhas, "replicas": len(entregues)}


# ---------------------------------------------------------------------------
# Recebimento: pergunta pelo balde, filtra em casa
# ---------------------------------------------------------------------------

def buscar_nos_peers(*, peers: Iterable[str], address: str,
                     limite: int = MAX_MSGS_POR_BUSCA) -> list[dict[str, Any]]:
    """Baixa o balde do endereço nos peers e devolve só o que é para mim.

    O filtro final é local: o nó remoto nunca soube qual endereço do balde
    interessava a quem perguntou.
    """
    b = bucket_de(address)
    vistos: set[str] = set()
    minhas: list[dict[str, Any]] = []

    for peer in peers:
        base = str(peer).rstrip("/")
        try:
            r = httpx.get(f"{base}/chat/bucket/{b}", params={"limite": limite},
                          timeout=TIMEOUT)
            if r.status_code != 200:
                continue
            for m in (r.json().get("mensagens") or []):
                if str(m.get("to_address")) != address:
                    continue                      # do balde, mas de outra pessoa
                mid = str(m.get("id") or "")
                if mid and mid not in vistos:
                    vistos.add(mid)
                    minhas.append({**m, "_peer": base})
        except Exception:
            continue

    minhas.sort(key=lambda m: str(m.get("timestamp") or ""))
    return minhas


def confirmar_recebimento(*, peers: Iterable[str], address: str,
                          ids: list[str], prova: dict) -> int:
    """Avisa os nós que as mensagens foram entregues, para poderem apagar.

    Leva a prova assinada pelo dono do endereço: sem ela, os nós recusam.
    """
    if not ids:
        return 0
    apagadas = 0
    for peer in peers:
        base = str(peer).rstrip("/")
        try:
            r = httpx.post(base + "/chat/ack",
                           json={"address": address, "ids": ids, "prova": prova}, timeout=TIMEOUT)
            if r.status_code == 200:
                apagadas += int(r.json().get("apagadas") or 0)
        except Exception:
            continue
    return apagadas


# ---------------------------------------------------------------------------
# Descoberta de chave pública (sem revelar quem procura)
# ---------------------------------------------------------------------------

def descobrir_pubkey(*, peers: Iterable[str], address: str) -> dict | None:
    """Procura na rede o CARTÃO de chat de um endereço (chave de trancar da época + prova).

    Sem isto, só dava para conversar com quem tivesse aberto o chat no MESMO
    nó — o que na prática obrigava todo mundo a usar um nó só.

    Só aceita cartão assinado pelo próprio endereço: um peer que respondesse
    com a chave dele no lugar da do destinatário leria as mensagens.
    `local=1` pede ao peer que responda só o que tem, sem perguntar adiante.
    """
    from capsula.crypto.chat_provas import cartao_substitui, cartao_valido
    melhor = None   # entre os peers, fica o cartão da época mais nova
    for peer in peers:
        base = str(peer).rstrip("/")
        try:
            r = httpx.get(f"{base}/chat/pubkey/{address}?local=1", timeout=TIMEOUT)
            if r.status_code == 200:
                cartao = r.json() or {}
                if cartao.get("address") == address and cartao_valido(cartao) \
                        and cartao_substitui(cartao, melhor):
                    melhor = cartao
        except Exception:
            continue
    return melhor


def publicar_pubkey(*, peers: Iterable[str], cartao: dict,
                    max_peers: int = MAX_PEERS_REPLICA) -> int:
    """Anuncia aos peers o cartão de chat (endereço, época, chave de trancar e prova).

    Nada de IP, nada que localize a pessoa. É o mínimo para outros conseguirem
    cifrar para ela — e conferirem que a chave é mesmo dela.
    """
    ok = 0
    for peer in list(peers)[:max_peers]:
        base = str(peer).rstrip("/")
        try:
            r = httpx.post(base + "/chat/pubkey/relay", json=cartao, timeout=TIMEOUT)
            if r.status_code == 200:
                ok += 1
        except Exception:
            continue
    return ok
