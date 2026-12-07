#!/usr/bin/env python3
"""
Capsula Recover Tool (FINAL / BYTE-SAFE)
Bifrost → Prism → ZSTD → Engine
"""

import os
import json

from capsula.core.capsula_cm_engine import CapsulaCMEngine
from capsula.network.capsula_bifrost import PrismRefractor, RainbowShard
from capsula.transport import zstd_codec


def recover_from_shards(bid_path: str, output_file: str, wallet_key: str):
    print(f"🔍 Lendo shards em {bid_path}")

    manifest_path = os.path.join(bid_path, "manifest.json")
    if not os.path.exists(manifest_path):
        raise RuntimeError("manifest.json não encontrado")

    with open(manifest_path) as f:
        manifest = json.load(f)

    shard_files = sorted(
        os.path.join(bid_path, f)
        for f in os.listdir(bid_path)
        if f.endswith(".shard")
    )

    if len(shard_files) != 7:
        raise RuntimeError(f"Esperado 7 shards, encontrado {len(shard_files)}")

    # =====================================================
    # 1️⃣ Ler shards e converter BYTES → OBJETOS RainbowShard
    # =====================================================

    shards = []
    for path in shard_files:
        with open(path, "rb") as f:
            shard_bytes = f.read()
            # CORREÇÃO: Desserializar bytes para objeto RainbowShard
            shard_obj = RainbowShard.from_bytes(shard_bytes)
            shards.append(shard_obj)

    # =====================================================
    # 2️⃣ Prism → convergência (agora recebe objetos corretos)
    # =====================================================

    prism = PrismRefractor(wallet_key)
    payload = prism.converge(shards)

    if payload is None:
        raise RuntimeError("Falha na convergência dos shards (incompletos ou corrompidos)")

    # =====================================================
    # 3️⃣ Transporte → ZSTD (se indicado)
    # =====================================================

    if manifest.get("transport") == "zstd":
        caps_data = zstd_codec.decompress(payload)
    else:
        caps_data = payload

    # =====================================================
    # 4️⃣ Engine → descompressão final
    # =====================================================

    engine = CapsulaCMEngine(wallet_key)
    ok, msg = engine.decompress(caps_data, output_file)

    if not ok:
        raise RuntimeError(msg)

    print("🌈 Shards convergidos com sucesso")
    print("⚙️ Payload entregue ao Engine")
    print("✅ Recover concluído")