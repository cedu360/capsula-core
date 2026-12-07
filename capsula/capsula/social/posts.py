"""Feed social: posts, curtidas e comentários.

O `/feed` existente lista ARQUIVOS do mercado de dados. Aqui o objeto é o
POST: um texto curto publicado por um endereço, que pode citar um anúncio
da loja e receber curtidas e comentários.

Event-sourced como o resto do sistema — o feed é recalculado lendo os
eventos assinados do ledger. Curtidas ficam FORA da chain no sentido de
não custarem taxa nem virarem transação: são eventos leves, e o contador é
derivado (idempotente por carteira, como no indexer).

Eventos:
    POST_CREATED    publicação
    POST_DELETED    o autor apaga (o texto some do feed; o evento fica)
    POST_LIKED      curtida (uma por carteira, alternável)
    POST_COMMENTED  comentário
"""

from __future__ import annotations

import hashlib
import json
import re
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Iterable, Optional

EV_POST = "POST_CREATED"
EV_DELETE = "POST_DELETED"
EV_LIKE = "POST_LIKED"
EV_COMENTARIO = "POST_COMMENTED"

MAX_TEXTO = 1000
MAX_COMENTARIO = 500


def _canonical_json_bytes(obj: Any) -> bytes:
    return json.dumps(obj, ensure_ascii=False, sort_keys=True,
                      separators=(",", ":")).encode("utf-8")


def now_ts() -> float:
    return float(time.time())


def compute_post_id(payload: dict) -> str:
    return hashlib.sha256(_canonical_json_bytes(payload)).hexdigest()[:32]


def extrair_hashtags(texto: str) -> list[str]:
    return sorted({t.lower() for t in re.findall(r"#(\w{2,30})", texto or "")})


@dataclass
class Comentario:
    autor: str
    texto: str
    ts: float


@dataclass
class Post:
    post_id: str
    autor: str = ""
    texto: str = ""
    listing_id: str = ""          # opcional: post citando um anúncio
    hashtags: list[str] = field(default_factory=list)
    criado_em: float = 0.0
    apagado: bool = False
    curtidas: set[str] = field(default_factory=set)      # carteiras (idempotente)
    comentarios: list[Comentario] = field(default_factory=list)

    def to_dict(self, *, eu: str = "") -> dict:
        return {
            "post_id": self.post_id,
            "autor": self.autor,
            "texto": self.texto,
            "listing_id": self.listing_id,
            "hashtags": self.hashtags,
            "criado_em": self.criado_em,
            "curtidas": len(self.curtidas),
            "eu_curti": bool(eu) and eu in self.curtidas,
            "comentarios": [{"autor": c.autor, "texto": c.texto, "ts": c.ts}
                            for c in self.comentarios],
            "comentarios_count": len(self.comentarios),
        }


def validar_post(texto: str) -> None:
    t = (texto or "").strip()
    if not t:
        raise ValueError("o post não pode ser vazio")
    if len(t) > MAX_TEXTO:
        raise ValueError(f"o post passa de {MAX_TEXTO} caracteres")


# ---------------------------------------------------------------------------
# Construtores de evento
# ---------------------------------------------------------------------------

def evento_publicar(*, autor: str, texto: str, listing_id: str = "",
                    ts: Optional[float] = None) -> dict:
    validar_post(texto)
    if not autor:
        raise ValueError("autor é obrigatório")
    ts = now_ts() if ts is None else float(ts)
    texto = texto.strip()
    post_id = compute_post_id({"autor": autor, "texto": texto, "ts": ts})
    return {
        "type": EV_POST,
        "timestamp": ts,
        "meta": {"type": EV_POST, "post_id": post_id, "autor": autor, "texto": texto,
                 "listing_id": str(listing_id or ""), "hashtags": extrair_hashtags(texto)},
    }


def evento_apagar(*, post_id: str, autor: str, ts: Optional[float] = None) -> dict:
    return {"type": EV_DELETE, "timestamp": now_ts() if ts is None else float(ts),
            "meta": {"type": EV_DELETE, "post_id": post_id, "autor": autor}}


