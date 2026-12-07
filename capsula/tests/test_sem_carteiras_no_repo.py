"""Nenhum arquivo de carteira (semente, frase, backup) pode estar versionado.

Carteira commitada é segredo no histórico do Git. O .gitignore bloqueia os
padrões; este teste pega o caso de alguém forçar com `git add -f`.

    python -m pytest tests/test_sem_carteiras_no_repo.py
"""

import fnmatch
import shutil
import subprocess
from pathlib import Path

import pytest

RAIZ = Path(__file__).resolve().parents[2]
PADROES = ("*.seed", "*.wallet", "wallet*.json", "wallet_legacy_pre_bip39.json")


def _git(*args: str) -> str:
    return subprocess.run(["git", *args], cwd=RAIZ, capture_output=True, text=True, check=True).stdout


@pytest.fixture(scope="module")
def versionados() -> list[str]:
    if shutil.which("git") is None or not (RAIZ / ".git").exists():
        pytest.skip("fora de um clone do Git")
    return _git("ls-files").splitlines()


def test_nenhuma_carteira_versionada(versionados):
    achados = [f for f in versionados
               if any(fnmatch.fnmatch(Path(f).name, p) for p in PADROES)]
    assert achados == [], "arquivos de carteira no repositório: " + ", ".join(achados)


@pytest.mark.parametrize("nome", ["wallet.json", "wallet.seed", "minha.wallet", "wallet_novo.json"])
def test_carteira_nova_fica_fora_do_commit(versionados, nome):
    # git check-ignore devolve 0 quando o caminho é ignorado
    r = subprocess.run(["git", "check-ignore", "-q", f"capsula/{nome}"], cwd=RAIZ)
    assert r.returncode == 0, f"{nome} não está no .gitignore"
