# Ledger routes (MVP)

Este arquivo é apenas documentação.

Ledger de eventos **filesystem-only** (sem SQLite/DB):

Estrutura típica:

- `~/.capsula/ledger/mempool.jsonl`
- `~/.capsula/ledger/chain.meta`
- `~/.capsula/ledger/blocks/block_XXXXXXXX.json`

Endpoints implementados para auditoria do ledger de eventos:

- `POST /ledger/mine` (manual)
- `GET /events/recent?limit=200`
- `GET /events/by_wallet?fingerprint=...&limit=200`
- `GET /events/by_bid?fingerprint=...&bid=...&limit=200`
- `GET /events/proof?event_hash=...`

