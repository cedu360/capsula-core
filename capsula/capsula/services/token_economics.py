"""capsula.services.token_economics

Guardrails econômicos do CEDUCOIN.

Princípios:
- Supply máximo absoluto (MAX_SUPPLY)
- Emissão anual controlada (5% do max_supply via node rewards)
- Airdrop limitado: 1 por wallet, N por IP/dia, M total/dia
- Preço de compra baseado em custo real de storage

Todas as constantes são configuráveis via variáveis de ambiente.
"""

from __future__ import annotations

import hmac
import json
import os
import threading
import time
import uuid
from pathlib import Path


# Onde ficam airdrops, ordens e locks. Segue CAPSULA_HOME quando definido,
# para que testes e instancias paralelas nao escrevam nos dados de producao.
BASE_DIR = Path(os.environ.get("CAPSULA_HOME") or (Path.home() / ".capsula"))
AIRDROP_FILE = BASE_DIR / "airdrop_claims.json"
BUY_ORDERS_FILE = BASE_DIR / "buy_orders.json"
SELL_ORDERS_FILE = BASE_DIR / "sell_orders.json"

_lock = threading.Lock()


# ---------------------------------------------------------------------------
# Helpers de configuração
# ---------------------------------------------------------------------------

def _cfg_float(key: str, default: float) -> float:
    try:
        return float(os.environ.get(key, default))
    except (ValueError, TypeError):
        return default


def _cfg_int(key: str, default: int) -> int:
    try:
        return int(os.environ.get(key, default))
    except (ValueError, TypeError):
        return default


# ---------------------------------------------------------------------------
# Constantes econômicas
# ---------------------------------------------------------------------------

MAX_SUPPLY            = _cfg_float("CAPSULA_TOKEN_MAX_SUPPLY",      10_000_000.0)
ANNUAL_EMISSION_RATE  = _cfg_float("CAPSULA_TOKEN_EMISSION_RATE",   0.05)         # 5% ao ano
AIRDROP_AMOUNT        = _cfg_float("CAPSULA_AIRDROP_AMOUNT",        5.0)          # CEDUCOIN por nova wallet
AIRDROP_POOL          = _cfg_float("CAPSULA_AIRDROP_POOL",          50_000.0)     # limite interno (airdrop_claims.json)
AIRDROP_MAX_IP_DAY    = _cfg_int("CAPSULA_AIRDROP_MAX_IP_DAY",      3)            # por IP por dia
AIRDROP_MAX_TOTAL_DAY = _cfg_int("CAPSULA_AIRDROP_MAX_TOTAL_DAY",   1_000)        # sistema inteiro por dia
AIRDROP_LOCK_DAYS     = _cfg_int("CAPSULA_AIRDROP_LOCK_DAYS",       14)           # dias de lock pós-airdrop
NODE_BONUS_AMOUNT     = _cfg_float("CAPSULA_NODE_BONUS_AMOUNT",     20.0)         # bônus extra para operador de node
CEDU_PRICE_BRL        = _cfg_float("CAPSULA_CEDU_PRICE_BRL",        2.0)          # R$ por CEDUCOIN
PIX_KEY               = os.environ.get("CAPSULA_PIX_KEY", "")                     # chave Pix do operador

# ---- Recompra (o usuario vende CEDUCOIN de volta e recebe em Pix) ----
# O preco de recompra e' MENOR que o de venda de proposito. A diferenca (spread)
# cobre o custo da operacao e o risco de quem opera: recomprar pelo mesmo preco
# que vende garante prejuizo a cada ciclo.
CEDU_BUYBACK_BRL      = _cfg_float("CAPSULA_CEDU_BUYBACK_BRL",
                                   round(_cfg_float("CAPSULA_CEDU_PRICE_BRL", 2.0) * 0.90, 4))
