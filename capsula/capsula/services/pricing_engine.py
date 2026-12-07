"""capsula.services.pricing_engine

Precificação dinâmica do protocolo Capsula — modelo de 3 categorias:

  Categoria A — Recursos pesados (storage, download, streaming)
    Cobrança proporcional ao recurso consumido × duração.
    Preço base: 0,60 CEDU/GB/mês (≈ R$1,20/GB/mês com 1 CEDU = R$2)
    Divisão: 50% nodes · 50% protocolo.

  Categoria B — Operações de ledger (contrato, marketplace, assinatura)
    Taxa fixa por operação: 0,02 CEDU.
    100% protocolo.

  Categoria C — Social (like, comentário, visualização)
    Grátis. Apenas rate-limit técnico.

Ajuste dinâmico EIP-1559 (Categoria A):
  - Mede uploads por janela de tempo.
  - Se uso > alvo → preço sobe.
  - Se uso < alvo → preço desce.
  - reward_rate dos nodes acompanha no mesmo sentido.

Persistência: ~/.capsula/pricing_state.json (escrita atômica)
"""

from __future__ import annotations

import json
import os
import threading
import time
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Optional

from capsula.node.config import capsula_root

# ---------------------------------------------------------------------------
# Configuração via variáveis de ambiente
# ---------------------------------------------------------------------------

BASE_DIR            = capsula_root()
_STATE_FILE         = BASE_DIR / "pricing_state.json"

# --- Categoria A: Storage ---
# 0,60 CEDU/GB/mês ÷ 1.048.576 KB/GB ≈ 5,72e-7 CEDU/KB/mês
# Break-even DigitalOcean (~$0,46/GB/mês) com margem ~40%.
STORAGE_RATE_PER_GB = float(os.environ.get("CAPSULA_STORAGE_RATE_PER_GB", "0.60"))   # CEDU/GB/mês
STORAGE_MONTHS_DEF  = int(  os.environ.get("CAPSULA_STORAGE_MONTHS",      "1"))      # meses incluídos no upload
DOWNLOAD_RATE_PER_GB= float(os.environ.get("CAPSULA_DOWNLOAD_RATE_PER_GB","0.05"))   # CEDU/GB transferido

BASE_PRICE_PER_KB   = STORAGE_RATE_PER_GB / 1_048_576                                # CEDU/KB/mês (calculado)
# Override manual possível via env (útil em dev):
_env_price = os.environ.get("CAPSULA_PRICE_PER_KB")
if _env_price:
    BASE_PRICE_PER_KB = float(_env_price)

# Piso = 50% do break-even (não vende abaixo do custo mesmo em rede ociosa)
PRICE_MIN           = float(os.environ.get("CAPSULA_PRICE_MIN",  str(BASE_PRICE_PER_KB * 0.5)))
PRICE_MAX           = float(os.environ.get("CAPSULA_PRICE_MAX",  str(BASE_PRICE_PER_KB * 10.0)))

# --- Categoria B: Taxa fixa de ledger ---
LEDGER_FEE          = float(os.environ.get("CAPSULA_LEDGER_FEE",  "0.02"))   # CEDU por operação
MARKETPLACE_FEE_PCT = float(os.environ.get("CAPSULA_MARKET_FEE",  "0.03"))   # 3% sobre volume

# --- Ajuste dinâmico (EIP-1559) ---
PRICE_ELASTICITY    = float(os.environ.get("CAPSULA_PRICE_ELASTICITY",     "0.1"))
PRICE_TARGET        = int(  os.environ.get("CAPSULA_PRICE_TARGET_UPLOADS", "20"))   # uploads/janela alvo
PRICE_WINDOW_S      = int(  os.environ.get("CAPSULA_PRICE_WINDOW_S",       "3600")) # 1 hora

