#!/usr/bin/env python3
"""
🏆 CAPSULA ENGINE v16.1 (RLE FIX)
HTRFS + Cubo Reativo + Mapa 9 Reinos + Sub-Reinos + Elástico
Compatível com V13/V14/V15 (.caps / .capx)
Reversível, determinístico, deduplicável

NOVO em v16.0:
- _calcular_r(): redução hierárquica (pais-e-filhos) sobre os bytes do bloco
- Tipo 4 agora dispara quando o CONTEÚDO do bloco cai em corredor (não o cubo)
- reino_r armazenado no header do bloco Tipo 4 para decompress determinístico
- Espelho usado na predição vem do reino_r do bloco, não do estado do cubo

NOVO em v16.1:
- RLE_ESCAPE mudado de 0x00 para 0xFF
- Esquema: literal b (b != 0xFF) | [0xFF, b, N] → N cópias de b (qualquer b)
- Runs do escape byte agora comprimidos: [0xFF, 0xFF, N] = 3 bytes
- Delta de zeros perfeitos: 64 bytes → 3 bytes (era 128 bytes com escape=0x00)
- Corrigido bug no decode: out.append(0) → count-based via [ESC, b, N]
"""

import os
import struct
import hashlib
import secrets
from typing import Tuple, Optional, List, Dict, Set

from capsula.core.reactive_cube import ReactiveCube


# ============================================================
# 🌍 MAPA DOS 9 REINOS (LOCAL, SEM DEPENDÊNCIA EXTERNA)
# ============================================================

class Mapa9Reinos:
    MAPA = [
        [9,9,9,9,9,9,9,9,9,9],
        [9,1,2,3,4,5,6,7,8,9],
        [9,2,4,6,8,1,3,5,7,9],
        [9,3,6,9,3,6,9,3,6,9],  # Corredor 3
        [9,4,8,3,7,2,6,1,5,9],
        [9,5,1,6,2,7,3,8,4,9],
        [9,6,3,9,6,3,9,6,3,9],  # Corredor 6
        [9,7,5,3,1,8,6,4,2,9],
        [9,8,7,6,5,4,3,2,1,9],
        [9,9,9,9,9,9,9,9,9,9],
    ]

    # Sub-Reinos: sequência ordenada (ordem importa, repetição = peso)
    # Simetria: SUB_REINOS[k] == reversed(SUB_REINOS[10-k]) para todo k
    SUB_REINOS: Dict[int, List[int]] = {
        1: [1, 2, 2, 4],
        2: [4, 5, 8, 1],
        3: [7, 8, 5, 7],  # começa e termina no espelho (7)
        4: [4, 8, 5, 1],
        5: [7, 2, 2, 7],  # centro — espelho de si mesmo
        6: [1, 5, 8, 4],  # termina no espelho (4)
        7: [7, 5, 8, 7],
        8: [1, 8, 5, 4],
        9: [4, 2, 2, 1],
    }

    # Reinos que funcionam como corredores/gateways (3 = 9/3, 6 = 9×2/3)
    CORREDORES: Set[int] = {3, 6}

    def __init__(self):
        self.espelhos = {i: 10 - i for i in range(1, 10)}

    def hash_para_reino(self, data_hash: str) -> Tuple[int, int]:
        h = int(data_hash[:8], 16)
        x = (h % 8) + 1
        y = ((h >> 4) % 8) + 1
        reino = self.MAPA[y][x]
        return reino, self.espelhos[reino]

    def reino_atual(self, state_hash: bytes) -> int:
        """Mapeia hash do estado do cubo para o reino atual."""
        h = int.from_bytes(state_hash[:4], 'big')
        x = (h % 8) + 1
        y = ((h >> 4) % 8) + 1
        return self.MAPA[y][x]

    def eh_corredor(self, reino: int) -> bool:
        return reino in self.CORREDORES

    def espelho_de(self, reino: int) -> int:
        return self.espelhos[reino]