SELL_MIN_CEDU         = _cfg_float("CAPSULA_SELL_MIN_CEDU",         5.0)      # minimo por ordem
SELL_MAX_CEDU         = _cfg_float("CAPSULA_SELL_MAX_CEDU",       500.0)      # maximo por ordem
SELL_DAILY_CAP_BRL    = _cfg_float("CAPSULA_SELL_DAILY_CAP_BRL", 1000.0)      # teto de caixa por dia
SELL_PAY_DEADLINE_H   = _cfg_float("CAPSULA_SELL_PAY_DEADLINE_H",  48.0)      # prazo do operador pagar


# ---------------------------------------------------------------------------
# Pools internas do protocolo (sem chave privada — só o sistema controla)
# ---------------------------------------------------------------------------

# Endereços reservados do protocolo
POOL_ADDRESSES = {
    "SALE":       "CAPS_POOL_SALE",        # 2M — compras PIX/BTC
    "NODE":       "CAPS_POOL_NODE",        # 4M — rewards de storage
    "AIRDROP":    "CAPS_POOL_AIRDROP",     # 1M — welcome airdrops
    "FOUNDATION": "CAPS_POOL_FOUNDATION",  # 3M — grants, parcerias, time
}

# Distribuição inicial. Quem cunha é o bloco genesis (capsula/node/genesis.py),
# igual em todo nó — nunca o startup de cada nó.
POOL_GENESIS: dict[str, float] = {
    "CAPS_POOL_SALE":       2_000_000.0,
    "CAPS_POOL_NODE":       4_000_000.0,
    "CAPS_POOL_AIRDROP":      500_000.0,
    "CAPS_POOL_FOUNDATION": 3_500_000.0,
}

def get_pool_balance(blocks_dir: Path, pool_key: str) -> float:
    """Retorna o saldo atual de uma pool pelo nome (SALE, NODE, etc.)."""
    addr = POOL_ADDRESSES.get(pool_key, pool_key)
    try:
        from capsula.services.token_service import get_balance
        return get_balance(blocks_dir=blocks_dir, address=addr, token="CEDUCOIN")
    except Exception:
        return 0.0


# ---------------------------------------------------------------------------
# Supply tracking
# ---------------------------------------------------------------------------

def get_circulating_supply(blocks_dir: Path) -> float:
    """Total minted − total burned (apenas blocos confirmados)."""
    try:
        from capsula.services.token_service import get_balances
        balances = get_balances(blocks_dir=blocks_dir, default_token="CEDUCOIN")
        total = sum(
            addr_bal.get("CEDUCOIN", 0.0)
            for addr_bal in balances.values()
        )
        return max(0.0, total)
    except Exception:
        return 0.0


def check_mint_headroom(blocks_dir: Path, amount: float) -> tuple[bool, str]:
    """Verifica se é possível mintar `amount` sem ultrapassar MAX_SUPPLY."""
    current = get_circulating_supply(blocks_dir)
    if current + amount > MAX_SUPPLY:
        headroom = max(0.0, MAX_SUPPLY - current)
        return False, (
            f"Supply máximo atingido. Disponível para mint: {headroom:,.4f} CEDUCOIN "
            f"(teto={MAX_SUPPLY:,.0f}, circulando={current:,.2f})"
        )
    return True, ""


def get_emission_budget_annual() -> float:
    """Quanto pode ser emitido via node rewards no ano atual."""
    return MAX_SUPPLY * ANNUAL_EMISSION_RATE


# ---------------------------------------------------------------------------
# Airdrop — controle de claims
# ---------------------------------------------------------------------------

