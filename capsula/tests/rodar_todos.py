"""Roda a suíte inteira, cada arquivo no seu próprio processo.

Vários testes sobem a API (capsula.api.main) com um CAPSULA_HOME próprio, lido
na importação. Num processo só, o primeiro arquivo fixa o CAPSULA_HOME de todos
e os outros enxergam dados alheios. Por isso cada arquivo roda separado.

    python tests/rodar_todos.py            # todos
    python tests/rodar_todos.py regras bft # só os arquivos com esses trechos no nome

Sai com 1 se algum arquivo falhar.
"""

import subprocess
import sys
import time
from pathlib import Path

AQUI = Path(__file__).resolve().parent
RAIZ = AQUI.parent
SCRIPTS = {"test_consenso_rede.py"}   # rodam com python, não com pytest


def main(filtros: list[str]) -> int:
    arquivos = sorted(p for p in AQUI.glob("test_*.py") if not filtros or any(f in p.name for f in filtros))
    falhas = []
    for p in arquivos:
        cmd = [sys.executable, str(p)] if p.name in SCRIPTS else \
              [sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider", str(p)]
        t0 = time.time()
        r = subprocess.run(cmd, cwd=RAIZ, capture_output=True, text=True, encoding="utf-8", errors="replace")
        linhas = [l for l in r.stdout.strip().splitlines() if l.strip()]
        resumo = linhas[-1] if linhas else r.stderr.strip()[-200:]
        print(f"{'OK  ' if r.returncode == 0 else 'FALHOU'} {p.name:38} {time.time() - t0:6.1f}s  {resumo}")
        if r.returncode != 0:
            falhas.append((p.name, r.stdout[-4000:] + r.stderr[-2000:]))
    for nome, saida in falhas:
        print(f"\n===== {nome} =====\n{saida}")
    print(f"\n{len(arquivos) - len(falhas)} de {len(arquivos)} arquivos passaram")
    return 1 if falhas else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
