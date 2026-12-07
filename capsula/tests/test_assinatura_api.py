"""A API com requisições assinadas: a seed não precisa (nem pode) ir pela rede.

Sobe a API de verdade (TestClient) com dados descartáveis e confere:
  - operações assinadas funcionam e agem como o endereço certo;
  - assinatura adulterada, repetida ou de outra rota é recusada;
  - a seed só é aceita do próprio computador do nó;
  - o chat trafega cifrado e assinado, e o nó não aceita chave nem mensagem sem prova.
"""

import hashlib
import json
import os
import secrets
import sys
import tempfile
import time
import warnings
from pathlib import Path

warnings.filterwarnings("ignore")
RAIZ = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAIZ))

_TMP = Path(tempfile.mkdtemp(prefix="capsula_assinatura_api_"))
os.environ.update({
    "CAPSULA_HOME": str(_TMP / "home"),
    "CAPSULA_LEDGER_DIR": str(_TMP / "ledger"),
    "CAPSULA_SHARDS_DIR": str(_TMP / "shards"),
    "CAPSULA_SYNC": "0",
    "CAPSULA_SPAM_ENABLED": "0",
})

from fastapi.testclient import TestClient  # noqa: E402

import capsula.api.main as API  # noqa: E402
from capsula.auth import requisicao_assinada as RA  # noqa: E402
from capsula.crypto import chat_provas as CP  # noqa: E402
from capsula.crypto.chat_crypto import decrypt_message, encrypt_message, epoca_atual, publica_da_epoca, semente_do_chat  # noqa: E402
from capsula.wallet.capsula_wallet import Wallet  # noqa: E402

ALICE_SEED = "camera current regret cable negative control erode movie sponsor large roast regular"
BOB_SEED = "abandon abandon abandon abandon abandon abandon abandon abandon abandon abandon abandon about"
ALICE, BOB = Wallet.from_seed(ALICE_SEED), Wallet.from_seed(BOB_SEED)

LOCAL = TestClient(API.app)                                  # mesmo computador do nó
REMOTO = TestClient(API.app, client=("200.100.50.25", 5555))  # alguém pela internet


def assinado(carteira, metodo, caminho, corpo=b"", *, ts=None, nonce=None):
    ts = str(int(ts if ts is not None else time.time()))
    nonce = nonce or secrets.token_hex(16)
    msg = RA.mensagem(metodo, caminho, ts, nonce, corpo)
    return {"X-Capsula-Chave": carteira.auth_public_key, "X-Capsula-Ts": ts, "X-Capsula-Nonce": nonce,
            "X-Capsula-Assinatura": carteira._auth_signing_key().sign(msg).signature.hex(),
            "Content-Type": "application/json"}


def post(cliente, carteira, caminho, dados, **kw):
    corpo = json.dumps(dados).encode()
    return cliente.post(caminho, content=corpo, headers=assinado(carteira, "POST", caminho, corpo, **kw))


# ---------------------------------------------------------------------------

def test_login_assinado_pela_internet_sem_seed():
    r = post(REMOTO, ALICE, "/wallet/inspect", {})
    assert r.status_code == 200, r.text
    assert r.json()["address"] == ALICE.address
    print(f"  OK login pela internet só com assinatura: {ALICE.address}")


def embrulhado(carteira, metodo, caminho, corpo=b""):
    """O pedido como o site e o app mandam: assinatura na frente do corpo."""
    ts, nonce = str(int(time.time())), secrets.token_hex(16)
    a = carteira._auth_signing_key().sign(RA.mensagem(metodo, caminho, ts, nonce, corpo)).signature
    h = {"X-Capsula-Chave": carteira.auth_public_key, "X-Capsula-Ts": ts, "X-Capsula-Nonce": nonce,
         "X-Capsula-Assinatura": RA.NO_CORPO, "Content-Type": "application/json"}
    return h, RA.embrulhar(a, corpo), a


