"""Visibilidade do nó na rede: o outro lado consegue me alcançar?

Existe porque há dois papéis muito diferentes, e confundi-los frustra quem
instala esperando ganhar créditos:

  CLIENTE  usar o Capsula (enviar mensagem, comprar, publicar, buscar a
           própria caixa postal). Só precisa de saída para a internet —
           funciona atrás de qualquer roteador, sem configurar nada.

  SERVIDOR guardar shards de terceiros e servir de caixa postal para outros.
           Exige que os outros nós consigam ABRIR uma conexão até você — e
           é aí que o roteador de casa atrapalha: por padrão ele bloqueia
           conexões vindas de fora (NAT).

Este módulo mede em qual dos dois o nó está e diz, em português claro, o que
fazer. Sem prometer que "vai funcionar sozinho" quando não vai.
"""

from __future__ import annotations

import socket
from typing import Any

import httpx

TIMEOUT = 6.0


def ip_local() -> str:
    """IP desta máquina na rede local (o do roteador de casa)."""
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect(("8.8.8.8", 80))
        ip = s.getsockname()[0]
        s.close()
        return ip
    except Exception:
        return "127.0.0.1"


def porta_aberta_localmente(porta: int) -> bool:
    """O nó está mesmo escutando nesta porta?"""
    try:
        with socket.create_connection(("127.0.0.1", int(porta)), timeout=2):
            return True
    except Exception:
        return False


def alcancavel_na_rede_local(porta: int) -> bool:
    """Outro computador do mesmo Wi-Fi consegue chegar?

    Se falhar aqui e o nó estiver de pé, quase sempre é o firewall do Windows.
    """
    try:
        with socket.create_connection((ip_local(), int(porta)), timeout=3):
            return True
    except Exception:
        return False


def alcancavel_pela_internet(*, peers: list[str], self_url: str) -> dict[str, Any]:
    """Pede a um peer que tente abrir conexão de volta até nós.

    É o único jeito honesto de saber: quem responde é quem está do lado de
    fora. Sem peers, não há como afirmar nada — e o módulo diz isso em vez
    de chutar.
    """
    if not self_url:
        return {"testado": False, "motivo": "self_url não definido"}
    if not peers:
        return {"testado": False,
                "motivo": "nenhum peer conhecido para testar de fora"}

    for peer in peers[:3]:
        base = str(peer).rstrip("/")
        try:
            r = httpx.get(base + "/node/probe", params={"url": self_url},
                          timeout=TIMEOUT)
            if r.status_code == 200:
                j = r.json()
                return {"testado": True, "alcancavel": bool(j.get("alcancavel")),
                        "testado_por": base, "detalhe": j.get("detalhe", "")}
        except Exception:
            continue
    return {"testado": False, "motivo": "nenhum peer respondeu ao teste"}


def diagnostico(*, porta: int, self_url: str = "", peers: list[str] | None = None) -> dict[str, Any]:
    """Retrato completo: o que já funciona e o que falta para receber créditos."""
    peers = peers or []
    local = porta_aberta_localmente(porta)
    lan = alcancavel_na_rede_local(porta)
    net = alcancavel_pela_internet(peers=peers, self_url=self_url)

    if net.get("testado"):
        papel = "servidor" if net.get("alcancavel") else "cliente"
    else:
        papel = "cliente"     # sem prova de que é alcançável, assume o menor

    proximos: list[str] = []
    if not local:
        proximos.append("O nó não está escutando na porta %d — ele está rodando?" % porta)
    elif not lan:
        proximos.append(
            "Outros computadores da sua rede não conseguem chegar. Libere o "
            "Python no Firewall do Windows (rede privada)."
        )
    if papel == "cliente":
        proximos.append(
            "Para GUARDAR dados de outros e receber créditos, o seu roteador "
            "precisa encaminhar a porta %d para este computador "
            "(procure por 'port forwarding' ou 'redirecionamento de porta')." % porta
        )

    return {
        "papel": papel,
        "porta": int(porta),
        "ip_local": ip_local(),
        "escutando": local,
        "alcancavel_na_rede_local": lan,
        "internet": net,
        "pode_usar_o_sistema": local,          # cliente já usa tudo
        "pode_receber_creditos": papel == "servidor",
        "proximos_passos": proximos,
        "resumo": (
            "Você é um NÓ SERVIDOR: guarda dados de outros e recebe créditos."
            if papel == "servidor" else
            "Você é um NÓ CLIENTE: usa tudo (chat, loja, arquivos), mas ainda "
            "não recebe créditos por guardar — para isso é preciso abrir a "
            "porta no roteador."
        ),
    }
