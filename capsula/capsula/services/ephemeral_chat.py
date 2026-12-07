"""
Armazenamento efêmero de mensagens entre carteiras Capsula.

- Mensagens são apagadas ao serem lidas (get_and_clear).
- Mensagens expiram em 48h se não forem lidas.
- Sem registro no ledger.
- WebSocket registry para notificações em tempo real.
"""

import uuid
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from typing import Dict, List, Set


@dataclass
class EphemeralMessage:
    id: str
    from_address: str
    from_fingerprint: str
    timestamp: str
    encrypted: dict  # {epoca, token, nonce, ciphertext, remetente}
    expires_at: datetime = field(
        default_factory=lambda: datetime.now(timezone.utc) + timedelta(hours=48)
    )


class EphemeralChatStore:
    """
    Store em memória para mensagens efêmeras.

    - get_and_clear: lê e apaga todas as mensagens do endereço.
    - peek_count: conta sem apagar.
    - notify_ws: notifica via WebSocket se destinatário estiver conectado.
    """

    def __init__(self):
        self._inbox: Dict[str, List[EphemeralMessage]] = {}
        self._ws_connections: Dict[str, Set] = {}

    def store(self, to_address: str, msg: EphemeralMessage) -> None:
        self._inbox.setdefault(to_address, []).append(msg)
        self._purge_expired(to_address)

    def get_and_clear(self, address: str) -> List[EphemeralMessage]:
        """Retorna e apaga todas as mensagens não expiradas do endereço."""
        msgs = self._inbox.pop(address, [])
        now = datetime.now(timezone.utc)
        return [m for m in msgs if m.expires_at > now]

    def listar(self, address: str) -> List[EphemeralMessage]:
        """Mensagens pendentes, SEM apagar.

        No fluxo assinado quem abre é o navegador. Apagar na leitura (como
        get_and_clear) perdia a mensagem se o navegador não conseguisse abrir;
        agora ela só sai depois da confirmação assinada do destinatário.
        """
        self._purge_expired(address)
        return list(self._inbox.get(address, []))

    def peek_count(self, address: str) -> int:
        """Conta mensagens pendentes sem apagar."""
        self._purge_expired(address)
        return len(self._inbox.get(address, []))

    # ---- suporte ao chat P2P (caixa postal entre nós) ----

    def por_bucket(self, bucket: str, limite: int = 200) -> List[dict]:
        """Mensagens cujo destinatário cai neste balde.

        Devolve o balde inteiro de propósito: quem pergunta filtra em casa,
        então este nó nunca fica sabendo qual endereço do balde interessava.
        """
        from capsula.services.chat_p2p import bucket_de

        now = datetime.now(timezone.utc)
        saida: List[dict] = []
        for address, msgs in list(self._inbox.items()):
            if bucket_de(address) != bucket:
                continue
            for m in msgs:
                if m.expires_at <= now:
                    continue
                saida.append({
                    "id": m.id,
                    "to_address": address,
                    "from_address": m.from_address,
                    "from_fingerprint": m.from_fingerprint,
                    "timestamp": m.timestamp,
                    "encrypted": m.encrypted,
                })
                if len(saida) >= limite:
                    return saida
        return saida

    def ja_tem(self, to_address: str, msg_id: str) -> bool:
        """Evita guardar a mesma mensagem duas vezes (chegou por dois peers)."""
        return any(m.id == msg_id for m in self._inbox.get(to_address, []))

    def apagar(self, address: str, ids: List[str]) -> int:
        """Remove mensagens já entregues ao destinatário."""
        atuais = self._inbox.get(address)
        if not atuais:
            return 0
        alvo = set(ids or [])
        restantes = [m for m in atuais if m.id not in alvo]
        removidas = len(atuais) - len(restantes)
        if restantes:
            self._inbox[address] = restantes
        else:
            self._inbox.pop(address, None)
        return removidas

    def _purge_expired(self, address: str) -> None:
        now = datetime.now(timezone.utc)
        if address in self._inbox:
            self._inbox[address] = [
                m for m in self._inbox[address] if m.expires_at > now
            ]
            if not self._inbox[address]:
                del self._inbox[address]

    # ---- WebSocket registry ----

    def register_ws(self, address: str, ws) -> None:
        self._ws_connections.setdefault(address, set()).add(ws)

    def unregister_ws(self, address: str, ws) -> None:
        if address in self._ws_connections:
            self._ws_connections[address].discard(ws)

    async def notify_ws(self, address: str, data: dict) -> None:
        conns = self._ws_connections.get(address, set())
        dead: Set = set()
        for ws in conns:
            try:
                await ws.send_json(data)
            except Exception:
                dead.add(ws)
        for ws in dead:
            conns.discard(ws)


# ---- Singletons de módulo ----

_chat_store = EphemeralChatStore()
_pubkey_registry: Dict[str, str] = {}  # address → chave de trancar da época (hex)


def get_chat_store() -> EphemeralChatStore:
    return _chat_store


def get_pubkey_registry() -> Dict[str, str]:
    return _pubkey_registry