class _AirdropStore:
    """Persiste claims em ~/.capsula/airdrop_claims.json (escrita atômica)."""

    def __init__(self) -> None:
        BASE_DIR.mkdir(parents=True, exist_ok=True)
        self._lock = threading.Lock()
        # by_address: {address: timestamp}  — 1 claim por carteira, para sempre
        self._by_address: dict[str, float] = {}
        # by_ip: {ip: [timestamps]}         — N por IP por dia
        self._by_ip: dict[str, list[float]] = {}
        # total: [timestamps]               — M por dia no sistema
        self._total: list[float] = []
        # pool_used: total de CEDUCOIN distribuídos via airdrop
        self._pool_used: float = 0.0
        self._load()

    def _load(self) -> None:
        if not AIRDROP_FILE.exists():
            return
        try:
            raw = json.loads(AIRDROP_FILE.read_text(encoding="utf-8"))
            self._by_address = raw.get("by_address", {})
            self._by_ip = raw.get("by_ip", {})
            self._total = raw.get("total", [])
            self._pool_used = float(raw.get("pool_used", 0.0))
        except Exception:
            pass

    def _save(self) -> None:
        tmp = AIRDROP_FILE.with_suffix(".tmp")
        tmp.write_text(json.dumps({
            "by_address": self._by_address,
            "by_ip":      self._by_ip,
            "total":      self._total,
            "pool_used":  self._pool_used,
        }, indent=2), encoding="utf-8")
        tmp.replace(AIRDROP_FILE)

    @staticmethod
    def _today_start() -> float:
        now = time.time()
        return now - (now % 86400)   # início do dia UTC

    def check(self, address: str, ip: str) -> tuple[bool, str]:
        """Verifica permissão sem registrar."""
        if address in self._by_address:
            return False, "Este endereço já recebeu o airdrop de boas-vindas."

        # Pool global esgotado?
        pool_remaining = AIRDROP_POOL - self._pool_used
        if pool_remaining < AIRDROP_AMOUNT:
            return False, (
                f"Pool de airdrop esgotado. "
                f"Distribuídos: {self._pool_used:,.0f} / {AIRDROP_POOL:,.0f} CEDUCOIN."
            )

        today = self._today_start()

        ip_today = [t for t in self._by_ip.get(ip, []) if t >= today]
        if len(ip_today) >= AIRDROP_MAX_IP_DAY:
            return False, (
                f"Limite de {AIRDROP_MAX_IP_DAY} airdrops por IP por dia atingido."
            )

        total_today = [t for t in self._total if t >= today]
        if len(total_today) >= AIRDROP_MAX_TOTAL_DAY:
            return False, "Limite diário de airdrops do sistema atingido. Tente amanhã."

        return True, ""

    def record(self, address: str, ip: str) -> None:
        now = time.time()
        with self._lock:
            self._by_address[address] = now
            self._by_ip.setdefault(ip, []).append(now)
            self._total.append(now)
            self._pool_used += AIRDROP_AMOUNT
            self._save()

    def stats(self) -> dict:
        today = self._today_start()
        return {
            "total_ever":      len(self._by_address),
            "today":           len([t for t in self._total if t >= today]),
            "daily_limit":     AIRDROP_MAX_TOTAL_DAY,
            "airdrop_amount":  AIRDROP_AMOUNT,
            "pool_total":      AIRDROP_POOL,
            "pool_used":       self._pool_used,
            "pool_remaining":  max(0.0, AIRDROP_POOL - self._pool_used),
            "pool_active":     (AIRDROP_POOL - self._pool_used) >= AIRDROP_AMOUNT,
        }


_airdrop_store: _AirdropStore | None = None


def _get_airdrop_store() -> _AirdropStore:
    global _airdrop_store
    if _airdrop_store is None:
        with _lock:
            if _airdrop_store is None:
                _airdrop_store = _AirdropStore()
    return _airdrop_store


def check_airdrop(blocks_dir: Path, address: str, ip: str) -> tuple[bool, str]:
    """Verifica se o endereço pode receber airdrop agora."""
    ok, msg = _get_airdrop_store().check(address, ip)
    if not ok:
        return False, msg
    # Verifica saldo da pool de airdrop (não minta novo supply)
    pool_bal = get_pool_balance(blocks_dir, "AIRDROP")
    if pool_bal < AIRDROP_AMOUNT:
        return False, (
            f"Pool de airdrop esgotada. "
            f"Saldo restante: {pool_bal:.4f} CEDUCOIN."
        )
    return True, ""


def record_airdrop(address: str, ip: str) -> None:
    """Registra que o airdrop foi concedido. Chamar após TOKEN_MINT confirmado."""
    _get_airdrop_store().record(address, ip)


