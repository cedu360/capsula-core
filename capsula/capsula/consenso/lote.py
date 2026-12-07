"""Os eventos de uma requisição entram na fila JUNTOS, num arquivo só.

Uma operação vira mais de um evento: a transferência e a taxa, a compra e a
baixa no estoque. Todos carregam a mesma prova (chave, nonce) — e essa prova só
vale num bloco, senão repetir a requisição em outro nó gastaria o dinheiro duas
vezes.

Se cada evento fosse para a fila sozinho, um propositor podia pegar a
transferência antes de a taxa ser escrita: a transferência entraria no bloco, a
prova iria para a chain, e a taxa seria recusada para sempre ("prova já usada").

Por isso, enquanto a requisição roda, os eventos ficam num lote em memória; no
fim, o lote inteiro é gravado num único arquivo pendente. Ou o bloco leva o
grupo todo, ou não leva nada dele.

Eventos de fora de uma requisição (tarefas de fundo) continuam indo direto.
"""

from __future__ import annotations

import contextvars
import hashlib
import json
import time
from pathlib import Path
from typing import Optional

_LOTE: contextvars.ContextVar[Optional[list]] = contextvars.ContextVar("capsula_lote", default=None)


def abrir():
    return _LOTE.set([])


def adicionar(evento: dict) -> bool:
    """Guarda o evento no lote desta requisição. False = não há lote aberto."""
    lote = _LOTE.get()
    if lote is None:
        return False
    lote.append(evento)
    return True


def fechar(token, pasta_pendentes: Path) -> Optional[Path]:
    """Grava o lote da requisição num arquivo só e devolve o caminho."""
    lote = _LOTE.get()
    _LOTE.reset(token)
    if not lote:
        return None
    return gravar(lote, pasta_pendentes)


def _canonico(obj) -> bytes:
    return json.dumps(obj, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")


def id_evento(ev: dict) -> str:
    return hashlib.sha256(_canonico(ev)).hexdigest()


def id_grupo(grupo: list) -> str:
    """O mesmo nome em qualquer nó: o arquivo que eu gravei e o que me repassaram.

    Sem isto, o grupo voltava de um validador com outro nome, virava um segundo
    arquivo com os MESMOS eventos, e o propositor recusava o grupo inteiro por
    "evento repetido" — a operação nunca entrava em bloco.
    """
    if len(grupo) == 1:
        return id_evento(grupo[0])
    return id_evento({"grupo": [id_evento(ev) for ev in grupo]})


def gravar(eventos: list, pasta_pendentes: Path) -> Path:
    bruto = _canonico(eventos if len(eventos) > 1 else eventos[0])
    nome = f"ev_{int(time.time())}_{id_grupo(eventos)[:16]}.json"
    destino = Path(pasta_pendentes) / nome
    tmp = destino.with_suffix(".tmp")
    tmp.write_bytes(bruto)
    tmp.replace(destino)          # aparece na fila já completo
    return destino


class LoteMiddleware:
    """Abre um lote por requisição HTTP e grava tudo no fim (ASGI puro)."""

    def __init__(self, app, pasta_pendentes):
        self.app = app
        self.pasta_pendentes = pasta_pendentes

    async def __call__(self, scope, receive, send):
        if scope.get("type") != "http":
            return await self.app(scope, receive, send)
        token = abrir()
        try:
            return await self.app(scope, receive, send)
        finally:
            try:
                fechar(token, self.pasta_pendentes() if callable(self.pasta_pendentes) else self.pasta_pendentes)
            except Exception:
                pass
