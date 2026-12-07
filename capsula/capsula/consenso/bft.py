"""Quem propõe cada bloco, e quando ele passa a valer.

Validadores fixos (config.py), propositor em rodízio, bloco final com assinatura
de mais de 2/3 deles:

  1. Rodada. O tempo desde o último bloco, dividido pela duração da rodada, dá o
     número da rodada. propositor = validadores[(altura + rodada) % n]. Se ele
     estiver fora do ar, na rodada seguinte a vez é do próximo.

  2. Proposta. O propositor monta o bloco com os eventos pendentes que passam nas
     regras (regras.filtrar_pendentes), assina a proposta e pede votos.

  3. Voto. Cada validador confere: é mesmo a vez desse propositor, o bloco encadeia
     no último, o horário é plausível e TODOS os eventos passam nas regras. Só então
     assina. E assina UM bloco por altura — nunca dois diferentes (voto travado).

  4. Certificado. Com votos de um quórum (mais de 2/3), o bloco é final. Quem
     recebe bloco + certificado confere as assinaturas e as regras e grava, venha
     de qualquer nó.

Por que é seguro: dois certificados para blocos diferentes na mesma altura
precisariam de dois quóruns; dois quóruns têm pelo menos f+1 validadores em comum,
e ao menos um deles é honesto — e um honesto não assina dois blocos na mesma altura.
Com até f = (n-1)//3 validadores maliciosos, não há fork.

Empate de votos (acontece sem má-fé: dois propositores de rodadas vizinhas, cada
um com seu relógio): metade dos validadores trava num bloco, metade no outro, e
ninguém alcança o quórum. O nó sai disso sem abrir fork — ver _pode_trocar: só
muda de voto quando prova que o bloco antigo já não pode ser certificado (quem
diz tê-lo assinado + ele mesmo + quem não respondeu < quórum), e só para uma
rodada maior.

Limite que sobra (liveness): com validadores fora do ar, os calados contam como
possíveis assinantes, a troca é recusada e a altura espera eles voltarem. Nada é
finalizado errado.
"""

from __future__ import annotations

import json
import threading
import time
from collections import Counter
from pathlib import Path
from typing import Callable, Optional

from capsula.consensus.block_validator import canonical_json_bytes, hash_block_core, merkle_root
from capsula.consenso import autorizacao as A
from capsula.consenso import regras as R
from capsula.consenso.lote import id_grupo as _id_grupo
from capsula.consenso.config import RedeConfig

MAX_EVENTO_BYTES = 512 * 1024      # um evento leva até 3 assinaturas de ~50 KB, escritas em hex
MAX_PENDENTES = 5000
MAX_EVENTOS_POR_BLOCO = 64         # conferir as assinaturas de um bloco tem de caber numa rodada
RECUSADO_ESPERA = 60.0          # evento recusado fica este tempo (pode faltar o par dele)


def mensagem_proposta(altura: int, rodada: int, hash_bloco: str) -> bytes:
    return f"capsula-proposta-v1\n{int(altura)}\n{int(rodada)}\n{hash_bloco}".encode()


def mensagem_voto(altura: int, hash_bloco: str) -> bytes:
    return f"capsula-voto-v1\n{int(altura)}\n{hash_bloco}".encode()


def _confere(chave: str, dados: bytes, assinatura: str) -> bool:
    return A._confere(chave, dados, assinatura)


def certificado_valido(cert, bloco: dict, config: RedeConfig) -> tuple[bool, str]:
    if not isinstance(cert, dict):
        return False, "bloco sem certificado"
    if int(cert.get("altura") or -1) != int(bloco.get("index") or -2) or cert.get("hash") != bloco.get("hash"):
        return False, "certificado é de outro bloco"
    validos = set()
    for v in cert.get("votos") or []:
        chave = str((v or {}).get("validador") or "").lower()
        if config.eh_validador(chave) and _confere(chave, mensagem_voto(bloco["index"], bloco["hash"]),
                                                   str(v.get("assinatura") or "")):
            validos.add(chave)
    if len(validos) < config.quorum:
        return False, f"certificado com {len(validos)} votos válidos; o quórum é {config.quorum}"
    return True, "ok"


