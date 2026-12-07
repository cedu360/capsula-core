# scripts/dev

Scripts de desenvolvimento e experimentos. **Nada aqui roda em produção** —
são ferramentas de bancada, guardadas para referência.

Todos têm um bootstrap no topo que ajusta o `sys.path`, então funcionam de
qualquer diretório:

```bash
python scripts/dev/<script>.py
```

| script | o que faz | estado |
|---|---|---|
| `capsula_benchmark.py` | suíte completa: Engine → Bifrost → ZSTD → Wallet → Recover | usa o **motor antigo** |
| `test_all.py` | suíte v4, carrega a Wallet direto do arquivo | usa o **motor antigo** |
| `teste.py` | round-trip mínimo de compressão (checa SHA-256) | usa o **motor antigo** |
| `_engine_check.py` | sanity check rápido do engine | **quebrado** (ver abaixo) |
| `rapid.py` | experimento HTRFS v4.1 — mapa + ZSTD | histórico |

### `_engine_check.py` está quebrado (já estava antes da mudança de pasta)

Ele chama `engine.decompress_file(...)`, método que **não existe** no
`CapsulaEngine` — a API real é `compress()` / `decompress()`. O script também
espera um `engine_test.txt` no diretório atual. Ou seja: já era código morto.
Mantido só como referência histórica; use `teste.py` para um round-trip real.

## Aviso sobre o motor

Quatro destes ainda importam `capsula.core.capsula_engine` (o motor antigo,
que **inflava** arquivos já comprimidos: 684 B → 953 B numa imagem PNG).

O motor atual é `capsula.core.capsula_cm_engine.CapsulaCMEngine`, com dois
níveis:

- `tier="fast"` — zstd, ~160 MB/s, para dados quentes
- `tier="max"` — capsula_cm, taxa campeã (14,1% vs 18,3% do zstd em texto),
  ~0,1 MB/s, para arquivamento frio

Ao adaptar qualquer script daqui, troque o import:

```python
from capsula.core.capsula_cm_engine import CapsulaCMEngine
engine = CapsulaCMEngine(wallet.htrfs_key)
ok, msg, *_ = engine.compress(caminho, tier="fast")
```
