from __future__ import annotations

import hashlib
import json
import threading
import time
from dataclasses import asdict
from pathlib import Path
from typing import Optional

from capsula.storage.events import CapsulaEvent
from capsula.storage.fs_events import (
    FsLedgerEvent,
    validate_envelope,
    PRIVATE_EVENT_TYPES,
    ALL_EVENT_TYPES,
)


def _sha256_hex(b: bytes) -> str:
    return hashlib.sha256(b).hexdigest()


def _canonical_json_bytes(obj) -> bytes:
    # canonical: keys sorted, sem whitespace, utf-8
    s = json.dumps(obj, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return s.encode("utf-8")


from capsula.consensus.client import ConsensusClient
from capsula.consensus.node_registry import get_nodes, get_self


class FsEventLedger:
    """Enterprise Event Ledger (filesystem-first) — estilo mempool do Ethereum.

    Fonte de verdade jurídica: blocks/*.block
    Todo evento entra primeiro em pending/ (mempool). Só vira bloco quando atingir threshold.

    Estrutura:
      <root>/
        pending/
          ev_<ts>_<hash>.json
        chain.meta
        blocks/
          block_00000001.block
          block_00000002.block

    Notas:
    - Sem SQLite/DB.
    - Blocos são JSON determinístico + hash encadeado.
    - Pending é a única fila; proibido timeline/log paralelo fora do ledger.
    """

    def __init__(
        self,
        *,
        root_dir: Path,
        mine_interval_seconds: int = 300,
        mine_threshold_events: int = 100,
        consensus_enabled: bool = True,
        consensus_timeout_seconds: float = 3.0,
    ):
        self.root_dir = Path(root_dir).expanduser().resolve()
        self.blocks_dir = self.root_dir / "blocks"
        self.pending_dir = self.root_dir / "pending"
        self.meta_path = self.root_dir / "chain.meta"

        self.blocks_dir.mkdir(parents=True, exist_ok=True)
        self.pending_dir.mkdir(parents=True, exist_ok=True)
        self.root_dir.mkdir(parents=True, exist_ok=True)

        self.mine_interval_seconds = int(max(1, mine_interval_seconds))
        self.mine_threshold_events = int(max(1, mine_threshold_events))

        self.consensus_enabled = bool(consensus_enabled)
        self._consensus = ConsensusClient(timeout_seconds=consensus_timeout_seconds)

        self._lock = threading.RLock()
        self._stop = threading.Event()
        self._thread: Optional[threading.Thread] = None

        self._last_index, self._last_hash = self._load_chain_head()

    # ----------------------
    # Estado da chain
    # ----------------------

    def _load_chain_head(self) -> tuple[int, str]:
        # 1) tenta chain.meta
        try:
            if self.meta_path.exists():
                meta = json.loads(self.meta_path.read_text(encoding="utf-8"))
                return int(meta.get("last_index", 0)), str(meta.get("last_hash", ""))
        except Exception:
            pass

        # 2) fallback: scan blocks
        last_idx = 0
        last_hash = ""
        for p in sorted(self.blocks_dir.glob("block_*.block")):
            try:
                data = json.loads(p.read_text(encoding="utf-8"))
                idx = int(data.get("index", 0))
                if idx >= last_idx:
                    last_idx = idx
                    last_hash = str(data.get("hash", ""))
            except Exception:
                continue
        return last_idx, last_hash

    def _save_chain_head(self, idx: int, h: str) -> None:
        tmp = {"last_index": idx, "last_hash": h, "updated_at": time.time()}
        self.meta_path.write_text(json.dumps(tmp, indent=2), encoding="utf-8")

    # ----------------------
    # Pending (mempool em arquivos)
    # ----------------------

    def _pending_files_sorted(self) -> list[Path]:
        # Ordena por nome (começa com timestamp), que já preserva ordem de chegada.
        return sorted(self.pending_dir.glob("ev_*.json"))

    def pending_count(self) -> int:
        try:
            return len(list(self.pending_dir.glob("ev_*.json")))
        except Exception:
            return 0

    def add_event(self, ev: CapsulaEvent) -> CapsulaEvent:
        payload = ev.to_canonical_json_bytes()
        ev.event_hash = _sha256_hex(payload)

        ts = int(time.time())
        # Nome de arquivo determinístico o bastante e estável para ordenação.
        # Inclui hash para evitar colisões.
        fname = f"ev_{ts}_{ev.event_hash[:16]}.json"
        out = self.pending_dir / fname

        with self._lock:
            # best-effort: nunca sobrescreve; se colidir, acrescenta nano/extra.
            if out.exists():
                fname = f"ev_{ts}_{time.time_ns()}_{ev.event_hash[:16]}.json"
                out = self.pending_dir / fname
            out.write_bytes(payload)

        return ev

    def add_fs_event(self, event: FsLedgerEvent, extra: dict | None = None) -> FsLedgerEvent:
        """Adiciona um FsLedgerEvent (protocolo v1) à fila pending.

        Os eventos FS entram na mesma fila e passam pelo mesmo pipeline de
        mineração dos CapsulaEvent existentes — sem nenhuma alteração no
        bloco ou no merkle.

        Validação de envelope é feita antes de escrever em disco.
        O hash computado é event.compute_hash() (SHA-256 dos campos canônicos).
        """
        validate_envelope(event)

        # extra: provas do consenso (_prova). Não entram no hash do envelope FS.
        payload = json.dumps(
            {**event.to_dict(), **(extra or {})}, ensure_ascii=False, sort_keys=True, separators=(",", ":")
        ).encode("utf-8")
        event_hash = event.compute_hash()

        ts = int(time.time())
        fname = f"ev_{ts}_{event_hash[:16]}.json"
        out = self.pending_dir / fname

        with self._lock:
            if out.exists():
                fname = f"ev_{ts}_{time.time_ns()}_{event_hash[:16]}.json"
                out = self.pending_dir / fname
            out.write_bytes(payload)

        return event

    def _read_pending_events(self, max_events: int) -> tuple[list[dict], list[Path]]:
        events: list[dict] = []
        files: list[Path] = []

        for p in self._pending_files_sorted():
            try:
                b = p.read_bytes()
                lido = json.loads(b.decode("utf-8"))
                # um arquivo pode trazer o grupo de uma requisição (consenso/lote.py)
                events.extend(lido if isinstance(lido, list) else [lido])
                files.append(p)
            except Exception:
                # arquivo corrompido? não derruba, só ignora.
                continue
            if len(events) >= max_events:
                break

        return events, files

    
    def iter_pending_events(self, limit: int = 200) -> list[dict]:
        """Lista eventos pendentes (mempool) em ordem de chegada (best-effort)."""
        out: list[dict] = []
        for fp in self._pending_files_sorted():
            try:
                lido = json.loads(fp.read_text(encoding='utf-8'))
                for ev in (lido if isinstance(lido, list) else [lido]):
                    if isinstance(ev, dict):
                        out.append({**ev, '_pending': {'file': fp.name}})
                if len(out) >= limit:
                    break
            except Exception:
                continue
        return out
# ----------------------
    # Mining
    # ----------------------

    def _compute_block_hash(self, block_core: dict) -> str:
        # Hash do bloco depende APENAS do core determinístico.
        return _sha256_hex(_canonical_json_bytes(block_core))

    def _merkle_root(self, event_lines: list[bytes]) -> str | None:
        if not event_lines:
            return None
        layer = [_sha256_hex(b) for b in event_lines]
        while len(layer) > 1:
            if len(layer) % 2 == 1:
                layer.append(layer[-1])
            layer = [
                _sha256_hex((layer[i] + layer[i + 1]).encode("utf-8"))
                for i in range(0, len(layer), 2)
            ]
        return layer[0]

    def mine_once(self, *, force: bool = False, max_events: Optional[int] = None) -> Optional[dict]:
        """Minerar um bloco.

        Regras enterprise:
        - automático: só minera quando pending >= threshold
        - manual (/ledger/mine): pode forçar (force=True)
        """

        with self._lock:
            pending = self.pending_count()
            if not force and pending < self.mine_threshold_events:
                return None

            take = int(max_events or self.mine_threshold_events)
            events, files = self._read_pending_events(max_events=take)
            if not events:
                return None

            idx = self._last_index + 1

            event_lines = [_canonical_json_bytes(ev) for ev in events]
            mr = self._merkle_root(event_lines)

            core = {
                "index": idx,
                "prev_hash": self._last_hash or "0" * 64,
                "timestamp": time.time(),
                "events": events,
                "merkle_root": mr,
            }
            h = self._compute_block_hash(core)
            block = {**core, "hash": h}

            # Soft consensus (best-effort): coleta votos e anexa proof.
            if self.consensus_enabled:
                try:
                    votes = self._consensus.collect_votes(block)
                    nodes = get_nodes()
                    total = max(1, len(nodes))
                    approvals = 1 + sum(1 for v in votes if v.ok)  # inclui self implicitamente
                    block["quorum"] = {
                        "mode": "soft",
                        "self": asdict(get_self()),
                        "total_nodes": total,
                        "approvals": approvals,
                        "votes": [v.__dict__ for v in votes],
                        "collected_at": time.time(),
                    }
                except Exception:
                    pass

            out_path = self.blocks_dir / f"block_{idx:08d}.block"
            out_path.write_text(json.dumps(block, ensure_ascii=False, indent=2), encoding="utf-8")

            # remove eventos minerados
            for p in files:
                try:
                    p.unlink()
                except Exception:
                    pass

            self._last_index = idx
            self._last_hash = h
            self._save_chain_head(idx, h)

            return {"index": idx, "hash": h, "path": str(out_path), "events": len(events)}

    def start_auto_mine(self) -> None:
        """Auto-mine em background (best-effort).

        Enterprise mode: o loop só minera quando pending >= threshold.
        """

        if self._thread and self._thread.is_alive():
            return
        self._stop.clear()
        self._last_tick_at = time.time()
        self._thread = threading.Thread(target=self._loop, daemon=True)
        self._thread.start()

    def stop_auto_mine(self) -> None:
        self._stop.set()

    def _loop(self) -> None:
        while not self._stop.is_set():
            try:
                self._last_tick_at = time.time()
                if self.pending_count() >= self.mine_threshold_events:
                    self.mine_once(force=True)
            except Exception:
                pass
            self._stop.wait(self.mine_interval_seconds)

    def status(self) -> dict:
        """Status para UI (best-effort)."""

        try:
            last_tick = getattr(self, "_last_tick_at", None)
            if not last_tick:
                last_tick = time.time()
            elapsed = max(0.0, time.time() - float(last_tick))
            remaining = max(0, int(self.mine_interval_seconds - elapsed))
        except Exception:
            remaining = 0

        try:
            total_blocks = (
                len(list(self.blocks_dir.glob("block_*.block"))) +
                len(list(self.blocks_dir.glob("block_*.json")))
            )
        except Exception:
            total_blocks = 0

        nodes = get_nodes()

        return {
            "mine_interval_seconds": int(self.mine_interval_seconds),
            "mine_threshold_events": int(self.mine_threshold_events),
            "pending_events": int(self.pending_count()),
            "total_blocks": int(total_blocks),
            "seconds_to_next_tick": int(remaining),
            # útil pro frontend (rede)
            "total_nodes": max(1, len(nodes)) or 1,
        }

    # ----------------------
    # Leitura/auditoria
    # ----------------------

    def iter_recent_events(self, limit: int = 200) -> list[dict]:
        out: list[dict] = []
        for p in sorted(self.blocks_dir.glob("block_*.block"), reverse=True):
            try:
                b = json.loads(p.read_text(encoding="utf-8"))
                meta = {"index": b.get("index"), "hash": b.get("hash"), "path": str(p)}
                for ev in b.get("events", []) or []:
                    if isinstance(ev, dict):
                        ev = {**ev, "_block": meta}
                        out.append(ev)
                        if len(out) >= limit:
                            return out
            except Exception:
                continue
        return out

    def events_by_fingerprint(self, fingerprint: str, limit: int = 200) -> list[dict]:
        evs = self.iter_recent_events(limit=max(limit, 5000))
        out = [e for e in evs if e.get("fingerprint") == fingerprint]
        return out[:limit]

    def events_by_bid(self, fingerprint: str, bid: int, limit: int = 200) -> list[dict]:
        evs = self.iter_recent_events(limit=max(limit, 5000))
        out = [e for e in evs if e.get("fingerprint") == fingerprint and int(e.get("bid", -1)) == int(bid)]
        return out[:limit]

    # ------------------------------------------------------------------ #
    # Consultas — protocolo FS v1 (FsLedgerEvent)
    # ------------------------------------------------------------------ #

    def _is_fs_event(self, ev: dict) -> bool:
        """Retorna True se o dict é um FsLedgerEvent (protocolo v1)."""
        return ev.get("event_type") in ALL_EVENT_TYPES

    def iter_fs_events_by_owner(
        self,
        owner_bid: str,
        limit: int = 200,
        include_pending: bool = False,
    ) -> list[dict]:
        """Lista eventos FS de um owner específico (mais recentes primeiro).

        Args:
            owner_bid       : endereço público do owner
            limit           : máximo de eventos retornados
            include_pending : se True, inclui também eventos ainda não minerados
        """
        scan_limit = max(limit, 10_000)
        out: list[dict] = []

        # Blocos minerados
        for ev in self.iter_recent_events(limit=scan_limit):
            if self._is_fs_event(ev) and ev.get("owner_bid") == owner_bid:
                out.append(ev)
                if len(out) >= limit:
                    return out

        # Mempool (opcional)
        if include_pending and len(out) < limit:
            for ev in self.iter_pending_events(limit=scan_limit):
                if self._is_fs_event(ev) and ev.get("owner_bid") == owner_bid:
                    out.append(ev)
                    if len(out) >= limit:
                        break

        return out[:limit]

    def iter_fs_events_by_type(
        self,
        event_type: str,
        limit: int = 200,
    ) -> list[dict]:
        """Lista eventos FS de um tipo específico (mais recentes primeiro)."""
        scan_limit = max(limit, 10_000)
        out = [
            ev for ev in self.iter_recent_events(limit=scan_limit)
            if ev.get("event_type") == event_type
        ]
        return out[:limit]

    def fs_proof(self, event_id: str) -> Optional[dict]:
        """Retorna prova de existência de um FsLedgerEvent pelo seu event_id.

        Diferente de proof() que busca por event_hash do CapsulaEvent,
        este método busca pelo event_id (campo do envelope FsLedgerEvent).

        Returns:
            Dict com 'event' e 'block', ou None se não encontrado.
        """
        for p in sorted(self.blocks_dir.glob("block_*.block"), reverse=True):
            try:
                b = json.loads(p.read_text(encoding="utf-8"))
                for ev in b.get("events", []) or []:
                    if not isinstance(ev, dict):
                        continue
                    if ev.get("event_id") == event_id:
                        return {
                            "event": ev,
                            "event_id": event_id,
                            "block": {
                                "index": b.get("index"),
                                "hash": b.get("hash"),
                                "prev_hash": b.get("prev_hash"),
                                "merkle_root": b.get("merkle_root"),
                                "path": str(p),
                            },
                        }
            except Exception:
                continue
        return None

    def proof(self, event_hash: str) -> Optional[dict]:
        for p in sorted(self.blocks_dir.glob("block_*.block"), reverse=True):
            try:
                b = json.loads(p.read_text(encoding="utf-8"))
                for ev in b.get("events", []) or []:
                    if not isinstance(ev, dict):
                        continue
                    h = _sha256_hex(_canonical_json_bytes(ev))
                    if h == event_hash:
                        return {
                            "event": ev,
                            "event_hash": h,
                            "block": {
                                "index": b.get("index"),
                                "hash": b.get("hash"),
                                "prev_hash": b.get("prev_hash"),
                                "merkle_root": b.get("merkle_root"),
                                "path": str(p),
                            },
                        }
            except Exception:
                continue
        return None


    def accept_block(self, block: dict) -> tuple[bool, str]:
        """Aceita um bloco recebido de um peer (submit-block).

        Regras (MVP):
        - valida core/hash/merkle (block_validator)
        - só aceita se estender o head atual (index = last_index+1 e prev_hash = last_hash)
        - grava em blocks/block_XXXXXXXX.block
        - atualiza chain.meta
        """
        from capsula.consensus.block_validator import validate_block_core

        ok, detail = validate_block_core(block)
        if not ok:
            return False, f"invalid block: {detail}"

        try:
            idx = int(block.get('index'))
            prev = str(block.get('prev_hash') or '')
            h = str(block.get('hash') or '')
        except Exception:
            return False, 'invalid fields'

        with self._lock:
            if idx != (self._last_index + 1):
                return False, 'not next height'
            expected_prev = self._last_hash or ('0' * 64)
            if prev != expected_prev:
                return False, 'prev_hash mismatch'

            out_path = self.blocks_dir / f"block_{idx:08d}.block"
            if out_path.exists():
                return False, 'block already exists'
            # grava só o que o hash cobre: um peer não pode anexar campos extras
            # (quorum falso, lixo para encher disco) a um bloco que é válido
            verificado = {k: block[k] for k in
                          ("index", "prev_hash", "timestamp", "events", "merkle_root", "hash")}
            out_path.write_text(json.dumps(verificado, ensure_ascii=False, indent=2), encoding='utf-8')

            self._last_index = idx
            self._last_hash = h
            self._save_chain_head(idx, h)

        return True, 'ok'

    def validate_chain(self) -> tuple[bool, str, dict]:
        # Inclui blocos legados (.json) e novos (.block), ordenados por nome
        all_files = sorted(
            list(self.blocks_dir.glob("block_*.block")) +
            list(self.blocks_dir.glob("block_*.json"))
        )
        if not all_files:
            return True, "no blocks", {"blocks": 0}

        prev = "0" * 64
        checked = 0
        for fp in all_files:
            try:
                b = json.loads(fp.read_text(encoding="utf-8"))

                if str(b.get("prev_hash", "")) != prev:
                    return False, f"prev_hash mismatch at {fp.name}", {"at": str(fp), "checked": checked}

                # Blocos legados (.json) usam algoritmo de hash diferente; só valida continuidade
                if fp.suffix == ".json":
                    prev = str(b.get("hash", ""))
                    checked += 1
                    continue

                events = b.get("events") or []
                lines = [_canonical_json_bytes(ev) for ev in events]
                mr = self._merkle_root(lines)
                if mr != b.get("merkle_root"):
                    return False, f"invalid merkle_root at {fp.name}", {"at": str(fp), "checked": checked}

                core = {
                    "index": int(b.get("index")),
                    "prev_hash": str(b.get("prev_hash")),
                    "timestamp": float(b.get("timestamp")),
                    "events": events,
                    "merkle_root": b.get("merkle_root"),
                }
                h = self._compute_block_hash(core)
                if h != b.get("hash"):
                    return False, f"invalid block hash at {fp.name}", {"at": str(fp), "checked": checked}

                prev = str(b.get("hash"))
                checked += 1
            except Exception as e:
                return False, f"exception validating {fp.name}: {e}", {"at": str(fp), "checked": checked}

        return True, "ok", {"blocks": checked, "head_hash": prev}
