"""
WASM VM — wrapper sobre wasmtime com:
  - gas metering por instrução
  - host functions isoladas (storage, events, contexto)
  - sem acesso a filesystem, rede, relógio real, random nativo
  - determinístico: mesmo bytecode + mesmo estado → mesmo resultado

Host functions exportadas para o contrato:
  capsula_storage_read(key_ptr, key_len) → i32 (value_len, -1 se não existe)
  capsula_storage_write(key_ptr, key_len, val_ptr, val_len)
  capsula_emit_event(data_ptr, data_len)
  capsula_get_sender(out_ptr) → i32 (len)
  capsula_get_block_height() → i64
  capsula_get_contract_id(out_ptr) → i32 (len)
  capsula_get_input(out_ptr) → i32 (len)

O contrato deve exportar:
  capsula_main() → i32  (0 = ok, != 0 = revert)
  memory          — linear memory padrão WASM
"""

from __future__ import annotations

import json
import struct
from typing import Any

from .gas_meter import GasMeter, OutOfGasError
from .state import ContractStateDB


class VMError(Exception):
    """Erro durante execução WASM (distinto de OutOfGasError)."""


class RevertError(VMError):
    """Contrato chamou revert explicitamente."""
    def __init__(self, reason: str = ""):
        self.reason = reason
        super().__init__(f"Contract reverted: {reason}")


class WasmVM:
    """
    Executa um módulo WASM com gas metering e host functions Capsula.

    Uso:
        vm = WasmVM(bytecode, gas_meter, state_db, context)
        output = vm.run(input_data)
    """

    def __init__(
        self,
        bytecode: bytes,
        gas_meter: GasMeter,
        state_db: ContractStateDB,
        context: dict,          # {sender, block_height, contract_id, value}
    ):
        self._bytecode = bytecode
        self._gas = gas_meter
        self._state = state_db
        self._ctx = context
        self._events: list[dict] = []
        self._output: bytes = b""
        self._input: bytes = b""

        # buffer de retorno para host functions (compartilhado via memória WASM)
        self._return_buffer: bytes = b""

    def run(self, input_data: bytes) -> bytes:
        """
        Executa o contrato com os dados de entrada e retorna output.
        Levanta OutOfGasError ou RevertError em caso de falha.
        """
        self._input = input_data

        try:
            import wasmtime
        except ImportError:
            raise VMError(
                "wasmtime não instalado. "
                "Execute: pip3 install wasmtime --break-system-packages"
            )

        engine_cfg = wasmtime.Config()
        engine_cfg.consume_fuel = True      # gas via "fuel" do wasmtime
        engine = wasmtime.Engine(engine_cfg)
        store = wasmtime.Store(engine)

        # define fuel inicial (1 fuel = 1 instrução = 1 gas)
        store.set_fuel(self._gas.gas_remaining)

        module = wasmtime.Module(engine, self._bytecode)
        linker = wasmtime.Linker(engine)

        # ── registra host functions ──────────────────────────────

        memory_ref: list[wasmtime.Memory] = []   # preenchido após instanciação

        def _read_mem(ptr: int, length: int) -> bytes:
            if not memory_ref:
                raise VMError("Memória não disponível")
            return bytes(memory_ref[0].read(store, ptr, ptr + length))

        def _write_mem(ptr: int, data: bytes) -> None:
            if not memory_ref:
                raise VMError("Memória não disponível")
            memory_ref[0].write(store, data, ptr)

        def host_storage_read(ptr_k: int, len_k: int) -> int:
            self._gas.charge_storage_read(len_k)
            key = _read_mem(ptr_k, len_k)
            value = self._state.get(key)
            if value is None:
                return -1
            self._return_buffer = value
            return len(value)

        def host_storage_write(ptr_k: int, len_k: int, ptr_v: int, len_v: int) -> None:
            self._gas.charge_storage_write(len_k, len_v)
            key = _read_mem(ptr_k, len_k)
            value = _read_mem(ptr_v, len_v)
            self._state.put(key, value)

        def host_emit_event(ptr: int, length: int) -> None:
            self._gas.charge_emit_event(length)
            data = _read_mem(ptr, length)
            try:
                ev = json.loads(data.decode("utf-8"))
            except Exception:
                ev = {"raw": data.hex()}
            ev["_contract_id"] = self._ctx.get("contract_id", "")
            ev["_block_height"] = self._ctx.get("block_height", 0)
            self._events.append(ev)

        def host_get_sender(out_ptr: int) -> int:
            sender = self._ctx.get("sender", "").encode()
            _write_mem(out_ptr, sender)
            return len(sender)

        def host_get_block_height() -> int:
            return int(self._ctx.get("block_height", 0))

        def host_get_contract_id(out_ptr: int) -> int:
            cid = self._ctx.get("contract_id", "").encode()
            _write_mem(out_ptr, cid)
            return len(cid)

        def host_get_input(out_ptr: int) -> int:
            _write_mem(out_ptr, self._input)
            return len(self._input)

        def host_set_output(ptr: int, length: int) -> None:
            self._output = _read_mem(ptr, length)

        def host_revert(ptr: int, length: int) -> None:
            reason = _read_mem(ptr, length).decode("utf-8", errors="replace")
            raise RevertError(reason)

        # define funções host no linker
        _sig = lambda *args, **kw: wasmtime.FuncType(*args, **kw)
        _i32 = wasmtime.ValType.i32()
        _i64 = wasmtime.ValType.i64()

        linker.define_func("capsula", "storage_read",
            _sig([_i32, _i32], [_i32]), host_storage_read)
        linker.define_func("capsula", "storage_write",
            _sig([_i32, _i32, _i32, _i32], []), host_storage_write)
        linker.define_func("capsula", "emit_event",
            _sig([_i32, _i32], []), host_emit_event)
        linker.define_func("capsula", "get_sender",
            _sig([_i32], [_i32]), host_get_sender)
        linker.define_func("capsula", "get_block_height",
            _sig([], [_i64]), host_get_block_height)
        linker.define_func("capsula", "get_contract_id",
            _sig([_i32], [_i32]), host_get_contract_id)
        linker.define_func("capsula", "get_input",
            _sig([_i32], [_i32]), host_get_input)
        linker.define_func("capsula", "set_output",
            _sig([_i32, _i32], []), host_set_output)
        linker.define_func("capsula", "revert",
            _sig([_i32, _i32], []), host_revert)

        # instancia módulo
        instance = linker.instantiate(store, module)

        # captura memória
        mem = instance.exports(store).get("memory")
        if isinstance(mem, wasmtime.Memory):
            memory_ref.append(mem)

        # executa ponto de entrada
        capsula_main = instance.exports(store).get("capsula_main")
        if capsula_main is None:
            raise VMError("Contrato não exporta 'capsula_main'")

        ret_code = capsula_main(store)

        # recupera fuel restante e atualiza gas meter
        fuel_remaining = store.get_fuel()
        gas_spent = self._gas.gas_remaining - fuel_remaining
        if gas_spent > 0:
            self._gas.consume(gas_spent, "instructions")

        if ret_code != 0:
            raise RevertError(f"capsula_main returned {ret_code}")

        return self._output

    @property
    def events(self) -> list[dict]:
        return list(self._events)
