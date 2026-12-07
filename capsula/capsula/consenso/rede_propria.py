"""Rede de teste de um nó só: o nó cria as próprias chaves e o próprio rede.json.

Ligado por CAPSULA_REDE_PROPRIA=1. Serve para pôr uma rede de teste no ar num
servidor sem que nenhuma chave privada passe por chat, tela ou variável digitada:

  - no primeiro start, o nó sorteia a chave do validador e a do operador e grava
    cada uma em CAPSULA_HOME/chaves/<papel>.txt (só o dono lê);
  - grava CAPSULA_HOME/rede.json com as chaves PÚBLICAS e passa a usá-lo como
    configuração da rede;
  - nos starts seguintes, lê os mesmos arquivos.

No log só aparecem as chaves públicas.

O que isto NÃO é: uma rede em que ninguém decide sozinho. Com um validador só,
esse nó fecha os blocos sozinho, e quem tem acesso ao disco do servidor tem a
chave. Para uma rede de verdade, use a cerimônia (consenso/ceremonia.py), com as
chaves geradas por quem vai guardar cada uma.

A pasta `chaves` tem de ficar num disco que não some: sem ela o nó sorteia chaves
novas e deixa de ser o validador da rede que ele mesmo criou.
"""

from __future__ import annotations

import json
import os
import stat
from pathlib import Path

VARIAVEL = "CAPSULA_REDE_PROPRIA"
PAPEIS = (("validador", "CAPSULA_VALIDADOR_CHAVE"), ("operador", "CAPSULA_OPERADOR_CHAVE"))


def ligada() -> bool:
    return os.environ.get(VARIAVEL, "").strip().lower() in ("1", "sim", "true")


def _home() -> Path:
    return Path(os.environ.get("CAPSULA_HOME") or (Path.home() / ".capsula"))


def _gravar(p: Path, texto: str) -> None:
    """Grava inteiro ou não grava: arquivo temporário, fsync, troca de nome."""
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_name(p.name + ".tmp")
    with open(tmp, "w", encoding="utf-8") as f:
        f.write(texto)
        f.flush()
        os.fsync(f.fileno())
    try:
        os.chmod(tmp, stat.S_IRUSR | stat.S_IWUSR)
    except Exception:
        pass
    os.replace(tmp, p)


class ChaveDaRedeInvalida(SystemExit):
    """O nó não parte: a mensagem diz qual chave trocar e como."""


def _publica(texto_da_chave: str, papel: str, origem: str) -> str:
    from capsula.crypto.capsula_assinatura import SigningKey
    try:
        return SigningKey.de_texto(texto_da_chave).verify_key.encode().hex()
    except ValueError as e:
        raise ChaveDaRedeInvalida(
            f"[rede própria] a chave do {papel} ({origem}) não serve: {e}.\n"
            "  A rede usa a assinatura sem contador; não existe migração da chave antiga.\n"
            "  Para recomeçar a rede de teste: aponte CAPSULA_HOME para uma pasta nova "
            "(o nó sorteia chaves novas e um rede.json novo) e apague a variável, se ela "
            "existir, ou troque a chave por uma gerada com "
            "`python -c \"from capsula.crypto.capsula_assinatura import SigningKey as S; print(S.generate().texto())\"`.\n"
            "  A chain antiga não vale com chaves novas.") from None


def _conferir_rede(rede: Path, publicas: dict) -> None:
    """O rede.json que já existe precisa ser o destas chaves; senão o nó não é o validador da própria rede."""
    try:
        cfg = json.loads(rede.read_text(encoding="utf-8"))
    except Exception as e:
        raise ChaveDaRedeInvalida(f"[rede própria] não consegui ler {rede}: {e}") from None
    erros = []
    if publicas["validador"] not in (cfg.get("validadores") or []):
        erros.append(f"validador {publicas['validador'][:16]}… não está em {rede}")
    if str(cfg.get("operador") or "") != publicas["operador"]:
        erros.append(f"operador {publicas['operador'][:16]}… não é o de {rede}")
    if erros:
        raise ChaveDaRedeInvalida(
            "[rede própria] as chaves não são as desta rede: " + "; ".join(erros) + ".\n"
            "  Ou a chave foi trocada (variável ou arquivo em chaves/), ou o rede.json é de outra rede.\n"
            "  Volte a chave certa, ou recomece com CAPSULA_HOME numa pasta nova.")


def preparar() -> dict | None:
    """Chame ANTES de carregar a configuração da rede. Devolve as chaves públicas."""
    if not ligada():
        return None
    from capsula.crypto.capsula_assinatura import SigningKey

    home = _home()
    publicas: dict[str, str] = {}
    for papel, variavel in PAPEIS:
        texto = os.environ.get(variavel, "").strip()
        origem = f"da variável {variavel}"
        if not texto:
            arquivo = home / "chaves" / f"{papel}.txt"
            if not arquivo.exists():
                _gravar(arquivo, SigningKey.generate().texto() + "\n")
            texto = arquivo.read_text(encoding="utf-8").strip()
            origem = f"do arquivo {arquivo}"
        publicas[papel] = _publica(texto, papel, origem)
        os.environ[variavel] = texto

    rede = Path(os.environ.get("CAPSULA_REDE_CONFIG") or (home / "rede.json"))
    if rede.exists():
        _conferir_rede(rede, publicas)
    else:
        _gravar(rede, json.dumps({
            "nome": "capsula-teste",
            "validadores": [publicas["validador"]],
            "operador": publicas["operador"],
            "segundos_por_rodada": 4.0,
        }, indent=2) + "\n")
    os.environ["CAPSULA_REDE_CONFIG"] = str(rede)
    print(f"[rede própria] validador {publicas['validador']} | operador {publicas['operador']} | {rede}")
    return publicas