def evento_curtir(*, post_id: str, quem: str, ts: Optional[float] = None) -> dict:
    """Curtida alternável: o mesmo endereço curtindo de novo descurte."""
    return {"type": EV_LIKE, "timestamp": now_ts() if ts is None else float(ts),
            "meta": {"type": EV_LIKE, "post_id": post_id, "quem": quem}}


def evento_comentar(*, post_id: str, autor: str, texto: str,
                    ts: Optional[float] = None) -> dict:
    t = (texto or "").strip()
    if not t:
        raise ValueError("o comentário não pode ser vazio")
    if len(t) > MAX_COMENTARIO:
        raise ValueError(f"o comentário passa de {MAX_COMENTARIO} caracteres")
    return {"type": EV_COMENTARIO, "timestamp": now_ts() if ts is None else float(ts),
            "meta": {"type": EV_COMENTARIO, "post_id": post_id, "autor": autor, "texto": t}}


# ---------------------------------------------------------------------------
# Reconstrução do feed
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


_TIPOS = {EV_POST, EV_DELETE, EV_LIKE, EV_COMENTARIO}


def _aplicar(feed: dict[str, Post], ev: dict) -> None:
    meta = ev.get("meta") or {}
    t = str(ev.get("type") or meta.get("type") or "")
    if t not in _TIPOS:
        return
    pid = str(meta.get("post_id") or "")
    if not pid:
        return
    ts = float(ev.get("timestamp") or 0)

    if t == EV_POST:
        feed[pid] = Post(
            post_id=pid, autor=str(meta.get("autor") or ""),
            texto=str(meta.get("texto") or ""),
            listing_id=str(meta.get("listing_id") or ""),
            hashtags=list(meta.get("hashtags") or []),
            criado_em=ts,
        )
        return

    p = feed.get(pid)
    if p is None:
        return

    if t == EV_DELETE:
        # só o autor apaga
        if str(meta.get("autor") or "") == p.autor:
            p.apagado = True
            p.texto = ""

    elif t == EV_LIKE:
        quem = str(meta.get("quem") or "")
        if quem:
            # alterna: curtir de novo descurte (idempotente por carteira)
            p.curtidas.discard(quem) if quem in p.curtidas else p.curtidas.add(quem)

    elif t == EV_COMENTARIO:
        p.comentarios.append(Comentario(
            autor=str(meta.get("autor") or ""), texto=str(meta.get("texto") or ""), ts=ts))


def carregar_feed(*, ledger_root: Path, incluir_pendentes: bool = True) -> dict[str, Post]:
    root = Path(ledger_root)
    eventos: list[dict] = []
    for b in _iter_blocks(root / "blocks"):
        for ev in (b.get("events") or []):
            if isinstance(ev, dict):
                eventos.append(ev)
    if incluir_pendentes:
        eventos.extend(_iter_pending(root / "pending"))

    eventos.sort(key=lambda e: float(e.get("timestamp") or 0))
    feed: dict[str, Post] = {}
    for ev in eventos:
        _aplicar(feed, ev)
    return feed


def listar(*, ledger_root: Path, autor: str = "", hashtag: str = "", eu: str = "",
           ordenar: str = "recentes", limite: int = 30, offset: int = 0) -> dict:
    """Timeline. ordenar: recentes | populares"""
    feed = carregar_feed(ledger_root=ledger_root)
    posts = [p for p in feed.values() if not p.apagado]

    if autor:
        posts = [p for p in posts if p.autor == autor]
    if hashtag:
        h = hashtag.lstrip("#").lower()
        posts = [p for p in posts if h in p.hashtags]

    if ordenar == "populares":
        posts.sort(key=lambda p: (-(len(p.curtidas) * 2 + len(p.comentarios) * 3), -p.criado_em))
    else:
        posts.sort(key=lambda p: -p.criado_em)

    total = len(posts)
    pagina = posts[int(offset): int(offset) + int(limite)]
    return {"total": total, "limite": int(limite), "offset": int(offset),
            "posts": [p.to_dict(eu=eu) for p in pagina]}


def get_post(*, ledger_root: Path, post_id: str, eu: str = "") -> Optional[dict]:
    p = carregar_feed(ledger_root=ledger_root).get(str(post_id))
    if p is None or p.apagado:
        return None
    return p.to_dict(eu=eu)
