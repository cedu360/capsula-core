#!/usr/bin/env python3
"""
🧱 BLOCK MANAGER - Encadeamento Bitcoin-style
Cada bloco: hash anterior + nonce + PoW + Merkle root
"""

import json
import hashlib
import time
from pathlib import Path
from typing import Dict, Tuple, Optional, List, Any
from .block import Block


class BlockManager:
    def __init__(
        self,
        storage_path: str,
        block_capacity: int = 1024 * 1024,  # 1MB default
        close_threshold: float = 0.95,
    ):
        self.path = Path(storage_path)
        self.path.mkdir(parents=True, exist_ok=True)

        self.capacity = block_capacity
        self.threshold = close_threshold
        
        self.chain: List[Block] = []
        self.current: Optional[Block] = None
        self.shard_index: Dict[str, Tuple[str, int]] = {}

        self._load_chain()
        if not self.chain:
            self._new_block()
    
    def _load_chain(self):
        """Carrega blocos do disco em ordem"""
        block_files = sorted(self.path.glob("block_*.json"))
        for f in block_files:
            try:
                with open(f) as fp:
                    block = Block.from_dict(json.load(fp))
                    self.chain.append(block)
                    for i, s in enumerate(block.shards):
                        self.shard_index[s.shard_hash] = (block.block_hash, i)
            except Exception as e:
                print(f"[BlockManager] Erro ao carregar {f}: {e}")
        
        if self.chain:
            print(f"[BlockManager] {len(self.chain)} blocos carregados")

    def _new_block(self):
        """Cria novo bloco apontando para o anterior"""
        if self.chain:
            prev_hash = self.chain[-1].block_hash
            prev_index = self.chain[-1].index
        else:
            prev_hash = "0" * 64
            prev_index = -1
        
        self.current = Block(
            index=prev_index + 1,
            previous_hash=prev_hash,
            capacity_bytes=self.capacity,
            close_threshold=self.threshold,
        )

    def add_shard(self, data: bytes) -> dict:
        """Adiciona shard ao bloco atual"""
        shard_hash = self.current.add_shard(data)
        
        if shard_hash is None:
            self._close_block()
            self._new_block()
            shard_hash = self.current.add_shard(data)

        if self.current.utilization >= self.threshold:
            self._close_block()
            self._new_block()

        return {
            "shard_hash": shard_hash,
            "block_index": self.current.index,
        }

    def _close_block(self):
        """Fecha bloco: minera nonce e adiciona à chain"""
        if not self.current.shards:
            return
            
        block_hash = self.current.mine_nonce()
        self.chain.append(self.current)
        
        for i, s in enumerate(self.current.shards):
            self.shard_index[s.shard_hash] = (block_hash, i)

        self._save_block(self.current)
        
        print(f"[BlockManager] ⛏️  BLOCO #{self.current.index} FECHADO!")
        print(f"              Hash: {block_hash[:20]}...")
        print(f"              Prev: {self.current.previous_hash[:20]}...")

    def retrieve(self, shard_hash: str) -> Optional[bytes]:
        """
        🔑 RECUPERA SHARD - Procura em blocos fechados E no bloco atual (aberto)
        Não quebra compatibilidade: mantém busca em blocos fechados como prioridade
        """
        # 1. Procura em blocos fechados (chain persistida) - comportamento original Fase 3
        if shard_hash in self.shard_index:
            bh, idx = self.shard_index[shard_hash]
            block = self._load_block(bh)
            if block:
                return block.shards[idx].data
        
        # 2. NOVO: Procura no bloco atual (ainda aberto, não atingiu 95%)
        # Isso permite recuperar shards recentes sem esperar fechar bloco
        if self.current and not self.current.is_closed:
            for shard in self.current.shards:
                if shard.shard_hash == shard_hash:
                    return shard.data
        
        return None

    def force_close_block(self) -> bool:
        """
        Força fechamento do bloco atual (útil para testes ou flush manual)
        Não afeta o funcionamento automático (continua fechando em 95%)
        """
        if self.current and self.current.shards:
            self._close_block()
            self._new_block()
            return True
        return False

    def _save_block(self, block: Block):
        """Persiste bloco"""
        filename = f"block_{block.index:06d}_{block.block_hash[:16]}.json"
        with open(self.path / filename, "w") as fp:
            json.dump(block.to_dict(), fp, indent=2)

    def _load_block(self, block_hash: str) -> Optional[Block]:
        """Carrega bloco por hash"""
        try:
            for f in self.path.glob(f"*{block_hash[:16]}.json"):
                with open(f) as fp:
                    return Block.from_dict(json.load(fp))
        except:
            pass
        return None

    # ==================== API PÚBLICA (Fase 3) ====================

    def get_height(self) -> int:
        return len(self.chain) - 1

    def get_last_block(self) -> Optional[Dict[str, Any]]:
        if not self.chain:
            return None
        return self.chain[-1].to_dict()

    def get_blocks_range(self, start: int, end: int) -> List[Dict[str, Any]]:
        if start < 0:
            start = 0
        if end >= len(self.chain):
            end = len(self.chain) - 1
        if start > end or not self.chain:
            return []
        return [block.to_dict() for block in self.chain[start:end+1]]

    def add_external_block(self, block_dict: Dict[str, Any]) -> bool:
        """Adiciona bloco da rede (após validação)"""
        if any(b.index == block_dict['index'] for b in self.chain):
            return False
        
        # Verifica encadeamento
        if block_dict['index'] > 0:
            last_local = self.get_last_block()
            if last_local and block_dict['previous_hash'] != last_local['block_hash']:
                print(f"[BlockManager] ⚠️  Fork detectado em #{block_dict['index']}")
        
        try:
            new_block = Block.from_dict(block_dict)
            for i, shard in enumerate(new_block.shards):
                self.shard_index[shard.shard_hash] = (new_block.block_hash, i)
            self.chain.append(new_block)
            print(f"[BlockManager] ⬇️  Bloco #{new_block.index} adicionado via sync")
            return True
        except Exception as e:
            print(f"[BlockManager] Erro: {e}")
            return False

    def validate_chain(self) -> bool:
        """Valida integridade da blockchain"""
        for i in range(1, len(self.chain)):
            curr = self.chain[i]
            prev = self.chain[i-1]
            if curr.previous_hash != prev.block_hash:
                print(f"[BlockManager] ❌ Chain inválida em #{i}")
                return False
            if curr.index != prev.index + 1:
                return False
        return True

    def get_stats(self) -> Dict[str, Any]:
        return {
            "height": self.get_height(),
            "current_index": self.current.index if self.current else -1,
            "current_util": self.current.utilization if self.current else 0.0,
            "total_shards": len(self.shard_index),
            "valid": self.validate_chain()
        }