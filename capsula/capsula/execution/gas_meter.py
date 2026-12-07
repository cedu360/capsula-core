"""
Gas Meter — controla e contabiliza gas durante execução WASM.

Modelo de gas (fixo, determinístico):
  - 1 instrução WASM   = 1 gas
  - storage_read       = 50 gas
  - storage_write      = 200 gas  (+ 5 gas/byte armazenado)
  - emit_event         = 100 gas  (+ 3 gas/byte de dados)
  - call externo       = 2500 gas (reservado para Fase 3)

Se gas_remaining <= 0 durante execução → OutOfGasError.
Gas é debitado DURANTE execução, não no final.
"""

from __future__ import annotations

from dataclasses import dataclass, field


class OutOfGasError(Exception):
    """Levantada quando gas_limit é atingido durante execução."""
    def __init__(self, gas_used: int, gas_limit: int):
        self.gas_used = gas_used
        self.gas_limit = gas_limit
        super().__init__(
            f"Out of gas: used={gas_used}, limit={gas_limit}"
        )


@dataclass(frozen=True)
class GasConfig:
    """Configuração de custo de gas. Imutável por bloco."""
    instr_cost: int = 1          # por instrução WASM
    storage_read: int = 50       # por leitura de storage
    storage_write: int = 200     # por escrita de storage
    storage_write_per_byte: int = 5   # por byte escrito
    emit_event_base: int = 100   # base por emit_event
    emit_event_per_byte: int = 3 # por byte de dados do evento
    call_cost: int = 2_500       # custo de call externo (Fase 3)

    # Preço de gas em CEDUCOIN (por 1000 gas)
    gas_price_per_1k: int = 1    # 1 CEDUCOIN por 1000 gas (padrão)

    def fee_for(self, gas_used: int) -> float:
        """Calcula taxa em CEDUCOIN para um dado gasto de gas."""
        return round(gas_used * self.gas_price_per_1k / 1000, 8)


# Config padrão da rede
DEFAULT_GAS_CONFIG = GasConfig()


class GasMeter:
    """
    Medidor de gas com debito em tempo real.
    Cada operação chama .consume(amount) que levanta OutOfGasError
    se o limite for atingido.
    """

    def __init__(self, gas_limit: int, config: GasConfig = DEFAULT_GAS_CONFIG):
        if gas_limit <= 0:
            raise ValueError(f"gas_limit deve ser > 0, recebido: {gas_limit}")
        self._limit = gas_limit
        self._used = 0
        self._config = config

        # breakdown por categoria (para debug/auditoria)
        self._breakdown: dict[str, int] = {
            "instructions": 0,
            "storage_read": 0,
            "storage_write": 0,
            "emit_event": 0,
            "other": 0,
        }

    # ── propriedades ──────────────────────────────────────────────

    @property
    def gas_limit(self) -> int:
        return self._limit

    @property
    def gas_used(self) -> int:
        return self._used

    @property
    def gas_remaining(self) -> int:
        return max(0, self._limit - self._used)

    @property
    def is_exhausted(self) -> bool:
        return self._used >= self._limit

    @property
    def config(self) -> GasConfig:
        return self._config

    # ── consumo genérico ──────────────────────────────────────────

    def consume(self, amount: int, category: str = "other") -> None:
        """Debita `amount` gas. Levanta OutOfGasError se limit atingido."""
        if amount <= 0:
            return
        self._used += amount
        self._breakdown[category] = self._breakdown.get(category, 0) + amount
        if self._used > self._limit:
            raise OutOfGasError(self._used, self._limit)

    # ── operações específicas ─────────────────────────────────────

    def charge_instruction(self, count: int = 1) -> None:
        """Cobra gas por N instruções WASM."""
        self.consume(count * self._config.instr_cost, "instructions")

    def charge_storage_read(self, key_len: int = 0) -> None:
        """Cobra gas por leitura de storage."""
        self.consume(self._config.storage_read, "storage_read")

    def charge_storage_write(self, key_len: int = 0, value_len: int = 0) -> None:
        """Cobra gas por escrita de storage (base + por byte do valor)."""
        cost = self._config.storage_write + value_len * self._config.storage_write_per_byte
        self.consume(cost, "storage_write")

    def charge_emit_event(self, data_len: int = 0) -> None:
        """Cobra gas por emissão de evento."""
        cost = self._config.emit_event_base + data_len * self._config.emit_event_per_byte
        self.consume(cost, "emit_event")

    def charge_call(self) -> None:
        """Cobra gas por call externo (Fase 3)."""
        self.consume(self._config.call_cost, "other")

    # ── relatório ─────────────────────────────────────────────────

    def report(self) -> dict:
        return {
            "gas_limit": self._limit,
            "gas_used": self._used,
            "gas_remaining": self.gas_remaining,
            "gas_price_per_1k": self._config.gas_price_per_1k,
            "fee_ceducoin": self._config.fee_for(self._used),
            "breakdown": dict(self._breakdown),
        }
