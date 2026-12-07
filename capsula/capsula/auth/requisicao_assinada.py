"""Requisições assinadas: o navegador prova quem é sem mandar a seed.

Antes, toda operação mandava as 12 palavras para a API. Num nó de outra pessoa,
isso entregava a seed ao dono do nó.

Agora o navegador deriva a chave de assinatura da Capsula da seed localmente e
assina cada requisição. O nó recebe só:

    X-Capsula-Chave       chave pública (hex, 32 bytes)
    X-Capsula-Ts          horário em segundos (unix)
    X-Capsula-Nonce       16 bytes aleatórios (hex), nunca repetidos
    X-Capsula-Assinatura  a palavra "corpo": a assinatura vai na frente do corpo
    X-Capsula-Tx          (opcional) {"para","valor","token"} do débito assinado
    X-Capsula-Metodo      (opcional) o método de verdade, quando o pedido não
                          teria corpo (GET, DELETE) e por isso viaja como POST

A assinatura da Capsula tem dezenas de KB: não cabe em cabeçalho (os proxies
cortam). Por isso ela vai NA FRENTE do corpo:

    4 bytes   tamanho A da assinatura do pedido (inteiro, byte mais alto primeiro)
    A bytes   assinatura do pedido
    4 bytes   tamanho T da assinatura da transação (0 se não houver)
    T bytes   assinatura da transação
    resto     o corpo de verdade, exatamente os bytes que foram assinados

O nó tira essa frente e entrega à rota só o corpo de verdade, com o método de
verdade. (Assinatura em hex direto no cabeçalho continua aceita: serve para
ferramentas e testes locais, sem proxy no caminho.)

Mensagem assinada (bytes UTF-8, separados por \\n):

    capsula-req-v1
    <MÉTODO>
    <caminho com query, exatamente como enviado>
    <ts>
    <nonce>
    <sha256 hex do corpo, exatamente os bytes enviados>

O corpo entra pelo hash dos BYTES, não por um JSON "canônico": assim não há
diferença entre como o navegador e o Python escrevem números ou acentos.

O que isto garante: só quem tem a seed age como aquele endereço; o nó não pode
reaproveitar a assinatura para outra rota, outro corpo ou depois de 5 minutos,
nem repetir no mesmo nó.
Os nonces vistos ficam em CAPSULA_HOME/auth/nonces_http.log e voltam na
partida (o nó usa `ligar_nonces_em_disco`). Com consenso, o nó também recusa um
nonce que já está na chain, venha o pedido de onde vier.
O que NÃO garante: que outro nó recuse, dentro da janela de 5 minutos, um pedido
que ainda não virou bloco (uma leitura, por exemplo). Para o que vai para a
chain, quem decide é o consenso: o par (chave, nonce) entra uma vez só.
"""

from __future__ import annotations

import hashlib
import os
import threading
import time
from dataclasses import dataclass
from typing import Optional

from capsula.wallet.endereco import endereco_de_chave

VERSAO = "capsula-req-v1"
JANELA_SEGUNDOS = 300
MAX_CORPO_ASSINADO = 10 * 1024 * 1024

H_CHAVE = "x-capsula-chave"
H_TS = "x-capsula-ts"
H_NONCE = "x-capsula-nonce"
H_ASSINATURA = "x-capsula-assinatura"
H_TX = "x-capsula-tx"
H_METODO = "x-capsula-metodo"
CABECALHOS = (H_CHAVE, H_TS, H_NONCE, H_ASSINATURA)
NO_CORPO = "corpo"                      # valor de X-Capsula-Assinatura quando ela vai na frente do corpo
MAX_ASSINATURA = 128 * 1024             # bytes de UMA assinatura na frente do corpo
METODOS = ("GET", "HEAD", "POST", "PUT", "PATCH", "DELETE")


@dataclass(frozen=True)
class Identidade:
    """O que as rotas precisam saber de quem pede: o endereço e o fingerprint.

    Tem o mesmo formato que as rotas já usavam da Wallet (w.address,
    w.fingerprint), para trocar uma pela outra sem mexer na lógica delas.
    """
    address: str
    fingerprint: str
    chave_publica: str
    bid_counter: int = 0
    origem: str = "assinatura"          # "assinatura" ou "seed" (legado, só local)


