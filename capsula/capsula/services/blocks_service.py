#!/usr/bin/env python3
"""capsula.services.blocks_service

Leitura *somente* de blocos persistidos em disco para fins de demo (mempool-style).

Não conecta em rede, não valida consenso: apenas indexa JSONs existentes.

Formato observado no repo: block_000000_<hash>.json (test_data/node_a/blocks).
"""

from __future__ import annotations

import json
import os
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Optional


BLOCK_RE = re.compile(r"^block_(\d+)_([0-9a-fA-F]+)\.json$")


@dataclass
class BlockSummary:
    height: int
    block_hash: str
    previous_hash: str
    merkle_root: str
    timestamp: float
    nonce: int
    shards_count: int
    used_bytes: int
    utilization: float
    path: str


def _candidate_block_dirs(repo_root: Path) -> list[Path]:
    env = os.environ.get("CAPSULA_BLOCKS_DIR")
    dirs: list[Path] = []
    if env:
        dirs.append(Path(env).expanduser().resolve())

    # repo_root aqui é .../mvp/capsula (do workspace atual).
    # mas seus blocos reais estão em .../mvp/test_data/... (um nível acima).
    mvp_root = repo_root.parent

    # defaults observados
    dirs.extend([
        # principais (fora do pacote capsula)
        (mvp_root / "test_data" / "node_a" / "blocks"),
        (mvp_root / "test_data" / "node_b" / "blocks"),
        (mvp_root / "test_data" / "node_c" / "blocks"),
        (mvp_root / "test_data" / "node_d" / "blocks"),
        (mvp_root / "demo_data" / "node_a" / "blocks"),
        (mvp_root / "demo_data" / "node_b" / "blocks"),
        (mvp_root / "node_a" / "blocks"),
        (mvp_root / "node_b" / "blocks"),

        # caso você tenha blocos dentro deste subprojeto
        (repo_root / "test_data" / "node_a" / "blocks"),
        (repo_root / "demo_data" / "node_a" / "blocks"),

        # nodes dentro de .capsula
        (repo_root / "capsula" / ".capsula"),
        (repo_root / ".capsula"),
    ])

    # expande .capsula/*/blocks
    expanded: list[Path] = []
    for d in dirs:
        if d.name == ".capsula" and d.exists():
            for node_dir in d.glob("node_*"):
                b = node_dir / "blocks"
                expanded.append(b)
        else:
            expanded.append(d)

    out: list[Path] = []
    seen = set()
    for d in expanded:
        try:
            dd = d.resolve()
        except Exception:
            dd = d
        if str(dd) in seen:
            continue
        seen.add(str(dd))
        if dd.exists() and dd.is_dir():
            out.append(dd)
    return out


def list_blocks(repo_root: Path, limit: int = 20) -> tuple[list[BlockSummary], int]:
    blocks: list[BlockSummary] = []
    active_dirs = 0
    for bdir in _candidate_block_dirs(repo_root):
        # considera "nó ativo" se existe ao menos 1 bloco
        has_any = False
        for p in sorted(bdir.glob("block_*.json")):
            has_any = True
            m = BLOCK_RE.match(p.name)
            if not m:
                continue
            try:
                data = json.loads(p.read_text(encoding="utf-8"))
                blocks.append(
                    BlockSummary(
                        height=int(data.get("index", int(m.group(1)))),
                        block_hash=str(data.get("block_hash", m.group(2))),
                        previous_hash=str(data.get("previous_hash", "")),
                        merkle_root=str(data.get("merkle_root", "")),
                        timestamp=float(data.get("timestamp", 0.0)),
                        nonce=int(data.get("nonce", 0)),
                        shards_count=len(data.get("shards", []) or []),
                        used_bytes=int(data.get("used_bytes", 0)),
                        utilization=float(data.get("utilization", 0.0)),
                        path=str(p),
                    )
                )
            except Exception:
                continue
        if has_any:
            active_dirs += 1

    # dedup por hash, pega o maior height se duplicado
    by_hash: dict[str, BlockSummary] = {}
    for b in blocks:
        cur = by_hash.get(b.block_hash)
        if cur is None or b.height > cur.height:
            by_hash[b.block_hash] = b

    out = list(by_hash.values())
    out.sort(key=lambda x: (x.height, x.timestamp), reverse=True)
    return out[: max(1, limit)], active_dirs


def get_block_json(path: str) -> dict:
    p = Path(path)
    if not p.exists() or not p.is_file():
        raise FileNotFoundError("Bloco não encontrado")
    return json.loads(p.read_text(encoding="utf-8"))