def test_assinatura_na_frente_do_corpo():
    # POST: a rota recebe só o corpo de verdade
    corpo = json.dumps({"texto": "post com a assinatura no corpo"}).encode()
    h, viaja, _ = embrulhado(ALICE, "POST", "/posts/publicar", corpo)
    assert len(viaja) > 49_000, "a assinatura de ~50 KB viaja no corpo, não no cabeçalho"
    r = REMOTO.post("/posts/publicar", content=viaja, headers=h)
    assert r.status_code == 200, r.text
    assert any(p.get("texto") == "post com a assinatura no corpo" for p in LOCAL.get("/posts?limite=20").json()["posts"])

    # pedido sem corpo (GET) viaja como POST e diz o método de verdade, que é o que foi assinado
    caminho = f"/chat/count/{ALICE.address}"
    h, viaja, _ = embrulhado(ALICE, "GET", caminho)
    r = REMOTO.post(caminho, content=viaja, headers={**h, "X-Capsula-Metodo": "GET"})
    assert r.status_code == 200, r.text
    # sem dizer o método, o nó confere como POST e a assinatura (feita para GET) não vale
    h, viaja, _ = embrulhado(ALICE, "GET", caminho)
    assert REMOTO.post(caminho, content=viaja, headers=h).status_code == 401
    # método inventado
    h, viaja, _ = embrulhado(ALICE, "GET", caminho)
    assert REMOTO.post(caminho, content=viaja, headers={**h, "X-Capsula-Metodo": "TRACE"}).status_code == 401

    # corpo de verdade trocado depois de assinar
    h, viaja, a = embrulhado(ALICE, "POST", "/posts/publicar", corpo)
    r = REMOTO.post("/posts/publicar", content=RA.embrulhar(a, json.dumps({"texto": "golpe"}).encode()), headers=h)
    assert r.status_code == 401 and "inválida" in r.json()["detail"], r.text
    # frente mal formada: tamanho que não cabe, sem assinatura, corpo vazio
    for ruim in (b"", b"\x00\x00", (10**6).to_bytes(4, "big") + b"x" * 50, RA.embrulhar(b"", corpo)):
        h, _, _ = embrulhado(ALICE, "POST", "/posts/publicar", corpo)
        r = REMOTO.post("/posts/publicar", content=ruim, headers=h)
        assert r.status_code == 401, (ruim[:8], r.status_code, r.text)
    print("  OK assinatura na frente do corpo: POST e GET (como POST) aceitos; corpo trocado, método falso e frente mal formada recusados")


def test_operacao_assinada_age_como_o_dono():
    r = post(REMOTO, ALICE, "/posts/publicar", {"texto": "primeiro post assinado #capsula"})
    assert r.status_code == 200, r.text
    lista = LOCAL.get("/posts?limite=10").json()
    autores = {p.get("autor") for p in lista.get("posts", [])}
    assert ALICE.address in autores, lista
    print("  OK post publicado pela internet, com a Alice como autora")


def test_golpe_corpo_trocado_depois_de_assinar():
    corpo_assinado = json.dumps({"texto": "oi"}).encode()
    h = assinado(ALICE, "POST", "/posts/publicar", corpo_assinado)
    r = REMOTO.post("/posts/publicar", content=json.dumps({"texto": "golpe"}).encode(), headers=h)
    assert r.status_code == 401 and "inválida" in r.json()["detail"], r.text
    print("  OK corpo trocado depois de assinado: 401")


def test_golpe_assinatura_reaproveitada_em_outra_rota():
    corpo = json.dumps({"texto": "oi"}).encode()
    h = assinado(ALICE, "POST", "/posts/publicar", corpo)
    r = REMOTO.post("/posts/apagar", content=corpo, headers=h)
    assert r.status_code == 401, r.text
    print("  OK assinatura de uma rota usada em outra: 401")


def test_golpe_repetir_a_mesma_requisicao():
    corpo = json.dumps({"texto": "só uma vez"}).encode()
    h = assinado(ALICE, "POST", "/posts/publicar", corpo)
    assert REMOTO.post("/posts/publicar", content=corpo, headers=h).status_code == 200
    r = REMOTO.post("/posts/publicar", content=corpo, headers=h)
    assert r.status_code == 401 and "repetida" in r.json()["detail"], r.text
    print("  OK mesma requisição reenviada: 401 (nonce já usado)")


