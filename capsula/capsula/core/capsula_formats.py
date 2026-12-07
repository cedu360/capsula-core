#!/usr/bin/env python3
"""
Formatos e constantes binárias do sistema Capsula
"""
from enum import Enum

class MagicBytes(Enum):
    """Assinaturas mágicas dos arquivos"""
    PUBLIC = b'CAPS'      # Modo público (legível por todos)
    PRIVATE = b'CAPX'     # Identity-Bound (só dono lê)
    SHARD = b'SHARD'      # Fragmento Bifrost
    BLOCK = b'BLOCK'      # Bloco da ledger
    INDEX = b'IDX9'       # Índice SQLite serializado

class BlockFormat:
    """Estruturas de packing binário"""
    HEADER = '>QIB'       # file_size (8), num_blocks (4), mode (1)
    INDEX_ENTRY = '>II'   # uid (4), idx (4) - alterado de >HH para suportar arquivos grandes
    UNIQUE_HEADER = '>BI' # tipo (1), idx (4)
    UNIQUE_SIZE = '>I'    # tamanho dos dados (4 bytes)
    SHARD_HEADER = '>BBIIf' # color (1), src (1), tgt (4), seq (4), ts (4)