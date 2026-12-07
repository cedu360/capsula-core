"""O app Android servido pelo nó: o arquivo chega inteiro e o SHA-256 da página é o dele."""

import hashlib
import os
import sys
import tempfile
import warnings
from pathlib import Path

warnings.filterwarnings("ignore")
RAIZ = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAIZ))

_TMP = Path(tempfile.mkdtemp(prefix="capsula_baixar_"))
os.environ.update({
    "CAPSULA_HOME": str(_TMP / "home"),
    "CAPSULA_LEDGER_DIR": str(_TMP / "ledger"),
    "CAPSULA_SHARDS_DIR": str(_TMP / "shards"),
    "CAPSULA_SYNC": "0",
    "CAPSULA_SPAM_ENABLED": "0",
})

from fastapi.testclient import TestClient  # noqa: E402

from capsula.api.main import app  # noqa: E402

APK = RAIZ / "capsula" / "baixar" / "capsula-carteira.apk"
PAGINA = RAIZ / "capsula" / "frontend" / "index.html"


def test_o_app_chega_inteiro_e_o_sha_da_pagina_confere():
    with TestClient(app) as c:
        r = c.get("/baixar/capsula-carteira.apk")
        assert r.status_code == 200
        assert r.headers["content-type"] == "application/vnd.android.package-archive"
        assert "capsula-carteira.apk" in r.headers["content-disposition"]
        sha = hashlib.sha256(r.content).hexdigest()
        assert sha == hashlib.sha256(APK.read_bytes()).hexdigest()
        assert r.content[:2] == b"PK"
        assert f"SHA-256: {sha}" in PAGINA.read_text(encoding="utf-8")
        assert 'href="/baixar/capsula-carteira.apk"' in c.get("/").text


if __name__ == "__main__":
    test_o_app_chega_inteiro_e_o_sha_da_pagina_confere()
    print("ok")