def test_golpe_requisicao_velha():
    r = post(REMOTO, ALICE, "/wallet/inspect", {}, ts=time.time() - 3600)
    assert r.status_code == 401 and "janela" in r.json()["detail"], r.text
    print("  OK requisição assinada há 1 hora: 401")


def test_seed_so_do_proprio_computador():
    corpo = {"mnemonic": ALICE_SEED, "passphrase": ""}
    assert LOCAL.post("/wallet/inspect", json=corpo).status_code == 200
    r = REMOTO.post("/wallet/inspect", json=corpo)
    assert r.status_code == 403 and "não aceita a seed pela rede" in r.json()["detail"], r.text
    r = REMOTO.post("/wallet/create")
    assert r.status_code == 403, r.text
    assert "mnemonic" in LOCAL.post("/wallet/create").json()
    print("  OK seed aceita só do próprio computador; pela internet: 403 (inclusive criar conta no nó)")


def test_arquivos_seguem_exigindo_o_proprio_no():
    r = post(REMOTO, ALICE, "/bid/materialize", {"mnemonic": ALICE_SEED, "bid": 1})
    assert r.status_code == 403, r.text
    # rotas que liam a seed direto do corpo, sem passar por _resolve_creds
    semente = {"mnemonic": ALICE_SEED, "passphrase": ""}
    # /sign/by-token com token válido: coberto em test_assinatura_documento.py
    for caminho, corpo in (("/bid/manifest", {**semente, "bid": 1}),
                           ("/auth/login", semente)):
        r = REMOTO.post(caminho, json=corpo)
        assert r.status_code == 403, (caminho, r.status_code, r.text)
    print("  OK tudo que precisa da seed no nó recusa pela internet (arquivo, documento, login legado): 403")


def test_transferencia_assinada_move_saldo():
    from capsula.storage.events import CapsulaEvent
    API.EVENT_LEDGER.add_event(CapsulaEvent(
        type="TOKEN_MINT", fingerprint="teste", address="", bid=0, file_hash="", timestamp=time.time(),
        meta={"token": "CEDUCOIN", "to": ALICE.address, "amount": 50.0, "reason": "teste"}))
    API.EVENT_LEDGER.mine_once(force=True)
    r = post(REMOTO, ALICE, "/token/transfer", {"to": BOB.address, "amount": 7, "token": "CEDUCOIN"})
    assert r.status_code == 200, r.text
    API.EVENT_LEDGER.mine_once(force=True)
    saldo = lambda a: LOCAL.get(f"/token/balance?address={a}&token=CEDUCOIN").json()["balance"]
    assert saldo(BOB.address) == 7.0, saldo(BOB.address)
    print(f"  OK transferência assinada: Bob recebeu 7 (Alice ficou com {saldo(ALICE.address):g})")


def _cartao(carteira, seed, epoca=None):
    epoca = epoca_atual() if epoca is None else epoca
    return CP.assinar_cartao(carteira, epoca, publica_da_epoca(semente_do_chat(seed), epoca))


