"""Laço da rede: roda dentro da API, em segundo plano, em todo nó.

A cada rodada:
  1. confere os peers e aprende novos (a cada DESCOBRIR_A_CADA rodadas);
  2. sincroniza a chain com os peers confiáveis, o mais alto primeiro;
  3. se este nó é alcançável, se anuncia (a cada ANUNCIAR_A_CADA rodadas).

Antes isso vivia só no capsula-node.py. Quem rodava a API direto (como o
localhost:8000) nunca sincronizava nada.

CAPSULA_SYNC=0 desliga. CAPSULA_SYNC_INTERVALO muda o intervalo (segundos).
"""

from __future__ import annotations

import os
import threading
import time
from typing import Callable, Optional

from capsula.node import ledger_sync
from capsula.node.peers import GerenciadorPeers

DESCOBRIR_A_CADA = 10
ANUNCIAR_A_CADA = 120


class Rede:
    def __init__(
        self,
        ledger,
        genesis: dict,
        *,
        peers: Optional[GerenciadorPeers] = None,
        ao_aceitar: Optional[Callable[[dict], None]] = None,
        cliente_para: Callable[[str], ledger_sync.ClienteChain] = ledger_sync.ClienteHttp,
        aceitar_certificado: Optional[Callable[[dict], tuple]] = None,
    ):
        self.ledger = ledger
        self.genesis = genesis
        self.peers = peers or GerenciadorPeers(genesis["genesis"])
        self.ao_aceitar = ao_aceitar
        self.cliente_para = cliente_para
        # com consenso, o bloco traz certificado: a origem deixa de importar e
        # qualquer peer ativo serve de fonte
        self.aceitar_certificado = aceitar_certificado
        self.intervalo = float(os.environ.get("CAPSULA_SYNC_INTERVALO", "30") or 30)
        self.ultima_rodada: Optional[float] = None
        self.ultima_descoberta: dict = {}
        self.resultados: dict[str, dict] = {}
        self._rodada = 0
        self._parar = threading.Event()
        self._thread: Optional[threading.Thread] = None
        self._lock = threading.Lock()

    @property
    def ativa(self) -> bool:
        return bool(self.genesis.get("compativel")) and os.environ.get("CAPSULA_SYNC", "1") != "0"

    def rodar_uma_vez(self, *, descobrir: bool = True) -> dict:
        """Uma rodada completa. Usado pelo laço e pelos testes."""
        if not self.ativa:
            return {"status": "desligada"}
        with self._lock:                        # nunca duas rodadas ao mesmo tempo
            if descobrir:
                self.ultima_descoberta = {**self.peers.descobrir(), "em": time.time()}
            else:
                for u in self.peers.conhecidos():
                    self.peers.verificar(u)

            fontes = self.peers.ativos() if self.aceitar_certificado else self.peers.fontes_de_blocos()
            alturas = {u: (self.peers.estado.get(u) or {}).get("altura") or 0 for u in fontes}
            for url in sorted(fontes, key=lambda u: alturas[u], reverse=True):
                r = ledger_sync.sincronizar(
                    self.ledger, self.cliente_para(url), self.genesis["genesis"],
                    ao_aceitar=None if self.aceitar_certificado else self.ao_aceitar,
                    aceitar=self.aceitar_certificado)
                self.resultados[url] = {**r, "em": time.time()}

            minha = os.environ.get("CAPSULA_SELF_URL", "")
            if minha and self._rodada % ANUNCIAR_A_CADA == 0:
                self.peers.anunciar_para_peers(minha)

            self._rodada += 1
            self.ultima_rodada = time.time()
            return {"fontes": fontes, "resultados": dict(self.resultados)}

    def _laco(self) -> None:
        while not self._parar.is_set():
            try:
                self.rodar_uma_vez(descobrir=self._rodada % DESCOBRIR_A_CADA == 0)
            except Exception:
                pass
            self._parar.wait(self.intervalo)

    def iniciar(self) -> None:
        if not self.ativa or (self._thread and self._thread.is_alive()):
            return
        self._parar.clear()
        self._thread = threading.Thread(target=self._laco, name="capsula-rede", daemon=True)
        self._thread.start()

    def parar(self) -> None:
        self._parar.set()

    def status(self) -> dict:
        divergentes = [u for u, r in self.resultados.items() if r.get("status") == "divergiu"]
        return {
            "ativa": self.ativa,
            "genesis": self.genesis,
            "altura_local": int(self.ledger._last_index),
            "intervalo_segundos": self.intervalo,
            "ultima_rodada": self.ultima_rodada,
            "peers": {
                "conhecidos": len(self.peers.estado),
                "ativos": len(self.peers.ativos()),
                "fontes_de_blocos": self.peers.fontes_de_blocos(),
                "detalhe": self.peers.estado,
            },
            "ultima_descoberta": self.ultima_descoberta,
            "sincronizacao": self.resultados,
            "alerta": (
                f"A chain deste nó diverge de {len(divergentes)} peer(s). Nada foi "
                "alterado; resolver isso exige consenso." if divergentes else None
            ),
        }
