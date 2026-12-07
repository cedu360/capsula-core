#!/usr/bin/env python3
"""
🏆 CAPSULA CM ENGINE — motor de compressão de DOIS NÍVEIS

Nível FAST (padrão): zstd — rápido (~160 MB/s enc, ~500 MB/s dec). Dados quentes.
Nível MAX (arquivo):  capsula_cm (CM 9 Reinos) — taxa campeã, ~0,1 MB/s. Dados frios.

Por que dois níveis? capsula_cm comprime MELHOR que o zstd (14,1% vs 18,3% em
código), mas é ~1600x mais lento. Num storage P2P, forçar tudo pelo capsula
travaria o sistema. Então: zstd por padrão (usável) + capsula sob demanda
(diferencial de "compressão máxima / guardar pra sempre").

Mesma API pública do CapsulaEngine (drop-in):
    compress(input_path, output_path=None, use_identity=False, tier='fast')
        -> (ok, msg, file_hash, caps_bytes, salt_hex_or_None, moves)
    decompress(caps_data, output_path)
        -> (ok, msg)

Formatos (o magic diz o codec — decompress é automático):
    CZS1 / CZX1  -> zstd     público / privado (AES-256-GCM da wallet)
    CCM1 / CCX1  -> capsula_cm  público / privado
    CAPS / CAPX  -> legado (cubo/9 reinos) — delegado ao motor antigo
"""

import os
import shutil
import struct
import hashlib
import secrets
import subprocess
import tempfile
import platform
from typing import Optional, List, Tuple

FAST_MAGIC_PUB, FAST_MAGIC_PRIV = b'CZS1', b'CZX1'
MAX_MAGIC_PUB,  MAX_MAGIC_PRIV  = b'CCM1', b'CCX1'
LEGACY_MAGICS = (b'CAPS', b'CAPX')


