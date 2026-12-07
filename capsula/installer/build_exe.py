#!/usr/bin/env python3
"""Gera o CapsulaNodeSetup.exe (Windows, arquivo unico).

Uso:
    python installer/build_exe.py

Saida: installer/dist/CapsulaNodeSetup.exe

O .exe carrega o Python embutido — o usuario final NAO precisa ter Python
instalado. Basta dar dois cliques.
"""

from __future__ import annotations

import shutil
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parent
NAME = "CapsulaNodeSetup"


def main() -> int:
    try:
        import PyInstaller  # noqa: F401
    except ImportError:
        print("PyInstaller nao encontrado. Instalando…")
        if subprocess.run([sys.executable, "-m", "pip", "install", "pyinstaller"]).returncode:
            print("ERRO ao instalar PyInstaller")
            return 1

    sep = ";" if sys.platform == "win32" else ":"
    args = [
        sys.executable, "-m", "PyInstaller",
        "--noconfirm", "--clean",
        "--onefile",
        "--windowed",                       # sem console preto
        "--name", NAME,
        "--distpath", str(HERE / "dist"),
        "--workpath", str(HERE / "build"),
        "--specpath", str(HERE),
        # o pacote inteiro do no vai junto
        "--add-data", f"{REPO / 'capsula'}{sep}capsula",
        "--add-data", f"{REPO / 'capsula-node.py'}{sep}.",
        # Bibliotecas que o PyInstaller nao consegue rastrear sozinho.
        # --collect-all traz modulos + dados + binarios: uvicorn e fastapi
        # carregam submodulos dinamicamente (protocolos, loops, validadores),
        # entao --hidden-import de alguns nomes NAO basta — foi o que quebrou
        # o build anterior com "No module named 'uvicorn'".
        "--collect-all", "uvicorn",
        "--collect-all", "fastapi",
        "--collect-all", "starlette",
        "--collect-all", "pydantic",
        "--collect-all", "pydantic_core",
        "--collect-all", "httpx",
        "--collect-all", "httpcore",
        "--collect-all", "anyio",
        "--collect-all", "mnemonic",
        "--collect-all", "nacl",
        "--collect-all", "cryptography",
        "--collect-all", "zstandard",
        "--hidden-import", "multipart",
        "--hidden-import", "websockets",
        "--collect-submodules", "capsula",
        str(HERE / "capsula_node_setup.py"),
    ]

    print("Empacotando… (leva alguns minutos)")
    r = subprocess.run(args)
    if r.returncode:
        print("ERRO no build")
        return r.returncode

    exe = HERE / "dist" / f"{NAME}.exe"
    if exe.exists():
        mb = exe.stat().st_size / (1024 * 1024)
        print(f"\nOK: {exe}  ({mb:.1f} MB)")
        print("Distribua esse arquivo. O usuario da 2 cliques e vira um no.")
        return 0
    print("ERRO: exe nao foi gerado")
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
