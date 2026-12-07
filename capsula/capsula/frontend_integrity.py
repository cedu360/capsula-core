"""Integridade e autenticidade do frontend servido pelo nó.

Por que existe: qualquer pessoa pode rodar um nó, e o nó serve a interface.
Um nó malicioso poderia servir uma cópia adulterada — visualmente idêntica,
mas que rouba a seed de quem digitar. Como isto é uma carteira, seria fatal.

Duas camadas:

  INTEGRIDADE  cada arquivo tem seu SHA-256 no manifesto, mais um
               "hash_do_conjunto" que identifica a versão inteira.
               Responde: "estes bytes são os do build oficial?"

  AUTENTICIDADE  o manifesto é ASSINADO (Ed25519) com a chave do projeto, e
               a chave pública fica embutida aqui no código.
               Responde: "quem publicou esta versão foi o projeto?"

A assinatura é o que fecha o buraco real: sem ela, um atacante que
controlasse o site de download trocaria o instalador E o hash publicado ao
mesmo tempo, e a verificação não valeria nada. Com ela, só quem tem a chave
privada consegue publicar uma versão que os nós aceitam como oficial — não
importa de onde o arquivo veio.

A chave privada NUNCA entra no repositório. Fica com o mantenedor, fora do
projeto (ver assinar_manifesto()).
"""

from __future__ import annotations

import hashlib
import os
import json
from pathlib import Path
from typing import Any

MANIFEST = "frontend.manifest.json"
EXTENSOES = (".html", ".js", ".css")

# Chave PÚBLICA do projeto (hex, Ed25519). É com ela que todo nó confere se
# a versão do frontend foi publicada por quem mantém o Capsula.
# Trocar esta constante = trocar a autoridade que assina os builds.
CHAVE_PUBLICA_PROJETO = "b74e5bd0c83dd3c48c10545d0904a62af332293b6946bd3f84308171ab76cc8a"

# Onde o mantenedor guarda a chave privada (fora do repositório).
# Ver: python -m capsula.frontend_integrity --gerar-chave
ENV_CHAVE_PRIVADA = "CAPSULA_SIGNING_KEY"


def _sha256(caminho: Path) -> str:
    h = hashlib.sha256()
    with open(caminho, "rb") as f:
        for bloco in iter(lambda: f.read(65536), b""):
            h.update(bloco)
    return h.hexdigest()


def _arquivos(frontend_dir: Path) -> list[Path]:
    return sorted(
        p for p in Path(frontend_dir).rglob("*")
        if p.is_file() and p.suffix.lower() in EXTENSOES and p.name != MANIFEST
    )


def gerar_manifesto(frontend_dir: Path) -> dict[str, Any]:
    """Calcula o hash de cada arquivo e o hash do conjunto."""
    fd = Path(frontend_dir)
    arquivos = {}
    for p in _arquivos(fd):
        arquivos[p.relative_to(fd).as_posix()] = {
            "sha256": _sha256(p),
            "bytes": p.stat().st_size,
        }

    # hash do conjunto: identifica a versão inteira com um número só
    resumo = hashlib.sha256(
        json.dumps(arquivos, sort_keys=True, separators=(",", ":")).encode("utf-8")
    ).hexdigest()

    return {"versao": 1, "arquivos": arquivos, "hash_do_conjunto": resumo}


def salvar_manifesto(frontend_dir: Path, *, assinar: bool = True) -> Path:
    """Gera o manifesto e, se houver chave privada disponível, assina."""
    fd = Path(frontend_dir)
    manifesto = gerar_manifesto(fd)
    if assinar:
        chave = os.environ.get(ENV_CHAVE_PRIVADA, "").strip()
        if chave:
            manifesto = assinar_manifesto(manifesto, chave)
    destino = fd / MANIFEST
    # newline="\n": no Windows o padrão seria CRLF, diferente do que o Git guarda
    destino.write_text(
        json.dumps(manifesto, indent=2, ensure_ascii=False) + "\n", encoding="utf-8", newline="\n")
    return destino


# ---------------------------------------------------------------------------
# Assinatura (Ed25519)
# ---------------------------------------------------------------------------

def _bytes_para_assinar(manifesto: dict[str, Any]) -> bytes:
    """Bytes canônicos do manifesto SEM o bloco de assinatura."""
    corpo = {k: v for k, v in manifesto.items() if k != "assinatura"}
    return json.dumps(corpo, sort_keys=True, separators=(",", ":")).encode("utf-8")


def gerar_chave() -> tuple[str, str]:
    """Cria um par de chaves para assinar builds. Retorna (privada, publica)."""
    from nacl.signing import SigningKey

    sk = SigningKey.generate()
    return sk.encode().hex(), sk.verify_key.encode().hex()


def assinar_manifesto(manifesto: dict[str, Any], chave_privada_hex: str) -> dict[str, Any]:
    from nacl.signing import SigningKey

    sk = SigningKey(bytes.fromhex(chave_privada_hex))
    corpo = {k: v for k, v in manifesto.items() if k != "assinatura"}
    assinatura = sk.sign(_bytes_para_assinar(corpo)).signature.hex()
    return {
        **corpo,
        "assinatura": {
            "algoritmo": "ed25519",
            "chave_publica": sk.verify_key.encode().hex(),
            "valor": assinatura,
        },
    }


