#!/usr/bin/env python3
"""
CLI v15.2 - Capsula (FINAL)
BIP-39 + Sessão Persistente + Bifrost + ZSTD (camada de transporte)
ENGINE NÃO MODIFICADA
"""

import argparse
import asyncio
import os
import time
import json

from capsula.wallet.capsula_wallet import Wallet, SessionManager
from capsula.client.capsula_client import CapsulaClient
from capsula.core.capsula_cm_engine import CapsulaCMEngine
from capsula.network.capsula_bifrost import BifrostBridge
from capsula.transport import zstd_codec


# =========================================================
# Helpers
# =========================================================

def parse_bid(bid_str: str) -> int:
    clean = bid_str.strip().lower().replace("bid_", "")
    return int(clean.lstrip("0") or "0")


def ensure_engine(client: CapsulaClient):
    if client.engine is None:
        client.engine = CapsulaCMEngine(client.wallet.htrfs_key)


# =========================================================
# CLI Principal
# =========================================================

def main_cli():
    parser = argparse.ArgumentParser(
        description="Capsula CLI (BIP-39 + Bifrost + ZSTD)"
    )

    parser.add_argument('--wallet', default=None, help='Carteira explícita')

    sub = parser.add_subparsers(dest='command', required=True)

    sub.add_parser('logout')
    sub.add_parser('whoami')
    sub.add_parser('create')
    sub.add_parser('info')
    sub.add_parser('list')

    p_compress = sub.add_parser('compress')
    p_compress.add_argument('file')
    p_compress.add_argument('--private', action='store_true')
    p_compress.add_argument('--bifrost', action='store_true')

    p_decompress = sub.add_parser('decompress')
    p_decompress.add_argument('capfile')
    p_decompress.add_argument('-o', '--output', required=True)

    p_recover = sub.add_parser('recover')
    p_recover.add_argument('--id', required=True)
    p_recover.add_argument('-o', '--output', required=True)

    args = parser.parse_args()

    # =========================
    # Sessão
    # =========================

    if args.command == 'logout':
        SessionManager.clear_session()
        print("🔓 Sessão encerrada")
        return

    if args.command == 'whoami':
        active = SessionManager.get_active_wallet()
        if not active:
            print("❌ Sem sessão ativa")
            return
        w = Wallet.load(active)
        print(f"👤 Ativo: {w.address}")
        print(f"   BID atual: {w.bid_counter}")
        print(f"   Arquivo: {active}")
        return

    if args.command == 'create':
        if os.path.exists("wallet.json"):
            print("❌ wallet.json já existe")
            return
        w = Wallet()
        w.save("wallet.json")
        SessionManager.set_active_wallet("wallet.json")
        print("✅ Carteira criada e logada")
        print("📝 MNEMONIC (GUARDE COM SEGURANÇA):")
        print(w.mnemonic)
        return

    # =========================
    # Resolve carteira
    # =========================

    try:
        wallet_path = SessionManager.require_wallet(args.wallet)
        client = CapsulaClient(wallet_path=wallet_path)
        ensure_engine(client)
        print(f"💼 Carteira: {client.wallet.address[:20]}... ({wallet_path})")
    except Exception as e:
        print(f"❌ {e}")
        return

    # =========================
    # Comandos
    # =========================

    if args.command == 'info':
        w = client.wallet
        print(w.address)
        print(f"BID: {w.bid_counter}")
        return

    if args.command == 'list':
        base = client.wallet.get_shards_base_path()
        if not os.path.exists(base):
            print("📂 Sem Bifrost")
            return
        for d in sorted(os.listdir(base)):
            path = os.path.join(base, d)
            shards = len([f for f in os.listdir(path) if f.endswith(".shard")])
            print(f"{d}: {shards}/7")
        return

    if args.command == 'compress':
        if not os.path.exists(args.file):
            print("❌ Arquivo não existe")
            return

        if args.bifrost:
            asyncio.run(compress_bifrost(args.file, client))
        else:
            ok, msg, *_ = client.engine.compress(
                args.file,
                use_identity=args.private
            )
            print(msg)
        return

    if args.command == 'decompress':
        with open(args.capfile, "rb") as f:
            data = f.read()

        ok, msg = client.engine.decompress(data, args.output)
        print(msg)
        return

    if args.command == 'recover':
        bid = parse_bid(args.id)
        cmd_recover(bid, args.output, client)
        return


# =========================================================
# Bifrost Compress (ZSTD = TRANSPORTE FINAL)
# =========================================================

async def compress_bifrost(filepath: str, client: CapsulaClient):
    bid = client.wallet.get_next_bid()
    bid_path = client.wallet.get_bid_path(bid)

    ok, msg, h, caps_data, _, _ = client.engine.compress(
        filepath,
        use_identity=True
    )

    if not ok:
        client.wallet.bid_counter -= 1
        print(msg)
        return

    # 🔒 ZSTD – APENAS transporte
    payload = zstd_codec.compress(caps_data)

    os.makedirs(bid_path, exist_ok=True)

    manifest = {
        "bid": bid,
        "filename": os.path.basename(filepath),
        "hash": h,
        "transport": "zstd",
        "timestamp": time.time()
    }

    with open(os.path.join(bid_path, "manifest.json"), "w") as f:
        json.dump(manifest, f, indent=2)

    # 🔑 fingerprint → REINO BASE (INT)
    source_reino, _ = client.engine.mapa.hash_para_reino(
        client.wallet.fingerprint
    )

    bridge = BifrostBridge(
        client.engine.mapa,
        client.wallet.htrfs_key
    )

    shards = bridge.prism.refract(payload, source_reino)

    for s in shards:
        with open(os.path.join(bid_path, f"{s.color.name}.shard"), "wb") as f:
            f.write(s.to_bytes())

    client.wallet.save(client.wallet_path)
    print(f"✅ BID {bid} criado em {bid_path}/")


# =========================================================
# Recover
# =========================================================

def cmd_recover(bid: int, output: str, client: CapsulaClient):
    bid_path = client.wallet.get_bid_path(bid)
    if not os.path.exists(bid_path):
        print("❌ BID não encontrado")
        return

    from capsula.tools.capsula_recover import recover_from_shards
    recover_from_shards(bid_path, output, client.wallet.htrfs_key)


# =========================================================

if __name__ == "__main__":
    main_cli()