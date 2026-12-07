"""DEPRECATED (CapsuleOS Enterprise Ledger)

Este módulo existia para manter uma timeline paralela por BID em arquivo local.

Na arquitetura enterprise, a blockchain (FsEventLedger) é a ÚNICA fonte de verdade.
Use os endpoints:
- GET /events/by_bid
- GET /events/by_wallet

Não adicione novos usos aqui.
"""

raise RuntimeError(
    "capsula.services.bid_events foi descontinuado: use FsEventLedger (/events/by_bid)."
)
