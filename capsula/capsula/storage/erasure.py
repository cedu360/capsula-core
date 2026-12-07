"""capsula.storage.erasure
Erasure coding (Reed-Solomon k-of-n) para fragmentação resiliente.

Parâmetros padrão:
  K = 4  — shards mínimos para reconstruir (dados)
  N = 7  — shards totais gerados (4 dados + 3 paridade)

Tolerância:
  Podem cair N-K = 3 shards quaisquer e o arquivo ainda é recuperável.
  Com 7 nodes, a rede aguenta perder qualquer 3 nodes.

Referência: zfec (usado pelo Tahoe-LAFS / IPFS)
"""

from __future__ import annotations

import zfec

# Parâmetros globais do esquema Reed-Solomon
K: int = 4   # shards mínimos para reconstruir
N: int = 7   # shards totais (K dados + N-K paridade)

_encoder = zfec.Encoder(K, N)
_decoder = zfec.Decoder(K, N)


def rs_encode(data: bytes) -> list[bytes]:
    """
    Codifica `data` em N shards usando Reed-Solomon.
    Qualquer K deles reconstroem o original.

    Todos os N shards retornados têm o mesmo tamanho.
    Os primeiros K são os dados originais (com padding),
    os últimos N-K são paridade gerada matematicamente.
    """
    # Padding: garante que len(data) seja múltiplo de K
    pad_len = (-len(data)) % K
    padded = data + b'\x00' * pad_len

    chunk_size = len(padded) // K
    data_chunks = [padded[i * chunk_size:(i + 1) * chunk_size] for i in range(K)]

    return list(_encoder.encode(data_chunks))   # N chunks, cada um com chunk_size bytes


def rs_decode(shards: list[bytes | None], original_size: int) -> bytes:
    """
    Reconstrói o dado original a partir de qualquer K shards disponíveis.

    `shards` deve ter comprimento N; posições indisponíveis = None.
    `original_size` é o tamanho do arquivo original (sem padding).

    Levanta ValueError se houver menos de K shards disponíveis.
    """
    available = [(i, s) for i, s in enumerate(shards) if s is not None]

    if len(available) < K:
        raise ValueError(
            f"Erasure decode falhou: precisa de {K} shards, "
            f"apenas {len(available)} disponíveis."
        )

    available = available[:K]           # usa exatamente K
    indices = [i for i, _ in available]
    blocks  = [s for _, s in available]

    data_chunks = _decoder.decode(blocks, indices)   # retorna K chunks originais
    return b''.join(data_chunks)[:original_size]     # remove padding


def encoding_meta() -> dict:
    """Metadados do esquema para gravar no manifest."""
    return {"codec": "rs", "k": K, "n": N}