class ErroAssinatura(Exception):
    pass


def mensagem(metodo: str, caminho: str, ts: str, nonce: str, corpo: bytes) -> bytes:
    return "\n".join([
        VERSAO, metodo.upper(), caminho, ts, nonce, hashlib.sha256(corpo).hexdigest(),
    ]).encode("utf-8")


class Nonces:
    """Nonces já usados dentro da janela.

    Em memória e, se houver `arquivo`, também em disco: um registro só de acréscimo
    ("ts chave:nonce" por linha), relido na partida. Assim um pedido assinado não
    vale de novo só porque o nó reiniciou.

    `na_chain(chave, nonce)`, se dada, consulta a chain: um pedido cujo nonce já
    entrou num bloco (feito em QUALQUER nó) é recusado aqui também.
    """

    def __init__(self, janela: float = JANELA_SEGUNDOS, arquivo=None, na_chain=None):
        self.janela = janela
        self._vistos: dict[str, float] = {}
        self._lock = threading.Lock()
        self._limpo_em = 0.0
        self.na_chain = na_chain
        self._arquivo = None
        if arquivo is not None:
            self._abrir(arquivo)

    def _abrir(self, arquivo) -> None:
        from pathlib import Path
        p = Path(arquivo)
        p.parent.mkdir(parents=True, exist_ok=True)
        limite = time.time() - 2 * self.janela
        vivos: dict[str, float] = {}
        if p.exists():
            for linha in p.read_text(encoding="utf-8", errors="replace").splitlines():
                ts, _, k = linha.partition(" ")
                try:
                    t = float(ts)
                except ValueError:
                    continue
                if t > limite and k:
                    vivos[k] = t
        # reescreve só o que ainda vale (o arquivo não cresce sem fim)
        tmp = p.with_name(p.name + ".tmp")
        tmp.write_text("".join(f"{t:.3f} {k}\n" for k, t in vivos.items()), encoding="utf-8")
        os.replace(tmp, p)
        self._vistos.update(vivos)
        self._arquivo = open(p, "a", encoding="utf-8")
        self._caminho = p

    def consumir(self, chave: str, nonce: str, agora: float) -> bool:
        k = chave + ":" + nonce
        if self.na_chain is not None:
            try:
                if self.na_chain(chave, nonce):
                    return False
            except Exception:
                pass
        with self._lock:
            if agora - self._limpo_em > 30:
                limite = agora - 2 * self.janela
                self._vistos = {x: t for x, t in self._vistos.items() if t > limite}
                self._limpo_em = agora
            if k in self._vistos:
                return False
            self._vistos[k] = agora
            if self._arquivo is not None:
                self._arquivo.write(f"{agora:.3f} {k}\n")
                self._arquivo.flush()
            return True


NONCES = Nonces()


def ligar_nonces_em_disco(pasta, na_chain=None) -> None:
    """Chamado pela API na partida: NONCES passa a sobreviver a reinício e a olhar a chain."""
    from pathlib import Path
    NONCES._abrir(Path(pasta) / "nonces_http.log")
    NONCES.na_chain = na_chain


def embrulhar(assinatura: bytes, corpo: bytes = b"", assinatura_tx: bytes = b"") -> bytes:
    """O corpo que viaja: as assinaturas na frente, o corpo de verdade depois."""
    return (len(assinatura).to_bytes(4, "big") + assinatura
            + len(assinatura_tx).to_bytes(4, "big") + assinatura_tx + corpo)


def desembrulhar(bruto: bytes) -> tuple[bytes, bytes, bytes]:
    """(assinatura do pedido, assinatura da transação, corpo de verdade). Levanta ErroAssinatura."""
    partes, p = [], 0
    for _ in range(2):
        if len(bruto) < p + 4:
            raise ErroAssinatura("corpo assinado mal formado")
        tam = int.from_bytes(bruto[p:p + 4], "big")
        p += 4
        if tam > MAX_ASSINATURA or len(bruto) < p + tam:
            raise ErroAssinatura("corpo assinado mal formado")
        partes.append(bytes(bruto[p:p + tam]))
        p += tam
    if not partes[0]:
        raise ErroAssinatura("corpo assinado sem assinatura")
    return partes[0], partes[1], bytes(bruto[p:])


