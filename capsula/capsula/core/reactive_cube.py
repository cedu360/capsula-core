#!/usr/bin/env python3
"""
🎲 ReactiveCube
Cubo mágico 3x3 físico e determinístico
Responsabilidade única: geometria e estado
"""

import hashlib
from typing import Dict, List


class ReactiveCube:
    FACES = ['U', 'D', 'L', 'R', 'F', 'B']

    def __init__(self, seed: bytes):
        # Estado: cada face tem 9 stickers
        self.state: Dict[str, List[str]] = {
            'U': ['U'] * 9,
            'D': ['D'] * 9,
            'L': ['L'] * 9,
            'R': ['R'] * 9,
            'F': ['F'] * 9,
            'B': ['B'] * 9,
        }

        # Embaralhamento inicial determinístico
        self._apply_seed(seed)

    # ======================================================
    # 🔑 SEED → SCRAMBLE INICIAL
    # ======================================================

    def _apply_seed(self, seed: bytes, moves: int = 20):
        rng = int.from_bytes(seed[:8], 'big')
        base = ['R', 'L', 'U', 'D', 'F', 'B']
        mods = ['', "'", '2']

        for _ in range(moves):
            face = base[rng % 6]
            mod = mods[(rng >> 3) % 3]
            self.rotate(face + mod)
            rng = (rng * 1103515245 + 12345) & 0xFFFFFFFFFFFFFFFF

    # ======================================================
    # 🔄 API PÚBLICA
    # ======================================================

    def rotate(self, move: str):
        if not move:
            return

        face = move[0]
        if face not in self.FACES:
            raise ValueError(f"Movimento inválido: {move}")

        times = 1
        direction = 1

        if len(move) > 1:
            if move[1] == "'":
                direction = -1
            elif move[1] == '2':
                times = 2

        for _ in range(times):
            self._rotate_face(face, direction)

    # ======================================================
    # 🔧 MECÂNICA DO CUBO (REAL)
    # ======================================================

    def _rotate_face(self, face: str, d: int):
        if face == 'R':
            self._R(d)
        elif face == 'L':
            self._L(d)
        elif face == 'U':
            self._U(d)
        elif face == 'D':
            self._D(d)
        elif face == 'F':
            self._F(d)
        elif face == 'B':
            self._B(d)

    def _rotate_stickers(self, f: str, d: int):
        s = self.state[f]
        if d == 1:
            self.state[f] = [s[6], s[3], s[0], s[7], s[4], s[1], s[8], s[5], s[2]]
        else:
            self.state[f] = [s[2], s[5], s[8], s[1], s[4], s[7], s[0], s[3], s[6]]

    # ---------------- R ----------------
    def _R(self, d):
        U, F, D, B = self.state['U'], self.state['F'], self.state['D'], self.state['B']
        if d == 1:
            U[2], U[5], U[8], F[2], F[5], F[8], D[2], D[5], D[8], B[6], B[3], B[0] = \
            B[6], B[3], B[0], U[2], U[5], U[8], F[2], F[5], F[8], D[2], D[5], D[8]
        else:
            U[2], U[5], U[8], B[6], B[3], B[0], D[2], D[5], D[8], F[2], F[5], F[8] = \
            F[2], F[5], F[8], U[2], U[5], U[8], B[6], B[3], B[0], D[2], D[5], D[8]
        self._rotate_stickers('R', d)

    # ---------------- L ----------------
    def _L(self, d):
        U, F, D, B = self.state['U'], self.state['F'], self.state['D'], self.state['B']
        if d == 1:
            U[0], U[3], U[6], B[8], B[5], B[2], D[0], D[3], D[6], F[0], F[3], F[6] = \
            F[0], F[3], F[6], U[0], U[3], U[6], B[8], B[5], B[2], D[0], D[3], D[6]
        else:
            U[0], U[3], U[6], F[0], F[3], F[6], D[0], D[3], D[6], B[8], B[5], B[2] = \
            B[8], B[5], B[2], U[0], U[3], U[6], F[0], F[3], F[6], D[0], D[3], D[6]
        self._rotate_stickers('L', d)

    # ---------------- U ----------------
    def _U(self, d):
        B, R, F, L = self.state['B'], self.state['R'], self.state['F'], self.state['L']
        if d == 1:
            B[0:3], R[0:3], F[0:3], L[0:3] = R[0:3], F[0:3], L[0:3], B[0:3]
        else:
            B[0:3], L[0:3], F[0:3], R[0:3] = L[0:3], F[0:3], R[0:3], B[0:3]
        self._rotate_stickers('U', d)

    # ---------------- D ----------------
    def _D(self, d):
        F, R, B, L = self.state['F'], self.state['R'], self.state['B'], self.state['L']
        if d == 1:
            F[6:9], R[6:9], B[6:9], L[6:9] = L[6:9], F[6:9], R[6:9], B[6:9]
        else:
            F[6:9], L[6:9], B[6:9], R[6:9] = R[6:9], F[6:9], L[6:9], B[6:9]
        self._rotate_stickers('D', d)

    # ---------------- F ----------------
    def _F(self, d):
        U, R, D, L = self.state['U'], self.state['R'], self.state['D'], self.state['L']
        if d == 1:
            U[6], U[7], U[8], R[0], R[3], R[6], D[2], D[1], D[0], L[8], L[5], L[2] = \
            L[8], L[5], L[2], U[6], U[7], U[8], R[0], R[3], R[6], D[2], D[1], D[0]
        else:
            U[6], U[7], U[8], L[8], L[5], L[2], D[2], D[1], D[0], R[0], R[3], R[6] = \
            R[0], R[3], R[6], U[6], U[7], U[8], L[8], L[5], L[2], D[2], D[1], D[0]
        self._rotate_stickers('F', d)

    # ---------------- B ----------------
    def _B(self, d):
        U, L, D, R = self.state['U'], self.state['L'], self.state['D'], self.state['R']
        if d == 1:
            U[2], U[1], U[0], L[0], L[3], L[6], D[6], D[7], D[8], R[8], R[5], R[2] = \
            R[8], R[5], R[2], U[2], U[1], U[0], L[0], L[3], L[6], D[6], D[7], D[8]
        else:
            U[2], U[1], U[0], R[8], R[5], R[2], D[6], D[7], D[8], L[0], L[3], L[6] = \
            L[0], L[3], L[6], U[2], U[1], U[0], R[8], R[5], R[2], D[6], D[7], D[8]
        self._rotate_stickers('B', d)

    # ======================================================
    # 🔒 HASH DO ESTADO (IMUTÁVEL)
    # ======================================================

    def get_state_hash(self) -> bytes:
        flat = ''.join(''.join(self.state[f]) for f in self.FACES)
        return hashlib.sha256(flat.encode()).digest()