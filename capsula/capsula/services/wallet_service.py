#!/usr/bin/env python3
"""capsula.services.wallet_service

Serviços de wallet para o MVP.
- Stateless: cria wallet e retorna dados (sem salvar).

Observação: BID counter não é persistido aqui; o upload escolhe BID pelo filesystem.
"""

from __future__ import annotations

from dataclasses import dataclass

from capsula.wallet.capsula_wallet import Wallet


@dataclass
class WalletCreated:
    mnemonic: str
    address: str
    fingerprint: str


def create_wallet() -> WalletCreated:
    w = Wallet()  # gera mnemonic nova
    return WalletCreated(mnemonic=w.mnemonic, address=w.address, fingerprint=w.fingerprint)
