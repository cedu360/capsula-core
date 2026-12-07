"""capsula.storage.pack_store
Container de shards no formato .capsula (inspirado em Git packfiles / IPFS CAR).

Formato do arquivo .capsula:
  [8 bytes] Header:  b'CPAK' (4B magic) + version uint8 (1B) + 3B reservados
  [N bytes] DATA:    shards concatenados em sequência (bytes crus)

Índice global (JSON atômico):
  ~/.capsula/node_storage/packs/global.idx
  {
    "version": 2,
    "shards": {
      "<hex>": {
        "pack": "pack_0000000001.capsula",
        "offset": 8,
        "size": 456,
        "node_copies": 1,          ← total de nodes que confirmaram ter este shard
        "confirmed_nodes": []      ← IDs dos peers externos que confirmaram
      }
    }
  }

PROTEÇÃO CONTRA DELEÇÃO:
  Um pack SÓ pode ser deletado via try_delete_pack() se TODOS os seus shards
  tiverem node_copies >= MIN_SHARD_COPIES (padrão = 3).
  Isso garante que um único node malicioso/offline não pode destruir dados.
"""

from __future__ import annotations

import json
import struct
import threading
from pathlib import Path
from typing import Optional


class PackStore:
    MAGIC = b'CPAK'
    VERSION = 2
    HEADER_SIZE = 8                    # 4 magic + 1 version + 3 reservados
    MAX_PACK_BYTES = 64 * 1024 * 1024  # 64 MB por pack
    ACTIVE_PACK_NAME = "pack_active.capsula"
    MIN_SHARD_COPIES = 3               # mínimo de nodes com o shard para permitir deleção local

    def __init__(self, base_dir: Path):
        self.packs_dir = base_dir / "packs"
        self.packs_dir.mkdir(parents=True, exist_ok=True)
        self._lock = threading.Lock()
        self._global_idx = self._load_global_idx()

        active = self.packs_dir / self.ACTIVE_PACK_NAME
        if not active.exists():
            self._init_active_pack(active)
        self._active_pack_path = active
        self._active_size = active.stat().st_size

    # ------------------------------------------------------------------
    # API pública — escrita
    # ------------------------------------------------------------------

    def store_shard(self, shard_hash: str, shard_bytes: bytes) -> None:
        """Armazena shard no pack ativo. Idempotente: skip se hash já existe."""
        with self._lock:
            if shard_hash in self._global_idx["shards"]:
                return

            if self._active_size + len(shard_bytes) > self.MAX_PACK_BYTES:
                self._rotate_pack()

            offset = self._active_size
            with open(self._active_pack_path, 'ab') as f:
                f.write(shard_bytes)
            self._active_size += len(shard_bytes)

            self._global_idx["shards"][shard_hash] = {
                "pack": self._active_pack_path.name,
                "offset": offset,
                "size": len(shard_bytes),
                "node_copies": 1,        # 1 = apenas este node por enquanto
                "confirmed_nodes": [],   # peers externos que confirmaram
            }
            self._save_global_idx()

    def confirm_peer_copy(self, shard_hash: str, node_id: str) -> None:
        """
        Registra que um peer externo confirmou ter o shard.
        Chamado pelo uploader após replicação bem-sucedida para um peer.
        Incrementa node_copies atomicamente (sem duplicar o mesmo peer).
        """
        with self._lock:
            entry = self._global_idx["shards"].get(shard_hash)
            if entry is None:
                return
            nodes = entry.setdefault("confirmed_nodes", [])
            if node_id not in nodes:
                nodes.append(node_id)
                entry["node_copies"] = 1 + len(nodes)  # local + externos
                self._save_global_idx()

    # ------------------------------------------------------------------
    # API pública — leitura
    # ------------------------------------------------------------------

    def fetch_shard(self, shard_hash: str) -> Optional[bytes]:
        """Busca shard pelo hash. Retorna bytes ou None se não encontrado."""
        with self._lock:
            entry = self._global_idx["shards"].get(shard_hash)
            if entry is None:
                return None
            pack_path = self.packs_dir / entry["pack"]
            if not pack_path.exists():
                return None
            with open(pack_path, 'rb') as f:
                f.seek(entry["offset"])
                return f.read(entry["size"])

    def has_shard(self, shard_hash: str) -> bool:
        """Verifica se shard existe no índice local."""
        with self._lock:
            return shard_hash in self._global_idx["shards"]

    def at_risk_shards(self) -> list[dict]:
        """
        Retorna shards com node_copies < MIN_SHARD_COPIES.
        Usados para alertar operadores e priorizar replicação.
        """
        with self._lock:
            result = []
            for h, entry in self._global_idx["shards"].items():
                copies = entry.get("node_copies", 1)
                if copies < self.MIN_SHARD_COPIES:
                    result.append({
                        "hash": h,
                        "pack": entry["pack"],
                        "node_copies": copies,
                        "confirmed_nodes": entry.get("confirmed_nodes", []),
                        "missing_copies": self.MIN_SHARD_COPIES - copies,
                    })
            return result

    def pack_summary(self) -> list[dict]:
        """Resumo de cada pack: tamanho, shards, cópias mínimas."""
        with self._lock:
            packs: dict[str, dict] = {}
            for h, entry in self._global_idx["shards"].items():
                name = entry["pack"]
                p = packs.setdefault(name, {
                    "pack": name,
                    "shards": 0,
                    "min_copies": self.MIN_SHARD_COPIES,
                    "safe_to_delete": True,
                })
                p["shards"] += 1
                copies = entry.get("node_copies", 1)
                if copies < self.MIN_SHARD_COPIES:
                    p["safe_to_delete"] = False
            return sorted(packs.values(), key=lambda x: x["pack"])

    # ------------------------------------------------------------------
    # API pública — deleção protegida
    # ------------------------------------------------------------------

    def try_delete_pack(self, pack_name: str) -> tuple[bool, str]:
        """
        Tenta deletar um pack selado com verificação de segurança.

        Regras:
          1. Nunca deleta pack_active.capsula (em escrita).
          2. Só deleta se TODOS os shards do pack tiverem
             node_copies >= MIN_SHARD_COPIES em outros nodes.

        Retorna (True, mensagem_ok) ou (False, motivo_bloqueio).
        """
        with self._lock:
            if pack_name == self.ACTIVE_PACK_NAME:
                return False, (
                    "Pack ativo não pode ser deletado. "
                    "Ele está em escrita e pode conter shards únicos."
                )

            pack_path = self.packs_dir / pack_name
            if not pack_path.exists():
                return False, f"Pack '{pack_name}' não encontrado em disco."

            # Coleta shards pertencentes a este pack
            at_risk = []
            total = 0
            for h, entry in self._global_idx["shards"].items():
                if entry["pack"] != pack_name:
                    continue
                total += 1
                copies = entry.get("node_copies", 1)
                if copies < self.MIN_SHARD_COPIES:
                    at_risk.append({
                        "hash": h[:12],
                        "node_copies": copies,
                        "faltam": self.MIN_SHARD_COPIES - copies,
                    })

            if at_risk:
                exemplos = at_risk[:5]
                return False, (
                    f"Deleção bloqueada: {len(at_risk)} de {total} shard(s) neste pack "
                    f"têm menos de {self.MIN_SHARD_COPIES} cópias confirmadas em outros nodes. "
                    f"Deleção destruiria dados irrecuperáveis. "
                    f"Exemplos: {exemplos}"
                )

            # Seguro: remove entradas do índice e o arquivo físico
            hashes = [h for h, e in self._global_idx["shards"].items()
                      if e["pack"] == pack_name]
            for h in hashes:
                del self._global_idx["shards"][h]
            pack_path.unlink()
            self._save_global_idx()

            return True, (
                f"Pack '{pack_name}' deletado com segurança. "
                f"{len(hashes)} shards removidos do índice local "
                f"(todos com >= {self.MIN_SHARD_COPIES} cópias em outros nodes)."
            )

    # ------------------------------------------------------------------
    # Internos
    # ------------------------------------------------------------------

    def _init_active_pack(self, path: Path) -> None:
        """Cria novo pack com header CPAK."""
        header = self.MAGIC + struct.pack(">B3s", self.VERSION, b'\x00\x00\x00')
        path.write_bytes(header)

    def _rotate_pack(self) -> None:
        """Sela pack ativo (renomeia) e cria novo pack_active."""
        # Encontra o maior número entre packs selados existentes.
        # glob amplo sem limite de dígitos; parse do número real (robusto contra gaps).
        max_num = 0
        for p in self.packs_dir.glob("pack_*.capsula"):
            if p.name == self.ACTIVE_PACK_NAME:
                continue
            try:
                n = int(p.stem.split("_", 1)[1])
                if n > max_num:
                    max_num = n
            except (IndexError, ValueError):
                pass
        next_num = max_num + 1
        sealed_name = f"pack_{next_num:010d}.capsula"
        sealed_path = self.packs_dir / sealed_name

        self._active_pack_path.rename(sealed_path)

        # Atualiza referências no índice: "pack_active.capsula" → nome selado
        for entry in self._global_idx["shards"].values():
            if entry["pack"] == self.ACTIVE_PACK_NAME:
                entry["pack"] = sealed_name

        self._init_active_pack(self._active_pack_path)
        self._active_size = self.HEADER_SIZE
        self._save_global_idx()

    def _load_global_idx(self) -> dict:
        idx_path = self.packs_dir / "global.idx"
        if idx_path.exists():
            try:
                return json.loads(idx_path.read_text(encoding="utf-8"))
            except Exception:
                pass
        return {"version": 2, "shards": {}}

    def _save_global_idx(self) -> None:
        """Escreve global.idx atomicamente (tmp → rename)."""
        idx_path = self.packs_dir / "global.idx"
        tmp_path = idx_path.with_suffix(".tmp")
        tmp_path.write_text(
            json.dumps(self._global_idx, indent=2),
            encoding="utf-8",
        )
        tmp_path.replace(idx_path)


# ------------------------------------------------------------------
# Singleton global thread-safe
# ------------------------------------------------------------------

_pack_store: Optional[PackStore] = None
_global_lock = threading.Lock()


def get_pack_store(base_dir: Path) -> PackStore:
    """Retorna a instância singleton do PackStore para base_dir."""
    global _pack_store
    with _global_lock:
        if _pack_store is None:
            _pack_store = PackStore(base_dir)
        return _pack_store