def montar_bloco(altura: int, prev_hash: str, ts: float, eventos: list) -> dict:
    core = {"index": int(altura), "prev_hash": prev_hash, "timestamp": float(ts), "events": eventos,
            "merkle_root": merkle_root([canonical_json_bytes(e) for e in eventos])}
    return {**core, "hash": hash_block_core(core)}


class No:
    """Participante do consenso. Validador se tiver chave; senão só confere e repassa."""

    def __init__(self, ledger, config: RedeConfig, *, pasta: Path, chave_privada: str = "",
                 peers: Callable[[], list] = lambda: [], http=None, relogio: Callable[[], float] = time.time,
                 ao_confirmar: Optional[Callable[[dict], None]] = None):
        from capsula.crypto.capsula_assinatura import SigningKey
        self.ledger = ledger
        self.config = config
        self.pasta = Path(pasta)
        (self.pasta / "certificados").mkdir(parents=True, exist_ok=True)
        self.peers = peers
        self.http = http
        self.agora = relogio
        self.ao_confirmar = ao_confirmar
        self._lock = threading.RLock()
        self._parar = threading.Event()
        self._threads: list = []
        self._propostas_feitas: set = set()
        self._enviados: dict = {}            # id do evento -> última vez que foi repassado
        self._recusados_em: dict = {}
        self.ultimo_erro: str = ""
        self.ultima_proposta: tuple = (0.0, "", "")   # (quando, resultado, motivo) — para o /consenso/status

        try:
            self.sk = SigningKey.de_texto(chave_privada) if chave_privada else None
        except ValueError as e:
            raise ValueError(f"a chave do validador (CAPSULA_VALIDADOR_CHAVE) não serve: {e}") from None
        self.chave_publica = self.sk.verify_key.encode().hex() if self.sk else ""
        if self.sk and not config.eh_validador(self.chave_publica):
            raise ValueError("a chave deste nó não está na lista de validadores da rede")

        self.estado = R.estado_da_chain(ledger.blocks_dir, config)
        self._arquivo_votos = self.pasta / "votos.json"
        try:
            self.votos = {int(k): v for k, v in json.loads(self._arquivo_votos.read_text(encoding="utf-8")).items()}
        except Exception:
            self.votos = {}

    # ------------------------------------------------------------------ util

    @property
    def validador(self) -> bool:
        return self.sk is not None

    def rodada(self, agora: Optional[float] = None) -> int:
        agora = self.agora() if agora is None else agora
        return int(max(0.0, agora - self.estado.ts) // self.config.segundos_por_rodada)

    def _salvar_votos(self) -> None:
        tmp = self._arquivo_votos.with_suffix(".tmp")
        tmp.write_text(json.dumps({str(k): v for k, v in self.votos.items()}), encoding="utf-8")
        tmp.replace(self._arquivo_votos)

    def certificado(self, altura: int) -> Optional[dict]:
        p = self.pasta / "certificados" / f"cert_{int(altura):08d}.json"
        try:
            return json.loads(p.read_text(encoding="utf-8"))
        except Exception:
            return None

    def _pendentes(self) -> list[tuple[Path, list]]:
        """Cada arquivo é um GRUPO: os eventos de uma requisição, indivisíveis."""
        saida = []
        for p in sorted(self.ledger.pending_dir.glob("*.json")):
            try:
                dados = json.loads(p.read_text(encoding="utf-8"))
            except Exception:
                continue
            grupo = dados if isinstance(dados, list) else [dados]
            if grupo and all(isinstance(ev, dict) for ev in grupo):
                saida.append((p, grupo))
        return saida

    def _post(self, url: str, caminho: str, corpo: dict, timeout: float = 5.0):
        if self.http is None:
            import httpx
            return httpx.post(url.rstrip("/") + caminho, json=corpo, timeout=timeout)
        return self.http.post(url.rstrip("/") + caminho, json=corpo, timeout=timeout)

    def _get(self, url: str, caminho: str, timeout: float = 5.0):
        if self.http is None:
            import httpx
            return httpx.get(url.rstrip("/") + caminho, timeout=timeout)
        return self.http.get(url.rstrip("/") + caminho, timeout=timeout)

    # -------------------------------------------------------------- eventos

    def receber_evento(self, ev) -> tuple[bool, str]:
        """Grupo repassado por outro nó. Guardado para entrar num bloco — ou não.

        Vem um evento (dict) ou o grupo de uma requisição (lista). O grupo é
        gravado inteiro num arquivo só: a prova dele vale num bloco apenas, e
        separar os eventos condenaria os que ficassem para trás.
        """
        grupo = ev if isinstance(ev, list) else [ev]
        if not grupo or not all(isinstance(e, dict) for e in grupo):
            return False, "evento mal formado"
        bruto = canonical_json_bytes(grupo if len(grupo) > 1 else grupo[0])
        if len(bruto) > MAX_EVENTO_BYTES * len(grupo):
            return False, "evento grande demais"
        gid = _id_grupo(grupo)
        with self._lock:
            if all(A.id_evento(e) in self.estado.eventos for e in grupo):
                return True, "já está na chain"
            if any(self.ledger.pending_dir.glob(f"*_{gid[:16]}.json")):
                return True, "já pendente"
            if len(list(self.ledger.pending_dir.glob("*.json"))) >= MAX_PENDENTES:
                return False, "fila de eventos cheia"
            destino = self.ledger.pending_dir / f"ev_{int(self.agora())}_{gid[:16]}.json"
            tmp = destino.with_suffix(".tmp")
            tmp.write_bytes(bruto)
            tmp.replace(destino)
        return True, "ok"

    def repassar_pendentes(self) -> int:
        """Manda os grupos pendentes aos validadores (até entrarem num bloco)."""
        enviados = 0
        agora = self.agora()
        for p, grupo in self._pendentes():
            gid = _id_grupo(grupo)
            if all(A.id_evento(ev) in self.estado.eventos for ev in grupo):
                p.unlink(missing_ok=True)
                continue
            if agora - self._enviados.get(gid, 0) < 5.0:
                continue
            self._enviados[gid] = agora
            corpo = {"evento": grupo if len(grupo) > 1 else grupo[0]}
            for url in self._urls_validadores():
                try:
                    self._post(url, "/consenso/evento", corpo, timeout=3.0)
                    enviados += 1
                except Exception:
                    continue
        return enviados

    def _urls_validadores(self) -> list[str]:
        """Os peers conhecidos; quem não é validador simplesmente guarda o evento."""
        return [u for u in self.peers() if u]

    # ----------------------------------------------------------------- votar

    def votar(self, proposta: dict) -> tuple[bool, dict]:
        """Um validador decide se assina o bloco proposto."""
        if not self.validador:
            return False, {"motivo": "este nó não é validador"}
        try:
            bloco = proposta["bloco"]
            rodada = int(proposta["rodada"])
            propositor = str(proposta["propositor"]).lower()
            assinatura = str(proposta["assinatura"])
            altura = int(bloco["index"])
        except (KeyError, TypeError, ValueError):
            return False, {"motivo": "proposta mal formada"}

        with self._lock:
            if altura <= self.estado.altura:
                return False, {"motivo": "altura já finalizada aqui", "altura": self.estado.altura}
            if altura > self.estado.altura + 1:
                return False, {"motivo": "atrasado", "altura": self.estado.altura}
            if not self.config.eh_validador(propositor) or self.config.propositor(altura, rodada) != propositor:
                return False, {"motivo": "não é a vez deste propositor"}
            agora_r = self.rodada()
            if not (agora_r - 2 <= rodada <= agora_r + 1):
                return False, {"motivo": f"rodada {rodada} fora do tempo (agora {agora_r})"}
            if not _confere(propositor, mensagem_proposta(altura, rodada, bloco.get("hash", "")), assinatura):
                return False, {"motivo": "assinatura do propositor não confere"}

            travado = self.votos.get(altura)
            if travado and travado["hash"] != bloco.get("hash"):
                pode, motivo = self._pode_trocar(altura, travado, rodada)
                if not pode:
                    return False, {"motivo": motivo, "hash": travado["hash"]}
                travado = None                # o bloco antigo não pode mais ser certificado
            if not travado:
                try:
                    R.aplicar_bloco(self.estado, bloco, self.config, agora=self.agora(), conferir_relogio=True)
                except R.BlocoInvalido as e:
                    return False, {"motivo": "bloco inválido: " + str(e)}
                anterior = self.votos.get(altura) or {}
                assinados = list(anterior.get("assinados") or ([anterior["hash"]] if anterior.get("hash") else []))
                if bloco["hash"] not in assinados:
                    assinados.append(bloco["hash"])
                self.votos[altura] = {"hash": bloco["hash"], "bloco": bloco, "rodada": rodada,
                                      "assinados": assinados}
                self._salvar_votos()          # grava ANTES de responder: o voto não pode ser esquecido
            voto = self.sk.sign(mensagem_voto(altura, bloco["hash"])).signature.hex()
        return True, {"validador": self.chave_publica, "assinatura": voto}

    def voto_na_altura(self, altura: int) -> Optional[dict]:
        return self.votos.get(int(altura))

    def voto_publico(self, altura: int) -> dict:
        """O que este nó conta aos outros: quem ele é e TUDO que assinou nesta altura.

        Responde mesmo sem voto — é essa resposta que prova que ele não assinou,
        e sem ela um nó calado seria contado como "pode ter assinado".
        """
        v = self.votos.get(int(altura)) or {}
        return {"validador": self.chave_publica, "altura": int(altura),
                "hash": v.get("hash"), "bloco": v.get("bloco"), "rodada": v.get("rodada"),
                "assinados": list(v.get("assinados") or ([v["hash"]] if v.get("hash") else []))}

    def _pode_trocar(self, altura: int, travado: dict, rodada_nova: int) -> tuple[bool, str]:
        """Só troca de voto se o bloco travado NÃO puder mais virar certificado.

        Dois propositores honestos de rodadas vizinhas podem propor blocos
        diferentes na mesma altura e travar parte dos validadores em cada um:
        ninguém alcança o quórum e a altura congela. Para destravar sem abrir
        fork, este nó conta quantos validadores ainda PODEM ter assinado o bloco
        antigo: os que dizem tê-lo assinado, mais ele mesmo, mais todos os que
        não responderam (podem ter assinado e estar fora do ar). Se esse total já
        é menor que o quórum, aquele bloco nunca vira certificado — e trocar é
        seguro. Só então o voto muda, e só para uma rodada MAIOR, senão dois nós
        ficariam trocando de lado um por causa do outro.
        """
        hash_antigo = str(travado.get("hash") or "")
        if int(travado.get("rodada") or -1) >= int(rodada_nova):
            return False, "já votei em outro bloco nesta altura (a rodada não avançou)"

        ouvidos: dict = {}
        for url in self._urls_validadores():
            try:
                r = self._get(url, f"/consenso/voto/{int(altura)}", timeout=2.0)
                if getattr(r, "status_code", 0) != 200:
                    continue
                j = r.json()
            except Exception:
                continue
            quem = str((j or {}).get("validador") or "")
            if self.config.eh_validador(quem):
                ouvidos[quem] = [str(h) for h in (j.get("assinados") or []) if h]

        mudos = [v for v in self.config.validadores if v != self.chave_publica and v not in ouvidos]
        assinaram = [v for v, hs in ouvidos.items() if hash_antigo in hs]
        podem = 1 + len(assinaram) + len(mudos)          # 1 = este nó, que assinou o antigo
        if podem >= self.config.quorum:
            return False, (f"já votei em outro bloco nesta altura e ele ainda pode ser "
                           f"certificado ({podem} de {self.config.quorum})")
        return True, "ok"

    # --------------------------------------------------------------- confirmar

    def confirmar(self, bloco: dict, cert: dict) -> tuple[bool, str]:
        """Grava um bloco certificado (de qualquer origem)."""
        with self._lock:
            altura = int(bloco.get("index") or 0)
            if altura <= self.estado.altura:
                return True, "já tenho"
            if altura != self.estado.altura + 1:
                return False, "atrasado"
            ok, motivo = certificado_valido(cert, bloco, self.config)
            if not ok:
                return False, motivo
            try:
                novo = R.aplicar_bloco(self.estado, bloco, self.config)
            except R.BlocoInvalido as e:
                # certificado válido para bloco inválido = mais de 1/3 dos validadores
                # assinou algo errado. Não grava, e deixa registrado.
                self.ultimo_erro = f"bloco {altura} certificado mas inválido: {e}"
                return False, self.ultimo_erro
            ok, msg = self.ledger.accept_block(bloco)
            if not ok:
                return False, "ledger recusou: " + msg
            (self.pasta / "certificados" / f"cert_{altura:08d}.json").write_text(json.dumps(cert), encoding="utf-8")
            self.estado = novo
            for k in [k for k in self.votos if k <= altura]:
                self.votos.pop(k, None)
            self._salvar_votos()
            ids = {A.id_evento(ev) for ev in bloco["events"]}
            for p, grupo in self._pendentes():
                if all(A.id_evento(ev) in ids for ev in grupo):
                    p.unlink(missing_ok=True)
        if self.ao_confirmar:
            try:
                self.ao_confirmar(bloco)
            except Exception:
                pass
        return True, "ok"

    # ----------------------------------------------------------------- propor

    def _bloco_ja_votado(self, altura: int) -> Optional[dict]:
        """Se algum validador já votou num bloco nesta altura, é ele que tem de seguir."""
        candidatos = []
        meu = self.votos.get(altura)
        if meu:
            candidatos.append(meu["bloco"])
        for url in self._urls_validadores():
            try:
                r = self._get(url, f"/consenso/voto/{altura}", timeout=2.0)
                if r.status_code != 200:
                    continue
                j = r.json()
                if isinstance(j.get("bloco"), dict):
                    candidatos.append(j["bloco"])
            except Exception:
                continue
        if not candidatos:
            return None
        mais_comum, _ = Counter(b.get("hash") for b in candidatos).most_common(1)[0]
        return next(b for b in candidatos if b.get("hash") == mais_comum)

    def propor(self) -> tuple[bool, str]:
        """Se for a vez deste validador, propõe, coleta votos e finaliza."""
        if not self.validador:
            return False, "não é validador"
        with self._lock:
            altura = self.estado.altura + 1
            rodada = self.rodada()
            if self.config.propositor(altura, rodada) != self.chave_publica:
                return False, "não é a minha vez"
            if (altura, rodada) in self._propostas_feitas:
                return False, "já propus nesta rodada"
            self._propostas_feitas.add((altura, rodada))

        bloco = self._bloco_ja_votado(altura)
        if bloco is None:
            with self._lock:
                agora = self.agora()
                pendentes = self._pendentes()
                eventos = [ev for _, grupo in pendentes for ev in grupo
                           if A.id_evento(ev) not in self.estado.eventos]
                if not eventos:
                    return False, "nada pendente"
                ts = max(agora, self.estado.ts + 0.001)
                aceitos, recusados = R.filtrar_pendentes(self.estado, eventos[:MAX_EVENTOS_POR_BLOCO], self.config, ts)
                self._descartar_recusados(pendentes, recusados, agora)
                if not aceitos:
                    return False, "nenhum evento pendente passou nas regras"
                bloco = montar_bloco(altura, self.estado.hash, ts, aceitos)

        proposta = {"bloco": bloco, "rodada": rodada, "propositor": self.chave_publica,
                    "assinatura": self.sk.sign(mensagem_proposta(altura, rodada, bloco["hash"])).signature.hex()}
        votos = []
        ok, voto = self.votar(proposta)
        if ok:
            votos.append(voto)
        for url in self._urls_validadores():
            try:
                r = self._post(url, "/consenso/votar", proposta, timeout=5.0)
                j = r.json()
                if r.status_code == 200 and j.get("assinatura"):
                    votos.append({"validador": j["validador"], "assinatura": j["assinatura"]})
            except Exception:
                continue
        # um validador pode ser alcançável por mais de uma URL (descoberta de
        # peers): sem isto o mesmo voto entrava duas vezes no certificado, que
        # ia inchado para dentro do bloco
        votos = list({str(v.get("validador") or "").lower(): v for v in votos}.values())
        cert = {"altura": altura, "hash": bloco["hash"], "votos": votos}
        ok, motivo = certificado_valido(cert, bloco, self.config)
        if not ok:
            return False, motivo
        ok, motivo = self.confirmar(bloco, cert)
        if ok:
            for url in self._urls_validadores():
                try:
                    self._post(url, "/consenso/confirmar", {"bloco": bloco, "certificado": cert}, timeout=5.0)
                except Exception:
                    continue
        return ok, motivo

    def _descartar_recusados(self, pendentes, recusados, agora) -> None:
        """Grupo recusado por tempo demais sai da fila — inteiro."""
        ids_recusados = {A.id_evento(ev) for ev, _ in recusados}
        for p, grupo in pendentes:
            gid = _id_grupo(grupo)
            if not any(A.id_evento(ev) in ids_recusados for ev in grupo):
                self._recusados_em.pop(gid, None)
                continue
            primeira = self._recusados_em.setdefault(gid, agora)
            if agora - primeira > RECUSADO_ESPERA:
                p.unlink(missing_ok=True)
                self._recusados_em.pop(gid, None)

    # ----------------------------------------------------------------- laços

    def iniciar(self, intervalo: float = 0.5) -> None:
        def laco_propor():
            while not self._parar.is_set():
                try:
                    ok, motivo = self.propor()
                    if motivo not in ("não é a minha vez", "já propus nesta rodada", "nada pendente"):
                        self.ultima_proposta = (self.agora(), "ok" if ok else "recusado", motivo)
                except Exception as e:
                    self.ultimo_erro = f"propor: {type(e).__name__}: {e}"
                self._parar.wait(intervalo)

        def laco_repassar():
            while not self._parar.is_set():
                try:
                    self.repassar_pendentes()
                except Exception as e:
                    self.ultimo_erro = f"repassar: {type(e).__name__}: {e}"
                self._parar.wait(1.0)

        alvos = [laco_repassar] + ([laco_propor] if self.validador else [])
        for alvo in alvos:
            t = threading.Thread(target=alvo, daemon=True, name=f"capsula-consenso-{alvo.__name__}")
            t.start()
            self._threads.append(t)

    def parar(self) -> None:
        self._parar.set()

    def status(self) -> dict:
        return {"ativo": True, "validador": self.validador, "chave": self.chave_publica,
                "validadores": self.config.n, "quorum": self.config.quorum, "tolera_maliciosos": self.config.tolera,
                "altura": self.estado.altura, "rodada": self.rodada(),
                "propositor_da_vez": self.config.propositor(self.estado.altura + 1, self.rodada()),
                "pendentes": len(list(self.ledger.pending_dir.glob("*.json"))),
                "ultima_proposta": {"quando": self.ultima_proposta[0], "resultado": self.ultima_proposta[1],
                                    "motivo": self.ultima_proposta[2]} if self.ultima_proposta[0] else None,
                "ultimo_erro": self.ultimo_erro or None}
