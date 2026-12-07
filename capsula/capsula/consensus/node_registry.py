from __future__ import annotations

import os
from dataclasses import dataclass
from typing import Optional


@dataclass(frozen=True)
class NodeInfo:
    node_id: str
    url: str
    pubkey: str = ""  # chave pública Ed25519 (hex) — usada pra verificar o voto do nó


def _split_csv(v: str) -> list[str]:
    return [x.strip() for x in (v or "").split(",") if x.strip()]


def get_self() -> NodeInfo:
    node_id = os.environ.get("CAPSULA_NODE_ID", "node1")
    url = os.environ.get("CAPSULA_SELF_URL", "")
    # chave pública própria (derivada da privada, se definida)
    pub = ""
    try:
        from capsula.consensus.signing import self_public_key_hex
        pub = self_public_key_hex()
    except Exception:
        pub = ""
    return NodeInfo(node_id=node_id, url=url, pubkey=pub)


def get_nodes() -> list[NodeInfo]:
    """Lista de nós autorizados, cada um com SUA chave pública.

    Config por env (a pubkey vem depois de '|', separada da url):
      CAPSULA_CONSENSUS_NODES="node1=https://api...|<pubhex>,node2=https://n2...|<pubhex>"

    A pubkey é opcional na string, mas SEM ela o nó não consegue ser verificado
    (o consenso recusa votos de nós sem chave pública registrada).
    Se a env estiver vazia, retorna lista vazia (consenso desativado na prática).
    """
    raw = os.environ.get("CAPSULA_CONSENSUS_NODES", "")
    nodes: list[NodeInfo] = []
    for item in _split_csv(raw):
        if "=" not in item:
            continue
        node_id, rest = item.split("=", 1)
        # rest = "url|pubkey"  (pubkey opcional)
        if "|" in rest:
            url, pubkey = rest.split("|", 1)
        else:
            url, pubkey = rest, ""
        node_id = node_id.strip()
        url = url.strip().rstrip("/")
        pubkey = pubkey.strip()
        if not node_id or not url:
            continue
        nodes.append(NodeInfo(node_id=node_id, url=url, pubkey=pubkey))
    return nodes


def get_node(node_id: str) -> Optional[NodeInfo]:
    """Busca um nó pelo id (ou None)."""
    for n in get_nodes():
        if n.node_id == node_id:
            return n
    return None