def test_chat_ponta_a_ponta_sem_texto_no_no():
    for carteira, seed in ((ALICE, ALICE_SEED), (BOB, BOB_SEED)):
        c = _cartao(carteira, seed)
        r = post(REMOTO, carteira, "/chat/pubkey/register",
                 {"epoca": c["epoca"], "pubkey": c["pubkey"], "assinatura": c["assinatura"]})
        assert r.status_code == 200, r.text

    # formato de antes (X25519, sem época) e época fora de hora: o nó recusa
    r = post(REMOTO, ALICE, "/chat/pubkey/register", {"pubkey": "ab" * 32, "assinatura": "00"})
    assert r.status_code == 400 and "formato antigo" in r.json()["detail"], r.text
    velho = _cartao(ALICE, ALICE_SEED, epoca_atual() - 5)
    r = post(REMOTO, ALICE, "/chat/pubkey/register",
             {"epoca": velho["epoca"], "pubkey": velho["pubkey"], "assinatura": velho["assinatura"]})
    assert r.status_code == 400 and "época" in r.json()["detail"], r.text

    cartao_bob = REMOTO.get(f"/chat/pubkey/{BOB.address}").json()
    assert CP.cartao_valido(cartao_bob)

    # o que o navegador da Alice faz: cifra para o Bob e assina como remetente
    texto = "segredo que o nó não pode ler"
    ts = time.strftime("%Y-%m-%dT%H:%M:%S+00:00", time.gmtime())
    enc = CP.assinar_remetente(ALICE, BOB.address, ts,
                               encrypt_message(texto, cartao_bob["pubkey"], cartao_bob["epoca"]))
    antiga = {"token": "ab" * 32, "nonce": "00" * 12, "ciphertext": "00" * 20, "remetente": enc["remetente"]}
    r = post(REMOTO, ALICE, "/chat/send", {"to_address": BOB.address, "timestamp": ts, "encrypted": antiga})
    assert r.status_code == 400 and "formato antigo" in r.json()["detail"], r.text
    r = post(REMOTO, ALICE, "/chat/send", {"to_address": BOB.address, "timestamp": ts, "encrypted": enc})
    assert r.status_code == 200, r.text

    guardado = json.dumps([m.__dict__ for m in API.get_chat_store()._msgs.get(BOB.address, [])], default=str) \
        if hasattr(API.get_chat_store(), "_msgs") else ""
    assert texto not in guardado

    r = post(REMOTO, BOB, "/chat/inbox", {})
    assert r.status_code == 200, r.text
    msgs = r.json()["messages"]
    assert r.json()["cifradas"] is True and len(msgs) == 1
    assert "text" not in msgs[0], "o nó devolveu texto claro numa caixa assinada"
    assert msgs[0]["verificado"] is True
    assert decrypt_message(msgs[0]["encrypted"], semente_do_chat(BOB_SEED)) == texto
    print("  OK chat: chave de trancar da época publicada com prova, mensagem cifrada no cliente,"
          " caixa devolvida fechada; formato antigo (X25519) recusado")


def _mandar(de, de_seed, para, texto):
    cartao = REMOTO.get(f"/chat/pubkey/{para.address}").json()
    ts = time.strftime("%Y-%m-%dT%H:%M:%S+00:00", time.gmtime())
    enc = CP.assinar_remetente(de, para.address, ts, encrypt_message(texto, cartao["pubkey"], cartao["epoca"]))
    r = post(REMOTO, de, "/chat/send", {"to_address": para.address, "timestamp": ts, "encrypted": enc})
    assert r.status_code == 200, r.text
    return r.json()["message_id"]


def _ids_na_caixa(carteira):
    r = post(REMOTO, carteira, "/chat/inbox", {})
    assert r.status_code == 200, r.text
    return {m["id"] for m in r.json()["messages"]}


def test_leitura_assinada_nao_apaga_ate_confirmar():
    mid = _mandar(ALICE, ALICE_SEED, BOB, "fica até eu confirmar")
    assert mid in _ids_na_caixa(BOB)
    assert mid in _ids_na_caixa(BOB), "a leitura apagou antes de o navegador confirmar"
    prova = CP.assinar_confirmacao(BOB, [mid])
    r = post(REMOTO, BOB, "/chat/confirmar", {"ids": [mid], "prova": prova})
    assert r.status_code == 200 and r.json()["apagadas_aqui"] == 1, r.text
    assert mid not in _ids_na_caixa(BOB)
    print("  OK leitura assinada não apaga; só a confirmação do navegador apaga")


def test_golpe_apagar_mensagens_alheias_sem_prova():
    mid = _mandar(ALICE, ALICE_SEED, BOB, "não pode sumir")
    r = REMOTO.post("/chat/ack", json={"address": BOB.address, "ids": [mid]})
    assert r.status_code == 401, r.text
    assert mid in _ids_na_caixa(BOB)
    print("  OK /chat/ack sem prova: 401, a mensagem continua lá (antes qualquer um apagava)")


