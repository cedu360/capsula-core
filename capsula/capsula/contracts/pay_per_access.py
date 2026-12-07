#!/usr/bin/env python3
"""
💰 SMART CONTRACTS - Access-Based Economy (Fase 8)
Foca num modelo "Pay-per-Access" (Pagar por Acesso) guiado por 12 palavras, 
sem processamento pesado (PoW).
"""

import time
from typing import Dict, Optional, List
from dataclasses import dataclass, asdict

# Taxa base que o dono do arquivo paga para baixar (em créditos fictícios)
BASE_ACCESS_FEE = 10 
# Bônus dado ao nó que provê o arquivo no download
PROVIDER_REWARD = 10

@dataclass
class AccountState:
    fingerprint: str
    balance: int
    last_updated: float

class PayPerAccessMarket:
    """Mercado descentralizado focado na transferência de valor no momento de ACESSO aos dados."""
    
    def __init__(self):
        # Mapeia fingerprint (derivado das 12 palavras) -> AccountState
        self.accounts: Dict[str, AccountState] = {}
        # Histórico de transferências
        self.transfers: List[Dict] = []
        
    def _ensure_account(self, fingerprint: str) -> AccountState:
        if fingerprint not in self.accounts:
            # Faucet inicial para testes no MVP
            self.accounts[fingerprint] = AccountState(
                fingerprint=fingerprint,
                balance=1000, 
                last_updated=time.time()
            )
        return self.accounts[fingerprint]
        
    def get_balance(self, fingerprint: str) -> int:
        return self._ensure_account(fingerprint).balance
        
    def process_access_payment(self, consumer_fingerprint: str, provider_node_id: str, file_hash: str) -> bool:
        """
        Transfere créditos do consumidor (quem chamou getshard/materialize) 
        para o provedor (quem entregou o sharddata)
        """
        consumer = self._ensure_account(consumer_fingerprint)
        provider = self._ensure_account(provider_node_id) # Usamos node_id como fingerprint do nó por enquanto
        
        if consumer.balance < BASE_ACCESS_FEE:
            return False # Saldo insuficiente
            
        consumer.balance -= BASE_ACCESS_FEE
        consumer.last_updated = time.time()
        
        provider.balance += PROVIDER_REWARD
        provider.last_updated = time.time()
        
        tx = {
            "timestamp": time.time(),
            "type": "access_payment",
            "consumer": consumer_fingerprint,
            "provider": provider_node_id,
            "target_file": file_hash,
            "amount": BASE_ACCESS_FEE
        }
        self.transfers.append(tx)
        return True
        
    def slash_node(self, node_fingerprint: str, file_hash: str, reason: str = "failed_proof_of_storage") -> bool:
        """
        💸 SLASHER: Penaliza o nó que falhou ou não respondeu ao Proof-of-Storage.
        Isto tira os créditos do Node infrator para desincentivar fraudes.
        """
        SLASH_PENALTY = 50 # Multa pesada em relação ao ganho normal
        node = self._ensure_account(node_fingerprint)
        
        node.balance -= SLASH_PENALTY
        node.last_updated = time.time()
        
        tx = {
            "timestamp": time.time(),
            "type": "slash_penalty",
            "provider": node_fingerprint,
            "target_file": file_hash,
            "amount": -SLASH_PENALTY,
            "reason": reason
        }
        self.transfers.append(tx)
        return True
        
    def to_dict(self) -> Dict:
        """Serializa o estado para gravar no Ledger JSON"""
        return {
            "accounts": {fp: {"fingerprint": acc.fingerprint, "balance": acc.balance, "last_updated": acc.last_updated} for fp, acc in self.accounts.items()},
            "transfers_count": len(self.transfers)
        }
