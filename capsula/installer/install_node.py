#!/usr/bin/env python3
"""Instalador de nó Capsula.

Uso:
    python installer/install_node.py

O que ele faz (interativo, com defaults sensatos):
  1. checa Python e instala as dependências
  2. cria/importa a carteira que vai RECEBER os créditos
  3. pergunta a pasta e quanto de espaço você quer compartilhar
  4. cria a identidade do nó (~/.capsula/node/node.json)
  5. grava a config em ~/.capsula/node/node_config.json
  6. gera um atalho de inicialização (start_node.bat / start_node.sh)

Depois é só rodar o atalho: o nó sobe, entra na rede e passa a guardar
shards. A seed é gravada só na sua máquina (~/.capsula/wallet.json) e
nunca é enviada ao servidor.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
DEPS = [
    "mnemonic",
    "pynacl",
    "cryptography",
    "fastapi",
    "uvicorn[standard]",
    "httpx",
    "zstandard",
    "python-multipart",
]
DEFAULT_BOOTSTRAP = "https://no-capsula-production.up.railway.app"
MIN_PY = (3, 10)


# ----------------------------------------------------------------------
# UI helpers
# ----------------------------------------------------------------------

def hr(title: str = "") -> None:
    print("\n" + "=" * 66)
    if title:
        print(f"  {title}")
        print("=" * 66)


def ask(prompt: str, default: str = "") -> str:
    suffix = f" [{default}]" if default else ""
    try:
        v = input(f"{prompt}{suffix}: ").strip()
    except (EOFError, KeyboardInterrupt):
        print()
        sys.exit(1)
    return v or default


def ask_yes(prompt: str, default: bool = True) -> bool:
    d = "S/n" if default else "s/N"
    v = ask(f"{prompt} ({d})").lower()
    if not v:
        return default
    return v.startswith("s") or v.startswith("y")


def capsula_root() -> Path:
    p = (Path.home() / ".capsula").expanduser().resolve()
    p.mkdir(parents=True, exist_ok=True)
    return p


def node_dir() -> Path:
    p = capsula_root() / "node"
    p.mkdir(parents=True, exist_ok=True)
    return p


# ----------------------------------------------------------------------
# Passos
# ----------------------------------------------------------------------

def step_python() -> None:
    hr("1/6  Verificando Python")
    if sys.version_info < MIN_PY:
        print(f"  ERRO: precisa de Python {MIN_PY[0]}.{MIN_PY[1]}+ (voce tem {sys.version.split()[0]})")
        sys.exit(1)
    print(f"  OK: Python {sys.version.split()[0]}")


def step_deps() -> None:
    hr("2/6  Dependencias")
    faltando = []
    for mod, pkg in [
        ("mnemonic", "mnemonic"),
        ("nacl", "pynacl"),
        ("cryptography", "cryptography"),
        ("fastapi", "fastapi"),
        ("uvicorn", "uvicorn[standard]"),
        ("httpx", "httpx"),
        ("zstandard", "zstandard"),
    ]:
        try:
            __import__(mod)
        except ImportError:
            faltando.append(pkg)

    if not faltando:
        print("  OK: tudo ja instalado")
        return

    print(f"  faltam: {', '.join(faltando)}")
    if not ask_yes("  instalar agora?"):
        print("  pulando (o no pode nao subir sem elas)")
        return
    cmd = [sys.executable, "-m", "pip", "install", *DEPS]
    print(f"  rodando: pip install {' '.join(DEPS)}")
    r = subprocess.run(cmd)
    if r.returncode != 0:
        print("  ERRO ao instalar dependencias.")
        sys.exit(1)
    print("  OK: dependencias instaladas")


def step_wallet() -> dict:
    """Cria ou importa a carteira que recebe os creditos."""
    hr("3/6  Carteira (onde voce recebe)")
    sys.path.insert(0, str(REPO_ROOT))
    from capsula.wallet.capsula_wallet import Wallet

    wallet_path = capsula_root() / "wallet.json"
    if wallet_path.exists():
        print(f"  ja existe uma carteira em {wallet_path}")
        if not ask_yes("  usar essa carteira?"):
            print("  ok, vamos criar/importar outra (a antiga sera sobrescrita)")
        else:
            data = json.loads(wallet_path.read_text(encoding="utf-8"))
            w = Wallet(data["mnemonic"])
            print(f"  endereco: {w.address}")
            return {"address": w.address, "fingerprint": w.fingerprint,
                    "auth_public_key": w.auth_public_key}

    print("  1) criar uma carteira nova")
    print("  2) importar minha seed (24 palavras; 12 de carteira antiga também entram)")
    escolha = ask("  escolha", "1")

    if escolha == "2":
        seed = ask("  cole suas 24 palavras (ou 12, se a carteira for antiga)")
        try:
            w = Wallet(seed)
        except Exception as e:
            print(f"  ERRO: seed invalida ({e})")
            sys.exit(1)
    else:
        w = Wallet()
        print("\n  >>> ANOTE SUA SEED AGORA. Ela nao pode ser recuperada. <<<\n")
        print(f"      {w.mnemonic}\n")
        input("  pressione ENTER depois de anotar em papel...")

    w.save(str(wallet_path))
    print(f"  carteira salva em {wallet_path}")
    print(f"  endereco: {w.address}")
    return {"address": w.address, "fingerprint": w.fingerprint,
            "auth_public_key": w.auth_public_key}


def step_storage() -> dict:
    hr("4/6  Espaco compartilhado")
    default_dir = str(capsula_root() / "node_storage")
    storage_dir = ask("  pasta onde guardar os shards", default_dir)
    p = Path(storage_dir).expanduser().resolve()
    p.mkdir(parents=True, exist_ok=True)

    try:
        free_gb = shutil.disk_usage(p).free / (1024 ** 3)
        print(f"  livre nesse disco: {free_gb:.1f} GB")
        sugestao = max(1, int(free_gb * 0.25))
    except Exception:
        sugestao = 10

    while True:
        raw = ask("  quantos GB voce quer compartilhar?", str(sugestao))
        try:
            gb = float(raw)
            if gb > 0:
                break
        except ValueError:
            pass
        print("  digite um numero maior que zero")

    return {"storage_dir": str(p), "storage_gb": gb}


def step_identity(bootstrap: str, port: int) -> dict:
    hr("5/6  Identidade do no")
    sys.path.insert(0, str(REPO_ROOT))
    from capsula.node.config import load_or_create_identity, peers_path

    ident = load_or_create_identity()
    print(f"  node_id: {ident.node_id}")

    pp = peers_path()
    if not pp.exists():
        pp.write_text(json.dumps([bootstrap], indent=2), encoding="utf-8")
        print(f"  peers iniciais: {bootstrap}")
    return {"node_id": ident.node_id}


def step_config(cfg: dict) -> Path:
    cfg_path = node_dir() / "node_config.json"
    cfg_path.write_text(json.dumps(cfg, indent=2, ensure_ascii=False), encoding="utf-8")
    return cfg_path


def step_launcher(cfg: dict) -> Path:
    hr("6/6  Atalho de inicializacao")
    py = sys.executable
    runner = REPO_ROOT / "capsula-node.py"
    args = (
        f'"{runner}" start '
        f'--bootstrap {cfg["bootstrap"]} '
        f'--port {cfg["port"]} '
        f'--storage {cfg["storage_gb"]}'
    )

    if os.name == "nt":
        path = REPO_ROOT / "start_node.bat"
        path.write_text(
            "@echo off\r\n"
            "title Capsula Node\r\n"
            f'cd /d "{REPO_ROOT}"\r\n'
            f'set CAPSULA_NODE_STORAGE_DIR={cfg["storage_dir"]}\r\n'
            f'"{py}" {args}\r\n'
            "pause\r\n",
            encoding="utf-8",
        )
    else:
        path = REPO_ROOT / "start_node.sh"
        path.write_text(
            "#!/usr/bin/env bash\n"
            f'cd "{REPO_ROOT}"\n'
            f'export CAPSULA_NODE_STORAGE_DIR="{cfg["storage_dir"]}"\n'
            f'exec "{py}" {args}\n',
            encoding="utf-8",
        )
        path.chmod(0o755)

    print(f"  criado: {path}")
    return path


# ----------------------------------------------------------------------

def main() -> None:
    hr("INSTALADOR DE NO CAPSULA")
    print("  Voce vai compartilhar espaco em disco e receber creditos por isso.")
    print("  Sua seed fica so' nesta maquina — nunca e' enviada ao servidor.")

    step_python()
    step_deps()
    wallet = step_wallet()
    storage = step_storage()

    hr("Rede")
    bootstrap = ask("  servidor de bootstrap", DEFAULT_BOOTSTRAP).rstrip("/")
    while True:
        raw = ask("  porta local do no", "8001")
        try:
            port = int(raw)
            if 1 <= port <= 65535:
                break
        except ValueError:
            pass
        print("  porta invalida")

    ident = step_identity(bootstrap, port)

    cfg = {
        "node_id": ident["node_id"],
        "address": wallet["address"],
        "fingerprint": wallet["fingerprint"],
        "auth_public_key": wallet["auth_public_key"],
        "storage_dir": storage["storage_dir"],
        "storage_gb": storage["storage_gb"],
        "bootstrap": bootstrap,
        "port": port,
        "version": 1,
    }
    cfg_path = step_config(cfg)
    launcher = step_launcher(cfg)

    hr("PRONTO")
    print(f"  config:     {cfg_path}")
    print(f"  carteira:   {capsula_root() / 'wallet.json'}")
    print(f"  storage:    {cfg['storage_dir']}  ({cfg['storage_gb']:g} GB)")
    print(f"  recebe em:  {cfg['address']}")
    print()
    print("  Para ligar o no:")
    print(f"    {launcher}")
    print()
    print("  Para ver o status:")
    print(f"    {sys.executable} \"{REPO_ROOT / 'capsula-node.py'}\" status")
    print()
    print("  Guarde sua seed em papel. Sem ela nao ha como recuperar a carteira.")


if __name__ == "__main__":
    main()