def test_golpe_prova_de_outro_endereco():
    mid = _mandar(ALICE, ALICE_SEED, BOB, "a Alice não apaga a caixa do Bob")
    prova_da_alice = CP.assinar_confirmacao(ALICE, [mid])
    r = REMOTO.post("/chat/ack", json={"address": BOB.address, "ids": [mid], "prova": prova_da_alice})
    assert r.status_code == 401 and "dono" in r.json()["detail"], r.text
    # e pelo nó da própria Alice, mandando a prova dela como se fosse do Bob
    r = post(REMOTO, ALICE, "/chat/confirmar", {"ids": [mid], "prova": CP.assinar_confirmacao(BOB, [mid])})
    assert r.status_code == 401, r.text
    assert mid in _ids_na_caixa(BOB)
    print("  OK prova assinada por outro endereço não apaga a caixa de ninguém")


def test_golpe_prova_reaproveitada_para_outros_ids():
    lida = _mandar(ALICE, ALICE_SEED, BOB, "esta o Bob leu")
    nao_lida = _mandar(ALICE, ALICE_SEED, BOB, "esta ainda não")
    prova = CP.assinar_confirmacao(BOB, [lida])
    r = REMOTO.post("/chat/ack", json={"address": BOB.address, "ids": [nao_lida], "prova": prova})
    assert r.status_code == 401, r.text
    r = REMOTO.post("/chat/ack", json={"address": BOB.address, "ids": [lida, nao_lida], "prova": prova})
    assert r.status_code == 401, r.text
    assert nao_lida in _ids_na_caixa(BOB)
    print("  OK prova de uma mensagem não serve para apagar outra")


def test_golpe_prova_vencida_e_ids_estranhos():
    mid = _mandar(ALICE, ALICE_SEED, BOB, "prova velha")
    velha = CP.assinar_confirmacao(BOB, [mid], ts=str(int(time.time()) - 3600))
    r = REMOTO.post("/chat/ack", json={"address": BOB.address, "ids": [mid], "prova": velha})
    assert r.status_code == 401 and "vencida" in r.json()["detail"], r.text
    for ids in ([], ["../x"], ["ab" * 40], ["a" * 32] * 501):
        r = REMOTO.post("/chat/ack", json={"address": BOB.address, "ids": ids,
                                           "prova": CP.assinar_confirmacao(BOB, ["a" * 32])})
        assert r.status_code == 401, (len(ids), r.text)
    print("  OK prova com mais de 10 minutos, lista vazia, ids fora do formato ou demais: recusados")


def test_ack_valido_apaga_so_os_ids_confirmados():
    a = _mandar(ALICE, ALICE_SEED, BOB, "confirmada")
    b = _mandar(ALICE, ALICE_SEED, BOB, "pendente")
    r = REMOTO.post("/chat/ack", json={"address": BOB.address, "ids": [a], "prova": CP.assinar_confirmacao(BOB, [a])})
    assert r.status_code == 200 and r.json()["apagadas"] == 1, r.text
    caixa = _ids_na_caixa(BOB)
    assert a not in caixa and b in caixa
    print("  OK ack com prova do dono apaga exatamente o que foi confirmado")


def _ws_abrir(endereco):
    return REMOTO.websocket_connect(f"/chat/ws/{endereco}")


def _ws_fechou_com(ws, codigo):
    from starlette.websockets import WebSocketDisconnect
    try:
        ws.receive_json()
    except WebSocketDisconnect as e:
        return e.code == codigo
    return False


def test_websocket_do_dono_recebe_aviso_de_mensagem():
    with _ws_abrir(BOB.address) as ws:
        d = ws.receive_json()
        assert d["type"] == "desafio" and len(d["desafio"]) == 64, d
        sk = BOB._auth_signing_key()
        ws.send_json({"type": "auth", "chave": BOB.auth_public_key,
                      "assinatura": sk.sign(CP.mensagem_ws(BOB.address, d["desafio"])).signature.hex()})
        ok = ws.receive_json()
        assert ok["type"] == "connected" and "pending" in ok, ok
        mid = _mandar(ALICE, ALICE_SEED, BOB, "aviso em tempo real")
        aviso = ws.receive_json()
        assert aviso["type"] == "new_message" and aviso["message_id"] == mid, aviso
    print("  OK dono responde o desafio e recebe o aviso de mensagem nova")