def tem_assinatura(headers) -> bool:
    return any(h in headers for h in CABECALHOS)


def verificar(metodo: str, caminho: str, headers, corpo: bytes, *,
              agora: Optional[float] = None, nonces: Nonces = NONCES,
              assinatura: Optional[bytes] = None) -> Identidade:
    """Confere a assinatura e devolve a identidade. Levanta ErroAssinatura.

    `corpo` é o corpo de verdade. `assinatura` vem em bytes quando viajou na frente
    do corpo; sem ela, vale o hex do cabeçalho.
    """
    from capsula.crypto.capsula_assinatura import BadSignatureError
    from capsula.crypto.capsula_assinatura import VerifyKey

    faltando = [h for h in CABECALHOS if not headers.get(h)]
    if faltando:
        raise ErroAssinatura("assinatura incompleta: faltam " + ", ".join(faltando))

    chave = headers[H_CHAVE].strip().lower()
    ts = headers[H_TS].strip()
    nonce = headers[H_NONCE].strip().lower()

    try:
        chave_b = bytes.fromhex(chave)
        assinatura_b = bytes(assinatura) if assinatura is not None else bytes.fromhex(headers[H_ASSINATURA].strip())
        nonce_b = bytes.fromhex(nonce)
        ts_i = int(ts)
    except ValueError:
        raise ErroAssinatura("cabeçalhos de assinatura mal formados")
    if len(chave_b) != 32 or len(assinatura_b) < 64 or len(nonce_b) < 16:
        raise ErroAssinatura("tamanho inválido de chave, assinatura ou nonce")
    if len(corpo) > MAX_CORPO_ASSINADO:
        raise ErroAssinatura("corpo grande demais para uma requisição assinada")

    agora = time.time() if agora is None else agora
    if abs(agora - ts_i) > JANELA_SEGUNDOS:
        raise ErroAssinatura(
            "horário da requisição fora da janela de 5 minutos: "
            "confira o relógio do computador")

    try:
        VerifyKey(chave_b).verify(mensagem(metodo, caminho, ts, nonce, corpo), assinatura_b)
    except BadSignatureError:
        raise ErroAssinatura("assinatura inválida")

    # só depois de conferida: senão qualquer um "gastaria" nonces alheios
    if not nonces.consumir(chave, nonce, agora):
        raise ErroAssinatura("requisição repetida (nonce já usado)")

    endereco, fingerprint = endereco_de_chave(chave_b)
    return Identidade(address=endereco, fingerprint=fingerprint, chave_publica=chave)