# --- Reward dos nodes ---
# Parte da receita Cat A (50%) distribui aos nodes via challenge reward.
# reward_rate ajusta junto com o preço.
BASE_REWARD_RATE    = float(os.environ.get("CAPSULA_NODE_REWARD_PER_GB_HB", "0.001"))
REWARD_MIN          = float(os.environ.get("CAPSULA_REWARD_RATE_MIN",       "0.0001"))
REWARD_MAX          = float(os.environ.get("CAPSULA_REWARD_RATE_MAX",       "0.01"))

_HISTORY_MAX        = 48   # últimas 48 janelas guardadas


# ---------------------------------------------------------------------------
# Estado persistente
# ---------------------------------------------------------------------------

@dataclass
class PricingState:
    price_per_kb:       float = BASE_PRICE_PER_KB
    reward_rate:        float = BASE_REWARD_RATE
    uploads_in_window:  int   = 0
    window_start:       float = field(default_factory=time.time)
    last_adjusted_at:   float = field(default_factory=time.time)
    total_uploads:      int   = 0
    total_adjustments:  int   = 0
    price_history:      list  = field(default_factory=list)


# ---------------------------------------------------------------------------
# Motor de precificação
# ---------------------------------------------------------------------------

class PricingEngine:
    """Singleton thread-safe de precificação dinâmica."""

    def __init__(self) -> None:
        self._lock  = threading.Lock()
        self._state = self._load()

    # --- Persistência ---

    def _load(self) -> PricingState:
        try:
            BASE_DIR.mkdir(parents=True, exist_ok=True)
            raw  = json.loads(_STATE_FILE.read_text())
            good = {k: v for k, v in raw.items()
                    if k in PricingState.__dataclass_fields__}
            return PricingState(**good)
        except Exception:
            return PricingState()

    def _save(self) -> None:
        try:
            tmp = _STATE_FILE.with_suffix(".tmp")
            tmp.write_text(json.dumps(asdict(self._state), indent=2))
            tmp.rename(_STATE_FILE)
        except Exception:
            pass

    # --- Registro de upload ---

    def record_upload(self) -> None:
        """Registra um upload concluído. Aciona ajuste se a janela expirou."""
        with self._lock:
            self._state.uploads_in_window += 1
            self._state.total_uploads     += 1
            if time.time() - self._state.window_start >= PRICE_WINDOW_S:
                self._adjust(time.time())
            self._save()

    # --- Ajuste de preço (interno) ---

    def _adjust(self, now: float) -> None:
        """Recalcula price_per_kb e reward_rate. Deve ser chamado com self._lock."""
        uploads     = self._state.uploads_in_window
        target      = max(1, PRICE_TARGET)
        usage_ratio = uploads / target
        k           = PRICE_ELASTICITY

        # EIP-1559 simplificado: desvio proporcional ao delta de uso
        new_price  = self._state.price_per_kb * (1.0 + k * (usage_ratio - 1.0))
        new_price  = max(PRICE_MIN, min(PRICE_MAX, new_price))

        # Reward sobe quando rede ocupada (precisamos de mais nodes),
        # desce quando ociosa (menos demanda de armazenamento).
        new_reward = self._state.reward_rate * (1.0 + k * (usage_ratio - 1.0) * 0.5)
        new_reward = max(REWARD_MIN, min(REWARD_MAX, new_reward))

        trend = (
            "up"     if new_price > self._state.price_per_kb * 1.0001 else
            "down"   if new_price < self._state.price_per_kb * 0.9999 else
            "stable"
        )

        self._state.price_history.append({
            "ts":              now,
            "price_per_kb":    self._state.price_per_kb,
            "new_price_per_kb": new_price,
            "uploads":         uploads,
            "usage_ratio":     round(usage_ratio, 4),
            "trend":           trend,
        })
        if len(self._state.price_history) > _HISTORY_MAX:
            self._state.price_history = self._state.price_history[-_HISTORY_MAX:]

        self._state.price_per_kb      = new_price
        self._state.reward_rate       = new_reward
        self._state.uploads_in_window = 0
        self._state.window_start      = now
        self._state.last_adjusted_at  = now
        self._state.total_adjustments += 1

    # --- API pública ---

    def trigger_adjustment(self) -> dict:
        """Força ajuste imediato (chamado na mineração de bloco)."""
        with self._lock:
            self._adjust(time.time())
            self._save()
        return self.get_stats()

    def get_price_per_kb(self) -> float:
        with self._lock:
            return self._state.price_per_kb

    def get_reward_rate(self) -> float:
        with self._lock:
            return self._state.reward_rate

    def get_stats(self) -> dict:
        with self._lock:
            s   = self._state
            now = time.time()

            elapsed   = now - s.window_start
            remaining = max(0.0, PRICE_WINDOW_S - elapsed)
            target    = max(1, PRICE_TARGET)
            usage_pct = round(s.uploads_in_window / target * 100, 1)

            # Simula próximo ajuste para calcular tendência atual
            usage_ratio = s.uploads_in_window / target
            k           = PRICE_ELASTICITY
            next_price  = s.price_per_kb * (1.0 + k * (usage_ratio - 1.0))
            next_price  = max(PRICE_MIN, min(PRICE_MAX, next_price))
            trend = (
                "up"     if next_price > s.price_per_kb * 1.0001 else
                "down"   if next_price < s.price_per_kb * 0.9999 else
                "stable"
            )

            price_gb     = s.price_per_kb * 1_048_576
            storage_1m   = round(price_gb, 6)
            upload_1m_gb = round(price_gb * STORAGE_MONTHS_DEF, 6)

            return {
                # --- Categoria A ---
                "price_per_kb":               s.price_per_kb,
                "price_per_gb_month":         round(price_gb, 8),
                "price_per_gb_month_brl":     round(price_gb * 2.0, 4),
                "storage_months_default":     STORAGE_MONTHS_DEF,
                "upload_cost_per_gb":         upload_1m_gb,        # inclui N meses
                "upload_cost_per_gb_brl":     round(upload_1m_gb * 2.0, 4),
                "download_rate_per_gb":       DOWNLOAD_RATE_PER_GB,
                # --- Categoria B ---
                "ledger_fee":                 LEDGER_FEE,
                "marketplace_fee_pct":        MARKETPLACE_FEE_PCT,
                # --- Reward nodes ---
                "reward_rate_per_gb":         s.reward_rate,
                # --- Dinâmica ---
                "trend":                      trend,
                "usage_pct":                  usage_pct,
                "uploads_in_window":          s.uploads_in_window,
                "uploads_target":             target,
                "window_elapsed_s":           int(elapsed),
                "window_remaining_s":         int(remaining),
                "window_s":                   PRICE_WINDOW_S,
                "last_adjusted_at":           s.last_adjusted_at,
                "total_uploads":              s.total_uploads,
                "total_adjustments":          s.total_adjustments,
                "price_history":              s.price_history[-10:],
                "config": {
                    "storage_rate_per_gb":    STORAGE_RATE_PER_GB,
                    "storage_months_default": STORAGE_MONTHS_DEF,
                    "download_rate_per_gb":   DOWNLOAD_RATE_PER_GB,
                    "ledger_fee":             LEDGER_FEE,
                    "marketplace_fee_pct":    MARKETPLACE_FEE_PCT,
                    "elasticity":             PRICE_ELASTICITY,
                    "target_uploads":         PRICE_TARGET,
                    "price_min":              PRICE_MIN,
                    "price_max":              PRICE_MAX,
                    "window_s":               PRICE_WINDOW_S,
                    "reward_min":             REWARD_MIN,
                    "reward_max":             REWARD_MAX,
                },
            }


# ---------------------------------------------------------------------------
# Singleton de módulo
# ---------------------------------------------------------------------------

_engine: Optional[PricingEngine] = None
_engine_lock = threading.Lock()


def get_pricing_engine() -> PricingEngine:
    global _engine
    if _engine is None:
        with _engine_lock:
            if _engine is None:
                _engine = PricingEngine()
    return _engine