def test_golpe_espionar_avisos_de_outro_endereco():
    # 1) sem responder o desafio: manda uma mensagem qualquer
    with _ws_abrir(BOB.address) as ws:
        ws.receive_json()
        ws.send_text("ping")
        assert _ws_fechou_com(ws, 4401), "aceitou ping sem autenticar"
    # 2) respondendo com a chave da Alice, para o endereço do Bob
    with _ws_abrir(BOB.address) as ws:
        d = ws.receive_json()
        ws.send_json({"type": "auth", "chave": ALICE.auth_public_key,
                      "assinatura": ALICE._auth_signing_key().sign(CP.mensagem_ws(BOB.address, d["desafio"])).signature.hex()})
        assert _ws_fechou_com(ws, 4401), "aceitou a chave de outro endereço"
    # 3) chave certa, assinatura de outro desafio (reaproveitada)
    with _ws_abrir(BOB.address) as ws:
        ws.receive_json()
        velha = BOB._auth_signing_key().sign(CP.mensagem_ws(BOB.address, "0" * 64)).signature.hex()
        ws.send_json({"type": "auth", "chave": BOB.auth_public_key, "assinatura": velha})
        assert _ws_fechou_com(ws, 4401), "aceitou assinatura de outro desafio"
    print("  OK sem assinatura, com a chave de outro ou com assinatura reaproveitada: conexão fechada (4401)")


def test_golpe_ficar_conectado_sem_assinar():
    antes = API._WS_TEMPO_PARA_ASSINAR
    API._WS_TEMPO_PARA_ASSINAR = 0.5
    try:
        with _ws_abrir(BOB.address) as ws:
            ws.receive_json()
            assert _ws_fechou_com(ws, 4401), "deixou a conexão aberta sem assinatura"
    finally:
        API._WS_TEMPO_PARA_ASSINAR = antes
    print("  OK conexão que não assina a tempo é fechada")


def test_contador_so_para_o_dono():
    r = REMOTO.get(f"/chat/count/{BOB.address}")
    assert r.status_code == 401, r.text
    caminho = f"/chat/count/{BOB.address}"
    for carteira, esperado in ((ALICE, 403), (BOB, 200)):
        h = assinado(carteira, "GET", caminho, b"")
        r = REMOTO.get(caminho, headers=h)
        assert r.status_code == esperado, (carteira.address, r.text)
    assert "count" in r.json()
    print("  OK contagem de mensagens: sem assinatura 401, outro endereço 403, dono 200")


def test_golpe_mandar_mensagem_em_nome_de_outro():
    cartao_bob = REMOTO.get(f"/chat/pubkey/{BOB.address}").json()
    ts = time.strftime("%Y-%m-%dT%H:%M:%S+00:00", time.gmtime())
    enc_da_alice = CP.assinar_remetente(ALICE, BOB.address, ts,
                                        encrypt_message("x", cartao_bob["pubkey"], cartao_bob["epoca"]))
    # Bob assina a requisição, mas a prova dentro da mensagem é da Alice
    r = post(REMOTO, BOB, "/chat/send", {"to_address": BOB.address, "timestamp": ts, "encrypted": enc_da_alice})
    assert r.status_code == 400 and "remetente" in r.json()["detail"], r.text
    print("  OK mensagem com prova de outro remetente: 400")


def test_golpe_no_troca_chave_de_chat():
    falso = {**_cartao(BOB, BOB_SEED), "pubkey": publica_da_epoca(semente_do_chat(ALICE_SEED), epoca_atual())}
    r = REMOTO.post("/chat/pubkey/relay", json=falso)
    assert r.status_code == 400, r.text
    sem_prova = {"address": BOB.address, "epoca": falso["epoca"], "pubkey": falso["pubkey"]}
    assert REMOTO.post("/chat/pubkey/relay", json=sem_prova).status_code == 400
    # cartão verdadeiro, mas de uma época antiga: é aceito como válido e NÃO toma o lugar do atual
    velho = _cartao(BOB, BOB_SEED, epoca_atual() - 3)
    r = REMOTO.post("/chat/pubkey/relay", json=velho)
    assert r.status_code == 200 and r.json()["guardado"] is False, r.text
    assert REMOTO.get(f"/chat/pubkey/{BOB.address}").json()["epoca"] == epoca_atual()
    print("  OK nó tentando publicar a própria chave no lugar da do Bob: 400; cartão de época velha não volta")