# ============================================================
# 🧠 CAPSULA ENGINE – ORQUESTRADOR ÚNICO
# ============================================================

class CapsulaEngine:
    MAGIC_PUBLIC  = b'CAPS'
    MAGIC_PRIVATE = b'CAPX'

    BLOCK_SIZE = 64
    RLE_ESCAPE = 0xFF   # 0xFF: raro em deltas de zeros → comprime runs sem dobrar zeros

    def __init__(self, wallet_private_key: Optional[str] = None):
        self.wallet_key = wallet_private_key
        self.mapa = Mapa9Reinos()
        self.cube: Optional[ReactiveCube] = None
        self.cube_history: List[str] = []
        # Estatísticas da última compressão
        self._stats: Dict[str, int] = {'tipo1': 0, 'tipo2': 0, 'tipo3': 0, 'tipo4': 0}


    # ========================================================
    # 🔑 SEED BASE (COMPATÍVEL V13)
    # ========================================================

    def _derive_seed(self, block_idx: int, file_salt: bytes, is_private: bool) -> bytes:
        if is_private and self.wallet_key:
            material = f"{self.wallet_key}:{block_idx}:{file_salt.hex()}"
            return hashlib.sha256(material.encode()).digest()
        return hashlib.sha256(f"capsula_block_{block_idx}".encode()).digest()


    # ========================================================
    # ⚡ TENSÃO → MOVIMENTO DO CUBO (3,6,9)
    # ========================================================

    def _calculate_cube_move(
        self,
        block_data: bytes,
        block_idx: int,
        file_salt: bytes,
        is_private: bool
    ) -> str:

        seed = self._derive_seed(block_idx, file_salt, is_private)
        tension = hashlib.sha256(block_data + seed).digest()
        t = int.from_bytes(tension[:4], 'big')

        axis = t % 3
        intensity = (t >> 2) % 3
        side = (t >> 4) % 2

        if axis == 0:
            move = 'R' if side == 0 else 'L'
        elif axis == 1:
            move = 'U' if side == 0 else 'D'
        else:
            move = 'F' if side == 0 else 'B'

        if intensity == 1:
            move += '2'
        elif intensity == 2:
            move += "'"

        return move


    # ========================================================
    # 🌍 REINO ATUAL DO CUBO
    # ========================================================

    def _reino_atual(self) -> int:
        """Retorna o reino atual baseado no estado do cubo."""
        return self.mapa.reino_atual(self.cube.get_state_hash())

    # ========================================================
    # 🔮 PREDIÇÃO BASEADA NO REINO + SUB-REINOS (v15.0)
    # ========================================================

    def _predict_from_reino(self, reino: int, base_seed: bytes) -> bytes:
        """
        Gera predição de 64 bytes usando o espaço do reino e seus sub-reinos.
        Os sub-reinos definem pesos e direção — substituindo os labels ASCII.
        """
        sub = self.mapa.SUB_REINOS[reino]
        state_hash = self.cube.get_state_hash()

        # Semente incorpora o reino e seus sub-reinos — entropia estruturada
        reino_material = bytes([reino] + sub) + state_hash + base_seed
        mixed = hashlib.sha256(reino_material).digest()
        seed = int.from_bytes(mixed[:8], 'big')

        pred = bytearray(self.BLOCK_SIZE)
        sub_len = len(sub)

        for i in range(self.BLOCK_SIZE):
            seed = (seed * 1103515245 + 12345) & 0xFFFFFFFFFFFFFFFF
            # Sub-reino influencia os bits superiores (estrutura do espaço)
            # LCG influencia os bits inferiores (variação dentro do espaço)
            sub_val = sub[i % sub_len]
            pred[i] = ((seed >> 16) ^ (sub_val * (i + 1) * 31)) & 0xFF

        return bytes(pred)

    def predict_from_cube(self, block_idx: int, file_salt: bytes, is_private: bool) -> bytes:
        """Predição usando o reino atual do cubo (v15.0)."""
        base_seed = self._derive_seed(block_idx, file_salt, is_private)
        reino = self._reino_atual()
        return self._predict_from_reino(reino, base_seed)


    # ========================================================
    # 🌳 REDUÇÃO HIERÁRQUICA (PAIS-E-FILHOS) — v16.0
    # ========================================================

    def _calcular_r(self, bloco: bytes) -> Tuple[int, int]:
        """
        Aplica redução hierárquica (pais-e-filhos) sobre os bytes do bloco.
        A cada nível, pares adjacentes são somados até restar 1 valor.

        Retorna (reino_r, depth):
          - reino_r : núcleo final mapeado para reino 1-9  →  (core % 9) + 1
          - depth   : número de níveis de redução (sempre log2(BLOCK_SIZE) para 64B)

        Para blocos de 64 bytes o núcleo é equivalente a sum(bytes) % 9 + 1,
        mas o algoritmo genérico funciona para qualquer tamanho.
        """
        valores = list(bloco)
        depth = 0

        while len(valores) > 1:
            novos = []
            for j in range(0, len(valores) - 1, 2):
                novos.append(valores[j] + valores[j + 1])
            # Se número ímpar de elementos, o último é absorvido pelo penúltimo
            if len(valores) % 2 == 1:
                if novos:
                    novos[-1] += valores[-1]
                else:
                    novos.append(valores[-1])
            valores = novos
            depth += 1

        core = valores[0]
        reino_r = (core % 9) + 1   # mapeia para 1-9
        return reino_r, depth


    # ========================================================
    # 🧩 RLE v16.1  (escape = 0xFF)
    # ========================================================
    #
    # Esquema:
    #   literal b  (b != ESC)       → [b]           1 byte
    #   N cópias de b (qualquer b)  → [ESC, b, N]   3 bytes  (N >= 4 para b != ESC)
    #                                                          (sempre para b == ESC)
    #
    # Garante que runs de zeros → [0xFF, 0x00, N] = 3 bytes
    # (com escape=0x00 antigo, 64 zeros → 128 bytes de escape duplo)

    def _rle_encode(self, data: bytes) -> bytes:
        ESC = self.RLE_ESCAPE
        out = bytearray()
        i = 0
        while i < len(data):
            b = data[i]
            # detecta run
            count = 1
            while i + count < len(data) and data[i + count] == b and count < 255:
                count += 1

            if b == ESC:
                # escape byte nunca pode ser literal — sempre usa forma de 3 bytes
                out.extend([ESC, ESC, count])
                i += count
            elif count >= 4:
                # run de 4+ bytes não-escape: 3 bytes em vez de 4+
                out.extend([ESC, b, count])
                i += count
            else:
                # literais (1–3 bytes idênticos)
                for _ in range(count):
                    out.append(b)
                i += count
        return bytes(out)

    def _rle_decode(self, data: bytes, size: int) -> bytes:
        ESC = self.RLE_ESCAPE
        out = bytearray()
        i = 0
        while i < len(data) and len(out) < size:
            if data[i] == ESC:
                # [ESC, b, N] → N cópias de b  (funciona para b == ESC também)
                b = data[i + 1]
                n = data[i + 2]
                out.extend([b] * n)
                i += 3
            else:
                out.append(data[i])
                i += 1
        return bytes(out[:size])


    # ========================================================
    # 📦 COMPRESSÃO REATIVA
    # ========================================================

    def compress(self, input_path: str, output_path: Optional[str] = None, use_identity: bool = False):

        if not os.path.exists(input_path):
            return False, "Arquivo não encontrado", None, b'', None, []

        output_path = output_path or (input_path + (".capx" if use_identity else ".caps"))
        file_salt = secrets.token_bytes(16) if use_identity else b''

        cube_seed = hashlib.sha256(file_salt + (self.wallet_key or "").encode()).digest()[:8]
        self.cube = ReactiveCube(cube_seed)
        self.cube_history = []

        with open(input_path, 'rb') as f:
            data = f.read()

        file_size = len(data)
        num_blocks = (file_size + self.BLOCK_SIZE - 1) // self.BLOCK_SIZE

        hash_to_uid: Dict[bytes, int] = {}
        unique_blocks = []   # (tipo, idx, data, move, meta)  meta=reino_r para tipo4, 0 caso contrário
        sequence = []
        self._stats = {'tipo1': 0, 'tipo2': 0, 'tipo3': 0, 'tipo4': 0}

        for i in range(num_blocks):
            block = data[i*self.BLOCK_SIZE:(i+1)*self.BLOCK_SIZE].ljust(self.BLOCK_SIZE, b'\x00')
            h = hashlib.sha256(block).digest()

            if h in hash_to_uid:
                sequence.append((hash_to_uid[h], i))
                continue

            uid = len(unique_blocks)
            hash_to_uid[h] = uid

            base_seed = self._derive_seed(i, file_salt, use_identity)
            reino = self._reino_atual()
            pred = self._predict_from_reino(reino, base_seed)
            move = self._calculate_cube_move(block, i, file_salt, use_identity)

            # ── R: redução hierárquica pais-e-filhos sobre os bytes do bloco ──
            reino_r, _ = self._calcular_r(block)

            if block == pred:
                unique_blocks.append((1, i, None, move, 0))
                self._stats['tipo1'] += 1
            else:
                delta = bytes(a ^ b for a, b in zip(block, pred))
                rle = self._rle_encode(delta)

                if len(rle) < 60:
                    unique_blocks.append((2, i, rle, move, 0))
                    self._stats['tipo2'] += 1
                else:
                    # ── Tipo 4: ELASTIC JUMP via R-trigger ──────────────────
                    # Dispara quando o CONTEÚDO do bloco cai em corredor (3 ou 6)
                    # reino_r é armazenado no bloco para que o decompress saiba
                    # qual espelho usar — independente do estado do cubo.
                    if self.mapa.eh_corredor(reino_r):
                        espelho_r = self.mapa.espelho_de(reino_r)
                        pred_e = self._predict_from_reino(espelho_r, base_seed)
                        delta_e = bytes(a ^ b for a, b in zip(block, pred_e))
                        rle_e = self._rle_encode(delta_e)
                        if len(rle_e) < self.BLOCK_SIZE:
                            unique_blocks.append((4, i, rle_e, move, reino_r))
                            self._stats['tipo4'] += 1
                            self.cube.rotate(move)
                            self.cube_history.append(move)
                            sequence.append((uid, i))
                            continue

                    unique_blocks.append((3, i, block, move, 0))
                    self._stats['tipo3'] += 1

            self.cube.rotate(move)
            self.cube_history.append(move)
            sequence.append((uid, i))

        caps = bytearray()
        caps.extend(self.MAGIC_PRIVATE if use_identity else self.MAGIC_PUBLIC)
        caps.extend(struct.pack('>QIB', file_size, num_blocks, 4 if use_identity else 1))
        if use_identity:
            caps.extend(file_salt)

        caps.extend(cube_seed)
        caps.extend(struct.pack('>I', len(unique_blocks)))

        for tipo, idx, d, move, meta in unique_blocks:
            caps.extend(struct.pack('>BI', tipo, idx))
            caps.extend(move.ljust(3)[:3].encode())
            # Tipo 4: armazena reino_r (1 byte) antes do payload
            # Permite decompress determinístico sem depender do estado do cubo
            if tipo == 4:
                caps.extend(struct.pack('>B', meta))   # meta = reino_r
            if tipo != 1:
                caps.extend(struct.pack('>I', len(d)))
                caps.extend(d)

        for uid, idx in sequence:
            caps.extend(struct.pack('>II', uid, idx))

        caps_bytes = bytes(caps)
        file_hash = hashlib.sha256(caps_bytes).hexdigest()

        with open(output_path, 'wb') as f:
            f.write(caps_bytes)

        reino, _ = self.mapa.hash_para_reino(file_hash)
        return True, f"{file_size:,}B → {len(caps_bytes):,}B | Reino {reino}", file_hash, caps_bytes, file_salt.hex() if use_identity else None, self.cube_history


    # ========================================================
    # 🔓 DESCOMPRESSÃO REATIVA (HARD SYNC)
    # ========================================================

    def decompress(self, caps_data: bytes, output_path: str):
        try:
            offset = 0

            magic = caps_data[offset:offset+4]
            is_private = (magic == self.MAGIC_PRIVATE)
            if magic not in (self.MAGIC_PUBLIC, self.MAGIC_PRIVATE):
                return False, "Magic inválido"
            offset += 4

            file_size, num_blocks, _ = struct.unpack('>QIB', caps_data[offset:offset+13])
            offset += 13

            file_salt = b''
            if is_private:
                file_salt = caps_data[offset:offset+16]
                offset += 16

            cube_seed = caps_data[offset:offset+8]
            offset += 8

            self.cube = ReactiveCube(cube_seed)
            self.cube_history = []

            n_uniques = struct.unpack('>I', caps_data[offset:offset+4])[0]
            offset += 4

            uniques = []
            for _ in range(n_uniques):
                tipo = caps_data[offset]
                offset += 1
                idx = struct.unpack('>I', caps_data[offset:offset+4])[0]
                offset += 4
                move = caps_data[offset:offset+3].decode().strip()
                offset += 3

                if tipo == 1:
                    uniques.append((tipo, idx, None, move, 0))
                else:
                    meta = 0
                    # Tipo 4: lê o reino_r armazenado antes do payload
                    if tipo == 4:
                        meta = caps_data[offset]   # reino_r (1 byte)
                        offset += 1
                    size = struct.unpack('>I', caps_data[offset:offset+4])[0]
                    offset += 4
                    d = caps_data[offset:offset+size]
                    offset += size
                    uniques.append((tipo, idx, d, move, meta))

            data = bytearray()
            used: Set[int] = set()

            for _ in range(num_blocks):
                uid, _ = struct.unpack('>II', caps_data[offset:offset+8])
                offset += 8

                if uid >= len(uniques):
                    return False, f"UID inválido: {uid}"

                tipo, stored_idx, d, move, meta = uniques[uid]
                base_seed = self._derive_seed(stored_idx, file_salt, is_private)
                reino = self._reino_atual()
                pred = self._predict_from_reino(reino, base_seed)

                if tipo == 1:
                    chunk = pred
                elif tipo == 2:
                    delta = self._rle_decode(d, self.BLOCK_SIZE)
                    chunk = bytes(a ^ b for a, b in zip(delta, pred))
                elif tipo == 4:
                    # ELASTIC JUMP via R-trigger:
                    # meta = reino_r armazenado no compress — independente do cubo
                    reino_r  = meta
                    espelho_r = self.mapa.espelho_de(reino_r)
                    pred_e   = self._predict_from_reino(espelho_r, base_seed)
                    delta    = self._rle_decode(d, self.BLOCK_SIZE)
                    chunk    = bytes(a ^ b for a, b in zip(delta, pred_e))
                else:
                    chunk = d.ljust(self.BLOCK_SIZE, b'\x00')[:self.BLOCK_SIZE]

                if uid not in used:
                    self.cube.rotate(move)
                    self.cube_history.append(move)
                    used.add(uid)

                data.extend(chunk)

            with open(output_path, 'wb') as f:
                f.write(data[:file_size])

            return True, "Descompressão concluída"

        except Exception as e:
            return False, f"Erro: {e}"