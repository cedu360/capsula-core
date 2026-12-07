# Capsula API (MVP)

API mínima *additiva* para demo local.

## Rodar

Na pasta `capsula/` do repositório (a que tem `setup.py`).

## Shards (padrão)

Por padrão a API procura dados em:
1) `CAPSULA_SHARDS_DIR` (se definido)
2) `~/.capsula/shards` (**recomendado**)
3) `.../mvp/capsula/shards` (compatibilidade)
4) `.../mvp/capsula/capsula/shards` (legado)

Para forçar um diretório específico:

```bash
export CAPSULA_SHARDS_DIR="$HOME/.capsula/shards"
```

```bash
# (opcional) ativar venv do projeto
source capsula/.venv/bin/activate

# instalar deps mínimas (se ainda não tiver)
pip install fastapi uvicorn

# rodar
python -m uvicorn capsula.api.main:app --reload --port 8000
```

Depois abra: http://127.0.0.1:8000/

## Endpoints

- `GET /health`
- `POST /wallet/inspect`
- `POST /bids/list`
- `POST /bid/manifest`
- `POST /bid/materialize`

Todos os endpoints são stateless: a API não persiste mnemonic.