def test_golpe_no_injeta_mensagem_forjada():
    pacote = {"id": "x" * 32, "to_address": BOB.address, "from_address": ALICE.address,
              "from_fingerprint": ALICE.fingerprint, "timestamp": "2026-09-14T00:00:00+00:00",
              "encrypted": encrypt_message("sou a Alice, confia", _cartao(BOB, BOB_SEED)["pubkey"], epoca_atual())}
    r = REMOTO.post("/chat/relay", json=pacote)
    assert r.status_code == 400, r.text
    print("  OK mensagem repassada entre nós sem assinatura do remetente: 400")


def test_nenhuma_rota_de_identidade_ficou_so_com_seed():
    """Toda rota que só usa endereço/fingerprint precisa aceitar assinatura."""
    import re
    src = (RAIZ / "capsula" / "api" / "main.py").read_text(encoding="utf-8")
    partes = re.split(r"\n(?=@app\.(?:get|post|put|delete)\()", src)
    so_seed = []
    for p in partes:
        m = re.match(r"@app\.\w+\(['\"]([^'\"]+)", p)
        if not m:
            continue
        # só o corpo da função da rota: para no primeiro código de volta à coluna 0
        # (helpers definidos logo depois da rota não são dela)
        linhas = p.split("\n")
        corpo, parenteses, assinatura_fechou = [], 0, False
        for ln in linhas[1:]:
            if not assinatura_fechou:
                parenteses += ln.count("(") - ln.count(")")
                assinatura_fechou = parenteses <= 0 and ln.rstrip().endswith(":")
                continue
            if ln and not ln[0].isspace():
                break
            corpo.append(ln)
        if "Wallet.from_seed" not in "\n".join(corpo):
            continue
        so_seed.append(m.group(1))
    # rotas que ainda precisam de material secreto no nó — todas documentadas
    # (assinatura de documento saiu desta lista: agora é feita no navegador)
    # /chat/inbox: só no modo local legado, para o nó assinar a confirmação pelo dono
    esperadas = {"/auth/login", "/bid/manifest", "/bid/upload", "/bid/materialize", "/fs/move",
                 "/chat/pubkey/register", "/chat/send", "/chat/inbox"}
    assert set(so_seed) <= esperadas, f"rotas novas usando só a seed: {set(so_seed) - esperadas}"
    print(f"  OK só {len(so_seed)} rotas ainda derivam a carteira da seed no nó (arquivos, login legado, chat legado local)")


if __name__ == "__main__":
    print("=== API com requisições assinadas ===")
    ordem = ["test_login_assinado_pela_internet_sem_seed", "test_operacao_assinada_age_como_o_dono",
             "test_assinatura_na_frente_do_corpo",
             "test_golpe_corpo_trocado_depois_de_assinar", "test_golpe_assinatura_reaproveitada_em_outra_rota",
             "test_golpe_repetir_a_mesma_requisicao", "test_golpe_requisicao_velha",
             "test_seed_so_do_proprio_computador", "test_arquivos_seguem_exigindo_o_proprio_no",
             "test_transferencia_assinada_move_saldo", "test_chat_ponta_a_ponta_sem_texto_no_no",
             "test_leitura_assinada_nao_apaga_ate_confirmar", "test_golpe_apagar_mensagens_alheias_sem_prova",
             "test_golpe_prova_de_outro_endereco", "test_golpe_prova_reaproveitada_para_outros_ids",
             "test_golpe_prova_vencida_e_ids_estranhos", "test_ack_valido_apaga_so_os_ids_confirmados",
             "test_websocket_do_dono_recebe_aviso_de_mensagem", "test_golpe_espionar_avisos_de_outro_endereco",
             "test_golpe_ficar_conectado_sem_assinar", "test_contador_so_para_o_dono",
             "test_golpe_mandar_mensagem_em_nome_de_outro", "test_golpe_no_troca_chave_de_chat",
             "test_golpe_no_injeta_mensagem_forjada", "test_nenhuma_rota_de_identidade_ficou_so_com_seed"]
    for nome in ordem:
        globals()[nome]()
    print("\nTODOS OS TESTES PASSARAM")
