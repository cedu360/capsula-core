"""CAPSULA_HOME isola o nó: nada é escrito no ~/.capsula de verdade.

Vários módulos calculam o diretório de dados na importação, por isso o
ambiente é definido ANTES de importar a API. O teste sobe a API (TestClient),
ganha saldo pelo airdrop, faz um upload local pequeno e confere que nenhum
arquivo ou pasta nova apareceu em Path.home()/".capsula".
"""

import os
import sys
import tempfile
import warnings
from pathlib import Path

warnings.filterwarnings("ignore")
RAIZ = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAIZ))

HOME_REAL = Path.home() / ".capsula"


def _listagem(raiz: Path) -> set[str]:
    if not raiz.exists():
        return set()
    return {str(p.relative_to(raiz)) for p in raiz.rglob("*")} | {"."}


ANTES = _listagem(HOME_REAL)

_TMP = Path(tempfile.mkdtemp(prefix="capsula_home_"))
os.environ.update({
    "CAPSULA_HOME": str(_TMP / "home"),
    "CAPSULA_SHARDS_DIR": str(_TMP / "home" / "shards"),
    "CAPSULA_SYNC": "0",
    "CAPSULA_SPAM_ENABLED": "0",
})
# sem CAPSULA_LEDGER_DIR: o ledger precisa cair em CAPSULA_HOME/ledger sozinho
os.environ.pop("CAPSULA_LEDGER_DIR", None)

from fastapi.testclient import TestClient  # noqa: E402

import capsula.api.main as API  # noqa: E402
from capsula.node.config import capsula_root, ledger_dir  # noqa: E402
from capsula.wallet.capsula_wallet import Wallet  # noqa: E402

SEED = "camera current regret cable negative control erode movie sponsor large roast regular"
CARTEIRA = Wallet.from_seed(SEED)
LOCAL = TestClient(API.app)


def test_diretorios_seguem_capsula_home():
    from capsula.services import audit, file_index, node_shard_registry, pricing_engine, storage_challenge
    home = Path(os.environ["CAPSULA_HOME"]).resolve()
    assert capsula_root() == home
    assert ledger_dir() == home / "ledger" == API._ledger_root()
    # o uploader lê o ledger por ledger_dir(): precisa ser o mesmo que o nó usa
    os.environ["CAPSULA_LEDGER_DIR"] = str(_TMP / "outro_ledger")
    try:
        assert ledger_dir() == API._ledger_root() == (_TMP / "outro_ledger").resolve()
    finally:
        os.environ.pop("CAPSULA_LEDGER_DIR")
    for nome, p in (("audit", audit.AUDIT_DIR),
                    ("file_index", file_index.INDEX_PATH), ("node_shard_registry", node_shard_registry.BASE_DIR),
                    ("pricing_engine", pricing_engine.BASE_DIR), ("storage_challenge", storage_challenge.BASE_DIR)):
        assert Path(p).resolve().is_relative_to(home), (nome, p)
    print(f"  OK todos os diretórios de dados dentro de CAPSULA_HOME ({home})")


def test_upload_local_nao_toca_no_home_real():
    r = LOCAL.post("/token/airdrop", json={"address": CARTEIRA.address})
    assert r.status_code == 200, r.text
    API.EVENT_LEDGER.mine_once(force=True)

    conteudo = b"isolamento do CAPSULA_HOME " * 8
    r = LOCAL.post("/bid/upload", data={"mnemonic": SEED, "passphrase": ""},
                   files={"file": ("isolamento.txt", conteudo, "text/plain")})
    assert r.status_code == 200, r.text
    corpo = r.json()
    assert not corpo.get("duplicate_detected"), corpo
    bid = corpo.get("bid")
    assert bid, corpo

    shards = Path(os.environ["CAPSULA_SHARDS_DIR"]) / f"wallet_{CARTEIRA.fingerprint}" / f"bid_{int(bid):06d}"
    assert shards.is_dir(), f"shards não foram gravados em {shards}"
    print(f"  OK upload local gravou o BID {bid} dentro de CAPSULA_HOME")


def test_nada_novo_no_capsula_real():
    novos = sorted(_listagem(HOME_REAL) - ANTES)
    assert not novos, f"escrito em {HOME_REAL} apesar de CAPSULA_HOME: {novos[:20]}"
    print(f"  OK nada criado em {HOME_REAL}")


if __name__ == "__main__":
    print("=== CAPSULA_HOME isola os dados do nó ===")
    for nome in ["test_diretorios_seguem_capsula_home", "test_upload_local_nao_toca_no_home_real",
                 "test_nada_novo_no_capsula_real"]:
        globals()[nome]()
    print("\nTODOS OS TESTES PASSARAM")
