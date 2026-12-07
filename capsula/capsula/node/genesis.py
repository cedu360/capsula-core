"""Bloco genesis da rede Capsula — idêntico, byte a byte, em todos os nós.

Antes, cada nó criava o próprio bloco 1 no primeiro startup, com o horário do
momento. Consequências:
  - dois nós nunca tinham a mesma chain, então sincronizar era impossível
    (o bloco 1 de um nunca encaixava no do outro);
  - cada instalação cunhava de novo os 10 milhões de CEDUCOIN das pools, e o
    supply da rede crescia a cada nó instalado.

Aqui o genesis é construído de forma determinística (horário fixo, eventos em
ordem fixa). Todo nó chega ao mesmo hash, e ele é conferido contra GENESIS_HASH.
Mudar qualquer coisa neste arquivo cria OUTRA rede — por isso o teste trava o
hash e falha se alguém mexer sem querer.
"""

from __future__ import annotations

import json
from pathlib import Path

from capsula.consensus.block_validator import canonical_json_bytes, hash_block_core, merkle_root

# 2026-12-06 00:00:00 UTC. Fixo: é o que torna o bloco igual em todo nó.
# REDE NOVA: a rede anterior (genesis de 2026-09-01, assinaturas Ed25519) foi
# encerrada. Nesta, toda assinatura é a da Capsula (crypto/capsula_assinatura.py)
# e as moedas nascem de novo aqui. Chains antigas não conversam com esta.
GENESIS_TIMESTAMP = 1796515200.0

# Distribuição inicial, em ordem fixa. Espelha token_economics.POOL_GENESIS,
# mas fica congelada aqui: mudar lá não pode mudar a rede em silêncio.
POOLS_GENESIS: tuple[tuple[str, float], ...] = (
    ("CAPS_POOL_SALE",       2_000_000.0),
    ("CAPS_POOL_NODE",       4_000_000.0),
    ("CAPS_POOL_AIRDROP",      500_000.0),
    ("CAPS_POOL_FOUNDATION", 3_500_000.0),
)

# Genesis SEM consenso (rede.json sem validadores). Conferido por tests/test_rede.py.
GENESIS_HASH = "309edf8cf52b0149df9cb037541b6bf4f9ece18e81ec4b4eefa8d6ca039887e3"


def construir_genesis(config=None) -> dict:
    """Monta o bloco 1 da rede. Mesmo formato de um bloco minerado.

    Com validadores configurados, o bloco 1 também traz um evento CONSENSO_CONFIG
    com a lista deles e a chave do operador. Isso muda o hash: redes com listas de
    validadores diferentes são redes diferentes, e nenhuma aceita blocos da outra.
    """
    eventos = [
        {
            "address": "",
            "bid": 0,
            "file_hash": "",
            "filename": None,
            "fingerprint": "",
            "meta": {
                "amount": valor,
                "pool": pool,
                "reason": "genesis_pool",
                "to": pool,
                "token": "CEDUCOIN",
            },
            "size_original": None,
            "timestamp": GENESIS_TIMESTAMP,
            "type": "TOKEN_MINT",
        }
        for pool, valor in POOLS_GENESIS
    ]
    if config is not None and getattr(config, "ativo", False):
        eventos.append({
            "address": "", "bid": 0, "file_hash": "", "filename": None, "fingerprint": "",
            "meta": config.para_genesis(), "size_original": None,
            "timestamp": GENESIS_TIMESTAMP, "type": "CONSENSO_CONFIG",
        })
    core = {
        "index": 1,
        "prev_hash": "0" * 64,
        "timestamp": GENESIS_TIMESTAMP,
        "events": eventos,
        "merkle_root": merkle_root([canonical_json_bytes(e) for e in eventos]),
    }
    return {**core, "hash": hash_block_core(core)}


def hash_esperado(config=None) -> str:
    if config is None or not getattr(config, "ativo", False):
        return GENESIS_HASH
    return construir_genesis(config)["hash"]


def hash_do_bloco_1(blocks_dir: Path) -> str | None:
    """Hash do bloco 1 gravado neste nó (None se a chain está vazia)."""
    for nome in ("block_00000001.block", "block_00000001.json"):
        p = Path(blocks_dir) / nome
        if p.exists():
            try:
                return str(json.loads(p.read_text(encoding="utf-8")).get("hash") or "")
            except Exception:
                return ""
    return None


def garantir(ledger, config=None) -> dict:
    """Instala o genesis numa chain vazia, ou diz se a chain existente é desta rede.

    Nunca apaga nem reescreve blocos: uma chain antiga, criada antes do genesis
    fixo, fica intacta e só é marcada como incompatível (não sincroniza).
    """
    esperado = hash_esperado(config)
    atual = hash_do_bloco_1(ledger.blocks_dir)
    if atual is None:
        ok, msg = ledger.accept_block(construir_genesis(config))
        if not ok:
            return {"compativel": False, "status": "erro", "detalhe": msg,
                    "genesis": esperado}
        return {"compativel": True, "status": "instalado", "genesis": esperado}

    if atual == esperado:
        return {"compativel": True, "status": "ok", "genesis": esperado}

    return {
        "compativel": False,
        "status": "chain_antiga",
        "genesis": esperado,
        "bloco_1_local": atual,
        "detalhe": (
            "Esta chain foi criada antes do genesis fixo da rede. Os dados continuam "
            "aqui, mas este nó não sincroniza com os outros. Para entrar na rede, "
            "faça backup da pasta do ledger e comece uma chain nova."
        ),
    }