def verificar_assinatura(manifesto: dict[str, Any]) -> dict[str, Any]:
    """Confere a assinatura do manifesto contra a chave pública do projeto."""
    ass = manifesto.get("assinatura") or {}
    if not ass:
        return {"assinado": False, "valida": None,
                "detalhe": "manifesto sem assinatura — não dá para provar a origem"}

    pub_no_arquivo = str(ass.get("chave_publica") or "").lower()
    if not CHAVE_PUBLICA_PROJETO:
        confere_autoridade = None
        detalhe_autoridade = ("nó sem chave pública do projeto configurada — "
                              "a assinatura é verificada, mas não a autoridade")
    else:
        confere_autoridade = (pub_no_arquivo == CHAVE_PUBLICA_PROJETO.lower())
        detalhe_autoridade = ("assinado pela chave do projeto" if confere_autoridade else
                              "ASSINADO POR OUTRA CHAVE — não é um build oficial")

    try:
        from nacl.signing import VerifyKey

        VerifyKey(bytes.fromhex(pub_no_arquivo)).verify(
            _bytes_para_assinar(manifesto), bytes.fromhex(str(ass.get("valor") or "")))
        valida = True
    except Exception:
        valida = False

    return {
        "assinado": True,
        "valida": valida,
        "chave_publica": pub_no_arquivo,
        "e_do_projeto": confere_autoridade,
        "detalhe": detalhe_autoridade if valida else "assinatura NÃO confere com o conteúdo",
    }


def verificar(frontend_dir: Path) -> dict[str, Any]:
    """Compara os arquivos em disco com o manifesto.

    Retorna sempre um dicionário (nunca levanta): o nó não deve deixar de
    subir por causa disto — deve avisar.
    """
    fd = Path(frontend_dir)
    caminho = fd / MANIFEST
    if not caminho.exists():
        return {"ok": None, "estado": "sem_manifesto",
                "detalhe": "nó sem manifesto — não dá para verificar a interface"}

    try:
        esperado = json.loads(caminho.read_text(encoding="utf-8"))
    except Exception as e:
        return {"ok": False, "estado": "manifesto_ilegivel", "detalhe": str(e)}

    atual = gerar_manifesto(fd)
    esp_arq = esperado.get("arquivos") or {}
    at_arq = atual["arquivos"]

    alterados = sorted(n for n in esp_arq if n in at_arq
                       and at_arq[n]["sha256"] != esp_arq[n]["sha256"])
    faltando = sorted(n for n in esp_arq if n not in at_arq)
    extras = sorted(n for n in at_arq if n not in esp_arq)

    integro = not (alterados or faltando or extras)
    ass = verificar_assinatura(esperado)

    # só é "oficial" se os bytes batem E a assinatura é do projeto
    oficial = integro and ass.get("valida") is True and ass.get("e_do_projeto") is not False

    return {
        "ok": integro,
        "oficial": oficial,
        "estado": "integro" if integro else "adulterado",
        "hash_do_conjunto": atual["hash_do_conjunto"],
        "hash_esperado": esperado.get("hash_do_conjunto", ""),
        "arquivos_verificados": len(at_arq),
        "alterados": alterados,
        "faltando": faltando,
        "extras": extras,
        "assinatura": ass,
        "como_conferir": (
            "'oficial: true' significa que os arquivos batem com o build "
            "assinado pelo projeto. Se for false, este nó está servindo uma "
            "interface modificada: NÃO digite sua seed."
        ),
    }


if __name__ == "__main__":
    import sys

    if "--gerar-chave" in sys.argv:
        priv, pub = gerar_chave()
        print("Par de chaves do projeto (guarde a privada FORA do repositório):\n")
        print(f"  privada: {priv}")
        print(f"  publica: {pub}\n")
        print("Para assinar os builds, exporte a privada antes de gerar o manifesto:")
        print(f"  set {ENV_CHAVE_PRIVADA}={priv}        (Windows)")
        print(f"  export {ENV_CHAVE_PRIVADA}={priv}     (Linux/Mac)\n")
        print("E cole a PÚBLICA em CHAVE_PUBLICA_PROJETO neste arquivo, para que")
        print("todos os nós saibam qual chave é a autoridade dos builds.")
        raise SystemExit(0)

    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    fd = Path(args[0]) if args else Path(__file__).parent / "frontend"

    if "--verificar" in sys.argv:
        print(json.dumps(verificar(fd), indent=2, ensure_ascii=False))
    else:
        destino = salvar_manifesto(fd)
        m = json.loads(destino.read_text(encoding="utf-8"))
        print(f"manifesto gerado: {destino}")
        print(f"arquivos: {len(m['arquivos'])}")
        print(f"hash do conjunto: {m['hash_do_conjunto']}")
        if m.get("assinatura"):
            print(f"ASSINADO pela chave {m['assinatura']['chave_publica'][:16]}…")
        else:
            print(f"NÃO assinado (defina {ENV_CHAVE_PRIVADA} para assinar)")
