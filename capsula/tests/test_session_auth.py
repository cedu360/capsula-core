import importlib
import os
import tempfile
import time
import unittest
from pathlib import Path

# Nada escreve no ~/.capsula real: vários serviços usam Path.home() direto,
# então o home inteiro aponta para uma pasta temporária antes de importar a API.
_TMP_HOME = Path(tempfile.mkdtemp(prefix="capsula_session_test_"))
os.environ["USERPROFILE"] = str(_TMP_HOME)
os.environ["HOME"] = str(_TMP_HOME)
os.environ["CAPSULA_HOME"] = str(_TMP_HOME / ".capsula")
os.environ["CAPSULA_LEDGER_DIR"] = str(_TMP_HOME / ".capsula" / "ledger")

from fastapi.testclient import TestClient  # noqa: E402


def load_app(*, enable_session: bool, shards_dir: str, ttl_seconds: int = 900):
    os.environ["CAPSULA_SHARDS_DIR"] = shards_dir
    os.environ["CAPSULA_ENABLE_SESSION_AUTH"] = "1" if enable_session else "0"
    os.environ["CAPSULA_SESSION_TTL_SECONDS"] = str(ttl_seconds)
    # Estes testes são de autenticação por sessão, não de economia: a carteira
    # nova não tem CEDUCOIN e o gate de saldo do upload responderia 402.
    os.environ["CAPSULA_SPAM_ENABLED"] = "0"

    # reload para recalcular SHARDS_DIRS e TTL
    import capsula.api.main as main

    try:
        main.SESSION_STORE.stop_background_cleanup()
    except Exception:
        pass

    main = importlib.reload(main)
    return main.app


class SessionAuthTests(unittest.TestCase):
    def test_flag_off_keeps_old_behavior(self):
        with tempfile.TemporaryDirectory() as td:
            app = load_app(enable_session=False, shards_dir=td)
            c = TestClient(app)

            # cria carteira
            j = c.post("/wallet/create", json={}).json()
            mnemonic = j["mnemonic"]

            # sem Authorization (flag off) deve funcionar como hoje
            r = c.post("/wallet/inspect", json={"mnemonic": mnemonic, "passphrase": ""})
            self.assertEqual(r.status_code, 200)

            r = c.post("/bids/list", json={"mnemonic": mnemonic, "passphrase": ""})
            self.assertEqual(r.status_code, 200)

    def test_flag_on_requires_bearer_and_allows_calls_without_mnemonic(self):
        with tempfile.TemporaryDirectory() as td:
            app = load_app(enable_session=True, shards_dir=td, ttl_seconds=900)
            c = TestClient(app)

            # cria carteira
            j = c.post("/wallet/create", json={}).json()
            mnemonic = j["mnemonic"]

            # protegido sem bearer -> 401
            r = c.post("/bids/list", json={"mnemonic": mnemonic, "passphrase": ""})
            self.assertEqual(r.status_code, 401)

            # login -> token
            login = c.post("/auth/login", json={"mnemonic": mnemonic, "passphrase": ""})
            self.assertEqual(login.status_code, 200)
            token = login.json()["session_token"]
            h = {"Authorization": f"Bearer {token}"}

            # agora sem mnemonic -> OK
            r = c.post("/wallet/inspect", headers=h, json={})
            self.assertEqual(r.status_code, 200)

            r = c.post("/bids/list", headers=h, json={})
            self.assertEqual(r.status_code, 200)

            # upload sem mnemonic/passphrase no form (API reinjeta)
            files = {"file": ("hello.txt", b"hello world", "text/plain")}
            r = c.post("/bid/upload", headers=h, files=files)
            self.assertEqual(r.status_code, 200)
            bid = r.json()["bid"]
            self.assertTrue(bid >= 1)

            # materialize sem mnemonic
            r = c.post("/bid/materialize", headers=h, json={"bid": bid})
            self.assertEqual(r.status_code, 200)
            self.assertGreater(len(r.content), 0)

    def test_session_expires(self):
        with tempfile.TemporaryDirectory() as td:
            app = load_app(enable_session=True, shards_dir=td, ttl_seconds=1)
            c = TestClient(app)

            mnemonic = c.post("/wallet/create", json={}).json()["mnemonic"]
            token = c.post("/auth/login", json={"mnemonic": mnemonic, "passphrase": ""}).json()["session_token"]
            h = {"Authorization": f"Bearer {token}"}

            # imediatamente OK
            r = c.post("/wallet/inspect", headers=h, json={})
            self.assertEqual(r.status_code, 200)

            time.sleep(1.2)
            r = c.post("/wallet/inspect", headers=h, json={})
            self.assertEqual(r.status_code, 401)


if __name__ == "__main__":
    unittest.main()