def airdrop_stats() -> dict:
    return _get_airdrop_store().stats()


# ---------------------------------------------------------------------------
# Compra via Pix — gerenciamento de ordens
# ---------------------------------------------------------------------------

def _conferir_segredo(enviado: str, *nomes_das_variaveis: str) -> tuple[bool, str]:
    """Confere o segredo do webhook. Sem segredo configurado, NADA e aceito.

    Fechar aqui e obrigatorio: confirmar um pagamento cunha moeda (na compra)
    ou entrega as moedas travadas do vendedor (na venda). Se a instalacao nao
    definiu o segredo, o certo e recusar e avisar o operador — nunca liberar.
    """
    esperado = ""
    for nome in nomes_das_variaveis:
        esperado = os.environ.get(nome, "")
        if esperado:
            break
    if not esperado:
        return False, (
            "confirmacao de pagamento desativada: defina "
            f"{nomes_das_variaveis[0]} no servidor antes de confirmar ordens."
        )
    if not hmac.compare_digest(str(enviado or ""), esperado):
        return False, "webhook_secret invalido"
    return True, "ok"


class _BuyOrderStore:
    """Persiste ordens de compra em ~/.capsula/buy_orders.json."""

    def __init__(self) -> None:
        BASE_DIR.mkdir(parents=True, exist_ok=True)
        self._orders: dict[str, dict] = {}
        self._lock = threading.Lock()
        self._load()

    def _load(self) -> None:
        if not BUY_ORDERS_FILE.exists():
            return
        try:
            self._orders = json.loads(BUY_ORDERS_FILE.read_text(encoding="utf-8"))
        except Exception:
            pass

    def _save(self) -> None:
        tmp = BUY_ORDERS_FILE.with_suffix(".tmp")
        tmp.write_text(json.dumps(self._orders, indent=2), encoding="utf-8")
        tmp.replace(BUY_ORDERS_FILE)

    def create(self, address: str, amount_cedu: float, ip: str = "") -> dict:
        order_id = str(uuid.uuid4())
        amount_brl = round(amount_cedu * CEDU_PRICE_BRL, 2)
        now = time.time()
        order = {
            "order_id":   order_id,
            "address":    address,
            "amount_cedu": amount_cedu,
            "amount_brl": amount_brl,
            "pix_key":    PIX_KEY,
            "status":     "pending",     # pending → paid → minted | expired
            "created_at": now,
            "expires_at": now + 3600,    # 1 hora para pagar
            "paid_at":    None,
            "minted_at":  None,
            "ip":         ip,
        }
        with self._lock:
            self._orders[order_id] = order
            self._save()
        return order

    def get(self, order_id: str) -> dict | None:
        return self._orders.get(order_id)

    def confirm_paid(self, order_id: str, webhook_secret: str = "") -> tuple[bool, str]:
        """Marca ordem como paga. Chamado pelo webhook do gateway ou pelo admin."""
        ok, msg = _conferir_segredo(webhook_secret, "CAPSULA_BUY_WEBHOOK_SECRET")
        if not ok:
            return False, msg

        with self._lock:
            order = self._orders.get(order_id)
            if order is None:
                return False, "ordem não encontrada"
            if order["status"] != "pending":
                return False, f"ordem já processada: {order['status']}"
            if time.time() > order["expires_at"]:
                order["status"] = "expired"
                self._save()
                return False, "ordem expirada"
            order["status"] = "paid"
            order["paid_at"] = time.time()
            self._save()
        return True, "ok"

    def mark_minted(self, order_id: str) -> None:
        with self._lock:
            order = self._orders.get(order_id)
            if order:
                order["status"] = "minted"
                order["minted_at"] = time.time()
                self._save()

    def list_orders(self, address: str | None = None) -> list[dict]:
        orders = list(self._orders.values())
        if address:
            orders = [o for o in orders if o.get("address") == address]
        return sorted(orders, key=lambda o: o.get("created_at", 0), reverse=True)

    def expire_old(self) -> int:
        """Expira ordens pending passadas de 1h. Retorna quantidade expirada."""
        now = time.time()
        count = 0
        with self._lock:
            for o in self._orders.values():
                if o["status"] == "pending" and now > o["expires_at"]:
                    o["status"] = "expired"
                    count += 1
            if count:
                self._save()
        return count


