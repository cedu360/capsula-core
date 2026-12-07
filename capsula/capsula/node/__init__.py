"""Capsula Node (daemon de rede).

Este pacote contém o processo separado responsável por:
- sync do ledger (blocks)
- comunicação com peers
- (futuro) sync de shards / rewards

A API FastAPI continua focada em wallet/upload/materialize/UI.
"""
