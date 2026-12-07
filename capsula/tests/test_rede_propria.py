"""Rede de teste de um nó só (CAPSULA_REDE_PROPRIA=1): o nó cria chaves e rede.json,
fecha blocos sozinho, e depois de reiniciar continua com as mesmas chaves e a mesma chain.

    python tests/test_rede_propria.py
"""

from __future__ import annotations

import json
import os
import shutil
import socket
import subprocess
import sys
import tempfile
import time
import urllib.request
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1]
TMP = Path(tempfile.mkdtemp(prefix="capsula_rede_propria_"))


def _porta() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def _get(url: str):
    with urllib.request.urlopen(url, timeout=5) as r:
        return json.loads(r.read().decode("utf-8"))


def _subir(home: Path, porta: int, ligada: bool = True) -> subprocess.Popen:
    env = {k: v for k, v in os.environ.items()
           if k not in ("CAPSULA_REDE_CONFIG", "CAPSULA_VALIDADOR_CHAVE", "CAPSULA_OPERADOR_CHAVE", "CAPSULA_REDE_PROPRIA")}
    env.update({"CAPSULA_HOME": str(home), "CAPSULA_SELF_URL": f"http://127.0.0.1:{porta}",
                "CAPSULA_SPAM_ENABLED": "0", "PYTHONPATH": str(RAIZ), "PYTHONIOENCODING": "utf-8"})
    if ligada:
        env["CAPSULA_REDE_PROPRIA"] = "1"
    log = open(TMP / f"no_{porta}.log", "ab")
    proc = subprocess.Popen([sys.executable, "-m", "uvicorn", "capsula.api.main:app", "--host", "127.0.0.1",
                             "--port", str(porta), "--log-level", "warning"],
                            cwd=str(RAIZ), env=env, stdout=log, stderr=subprocess.STDOUT)
    fim = time.time() + 60
    while time.time() < fim:
        try:
            _get(f"http://127.0.0.1:{porta}/consenso/status")
            return proc
        except Exception:
            if proc.poll() is not None:
                break
            time.sleep(0.3)
    proc.kill()
    raise AssertionError("o nó não subiu:\n" + (TMP / f"no_{porta}.log").read_text(errors="replace")[-3000:])


def _parar(proc: subprocess.Popen) -> None:
    proc.terminate()
    try:
        proc.wait(timeout=10)
    except subprocess.TimeoutExpired:
        proc.kill()


def test_no_cria_chaves_e_rede_e_continua_depois_de_reiniciar():
    home = TMP / "no"
    porta = _porta()
    proc = _subir(home, porta)
    try:
        st = _get(f"http://127.0.0.1:{porta}/consenso/status")
        assert st["ativo"] is True and st["validador"] is True, st
        assert st["validadores_da_rede"] == [st["chave"]], st
        assert len(st["operador"]) == 64 and st["operador"] != st["chave"], st
        rede = json.loads((home / "rede.json").read_text(encoding="utf-8"))
        assert rede["validadores"] == [st["chave"]] and rede["operador"] == st["operador"]
        for papel in ("validador", "operador"):
            texto = (home / "chaves" / f"{papel}.txt").read_text(encoding="utf-8").strip()
            assert len(texto) == 64 and bytes.fromhex(texto), "a chave é a semente de 32 bytes, em hex"
        log = (TMP / f"no_{porta}.log").read_text(errors="replace")
        for papel in ("validador", "operador"):
            privada = (home / "chaves" / f"{papel}.txt").read_text(encoding="utf-8").strip().split(":")[0]
            assert privada not in log, "chave privada não pode aparecer no log"
        chave, operador = st["chave"], st["operador"]
    finally:
        _parar(proc)

    proc = _subir(home, porta)
    try:
        st = _get(f"http://127.0.0.1:{porta}/consenso/status")
        assert st["chave"] == chave and st["operador"] == operador, "mesmas chaves depois de reiniciar"
        assert st["ativo"] is True and st["validador"] is True and not st.get("ultimo_erro"), st
    finally:
        _parar(proc)


def test_sem_a_variavel_nada_muda():
    home = TMP / "comum"
    porta = _porta()
    proc = _subir(home, porta, ligada=False)
    try:
        assert _get(f"http://127.0.0.1:{porta}/consenso/status") == {"ativo": False}
        assert not (home / "chaves").exists() and not (home / "rede.json").exists()
    finally:
        _parar(proc)


if __name__ == "__main__":
    falhas = 0
    try:
        for nome, f in sorted(globals().items()):
            if nome.startswith("test_") and callable(f):
                try:
                    f()
                    print("ok  ", nome)
                except Exception as e:
                    falhas += 1
                    print("FALHOU", nome, "::", repr(e)[:1500])
    finally:
        shutil.rmtree(TMP, ignore_errors=True)
    print("TODOS OS TESTES PASSARAM" if not falhas else f"{falhas} FALHARAM")
    sys.exit(1 if falhas else 0)