class CapsulaCMEngine:
    # mantidos por compat com codigo que referencia MAGIC_PUBLIC/PRIVATE
    MAGIC_PUBLIC = MAX_MAGIC_PUB
    MAGIC_PRIVATE = MAX_MAGIC_PRIV

    def __init__(self, wallet_private_key: Optional[str] = None, exe_path: Optional[str] = None):
        self.wallet_key = wallet_private_key
        self.exe = exe_path or self._find_exe()

    # ------------------------------------------------------------------
    # localizar o binário campeão (vendorizado em capsula/native/)
    # ------------------------------------------------------------------
    def _find_exe(self) -> str:
        here = os.path.dirname(os.path.abspath(__file__))
        win = platform.system() == 'Windows'
        name = 'capsula_cm.exe' if win else 'capsula_cm'
        candidates = [
            os.path.join(here, '..', 'native', name),
            os.path.join(here, '..', '..', 'native', name),
            os.path.join(here, '..', '..', '..', 'native', name),
            r'C:\dev\capsula\capsula_cm.exe',
            name,
        ]
        for c in candidates:
            if os.path.exists(c):
                return os.path.abspath(c)
        return name  # tenta no PATH

    def _run(self, mode: str, inp: str, outp: str):
        r = subprocess.run([self.exe, mode, inp, outp], capture_output=True)
        if r.returncode != 0 or not os.path.exists(outp):
            err = r.stderr.decode(errors='replace')[:300]
            raise RuntimeError(f"capsula_cm {mode} falhou (exe={self.exe}): {err}")

    # ---- codec capsula_cm (nível MAX) ----
    def _cm_compress(self, data: bytes) -> bytes:
        d = tempfile.mkdtemp(prefix='caps_cm_')
        try:
            i = os.path.join(d, 'i'); o = os.path.join(d, 'o.ccm')
            with open(i, 'wb') as f:
                f.write(data)
            self._run('enc', i, o)
            with open(o, 'rb') as f:
                return f.read()
        finally:
            shutil.rmtree(d, ignore_errors=True)

    def _cm_decompress(self, ccm: bytes) -> bytes:
        d = tempfile.mkdtemp(prefix='caps_cm_')
        try:
            i = os.path.join(d, 'i.ccm'); o = os.path.join(d, 'o')
            with open(i, 'wb') as f:
                f.write(ccm)
            self._run('dec', i, o)
            with open(o, 'rb') as f:
                return f.read()
        finally:
            shutil.rmtree(d, ignore_errors=True)

    # ---- codec zstd (nível FAST) ----
    def _zstd_compress(self, data: bytes, level: int = 19) -> bytes:
        import zstandard as zstd
        return zstd.ZstdCompressor(level=level).compress(data)

    def _zstd_decompress(self, blob: bytes, orig_len: int) -> bytes:
        import zstandard as zstd
        return zstd.ZstdDecompressor().decompress(blob, max_output_size=orig_len)

    # ------------------------------------------------------------------
    # crypto do modo privado (AES-256-GCM, chave derivada da wallet)
    # ------------------------------------------------------------------
    def _derive_key(self, salt: bytes) -> bytes:
        from cryptography.hazmat.primitives.kdf.pbkdf2 import PBKDF2HMAC
        from cryptography.hazmat.primitives import hashes
        kdf = PBKDF2HMAC(
            algorithm=hashes.SHA256(),
            length=32,
            salt=b'CAPSULA_CM_v1' + salt,
            iterations=100_000,
        )
        return kdf.derive((self.wallet_key or '').encode())

    def _wrap(self, payload: bytes, orig_len: int, use_identity: bool,
              magic_pub: bytes, magic_priv: bytes) -> Tuple[bytes, Optional[str]]:
        if use_identity:
            from cryptography.hazmat.primitives.ciphers.aead import AESGCM
            salt = secrets.token_bytes(16)
            nonce = secrets.token_bytes(12)
            enc = AESGCM(self._derive_key(salt)).encrypt(nonce, payload, None)
            caps = magic_priv + struct.pack('<Q', orig_len) + salt + nonce + enc
            return caps, salt.hex()
        caps = magic_pub + struct.pack('<Q', orig_len) + payload
        return caps, None

    # ------------------------------------------------------------------
    # API pública (drop-in do CapsulaEngine) — agora com tier
    # ------------------------------------------------------------------
    def compress(self, input_path: str, output_path: Optional[str] = None,
                 use_identity: bool = False, tier: str = 'fast'):
        """tier='fast' (zstd, padrão) | 'max' (capsula_cm, arquivo profundo)."""
        if not os.path.exists(input_path):
            return False, "Arquivo não encontrado", None, b'', None, []

        output_path = output_path or (input_path + (".capx" if use_identity else ".caps"))
        with open(input_path, 'rb') as f:
            data = f.read()
        file_hash = hashlib.sha256(data).hexdigest()

        if tier == 'max':
            payload = self._cm_compress(data)
            caps, salt_hex = self._wrap(payload, len(data), use_identity,
                                        MAX_MAGIC_PUB, MAX_MAGIC_PRIV)
            codec = 'capsula_cm'
        else:  # 'fast'
            payload = self._zstd_compress(data)
            caps, salt_hex = self._wrap(payload, len(data), use_identity,
                                        FAST_MAGIC_PUB, FAST_MAGIC_PRIV)
            codec = 'zstd'

        with open(output_path, 'wb') as f:
            f.write(caps)

        pct = (len(caps) / len(data) * 100) if data else 0.0
        msg = f"{len(data):,}B -> {len(caps):,}B ({pct:.1f}%) | {codec} [{tier}]"
        return True, msg, file_hash, caps, salt_hex, []

    def decompress(self, caps_data: bytes, output_path: str):
        try:
            magic = caps_data[:4]

            # backward-compat: formatos antigos (cubo/9 reinos) -> motor legado
            if magic in LEGACY_MAGICS:
                from capsula.core.capsula_engine import CapsulaEngine
                return CapsulaEngine(self.wallet_key).decompress(caps_data, output_path)

            is_fast = magic in (FAST_MAGIC_PUB, FAST_MAGIC_PRIV)
            is_max = magic in (MAX_MAGIC_PUB, MAX_MAGIC_PRIV)
            if not (is_fast or is_max):
                return False, "Magic invalido (nao e' formato CZS/CCM/CAPS)"

            is_priv = magic in (FAST_MAGIC_PRIV, MAX_MAGIC_PRIV)
            orig_len = struct.unpack('<Q', caps_data[4:12])[0]
            body = caps_data[12:]

            if is_priv:
                from cryptography.hazmat.primitives.ciphers.aead import AESGCM
                salt, nonce, enc = body[:16], body[16:28], body[28:]
                payload = AESGCM(self._derive_key(salt)).decrypt(nonce, enc, None)
            else:
                payload = body

            data = self._zstd_decompress(payload, orig_len) if is_fast else self._cm_decompress(payload)
            if len(data) != orig_len:
                return False, f"Tamanho divergente: {len(data)} != {orig_len}"

            with open(output_path, 'wb') as f:
                f.write(data)
            return True, "Descompressao concluida"
        except Exception as e:
            return False, f"Erro: {e}"

    # ------------------------------------------------------------------
    # prova de posse: só a wallet dona deriva a chave que valida o tag GCM
    # ------------------------------------------------------------------
    def verify_ownership(self, caps_data: bytes) -> bool:
        try:
            magic = caps_data[:4]
            # formatos legados privados -> delega ao motor antigo
            if magic == b'CAPX':
                from capsula.core.capsula_engine import CapsulaEngine
                old = CapsulaEngine(self.wallet_key)
                if hasattr(old, 'verify_ownership'):
                    return bool(old.verify_ownership(caps_data))
                return False
            # só faz sentido pra cápsula PRIVADA (pública não tem dono)
            if magic not in (FAST_MAGIC_PRIV, MAX_MAGIC_PRIV):
                return False
            from cryptography.hazmat.primitives.ciphers.aead import AESGCM
            body = caps_data[12:]
            salt, nonce, enc = body[:16], body[16:28], body[28:]
            # se o tag GCM validar, esta wallet é a dona; senão, lança exceção
            AESGCM(self._derive_key(salt)).decrypt(nonce, enc, None)
            return True
        except Exception:
            return False


# canonizador de formato: ajuda o materializer a saber se é um payload nosso
def is_ccm_format(data: bytes) -> bool:
    return data[:4] in (FAST_MAGIC_PUB, FAST_MAGIC_PRIV, MAX_MAGIC_PUB, MAX_MAGIC_PRIV)
