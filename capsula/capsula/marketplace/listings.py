"""Anúncios de produtos do marketplace P2P.

Diferente de `services/marketplace.py`, que lista ARQUIVOS (fingerprint+bid),
aqui o objeto é um PRODUTO: físico ou digital, com título, descrição, fotos,
preço, estoque e categoria.

Segue o padrão do sistema: EVENT-SOURCED. O catálogo é recalculado lendo os
eventos assinados do ledger — não existe banco mutável, e todo nó chega ao
mesmo catálogo sozinho.

Eventos:
    LISTING_CREATED   anúncio publicado
    LISTING_UPDATED   preço/estoque/descrição alterados
    LISTING_PAUSED    fora do ar temporariamente
    LISTING_CLOSED    encerrado (não volta)
    LISTING_SOLD      baixa de estoque após uma venda
"""

from __future__ import annotations

import hashlib
import json
import re
import time
import unicodedata
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Iterable, Optional

EV_CRIADO = "LISTING_CREATED"
EV_ATUALIZADO = "LISTING_UPDATED"
EV_PAUSADO = "LISTING_PAUSED"
EV_ENCERRADO = "LISTING_CLOSED"
EV_VENDIDO = "LISTING_SOLD"

ATIVO = "ativo"
PAUSADO = "pausado"
ENCERRADO = "encerrado"
ESGOTADO = "esgotado"

TIPO_FISICO = "fisico"
TIPO_DIGITAL = "digital"

CATEGORIAS = [
    "eletronicos", "roupas", "calcados", "casa", "esporte", "beleza",
    "livros", "games", "colecionaveis", "servicos", "digital", "outros",
]

MAX_TITULO = 120
MAX_DESCRICAO = 4000
MAX_FOTOS = 8