_buy_store: _BuyOrderStore | None = None


def get_buy_store() -> _BuyOrderStore:
    global _buy_store
    if _buy_store is None:
        with _lock:
            if _buy_store is None:
                _buy_store = _BuyOrderStore()
    return _buy_store


# ---------------------------------------------------------------------------
# Lock de tokens — airdrop bloqueado por N dias
# ---------------------------------------------------------------------------

TOKEN_LOCKS_FILE = BASE_DIR / "token_locks.json"


class _TokenLockStore:
    """
    Bloqueia tokens recebidos via airdrop por AIRDROP_LOCK_DAYS dias.

    Tokens bloqueados:
    - NÃO podem ser transferidos (TOKEN_TRANSFER)
    - PODEM ser gastos em uploads (TOKEN_BURN) — incentiva uso real

    Estrutura: {address: {locked: float, locked_until: float, reason: str}}
    """

    def __init__(self) -> None:
        BASE_DIR.mkdir(parents=True, exist_ok=True)
        self._locks: dict[str, dict] = {}
        self._lock = threading.Lock()
        self._load()

    def _load(self) -> None:
        if not TOKEN_LOCKS_FILE.exists():
            return
        try:
            self._locks = json.loads(TOKEN_LOCKS_FILE.read_text(encoding="utf-8"))
        except Exception:
            pass

    def _save(self) -> None:
        tmp = TOKEN_LOCKS_FILE.with_suffix(".tmp")
        tmp.write_text(json.dumps(self._locks, indent=2), encoding="utf-8")
        tmp.replace(TOKEN_LOCKS_FILE)

    def lock(self, address: str, amount: float, days: int, reason: str = "airdrop_lock") -> dict:
        """Registra um lock de tokens. Sobrescreve lock anterior se existir."""
        entry = {
            "locked": amount,
            "locked_until": time.time() + days * 86400,
            "reason": reason,
            "locked_at": time.time(),
        }
        with self._lock:
            self._locks[address] = entry
            self._save()
        return entry

    def get_active_lock(self, address: str) -> dict | None:
        """Retorna o lock ativo do endereço, ou None se não há lock ou já expirou."""
        entry = self._locks.get(address)
        if entry is None:
            return None
        if time.time() > entry["locked_until"]:
            return None   # expirado — não remove, mantém histórico
        return entry

    def check_transfer(self, address: str, transfer_amount: float, balance: float) -> tuple[bool, str]:
        """
        Verifica se a transferência é permitida considerando o lock.

        Lógica: o usuário pode transferir apenas (balance − locked).
        Se a transferência consumiria tokens bloqueados → rejeita.
        """
        entry = self.get_active_lock(address)
        if entry is None:
            return True, ""

        locked = entry["locked"]
        free = max(0.0, balance - locked)
        if transfer_amount > free:
            days_left = max(0, int((entry["locked_until"] - time.time()) / 86400) + 1)
            return False, (
                f"Tokens bloqueados por mais {days_left} dia(s) (motivo: {entry['reason']}). "
                f"Livre para transferir: {free:.4f} CEDUCOIN. "
                f"Tente usar os tokens para upload enquanto isso."
            )
        return True, ""

    def lock_info(self, address: str) -> dict:
        """Retorna info de lock para exposição na API."""
        entry = self.get_active_lock(address)
        if entry is None:
            return {"locked": False}
        days_left = max(0, int((entry["locked_until"] - time.time()) / 86400) + 1)
        return {
            "locked": True,
            "amount": entry["locked"],
            "locked_until": entry["locked_until"],
            "days_left": days_left,
            "reason": entry["reason"],
        }


_lock_store: _TokenLockStore | None = None


