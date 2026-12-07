"""Sincronização da chain entre nós.

A versão anterior só buscava o ÚLTIMO bloco de cada peer. Se o nó estivesse um
bloco atrás, funcionava; dois ou mais, e o bloco recusava com "not next height"
— para sempre. Um nó que ficasse desligado uma tarde nunca mais alcançava a rede.

Aqui o nó:
  1. pergunta a altura do peer e confere se é a mesma rede (mesmo genesis);
  2. confere se as duas chains concordam até onde ambas vão;
  3. se concordam, baixa em ordem TODOS os blocos que faltam, validando cada um
     (hash, merkle, encadeamento) antes de gravar;
  4. se discordam, acha o último bloco em comum e REPORTA a divergência.

O que isto NÃO faz, de propósito: decidir qual chain está certa quando duas
divergem, e julgar se os eventos de um bloco são legítimos. Isso é consenso.
Sem ele, reescrever a chain local por causa de um peer seria entregar o
histórico a quem responder primeiro. Por isso a divergência é só reportada,
e os blocos só são baixados de peers confiáveis (ver peers.py).
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Callable, Optional, Protocol

import httpx

# Um bloco maior que isto vindo de um peer é recusado sem ler: evita que um nó
# malicioso derrube outro mandando uma resposta gigante.
MAX_BYTES_BLOCO = 20 * 1024 * 1024
MAX_HASHES_POR_PEDIDO = 1000
MAX_BLOCOS_POR_RODADA = 500


class ClienteChain(Protocol):
    """O que a sincronização precisa saber de um peer."""

    def head(self) -> Optional[dict]: ...
    def hashes(self, de: int, ate: int) -> Optional[dict[int, str]]: ...
    def bloco(self, indice: int) -> Optional[dict]: ...


class ClienteHttp:
    """Fala com um peer pela API HTTP."""

    def __init__(self, base: str, timeout: float = 10.0):
        self.base = base.rstrip("/")
        self.timeout = timeout

    def _get(self, caminho: str, limite: int = 2 * 1024 * 1024):
        try:
            with httpx.stream("GET", self.base + caminho, timeout=self.timeout) as r:
                if r.status_code != 200:
                    return None
                corpo = bytearray()
                for pedaco in r.iter_bytes():
                    corpo.extend(pedaco)
                    if len(corpo) > limite:
                        return None
            return json.loads(bytes(corpo).decode("utf-8"))
        except Exception:
            return None

    def head(self) -> Optional[dict]:
        j = self._get("/chain/head")
        if not isinstance(j, dict) or "index" not in j:
            return None
        return j

    def hashes(self, de: int, ate: int) -> Optional[dict[int, str]]:
        j = self._get(f"/chain/hashes?de={int(de)}&ate={int(ate)}")
        if not isinstance(j, dict) or not isinstance(j.get("hashes"), list):
            return None
        try:
            return {int(h["index"]): str(h["hash"]) for h in j["hashes"]}
        except Exception:
            return None

    def bloco(self, indice: int) -> Optional[dict]:
        j = self._get(f"/chain/block?index={int(indice)}", limite=MAX_BYTES_BLOCO)
        return j if isinstance(j, dict) else None


# ---------------------------------------------------------------------------
# Leitura da chain local
# ---------------------------------------------------------------------------

def hash_local(blocks_dir: Path, indice: int) -> Optional[str]:
    for sufixo in (".block", ".json"):
        p = Path(blocks_dir) / f"block_{int(indice):08d}{sufixo}"
        if p.exists():
            try:
                return str(json.loads(p.read_text(encoding="utf-8")).get("hash") or "")
            except Exception:
                return None
    return None


def hashes_locais(blocks_dir: Path, de: int, ate: int) -> dict[int, str]:
    de = max(1, int(de))
    ate = min(int(ate), de + MAX_HASHES_POR_PEDIDO - 1)
    out: dict[int, str] = {}
    for i in range(de, ate + 1):
        h = hash_local(blocks_dir, i)
        if h is None:
            break
        out[i] = h
    return out


def achar_ancestral_comum(blocks_dir: Path, cliente: ClienteChain, ate: int) -> Optional[int]:
    """Último índice em que as duas chains têm o mesmo bloco (0 = nem o genesis)."""
    fim = int(ate)
    while fim >= 1:
        ini = max(1, fim - 99)
        remotos = cliente.hashes(ini, fim)
        if remotos is None:
            return None  # peer parou de responder no meio da busca
        for i in range(fim, ini - 1, -1):
            if i in remotos and remotos[i] == hash_local(blocks_dir, i):
                return i
        fim = ini - 1
    return 0


# ---------------------------------------------------------------------------
# Sincronização
# ---------------------------------------------------------------------------

def sincronizar(
    ledger,
    cliente: ClienteChain,
    genesis_hash: str,
    *,
    max_blocos: int = MAX_BLOCOS_POR_RODADA,
    ao_aceitar: Optional[Callable[[dict], None]] = None,
    aceitar: Optional[Callable[[dict], tuple]] = None,
) -> dict:
    """Uma rodada de sincronização com um peer. Nunca apaga blocos locais.

    `ao_aceitar` é chamado para cada bloco gravado (a API usa para atualizar
    os índices, que senão ficariam sem os eventos vindos de fora).
    """
    head = cliente.head()
    if head is None:
        return {"status": "offline"}

    if str(head.get("genesis") or "") != genesis_hash:
        return {"status": "outra_rede", "genesis_do_peer": head.get("genesis")}

    try:
        remoto = int(head["index"])
        remoto_hash = str(head.get("hash") or "")
    except Exception:
        return {"status": "resposta_invalida"}

    local = int(ledger._last_index)
    base = min(local, remoto)

    # as duas chains concordam até onde ambas vão?
    if base >= 1:
        if base == remoto:
            hash_remoto_base = remoto_hash
        else:
            hs = cliente.hashes(base, base)
            if not hs or base not in hs:
                return {"status": "offline", "detalhe": "peer não informou hashes"}
            hash_remoto_base = hs[base]

        if hash_remoto_base != hash_local(ledger.blocks_dir, base):
            ancestral = achar_ancestral_comum(ledger.blocks_dir, cliente, base)
            return {
                "status": "divergiu",
                "altura_local": local,
                "altura_peer": remoto,
                "ancestral_comum": ancestral,
                "divergiu_no_bloco": None if ancestral is None else ancestral + 1,
                "detalhe": (
                    "As chains discordam a partir deste bloco. Nada foi alterado: "
                    "escolher qual está certa exige consenso, que ainda não existe."
                ),
            }

    if remoto <= local:
        return {"status": "em_dia" if remoto == local else "a_frente_do_peer",
                "altura_local": local, "altura_peer": remoto}

    alvo = min(remoto, local + max(1, int(max_blocos)))
    baixados = 0
    for i in range(local + 1, alvo + 1):
        bloco = cliente.bloco(i)
        if bloco is None:
            return {"status": "parcial", "baixados": baixados, "altura_local": i - 1,
                    "altura_peer": remoto, "detalhe": f"peer não entregou o bloco {i}"}

        if bloco.get("redigido"):
            # o peer removeu dados privados (IP) antes de mandar: o merkle não
            # fecha mais e o bloco não pode ser verificado. Melhor dizer isso
            # claramente do que gravar um "invalid merkle_root" misterioso.
            return {"status": "rejeitado", "bloco": i, "baixados": baixados,
                    "altura_local": i - 1, "altura_peer": remoto,
                    "detalhe": "bloco contém dados privados gravados antes da correção "
                               "e não pode ser verificado"}

        # com consenso, quem aceita é o nó do consenso: confere certificado e regras
        ok, msg = aceitar(bloco) if aceitar is not None else ledger.accept_block(bloco)
        if not ok:
            return {"status": "rejeitado", "bloco": i, "baixados": baixados,
                    "altura_local": i - 1, "altura_peer": remoto, "detalhe": msg}
        baixados += 1
        if ao_aceitar is not None:
            try:
                ao_aceitar(bloco)
            except Exception:
                pass

    return {
        "status": "sincronizado" if alvo == remoto else "parcial",
        "baixados": baixados,
        "altura_local": int(ledger._last_index),
        "altura_peer": remoto,
    }