def _canonical_json_bytes(obj: Any) -> bytes:
    s = json.dumps(obj, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return s.encode("utf-8")


def now_ts() -> float:
    return float(time.time())


def compute_listing_id(payload: dict) -> str:
    return hashlib.sha256(_canonical_json_bytes(payload)).hexdigest()[:32]


# ---------------------------------------------------------------------------
# Busca: normalização e índice de texto
# ---------------------------------------------------------------------------

def normalizar(texto: str) -> str:
    """Minúsculas, sem acento — para a busca achar 'tenis' quando digitam 'tênis'."""
    t = unicodedata.normalize("NFD", str(texto or "").lower())
    t = "".join(c for c in t if unicodedata.category(c) != "Mn")
    return re.sub(r"\s+", " ", t).strip()


def tokens(texto: str) -> set[str]:
    return {p for p in re.split(r"[^a-z0-9]+", normalizar(texto)) if len(p) >= 2}


# ---------------------------------------------------------------------------
# Estado de um anúncio
# ---------------------------------------------------------------------------

@dataclass
class Listing:
    listing_id: str
    vendedor: str = ""
    titulo: str = ""
    descricao: str = ""
    preco: int = 0
    token: str = "CEDUCOIN"
    categoria: str = "outros"
    tipo: str = TIPO_FISICO
    fotos: list[str] = field(default_factory=list)   # hashes de shard
    estoque: int = 1
    regiao: str = ""                                  # região aproximada, não endereço
    estado: str = ATIVO
    criado_em: float = 0.0
    atualizado_em: float = 0.0
    vendas: int = 0

    def disponivel(self) -> bool:
        return self.estado == ATIVO and self.estoque > 0

    def to_dict(self) -> dict:
        d = dict(self.__dict__)
        d["disponivel"] = self.disponivel()
        return d


def validar_anuncio(*, titulo: str, preco: int, categoria: str, tipo: str,
                    descricao: str = "", fotos: Optional[list[str]] = None,
                    estoque: int = 1) -> None:
    """Valida o anúncio. Levanta ValueError com mensagem clara."""
    if not str(titulo or "").strip():
        raise ValueError("título é obrigatório")
    if len(titulo) > MAX_TITULO:
        raise ValueError(f"título passa de {MAX_TITULO} caracteres")
    if len(descricao or "") > MAX_DESCRICAO:
        raise ValueError(f"descrição passa de {MAX_DESCRICAO} caracteres")
    if int(preco) <= 0:
        raise ValueError("preço deve ser positivo")
    if int(estoque) <= 0:
        raise ValueError("estoque deve ser positivo")
    if categoria not in CATEGORIAS:
        raise ValueError(f"categoria inválida (use uma de: {', '.join(CATEGORIAS)})")
    if tipo not in (TIPO_FISICO, TIPO_DIGITAL):
        raise ValueError("tipo deve ser 'fisico' ou 'digital'")
    if fotos and len(fotos) > MAX_FOTOS:
        raise ValueError(f"máximo de {MAX_FOTOS} fotos")


# ---------------------------------------------------------------------------
# Construtores de evento
# ---------------------------------------------------------------------------

def evento_criar(*, vendedor: str, titulo: str, preco: int, categoria: str = "outros",
                 tipo: str = TIPO_FISICO, descricao: str = "",
                 fotos: Optional[list[str]] = None, estoque: int = 1,
                 regiao: str = "", token: str = "CEDUCOIN",
                 ts: Optional[float] = None) -> dict:
    validar_anuncio(titulo=titulo, preco=preco, categoria=categoria, tipo=tipo,
                    descricao=descricao, fotos=fotos, estoque=estoque)
    if not vendedor:
        raise ValueError("vendedor é obrigatório")

    ts = now_ts() if ts is None else float(ts)
    listing_id = compute_listing_id(
        {"vendedor": vendedor, "titulo": titulo, "preco": int(preco), "ts": ts})
    return {
        "type": EV_CRIADO,
        "timestamp": ts,
        "meta": {
            "type": EV_CRIADO,
            "listing_id": listing_id,
            "vendedor": vendedor,
            "titulo": str(titulo).strip(),
            "descricao": str(descricao or "").strip(),
            "preco": int(preco),
            "token": token,
            "categoria": categoria,
            "tipo": tipo,
            "fotos": list(fotos or []),
            "estoque": int(estoque),
            "regiao": str(regiao or "").strip(),
        },
    }


def evento_atualizar(*, listing_id: str, vendedor: str, campos: dict,
                     ts: Optional[float] = None) -> dict:
    permitidos = {"titulo", "descricao", "preco", "estoque", "fotos", "regiao", "categoria"}
    mudancas = {k: v for k, v in (campos or {}).items() if k in permitidos}
    if not mudancas:
        raise ValueError("nada para atualizar")
    if "preco" in mudancas and int(mudancas["preco"]) <= 0:
        raise ValueError("preço deve ser positivo")
    if "estoque" in mudancas and int(mudancas["estoque"]) < 0:
        raise ValueError("estoque não pode ser negativo")
    if "categoria" in mudancas and mudancas["categoria"] not in CATEGORIAS:
        raise ValueError("categoria inválida")
    return {
        "type": EV_ATUALIZADO,
        "timestamp": now_ts() if ts is None else float(ts),
        "meta": {"type": EV_ATUALIZADO, "listing_id": listing_id,
                 "vendedor": vendedor, **mudancas},
    }


def evento_pausar(*, listing_id: str, vendedor: str, ts: Optional[float] = None) -> dict:
    return {"type": EV_PAUSADO, "timestamp": now_ts() if ts is None else float(ts),
            "meta": {"type": EV_PAUSADO, "listing_id": listing_id, "vendedor": vendedor}}


def evento_reativar(*, listing_id: str, vendedor: str, ts: Optional[float] = None) -> dict:
    return {"type": EV_ATUALIZADO, "timestamp": now_ts() if ts is None else float(ts),
            "meta": {"type": EV_ATUALIZADO, "listing_id": listing_id,
                     "vendedor": vendedor, "estado": ATIVO}}


def evento_encerrar(*, listing_id: str, vendedor: str, ts: Optional[float] = None) -> dict:
    return {"type": EV_ENCERRADO, "timestamp": now_ts() if ts is None else float(ts),
            "meta": {"type": EV_ENCERRADO, "listing_id": listing_id, "vendedor": vendedor}}


def evento_vendido(*, listing_id: str, order_id: str, quantidade: int = 1,
                   ts: Optional[float] = None) -> dict:
    return {"type": EV_VENDIDO, "timestamp": now_ts() if ts is None else float(ts),
            "meta": {"type": EV_VENDIDO, "listing_id": listing_id,
                     "order_id": order_id, "quantidade": int(quantidade)}}


# ---------------------------------------------------------------------------
# Reconstrução do catálogo a partir do ledger
# ---------------------------------------------------------------------------

def _iter_blocks(blocks_dir: Path) -> Iterable[dict]:
    for p in sorted(Path(blocks_dir).glob("block_*.block")):
        try:
            yield json.loads(p.read_text(encoding="utf-8"))
        except Exception:
            continue


def _iter_pending(pending_dir: Path) -> Iterable[dict]:
    for p in sorted(Path(pending_dir).glob("ev_*.json")):
        try:
            ev = json.loads(p.read_text(encoding="utf-8"))
            if isinstance(ev, dict):
                yield ev
        except Exception:
            continue


_TIPOS = {EV_CRIADO, EV_ATUALIZADO, EV_PAUSADO, EV_ENCERRADO, EV_VENDIDO}


def _aplicar(cat: dict[str, Listing], ev: dict) -> None:
    meta = ev.get("meta") or {}
    t = str(ev.get("type") or meta.get("type") or "")
    if t not in _TIPOS:
        return
    lid = str(meta.get("listing_id") or "")
    if not lid:
        return
    ts = float(ev.get("timestamp") or 0)

    if t == EV_CRIADO:
        cat[lid] = Listing(
            listing_id=lid,
            vendedor=str(meta.get("vendedor") or ""),
            titulo=str(meta.get("titulo") or ""),
            descricao=str(meta.get("descricao") or ""),
            preco=int(meta.get("preco") or 0),
            token=str(meta.get("token") or "CEDUCOIN"),
            categoria=str(meta.get("categoria") or "outros"),
            tipo=str(meta.get("tipo") or TIPO_FISICO),
            fotos=list(meta.get("fotos") or []),
            estoque=int(meta.get("estoque") or 1),
            regiao=str(meta.get("regiao") or ""),
            criado_em=ts, atualizado_em=ts,
        )
        return

    it = cat.get(lid)
    if it is None:
        return
    # só o dono altera (o evento carrega quem assinou)
    autor = str(meta.get("vendedor") or "")
    if t in (EV_ATUALIZADO, EV_PAUSADO, EV_ENCERRADO) and autor and autor != it.vendedor:
        return

    if t == EV_ATUALIZADO:
        for campo in ("titulo", "descricao", "regiao", "categoria"):
            if campo in meta:
                setattr(it, campo, str(meta[campo]))
        if "preco" in meta:
            it.preco = int(meta["preco"])
        if "estoque" in meta:
            it.estoque = int(meta["estoque"])
        if "fotos" in meta:
            it.fotos = list(meta["fotos"] or [])
        if meta.get("estado") == ATIVO and it.estado == PAUSADO:
            it.estado = ATIVO
        it.atualizado_em = ts

    elif t == EV_PAUSADO and it.estado == ATIVO:
        it.estado, it.atualizado_em = PAUSADO, ts

    elif t == EV_ENCERRADO:
        it.estado, it.atualizado_em = ENCERRADO, ts

    elif t == EV_VENDIDO:
        it.vendas += int(meta.get("quantidade") or 1)
        it.estoque = max(0, it.estoque - int(meta.get("quantidade") or 1))
        it.atualizado_em = ts
        if it.estoque == 0 and it.estado == ATIVO:
            it.estado = ESGOTADO


def carregar_catalogo(*, ledger_root: Path, incluir_pendentes: bool = True) -> dict[str, Listing]:
    """Reconstrói todos os anúncios a partir dos eventos do ledger."""
    root = Path(ledger_root)
    cat: dict[str, Listing] = {}
    eventos: list[dict] = []

    for b in _iter_blocks(root / "blocks"):
        for ev in (b.get("events") or []):
            if isinstance(ev, dict):
                eventos.append(ev)
    if incluir_pendentes:
        eventos.extend(_iter_pending(root / "pending"))

    eventos.sort(key=lambda e: float(e.get("timestamp") or 0))
    for ev in eventos:
        _aplicar(cat, ev)
    return cat


def get_listing(*, ledger_root: Path, listing_id: str) -> Optional[Listing]:
    return carregar_catalogo(ledger_root=ledger_root).get(str(listing_id))


def buscar(*, ledger_root: Path, q: str = "", categoria: str = "", tipo: str = "",
           vendedor: str = "", preco_min: int = 0, preco_max: int = 0,
           apenas_disponiveis: bool = True, ordenar: str = "recentes",
           limite: int = 50, offset: int = 0) -> dict:
    """Busca no catálogo. Casa por palavra no título/descrição, sem acento."""
    cat = carregar_catalogo(ledger_root=ledger_root)
    itens = list(cat.values())

    if apenas_disponiveis:
        itens = [i for i in itens if i.disponivel()]
    if categoria:
        itens = [i for i in itens if i.categoria == categoria]
    if tipo:
        itens = [i for i in itens if i.tipo == tipo]
    if vendedor:
        itens = [i for i in itens if i.vendedor == vendedor]
    if preco_min:
        itens = [i for i in itens if i.preco >= int(preco_min)]
    if preco_max:
        itens = [i for i in itens if i.preco <= int(preco_max)]

    if q:
        termos = tokens(q)
        if termos:
            def pontos(i: Listing) -> int:
                t_tit, t_desc = tokens(i.titulo), tokens(i.descricao)
                # título vale mais que descrição
                return sum(3 for x in termos if x in t_tit) + sum(1 for x in termos if x in t_desc)
            itens = [(p, i) for i in itens if (p := pontos(i)) > 0]
            itens.sort(key=lambda pi: (-pi[0], -pi[1].criado_em))
            itens = [i for _, i in itens]
        else:
            itens = []
    else:
        if ordenar == "barato":
            itens.sort(key=lambda i: i.preco)
        elif ordenar == "caro":
            itens.sort(key=lambda i: -i.preco)
        elif ordenar == "vendidos":
            itens.sort(key=lambda i: -i.vendas)
        else:
            itens.sort(key=lambda i: -i.criado_em)

    total = len(itens)
    pagina = itens[int(offset): int(offset) + int(limite)]
    return {"total": total, "limite": int(limite), "offset": int(offset),
            "itens": [i.to_dict() for i in pagina]}
