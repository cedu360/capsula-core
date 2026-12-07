# 🏛️ Capsula Ledger System v13.1

Sistema de armazenamento distribuído baseado na mitologia nórdica, 
combinando compressão HTRFS, Ledger estruturada e a Ponte Bifrost.

## Estrutura

---

### 📄 `capsula/__init__.py`
```python
"""
Capsula Ledger System - Armazenamento mitológico distribuído
"""
__version__ = "13.1"
__author__ = "Carlos Eduardo Siqueira"


## Conceitos

- **9 Reinos**: Sharding determinístico baseado no hash do arquivo
- **HTRFS**: Compressão reversível usando cubos mágicos determinísticos
- **Identity-Bound**: Arquivos .capx só são legíveis pelo dono (silêncio criptográfico)
- **Bifrost**: Layer 9 de comunicação de emergência entre reinos via 7 cores

## Uso Rápido

```bash
# Compactar
python -m client.capsula_cli compress arquivo.pdf --private

# Verificar propriedade
python -m tools.capsula_verify arquivo.capx --key <chave>

# Minerar
python -m client.capsula_cli mine

# Modo Bifrost (distribui em 7 reinos)
python -m client.capsula_cli compress arquivo.pdf --bifrost

# Recuperação de desastre (Ragnarök)
python -m tools.capsula_recover --shards ./shards/ -o output.pdf --key <chave>