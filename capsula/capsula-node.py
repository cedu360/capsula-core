#!/usr/bin/env python3
"""capsula-node — CLI para operar um node da rede Capsula.

Uso:
  python capsula-node.py init
  python capsula-node.py start
  python capsula-node.py start --bootstrap https://capsula.site --port 8001 --storage 50
  python capsula-node.py status
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import sys
import time
import threading
from pathlib import Path


# ---------------------------------------------------------------------------
# Helpers de bootstrap
# ---------------------------------------------------------------------------

def _bootstrap_url(url: str) -> str:
    return url.rstrip("/")


def _detect_self_url(host: str, port: int) -> str:
    """Tenta detectar IP público do node. Fallback para IP local."""
    if host not in ("0.0.0.0", ""):
        return f"http://{host}:{port}"
    try:
        import socket
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect(("8.8.8.8", 80))
        ip = s.getsockname()[0]
        s.close()
        return f"http://{ip}:{port}"
    except Exception:
        return f"http://127.0.0.1:{port}"


# ---------------------------------------------------------------------------
# Subcomando: init
# ---------------------------------------------------------------------------

def cmd_init(_args: argparse.Namespace) -> None:
    # Adiciona raiz do pacote ao path para importar capsula.*
    _add_package_path()

    from capsula.node.config import load_or_create_identity, peers_path

    ident = load_or_create_identity()
    print(f"Node inicializado.")
    print(f"  node_id : {ident.node_id}")
    print(f"  criado  : {time.strftime('%Y-%m-%d %H:%M:%S', time.localtime(ident.created_at))}")

    p = peers_path()
    if not p.exists():
        p.write_text(json.dumps([], indent=2), encoding="utf-8")
        print(f"  peers   : {p} (criado vazio)")
    else:
        print(f"  peers   : {p} (já existe)")


# ---------------------------------------------------------------------------
# Subcomando: status
# ---------------------------------------------------------------------------

def cmd_status(_args: argparse.Namespace) -> None:
    _add_package_path()

    from capsula.node.config import load_or_create_identity, load_peers

    ident = load_or_create_identity()
    peers = load_peers()

    print(f"=== Capsula Node Status ===")
    print(f"  node_id      : {ident.node_id}")
    print(f"  criado em    : {time.strftime('%Y-%m-%d %H:%M:%S', time.localtime(ident.created_at))}")
    print(f"  peers ({len(peers)}) :")
    for p in peers:
        print(f"    - {p}")
    if not peers:
        print("    (nenhum peer conhecido)")


# ---------------------------------------------------------------------------
# Subcomando: start
# ---------------------------------------------------------------------------

def cmd_start(args: argparse.Namespace) -> None:
    _add_package_path()

    import httpx
    from capsula.node.config import load_or_create_identity, load_peers, save_peers

    # 1) Carrega identidade
    ident = load_or_create_identity()
    node_id = ident.node_id

    # 2) Determina URLs
    bootstrap = _bootstrap_url(args.bootstrap)
    self_url = args.self_url or _detect_self_url(args.host, args.port)
    self_url = self_url.rstrip("/")

    print(f"=== Capsula Node ===")
    print(f"  node_id    : {node_id}")
    print(f"  self_url   : {self_url}")
    print(f"  bootstrap  : {bootstrap}")
    print(f"  porta      : {args.port}")
    print(f"  storage    : {args.storage} GB")
    if args.address:
        print(f"  address    : {args.address}")

    # 3) Adiciona bootstrap a peers.json
    peers = load_peers()
    if bootstrap not in peers:
        peers.append(bootstrap)
        save_peers(peers)
        print(f"  bootstrap adicionado aos peers")

    # 4) Seta env vars para a API interna
    os.environ["CAPSULA_NODE_ID"] = node_id
    os.environ["CAPSULA_SELF_URL"] = self_url
    # Peers para distribuição de shards (inclui bootstrap)
    all_peers = list({p for p in load_peers() if p})
    os.environ["CAPSULA_SHARD_PEERS"] = ",".join(all_peers)

    # 5) Registra no bootstrap
    _register_on_bootstrap(httpx, bootstrap, node_id, self_url, args.storage, args.address)

    # 6) Thread de heartbeat (a cada 60s)
    hb_stop = threading.Event()
    hb_thread = threading.Thread(
        target=_heartbeat_loop,
        args=(httpx, bootstrap, node_id, hb_stop),
        daemon=True,
    )
    hb_thread.start()
    print(f"  heartbeat  : iniciado (60s)")

    # 7) Sincronização da chain e descoberta de peers rodam dentro da API
    #    (capsula/node/rede.py) — assim quem roda a API direto também sincroniza
    print(f"  rede       : sincronização e descoberta de peers dentro da API")

    # 8) Inicia uvicorn — blocking
    print(f"\nIniciando API na porta {args.port}...\n")
    try:
        import uvicorn

        # Empacotado (PyInstaller), a configuração de log padrão do uvicorn
        # quebra com "Unable to configure formatter 'default'": ela resolve as
        # classes de formatter por nome, e no executável esses nomes não estão
        # no lugar esperado. log_config=None usa o logging puro do Python e
        # evita o dictConfig — o servidor sobe igual.
        empacotado = getattr(sys, "frozen", False)
        uvicorn.run(
            "capsula.api.main:app",
            host=args.host,
            port=args.port,
            log_level="info",
            log_config=None if empacotado else uvicorn.config.LOGGING_CONFIG,
            # a assinatura da Capsula vai nos cabeçalhos e é grande (cerca de 10 KB em hex cada)
            h11_max_incomplete_event_size=262144,
        )
    except KeyboardInterrupt:
        print("\nNode encerrado.")
    finally:
        hb_stop.set()


# ---------------------------------------------------------------------------
# Loops de background
# ---------------------------------------------------------------------------

def _register_on_bootstrap(
    httpx,
    bootstrap: str,
    node_id: str,
    self_url: str,
    storage_gb: float,
    address: str = "",
) -> None:
    version = _get_version()
    try:
        r = httpx.post(
            f"{bootstrap}/node/register",
            json={
                "node_id": node_id,
                "url": self_url,
                "storage_gb": float(storage_gb),
                "version": version,
                "address": str(address or ""),
            },
            timeout=10.0,
        )
        if r.status_code == 200:
            print(f"  registro   : OK em {bootstrap}")
        else:
            print(f"  registro   : AVISO status={r.status_code} — {r.text[:120]}")
    except Exception as e:
        print(f"  registro   : FALHOU ({e}) — continuando sem registro")


def _get_local_shards() -> list[str]:
    """Retorna lista de shard_hashes armazenados localmente."""
    shards_dir = Path.home() / ".capsula" / "node_storage" / "shards"
    if not shards_dir.exists():
        return []
    return [p.stem for p in shards_dir.glob("*.bin")]


def _respond_to_challenge(httpx, bootstrap: str, node_id: str, challenge: dict) -> None:
    """Lê o shard local, calcula o hash do trecho e responde ao challenge."""
    shard_hash = challenge.get("id_shard") or challenge.get("shard_hash", "")
    challenge_id = challenge.get("id", "")
    offset = int(challenge.get("offset", 0))
    length = int(challenge.get("length", 64))

    if not shard_hash or not challenge_id:
        return

    shard_path = Path.home() / ".capsula" / "node_storage" / "shards" / f"{shard_hash}.bin"
    if not shard_path.exists():
        return

    try:
        shard_bytes = shard_path.read_bytes()
        chunk = shard_bytes[offset: offset + length]
        response_hash = hashlib.sha256(chunk).hexdigest()
        httpx.post(
            f"{bootstrap}/node/challenge/respond",
            json={
                "node_id": node_id,
                "challenge_id": challenge_id,
                "response_hash": response_hash,
            },
            timeout=10.0,
        )
    except Exception:
        pass


def _heartbeat_loop(httpx, bootstrap: str, node_id: str, stop: threading.Event) -> None:
    while not stop.is_set():
        stop.wait(60)
        if stop.is_set():
            break
        try:
            shards = _get_local_shards()
            resp = httpx.post(
                f"{bootstrap}/node/heartbeat",
                json={"node_id": node_id, "shards": shards},
                timeout=5.0,
            )
            data = resp.json()
            if data.get("challenge"):
                _respond_to_challenge(httpx, bootstrap, node_id, data["challenge"])
        except Exception:
            pass


# ---------------------------------------------------------------------------
# Utilitários
# ---------------------------------------------------------------------------

def _add_package_path() -> None:
    """Garante que o pacote capsula está importável."""
    here = Path(__file__).resolve().parent
    # capsula-node.py fica em <mvp>/capsula/ — o pacote é <mvp>/capsula/capsula/
    # então o parent de capsula/ é <mvp>/capsula que já contém o pacote
    pkg_root = str(here)
    if pkg_root not in sys.path:
        sys.path.insert(0, pkg_root)


def _get_version() -> str:
    try:
        here = Path(__file__).resolve().parent
        vf = here / "capsula" / "VERSION"
        if vf.exists():
            return vf.read_text(encoding="utf-8").strip()
    except Exception:
        pass
    return "0.1.0"


# ---------------------------------------------------------------------------
# Parser principal
# ---------------------------------------------------------------------------

def main() -> None:
    parser = argparse.ArgumentParser(
        prog="capsula-node",
        description="CLI para operar um node da rede Capsula",
    )
    sub = parser.add_subparsers(dest="cmd", required=True)

    # init
    sub.add_parser("init", help="Inicializa identidade do node")

    # status
    sub.add_parser("status", help="Exibe status do node local")

    # start
    p_start = sub.add_parser("start", help="Inicia o node (API + heartbeat + daemon)")
    p_start.add_argument(
        "--bootstrap",
        default="https://no-capsula-production.up.railway.app",
        help="URL do nó raiz (default: https://no-capsula-production.up.railway.app)",
    )
    p_start.add_argument(
        "--port",
        type=int,
        default=8001,
        help="Porta local (default: 8001)",
    )
    p_start.add_argument(
        "--host",
        default="0.0.0.0",
        help="Bind host (default: 0.0.0.0)",
    )
    p_start.add_argument(
        "--storage",
        type=float,
        default=10.0,
        help="Capacidade de armazenamento declarada em GB (default: 10)",
    )
    p_start.add_argument(
        "--self-url",
        default=None,
        help="URL pública deste node (auto-detectada se não informada)",
    )
    p_start.add_argument(
        "--address",
        default="",
        help="Endereço CEDUCOIN do operador (para receber recompensas de armazenamento)",
    )

    args = parser.parse_args()

    if args.cmd == "init":
        cmd_init(args)
    elif args.cmd == "status":
        cmd_status(args)
    elif args.cmd == "start":
        cmd_start(args)


if __name__ == "__main__":
    main()
