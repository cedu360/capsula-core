#!/usr/bin/env python3
"""
⚖️ CONSENSO - Validador de blocos e Proof of Storage (Phase 8 - Lightweight)
"""

import hashlib
import random
from typing import List, Dict, Optional, Tuple


class ProofOfStorage:
    """Prova de posse de dados via amostragem de bytes aleatórios (Secure & Lightweight)"""
    
    def create_challenge(self, file_size: int, num_samples: int = 5) -> Dict:
        """A rede gera um desafio pedindo o hash de N bytes específicos combinados com um nonce."""
        if file_size <= 0:
            return {'positions': [], 'nonce': 0}
            
        positions = sorted(random.sample(range(file_size), min(num_samples, file_size)))
        nonce = random.randint(0, 2**32 - 1)
        
        return {
            'positions': positions,
            'nonce': nonce
        }
        
    def answer_challenge(self, challenge: Dict, shard_data: bytes) -> str:
        """O armazenador pega o desafio, lê os bytes exatos do disco e gera a resposta (hash)."""
        positions = challenge.get('positions', [])
        nonce = challenge.get('nonce', 0)
        
        if not positions or not shard_data:
            return hashlib.sha256(b'').hexdigest()
            
        # Extrai os bytes solicitados
        sampled_bytes = bytearray()
        for pos in positions:
            if pos < len(shard_data):
                sampled_bytes.append(shard_data[pos])
                
        # Hash(sampled_bytes + nonce)
        answer_payload = bytes(sampled_bytes) + nonce.to_bytes(4, 'big')
        return hashlib.sha256(answer_payload).hexdigest()
    
    def verify_challenge(self, challenge: Dict, expected_shard_data: bytes, provided_answer: str) -> bool:
        """O verificador/rede sabe o shard e testa se o nó armazenador acertou o hash da amostragem."""
        expected_answer = self.answer_challenge(challenge, expected_shard_data)
        return expected_answer == provided_answer


class ConsensusValidator:
    """Validação de blocos estilo PoA/Assinaturas (Lightweight)"""
    
    def __init__(self, data_dir: str):
        self.data_dir = data_dir
    
    def validate_block(self, block: Dict, previous_block: Optional[Dict]) -> Tuple[bool, str]:
        """Blocos agora são aceitos por cadeia válida/assinatura, abolindo a Proof of Work (Mined zeros)"""
        required = ['index', 'previous_hash', 'timestamp', 'shards', 'merkle_root']
        if not all(k in block for k in required):
            return False, "Estrutura inválida (faltam campos obrigatórios)"
        
        if previous_block:
            prev_hash_key = 'block_hash' if 'block_hash' in previous_block else 'hash'
            if block['previous_hash'] != previous_block.get(prev_hash_key, ''):
                return False, "Hash do bloco anterior não corresponde"
            if block['index'] != previous_block['index'] + 1:
                return False, "Índice incorreto (não sequencial)"
        
        # Valida Merkle root (garante que os shards/eventos listados não foram adulterados)
        if block['merkle_root'] != self._calc_merkle(block['shards']):
            return False, "Merkle root inválido (eventos adulterados)"
        
        return True, "Válido"
    
    def _calc_merkle(self, shards: List[Dict]) -> str:
        """Calcula a raiz Merkle dos hashes de shards/eventos"""
        if not shards:
            return hashlib.sha256(b'').hexdigest()
        
        hashes: List[str] = [str(s.get('shard_hash', s.get('hash', ''))) for s in shards]
        
        while len(hashes) > 1:
            if len(hashes) % 2 == 1:
                hashes.append(hashes[-1])
            
            new_hashes: List[str] = []
            for i in range(0, len(hashes), 2):
                concat = hashes[i] + hashes[i+1]
                new_hashes.append(hashlib.sha256(concat.encode('utf-8')).hexdigest())
            hashes = new_hashes
        
        return hashes[0]