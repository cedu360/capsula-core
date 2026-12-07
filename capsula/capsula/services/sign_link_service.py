import secrets
import json
from pathlib import Path

import re

from capsula.node.config import capsula_root

TOKENS_DIR = capsula_root() / "sign_tokens"
TOKENS_DIR.mkdir(parents=True, exist_ok=True)

# token_urlsafe(32) = 43 caracteres. O token vira nome de arquivo: sem esta
# checagem, "../../algo" leria (e depois apagaria) arquivos fora da pasta.
_FORMATO_TOKEN = re.compile(r"^[A-Za-z0-9_-]{20,128}$")


def _caminho(token: str):
    if not isinstance(token, str) or not _FORMATO_TOKEN.match(token):
        return None
    return TOKENS_DIR / token


def create_sign_token(fingerprint: str, bid: int, papel: str | None = None):
    token = secrets.token_urlsafe(32)

    data = {
        "fingerprint": fingerprint,
        "bid": bid,
    }
    # O papel fica AQUI, no servidor, e não na URL: quem recebe o link não
    # consegue trocar "cliente" por "advogado".
    if papel:
        data["papel"] = papel

    (TOKENS_DIR / token).write_text(json.dumps(data))
    return token


def resolve_sign_token(token: str):
    path = _caminho(token)
    if path is None or not path.exists():
        return None

    return json.loads(path.read_text())


# ⭐ ADICIONE ISTO
def delete_sign_token(token: str):
    path = _caminho(token)
    try:
        if path is not None and path.exists():
            path.unlink()
            return True
    except Exception:
        pass
    return False