def get_lock_store() -> _TokenLockStore:
    global _lock_store
    if _lock_store is None:
        with _lock:
            if _lock_store is None:
                _lock_store = _TokenLockStore()
    return _lock_store


# ---------------------------------------------------------------------------
# Bônus de node — extra para quem opera infraestrutura
# ---------------------------------------------------------------------------

NODE_BONUS_FILE = BASE_DIR / "node_bonus_claims.json"


class _NodeBonusStore:
    """
    Controla quais endereços já receberam o bônus de operador de node.
    1 bônus por endereço, para sempre.
    Persiste em ~/.capsula/node_bonus_claims.json
    """

    def __init__(self) -> None:
        BASE_DIR.mkdir(parents=True, exist_ok=True)
        self._claimed: dict[str, float] = {}   # {address: timestamp}
        self._lock = threading.Lock()
        self._load()

    def _load(self) -> None:
        if not NODE_BONUS_FILE.exists():
            return
        try:
            self._claimed = json.loads(NODE_BONUS_FILE.read_text(encoding="utf-8"))
        except Exception:
            pass

    def _save(self) -> None:
        tmp = NODE_BONUS_FILE.with_suffix(".tmp")
        tmp.write_text(json.dumps(self._claimed, indent=2), encoding="utf-8")
        tmp.replace(NODE_BONUS_FILE)

    def can_claim(self, address: str) -> bool:
        return bool(address) and address not in self._claimed

    def record(self, address: str) -> None:
        with self._lock:
            self._claimed[address] = time.time()
            self._save()


_node_bonus_store: _NodeBonusStore | None = None


def get_node_bonus_store() -> _NodeBonusStore:
    global _node_bonus_store
    if _node_bonus_store is None:
        with _lock:
            if _node_bonus_store is None:
                _node_bonus_store = _NodeBonusStore()
    return _node_bonus_store


# ---------------------------------------------------------------------------
# Venda / recompra via Pix — o usuário devolve CEDUCOIN e recebe em reais
# ---------------------------------------------------------------------------
#
# Espelho da compra, mas com uma diferença que importa: aqui QUEM PAGA É O
# OPERADOR. Isso muda o desenho em três pontos:
#
#   1. as moedas são TRAVADAS na criação da ordem (vão para a pool SALE).
#      Sem isso o usuário venderia, receberia o Pix e gastaria as mesmas
#      moedas antes da confirmação — o operador pagaria por nada.
#   2. existe PRAZO: se o operador não pagar dentro de SELL_PAY_DEADLINE_H,
#      o usuário cancela e recebe as moedas de volta. Ninguém fica refém.
#   3. existe TETO DIÁRIO de caixa: prometer recompra ilimitada é prometer
#      o que o caixa não sustenta.

