"""capsula.services.antispam

Proteção anti-spam em 3 camadas para os endpoints HTTP do Capsula Core MVP.

Camada 1 — Tamanho máximo de arquivo (upload only)
Camada 2 — Rate limiting por wallet (sliding window em memória, thread-safe)
Camada 3 — Saldo mínimo CEDUCOIN (gate; não debita tokens)

Kill switch: CAPSULA_SPAM_ENABLED=0 desativa tudo (útil em dev/teste).

Nenhuma dependência externa — sem Redis, sem banco.
"""

from __future__ import annotations

import os
import threading
import time
from pathlib import Path


# ---------------------------------------------------------------------------
# Configuração via variáveis de ambiente
# ---------------------------------------------------------------------------

def _enabled() -> bool:
    return os.environ.get("CAPSULA_SPAM_ENABLED", "1").strip() not in ("0", "false", "no")


def _cfg_int(name: str, default: int) -> int:
    try:
        return int(os.environ.get(name, default))
    except (ValueError, TypeError):
        return default


def _cfg_float(name: str, default: float) -> float:
    try:
        return float(os.environ.get(name, default))
    except (ValueError, TypeError):
        return default


# Tamanho máximo de arquivo em MB
_MAX_FILE_MB_ENV = "CAPSULA_SPAM_MAX_FILE_MB"
_DEFAULT_MAX_FILE_MB = 50.0

# Limites de operações por hora (janela de 1h)
_OP_CONFIG = {
    #  op          env var                             padrão
    # upload: controle é econômico (saldo CEDUCOIN). Limite técnico alto apenas
    # para proteção de infraestrutura contra bugs/loops — usuário nunca percebe.
    "upload":  ("CAPSULA_SPAM_UPLOAD_PER_HOUR",  10_000),
    "comment": ("CAPSULA_SPAM_COMMENT_PER_HOUR", 30),
    "react":   ("CAPSULA_SPAM_REACT_PER_HOUR",   100),
    "list":    ("CAPSULA_SPAM_LIST_PER_HOUR",    5),
    "profile": ("CAPSULA_SPAM_PROFILE_PER_HOUR", 10),
}

# Preço de upload por KB (CEDUCOIN/KB)
# Default: 0.05 CEDUCOIN/GB → 0.05 / 1_048_576 KB ≈ 4.77e-8 CEDUCOIN/KB
# Equivalente a R$0.10/GB com 1 CEDUCOIN = R$2
_PRICE_PER_KB_ENV = "CAPSULA_PRICE_PER_KB"
_DEFAULT_PRICE_PER_KB = 0.00000005

_WINDOW_SECONDS = 3600  # 1 hora


# ---------------------------------------------------------------------------
# Sliding window rate limiter (thread-safe, em memória)
# ---------------------------------------------------------------------------

class _SlidingWindowRateLimiter:
    """Mantém timestamps de chamadas por chave (address:op)."""

    def __init__(self) -> None:
        self._buckets: dict[str, list[float]] = {}
        self._lock = threading.Lock()

    def check(self, key: str, window_s: int, max_count: int) -> tuple[bool, int]:
        """Verifica e registra uma tentativa.

        Returns:
            (allowed, remaining_after) — se allowed=False, remaining_after=0
        """
        now = time.monotonic()
        cutoff = now - window_s

        with self._lock:
            timestamps = self._buckets.get(key, [])
            # descarta timestamps fora da janela
            timestamps = [t for t in timestamps if t > cutoff]

            if len(timestamps) >= max_count:
                self._buckets[key] = timestamps
                return False, 0

            timestamps.append(now)
            self._buckets[key] = timestamps
            remaining = max_count - len(timestamps)
            return True, remaining

    def peek(self, key: str, window_s: int, max_count: int) -> tuple[int, float]:
        """Lê o estado sem registrar tentativa.

        Returns:
            (remaining, seconds_until_oldest_expires)
        """
        now = time.monotonic()
        cutoff = now - window_s

        with self._lock:
            timestamps = self._buckets.get(key, [])
            timestamps = [t for t in timestamps if t > cutoff]
            self._buckets[key] = timestamps

            used = len(timestamps)
            remaining = max(0, max_count - used)

            if timestamps:
                oldest = min(timestamps)
                resets_in = max(0.0, (oldest + window_s) - now)
            else:
                resets_in = 0.0

            return remaining, resets_in


_limiter = _SlidingWindowRateLimiter()


# ---------------------------------------------------------------------------
# Camada 1 — Tamanho de arquivo
# ---------------------------------------------------------------------------

def check_file_size(data: bytes) -> tuple[bool, str]:
    """Verifica se o arquivo excede o limite configurado.

    Returns:
        (ok, msg_erro) — msg_erro vazio se ok=True
    """
    if not _enabled():
        return True, ""

    max_mb = _cfg_float(_MAX_FILE_MB_ENV, _DEFAULT_MAX_FILE_MB)
    max_bytes = int(max_mb * 1024 * 1024)

    if len(data) > max_bytes:
        actual_mb = len(data) / (1024 * 1024)
        return False, (
            f"Arquivo muito grande: {actual_mb:.1f} MB. "
            f"Limite máximo: {max_mb:.0f} MB."
        )
    return True, ""


