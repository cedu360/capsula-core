"""
🚀 Capsula Transport Layer - ZSTD
Camada de transporte opcional (NÃO interfere no Core)
"""

import zstandard as zstd


DEFAULT_LEVEL = 9   # bom equilíbrio (rápido + compressão)


def compress(data: bytes, level: int = DEFAULT_LEVEL) -> bytes:
    """
    Comprime payload usando ZSTD
    """
    cctx = zstd.ZstdCompressor(level=level)
    return cctx.compress(data)


def decompress(data: bytes) -> bytes:
    """
    Descomprime payload ZSTD
    """
    dctx = zstd.ZstdDecompressor()
    return dctx.decompress(data)