class _SellOrderStore:
    """Persiste ordens de venda em ~/.capsula/sell_orders.json."""

    def __init__(self) -> None:
        BASE_DIR.mkdir(parents=True, exist_ok=True)
        self._orders: dict[str, dict] = {}
        self._lock = threading.Lock()
        self._load()

    def _load(self) -> None:
        if not SELL_ORDERS_FILE.exists():
            return
        try:
            self._orders = json.loads(SELL_ORDERS_FILE.read_text(encoding="utf-8"))
        except Exception:
            pass

    def _save(self) -> None:
        tmp = SELL_ORDERS_FILE.with_suffix(".tmp")
        tmp.write_text(json.dumps(self._orders, indent=2), encoding="utf-8")
        tmp.replace(SELL_ORDERS_FILE)

    # ---- consultas ----

    def get(self, order_id: str) -> dict | None:
        return self._orders.get(order_id)

    def list_orders(self, address: str | None = None) -> list[dict]:
        orders = list(self._orders.values())
        if address:
            orders = [o for o in orders if o.get("address") == address]
        return sorted(orders, key=lambda o: o.get("created_at", 0), reverse=True)

    def pago_hoje_brl(self) -> float:
        """Quanto já foi pago (ou está reservado) nas últimas 24h."""
        limite = time.time() - 86400
        total = 0.0
        for o in self._orders.values():
            if o.get("status") in ("aguardando_pagamento", "pago") \
                    and float(o.get("created_at", 0)) >= limite:
                total += float(o.get("amount_brl", 0))
        return round(total, 2)

    def caixa_disponivel_brl(self) -> float:
        return round(max(0.0, SELL_DAILY_CAP_BRL - self.pago_hoje_brl()), 2)

    # ---- ciclo de vida ----

    def create(self, address: str, amount_cedu: float, pix_key: str,
               ip: str = "") -> dict:
        order_id = str(uuid.uuid4())
        amount_brl = round(amount_cedu * CEDU_BUYBACK_BRL, 2)
        now = time.time()
        order = {
            "order_id":     order_id,
            "address":      address,
            "amount_cedu":  amount_cedu,
            "amount_brl":   amount_brl,
            "taxa_brl":     round(amount_cedu * (CEDU_PRICE_BRL - CEDU_BUYBACK_BRL), 2),
            "pix_destino":  pix_key,          # chave Pix de quem vende
            "status":       "aguardando_pagamento",   # → pago | cancelada
            "created_at":   now,
            "prazo_pagamento": now + SELL_PAY_DEADLINE_H * 3600,
            "paid_at":      None,
            "cancelled_at": None,
            "comprovante":  "",
            "ip":           ip,
        }
        with self._lock:
            self._orders[order_id] = order
            self._save()
        return order

    def marcar_pago(self, order_id: str, webhook_secret: str = "",
                    comprovante: str = "") -> tuple[bool, str]:
        """Operador confirma que fez o Pix. As moedas já estão travadas."""
        ok, msg = _conferir_segredo(webhook_secret, "CAPSULA_SELL_WEBHOOK_SECRET",
                                    "CAPSULA_BUY_WEBHOOK_SECRET")
        if not ok:
            return False, msg

        with self._lock:
            order = self._orders.get(order_id)
            if order is None:
                return False, "ordem não encontrada"
            if order["status"] == "pago":
                return False, "ordem já foi paga"
            if order["status"] == "cancelada":
                return False, "ordem cancelada: as moedas já voltaram ao vendedor"
            order["status"] = "pago"
            order["paid_at"] = time.time()
            order["comprovante"] = str(comprovante or "")
            self._save()
        return True, "ok"

    def pode_cancelar(self, order_id: str, agora: float | None = None) -> tuple[bool, str]:
        """Prazo vencido sem pagamento → o vendedor tem direito às moedas de volta."""
        agora = time.time() if agora is None else agora
        order = self._orders.get(order_id)
        if order is None:
            return False, "ordem não encontrada"
        if order["status"] == "pago":
            return False, "ordem já paga: não dá para cancelar"
        if order["status"] == "cancelada":
            return False, "ordem já cancelada"
        if agora < float(order["prazo_pagamento"]):
            faltam = (float(order["prazo_pagamento"]) - agora) / 3600
            return False, f"prazo de pagamento ainda não venceu (faltam {faltam:.1f}h)"
        return True, "ok"

    def marcar_cancelada(self, order_id: str, motivo: str = "") -> tuple[bool, str]:
        """Cancela e devolve as moedas. Revalida por conta propria.

        Nao confia em quem chama: cancelar duas vezes emitiria dois eventos de
        devolucao (moeda de graca) e cancelar uma ordem ja paga devolveria as
        moedas a quem ja recebeu o Pix.
        """
        with self._lock:
            pode, msg = self.pode_cancelar(order_id)
            if not pode:
                return False, msg
            order = self._orders[order_id]
            order["status"] = "cancelada"
            order["cancelled_at"] = time.time()
            order["motivo_cancelamento"] = motivo
            self._save()
        return True, "ok"


_sell_store: _SellOrderStore | None = None


def get_sell_store() -> _SellOrderStore:
    global _sell_store
    if _sell_store is None:
        _sell_store = _SellOrderStore()
    return _sell_store