# ---------------------------------------------------------------------------
# Camada 2 — Rate limiting por wallet
# ---------------------------------------------------------------------------

def check_rate(address: str, op: str) -> tuple[bool, str]:
    """Verifica e registra uma tentativa de operação para o endereço.

    Args:
        address: endereço da wallet (chave do rate limiter)
        op: "upload" | "comment" | "react" | "list" | "profile"

    Returns:
        (ok, msg_erro)
    """
    if not _enabled():
        return True, ""

    if op not in _OP_CONFIG:
        return True, ""  # op desconhecida: não bloqueia

    env_var, default_limit = _OP_CONFIG[op]
    limit = _cfg_int(env_var, default_limit)
    key = f"{address}:{op}"

    allowed, remaining = _limiter.check(key, _WINDOW_SECONDS, limit)

    if not allowed:
        # Calcula quanto tempo até liberar (baseado no peek)
        _, resets_in = _limiter.peek(key, _WINDOW_SECONDS, limit)
        mins = int(resets_in / 60) + 1
        label = {
            "upload":  f"{limit} uploads/hora",
            "comment": f"{limit} comentários/hora",
            "react":   f"{limit} reações/hora",
            "list":    f"{limit} listagens/hora",
            "profile": f"{limit} atualizações de perfil/hora",
        }.get(op, f"{limit} operações/hora")
        return False, f"Limite atingido: {label}. Tente em {mins} min."

    return True, ""


# ---------------------------------------------------------------------------
# Camada 3 — Saldo / custo CEDUCOIN
# ---------------------------------------------------------------------------

def calculate_upload_cost(
    size_bytes: int,
    price_per_kb: float | None = None,
    storage_months: int | None = None,
) -> float:
    """Calcula o custo em CEDUCOIN para fazer upload de um arquivo.

    Fórmula: max(0.0001, size_bytes / 1024 * price_per_kb * storage_months)

    - price_per_kb: preço por KB/mês. Se None, usa PricingEngine (dinâmico).
    - storage_months: quantos meses de armazenamento incluir. Se None, usa
      CAPSULA_STORAGE_MONTHS (padrão 1).
    """
    if price_per_kb is None:
        try:
            from capsula.services.pricing_engine import get_pricing_engine
            price_per_kb = get_pricing_engine().get_price_per_kb()
        except Exception:
            price_per_kb = _cfg_float(_PRICE_PER_KB_ENV, _DEFAULT_PRICE_PER_KB)
    if storage_months is None:
        try:
            from capsula.services.pricing_engine import STORAGE_MONTHS_DEF
            storage_months = STORAGE_MONTHS_DEF
        except Exception:
            storage_months = 1
    storage_months = max(1, int(storage_months))
    cost = (size_bytes / 1024.0) * price_per_kb * storage_months
    return max(0.0001, cost)


def check_balance(
    blocks_dir: Path,
    address: str,
    op: str,
    size_bytes: int = 0,
    price_per_kb: float | None = None,
    storage_months: int | None = None,
) -> tuple[bool, str, float]:
    """Verifica se a wallet tem saldo para a operação e retorna o custo.

    Para op="upload": custo calculado pelo tamanho do arquivo.
    Para outras ops: custo = 0.0 (só verifica saldo mínimo fixo de 0.001).

    Args:
        blocks_dir: diretório de blocos do ledger (EVENT_LEDGER.blocks_dir)
        address:    endereço da wallet
        op:         "upload" | "list"
        size_bytes: tamanho do arquivo em bytes (usado apenas para op="upload")

    Returns:
        (ok, msg_erro, custo)
    """
    if not _enabled():
        return True, "", 0.0

    # Calcula custo exigido (usa preço dinâmico do PricingEngine)
    if op == "upload":
        cost = calculate_upload_cost(size_bytes, price_per_kb=price_per_kb, storage_months=storage_months)
    elif op == "list":
        cost = 0.001
    else:
        return True, "", 0.0

    try:
        from capsula.services.token_service import get_balance
        balance = get_balance(blocks_dir=blocks_dir, address=address, token="CEDUCOIN")
    except Exception:
        # fail-open: se não conseguir verificar, permite mas custo é 0
        return True, "", 0.0

    label = {"upload": "fazer upload", "list": "listar no marketplace"}.get(op, op)

    if balance < cost:
        return False, (
            f"Saldo insuficiente: precisa de {cost:.4f} CEDUCOIN para {label}. "
            f"Saldo atual: {balance:.4f} CEDUCOIN."
        ), 0.0

    return True, "", cost


# ---------------------------------------------------------------------------
# Status — para o endpoint GET /antispam/status
# ---------------------------------------------------------------------------

def get_status(address: str) -> dict:
    """Retorna o estado atual de quota para o endereço.

    Não registra tentativas (apenas leitura).
    """
    enabled = _enabled()
    limits: dict[str, dict] = {}

    for op, (env_var, default_limit) in _OP_CONFIG.items():
        limit = _cfg_int(env_var, default_limit)
        key = f"{address}:{op}"
        remaining, resets_in = _limiter.peek(key, _WINDOW_SECONDS, limit)
        limits[op] = {
            "remaining": remaining,
            "limit": limit,
            "window_h": 1,
            "resets_in_s": int(resets_in),
        }

    return {
        "address": address,
        "enabled": enabled,
        "limits": limits,
    }