class AssinaturaMiddleware:
    """Confere requisições assinadas antes de chegarem às rotas.

    ASGI puro porque precisa dos bytes EXATOS do corpo: lê, confere, guarda a
    identidade em scope["state"] e devolve o mesmo corpo para a rota ler.
    Requisição sem cabeçalhos de assinatura passa direto.
    """

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope.get("type") != "http":
            return await self.app(scope, receive, send)

        headers = {k.decode("latin-1").lower(): v.decode("latin-1") for k, v in scope.get("headers") or []}
        if not tem_assinatura(headers):
            return await self.app(scope, receive, send)

        no_corpo = headers.get(H_ASSINATURA, "").strip().lower() == NO_CORPO
        limite = MAX_CORPO_ASSINADO + (2 * MAX_ASSINATURA + 8 if no_corpo else 0)
        corpo = bytearray()
        mais = True
        while mais:
            msg = await receive()
            if msg["type"] == "http.disconnect":
                return
            corpo.extend(msg.get("body", b""))
            if len(corpo) > limite:
                return await _responder(send, 413, "corpo grande demais para uma requisição assinada")
            mais = msg.get("more_body", False)

        caminho = (scope.get("raw_path") or scope.get("path", "").encode()).decode("latin-1")
        if scope.get("query_string"):
            caminho += "?" + scope["query_string"].decode("latin-1")

        metodo = scope.get("method", "GET").upper()
        assinatura_b = assinatura_tx_b = None
        try:
            if no_corpo:
                assinatura_b, assinatura_tx_b, de_verdade = desembrulhar(bytes(corpo))
                corpo = bytearray(de_verdade)
                pedido = headers.get(H_METODO, "").strip().upper()
                if pedido:
                    if pedido not in METODOS or metodo != "POST":
                        raise ErroAssinatura("X-Capsula-Metodo inválido")
                    metodo = pedido
                # a rota recebe o pedido de verdade: método, e corpo sem as assinaturas
                scope = dict(scope)
                scope["method"] = metodo
                scope["headers"] = [(k, v) for k, v in scope.get("headers") or []
                                    if k.lower() not in (b"content-length", b"transfer-encoding")]
                scope["headers"].append((b"content-length", str(len(corpo)).encode()))
            ident = verificar(metodo, caminho, headers, bytes(corpo), assinatura=assinatura_b)
        except ErroAssinatura as e:
            return await _responder(send, 401, str(e))

        scope.setdefault("state", {})["capsula_identidade"] = ident

        # prova e transação para o consenso: o nó anexa aos eventos que gravar
        from capsula.consenso import autorizacao as _aut
        try:
            tx = _ler_tx(headers.get(H_TX), ident, headers, assinatura_tx_b)
        except ErroAssinatura as e:
            return await _responder(send, 401, str(e))
        assinatura_hex = assinatura_b.hex() if assinatura_b is not None else headers[H_ASSINATURA].strip().lower()
        prova = {"tipo": "req-v1", "chave": ident.chave_publica, "ts": headers[H_TS].strip(),
                 "nonce": headers[H_NONCE].strip().lower(), "assinatura": assinatura_hex,
                 "metodo": metodo, "caminho": caminho,
                 "corpo_sha256": hashlib.sha256(bytes(corpo)).hexdigest()}
        tokens = _aut.definir_requisicao(prova, tx)

        entregue = False

        async def receive_de_novo():
            nonlocal entregue
            if not entregue:
                entregue = True
                return {"type": "http.request", "body": bytes(corpo), "more_body": False}
            return await receive()

        try:
            return await self.app(scope, receive_de_novo, send)
        finally:
            _aut.restaurar_requisicao(tokens)


def _ler_tx(bruto, ident: Identidade, headers, assinatura_b: Optional[bytes] = None) -> dict | None:
    """Transação de dinheiro assinada no navegador (cabeçalho X-Capsula-Tx).

    A assinatura dela vem na frente do corpo (`assinatura_b`) ou, sem proxy no
    caminho, em hex dentro do próprio cabeçalho.
    """
    if not bruto:
        return None
    from capsula.consenso import autorizacao as _aut
    try:
        d = __import__("json").loads(bruto)
        para, valor, token = str(d["para"]), int(d["valor"]), str(d.get("token") or "CEDUCOIN")
        assinatura = assinatura_b.hex() if assinatura_b else str(d["assinatura"])
    except Exception:
        raise ErroAssinatura("X-Capsula-Tx mal formado")
    nonce = headers[H_NONCE].strip().lower()
    tx = {"de": ident.address, "para": para, "valor": valor, "token": token, "nonce": nonce,
          "chave": ident.chave_publica, "assinatura": assinatura.lower()}
    prova = {"chave": ident.chave_publica, "nonce": nonce}
    ok, motivo = _aut.conferir_tx(tx, prova)
    if not ok:
        raise ErroAssinatura("transação recusada: " + motivo)
    return tx


async def _responder(send, status: int, detalhe: str) -> None:
    import json
    corpo = json.dumps({"detail": detalhe}, ensure_ascii=False).encode("utf-8")
    await send({"type": "http.response.start", "status": status,
                "headers": [(b"content-type", b"application/json; charset=utf-8"),
                            (b"content-length", str(len(corpo)).encode()),
                            (b"access-control-allow-origin", b"*")]})
    await send({"type": "http.response.body", "body": corpo})
