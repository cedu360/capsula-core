"""O navegador e o Python derivam as MESMAS chaves e falam o mesmo protocolo.

frontend/chaves.js reimplementa, com o WebCrypto do navegador, o que o servidor
faz em Python. Se os dois divergirem num único bit, a mesma seed dá dois
endereços diferentes — e a pessoa "perde" a conta. Por isso cada derivação e
cada formato assinado é conferido aqui, rodando o arquivo real no Node.
"""

import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAIZ))
os.environ.setdefault("CAPSULA_HOME", tempfile.mkdtemp(prefix="capsula_chaves_"))

from mnemonic import Mnemonic  # noqa: E402

from capsula.auth import requisicao_assinada as RA  # noqa: E402
from capsula.crypto import chat_provas as CP  # noqa: E402
from capsula.crypto.chat_crypto import decrypt_message, encrypt_message, epoca_atual, publica_da_epoca, semente_do_chat  # noqa: E402
from capsula.wallet.capsula_wallet import Wallet  # noqa: E402
from capsula.wallet.endereco import endereco_de_chave  # noqa: E402

HARNESS = Path(__file__).with_name("chaves_harness.mjs")
NODE = shutil.which("node")

EPOCA = 2976      # uma época qualquer, fixa, para comparar as duas linguagens


def _pub(frase, epoca=None):
    return publica_da_epoca(semente_do_chat(frase), epoca_atual() if epoca is None else epoca)


def _cartao(carteira, frase, epoca=None):
    epoca = epoca_atual() if epoca is None else epoca
    return CP.assinar_cartao(carteira, epoca, _pub(frase, epoca))


ALICE = "camera current regret cable negative control erode movie sponsor large roast regular"
BOB = "abandon abandon abandon abandon abandon abandon abandon abandon abandon abandon abandon about"


def js(*passos):
    r = subprocess.run([NODE, str(HARNESS)], input=json.dumps(list(passos)), capture_output=True,
                       text=True, encoding="utf-8", timeout=120)
    assert r.stdout, r.stderr
    return json.loads(r.stdout)


def _sem_node():
    if NODE is None:
        print("  PULADO: node não instalado")
        return True
    return False


def test_mesmo_endereco_no_navegador_e_no_python():
    if _sem_node():
        return
    casos = [(ALICE, ""), (BOB, ""), (BOB, "senha extra"), (ALICE, "Café çã")]   # acento: NFKD
    res = js(*[{"op": "abrir", "frase": f, "senha": s, "epoca": EPOCA} for f, s in casos])
    for (frase, senha), r in zip(casos, res):
        w = Wallet.from_seed(frase, passphrase=senha)
        assert r["ok"], r
        assert (r["endereco"], r["fingerprint"], r["chave"]) == (w.address, w.fingerprint, w.auth_public_key), (frase, senha, r)
        assert r["chat"] == publica_da_epoca(semente_do_chat(frase, senha), EPOCA)
    print(f"  OK 4 carteiras (com senha extra e acento): endereço, chave e chave de trancar da época iguais")


def test_seed_bip39_igual():
    if _sem_node():
        return
    r = js({"op": "seed", "frase": BOB, "senha": "TREZOR"})[0]
    # vetor oficial do BIP-39 (Trezor): "abandon ... about" + senha "TREZOR"
    assert r["seed"].startswith("c55257c360c07c72029aebc1b53c05ed0362ada38ead3e3e9efa3708e5349553"), r
    assert r["seed"] == Mnemonic("english").to_seed(BOB, "TREZOR").hex()
    print("  OK seed BIP-39 bate com o vetor oficial de teste")


def test_validar_e_gerar_seed():
    if _sem_node():
        return
    trocada = ALICE.rsplit(" ", 1)[0] + " regret"          # última palavra errada: checksum falha
    r = js({"op": "validar", "frase": ALICE}, {"op": "validar", "frase": trocada},
           {"op": "validar", "frase": ALICE.replace("camera", "camerax")},
           {"op": "validar", "frase": "  CAMERA current  regret cable negative control erode movie sponsor large roast regular "},
           *[{"op": "gerar"} for _ in range(20)])
    assert r[0]["valida"] is True and r[1]["valida"] is False and r[2]["valida"] is False
    assert r[3]["valida"] is True, "maiúsculas e espaços extras deveriam ser aceitos"
    m = Mnemonic("english")
    geradas = [x["frase"] for x in r[4:]]
    assert len(set(geradas)) == 20
    assert all(len(g.split()) == 24 and m.check(g) for g in geradas)
    print("  OK validação BIP-39 igual ao Python; 20 seeds geradas no navegador são válidas e distintas")


def pedido_js(frase, caminho, corpo, tx=None, metodo="POST"):
    """O pedido que o navegador monta: (cabeçalhos, assinatura, assinatura da transação, corpo de verdade)."""
    p = {"op": "pedido", "frase": frase, "metodo": metodo, "caminho": caminho, "corpo": corpo}
    if tx:
        p["tx"] = tx
    r = js(p)[0]
    h = {k.lower(): v for k, v in r["headers"].items()}
    a, a_tx, de_verdade = RA.desembrulhar(bytes.fromhex(r["viaja"]))
    return h, a, a_tx, de_verdade


def test_requisicao_assinada_no_navegador_confere_no_servidor():
    if _sem_node():
        return
    corpo = json.dumps({"to": "CAPSx", "amount": 10.5, "nota": "pão"}, ensure_ascii=False)
    h, a, _, de_verdade = pedido_js(ALICE, "/token/transfer?x=1", corpo)
    assert h["x-capsula-assinatura"] == "corpo" and de_verdade == corpo.encode("utf-8")
    ident = RA.verificar("POST", "/token/transfer?x=1", h, corpo.encode("utf-8"), nonces=RA.Nonces(), assinatura=a)
    assert ident.address == Wallet.from_seed(ALICE).address

    for metodo, caminho, dados, motivo in [
        ("POST", "/token/transfer?x=1", corpo.replace("10.5", "99.5").encode(), "corpo trocado"),
        ("POST", "/token/transfer?x=2", corpo.encode(), "query trocada"),
        ("POST", "/escrow/criar?x=1", corpo.encode(), "rota trocada"),
        ("PUT", "/token/transfer?x=1", corpo.encode(), "método trocado"),
    ]:
        try:
            RA.verificar(metodo, caminho, h, dados, nonces=RA.Nonces(), assinatura=a)
            raise AssertionError(f"aceitou com {motivo}")
        except RA.ErroAssinatura:
            pass

    nonces = RA.Nonces()
    RA.verificar("POST", "/token/transfer?x=1", h, corpo.encode(), nonces=nonces, assinatura=a)
    try:
        RA.verificar("POST", "/token/transfer?x=1", h, corpo.encode(), nonces=nonces, assinatura=a)
        raise AssertionError("aceitou a mesma requisição duas vezes")
    except RA.ErroAssinatura as e:
        assert "repetida" in str(e)

    try:
        RA.verificar("POST", "/token/transfer?x=1", h, corpo.encode(), nonces=RA.Nonces(),
                     agora=int(h["x-capsula-ts"]) + 301, assinatura=a)
        raise AssertionError("aceitou requisição velha")
    except RA.ErroAssinatura as e:
        assert "janela" in str(e)
    print("  OK assinatura do navegador aceita; corpo/rota/query/método trocados, repetição e atraso recusados")


def test_transacao_assinada_no_navegador_confere_nas_regras_do_consenso():
    """O débito que o navegador assina é o que as regras conferem em todo nó."""
    if _sem_node():
        return
    from capsula.consenso import autorizacao as A

    bob = Wallet.from_seed(BOB).address
    corpo = json.dumps({"to": bob, "amount": 2.5, "token": "CEDUCOIN"})
    tx = {"para": bob, "valor": A.para_micro(2.5), "token": "CEDUCOIN"}
    h, a, a_tx, _ = pedido_js(ALICE, "/token/transfer", corpo, tx)
    ident = RA.verificar("POST", "/token/transfer", h, corpo.encode(), nonces=RA.Nonces(), assinatura=a)
    assinada = {**json.loads(h["x-capsula-tx"]), "assinatura": a_tx.hex()}
    assert "assinatura" not in json.loads(h["x-capsula-tx"]), "a assinatura da transação viaja no corpo, não no cabeçalho"
    prova = {"chave": ident.chave_publica, "nonce": h["x-capsula-nonce"]}
    completa = {"de": ident.address, "nonce": prova["nonce"], "chave": prova["chave"], **assinada}
    ok, motivo = A.conferir_tx(completa, prova)
    assert ok, motivo
    assert completa["valor"] == 250000000 and completa["para"] == bob

    # mexer no valor, no destino ou no nonce derruba a assinatura
    for campo, valor in [("valor", 250000001), ("para", Wallet.from_seed(ALICE).address), ("token", "OUTRO")]:
        ruim = {**completa, campo: valor}
        assert not A.conferir_tx(ruim, prova)[0], f"aceitou com {campo} trocado"
    assert not A.conferir_tx(completa, {**prova, "nonce": "0" * 32})[0], "aceitou com outro nonce"
    print("  OK transação assinada no navegador confere no Python; valor, destino e nonce são intocáveis")


def test_golpe_chave_de_outro_endereco():
    if _sem_node():
        return
    # atacante assina com a chave dele; não há como fazer o nó achar que é a Alice
    h, a, _, _ = pedido_js(BOB, "/token/transfer", "{}")
    ident = RA.verificar("POST", "/token/transfer", h, b"{}", nonces=RA.Nonces(), assinatura=a)
    assert ident.address != Wallet.from_seed(ALICE).address
    assert ident.address == endereco_de_chave(h["x-capsula-chave"])[0]
    print("  OK quem assina é quem aparece: o endereço sai da chave, não de um campo que se possa preencher")


def test_cartao_de_chat_nos_dois_sentidos():
    if _sem_node():
        return
    r = js({"op": "cartao", "frase": ALICE})[0]
    assert CP.cartao_valido(r["cartao"])

    assert r["cartao"]["epoca"] == epoca_atual() and r["cartao"]["pubkey"] == _pub(ALICE)

    py = _cartao(Wallet.from_seed(BOB), BOB)
    falso = {**py, "pubkey": _pub(ALICE)}                                   # nó troca a chave
    outro_dono = {**r["cartao"], "address": Wallet.from_seed(BOB).address}
    outra_epoca = {**py, "epoca": py["epoca"] + 1}                          # chave de uma época dita de outra
    antigo = {"address": py["address"], "pubkey": "ab" * 32, "chave": py["chave"], "assinatura": py["assinatura"]}
    res = js({"op": "cartaoValido", "cartao": py}, {"op": "cartaoValido", "cartao": falso},
             {"op": "cartaoValido", "cartao": outro_dono}, {"op": "cartaoValido", "cartao": outra_epoca},
             {"op": "cartaoValido", "cartao": antigo})
    assert [x["valido"] for x in res] == [True, False, False, False, False], res
    assert not any(CP.cartao_valido(c) for c in (falso, outro_dono, outra_epoca, antigo))
    velho = _cartao(Wallet.from_seed(BOB), BOB, py["epoca"] - 3)
    assert CP.cartao_valido(velho) and not CP.cartao_substitui(velho, py) and CP.cartao_substitui(py, velho)
    print("  OK cartão de chat confere nos dois lados; chave trocada, época trocada e formato antigo são recusados;"
          " cartão de época velha não toma o lugar do novo")


def test_mensagem_do_navegador_abre_no_python_e_vice_versa():
    if _sem_node():
        return
    alice, bob = Wallet.from_seed(ALICE), Wallet.from_seed(BOB)
    cartao_bob = _cartao(bob, BOB)

    # navegador (Alice) -> Python (Bob)
    r = js({"op": "cifrar", "frase": ALICE, "cartao": cartao_bob, "texto": "oi Bob, tudo certo? ✓ çã"})[0]
    assert r["ok"], r
    assert r["encrypted"]["epoca"] == cartao_bob["epoca"] and len(r["encrypted"]["token"]) == CP.TOKEN_HEX
    assert decrypt_message(r["encrypted"], semente_do_chat(BOB)) == "oi Bob, tudo certo? ✓ çã"
    assert CP.cifrado_bem_formado(r["encrypted"])[0]
    assert CP.remetente_valido(alice.address, bob.address, r["timestamp"], r["encrypted"])

    # Python (Bob) -> navegador (Alice)
    ts = "2026-09-14T22:00:00+00:00"
    enc = CP.assinar_remetente(bob, alice.address, ts, encrypt_message("resposta do Bob", _pub(ALICE, EPOCA), EPOCA))
    mexida = {**enc, "token": enc["token"][:100] + ("0" if enc["token"][100] != "0" else "1") + enc["token"][101:]}
    forjada = {**enc}                                            # nó diz que foi a Alice que mandou
    res = js({"op": "decifrar", "frase": ALICE,
              "msg": {"from_address": bob.address, "timestamp": ts, "encrypted": enc}},
             {"op": "decifrar", "frase": ALICE,
              "msg": {"from_address": "CAPSinventado00000000", "timestamp": ts, "encrypted": forjada}},
             {"op": "decifrar", "frase": ALICE,
              "msg": {"from_address": bob.address, "timestamp": "2026-09-14T22:00:01+00:00", "encrypted": enc}},
             {"op": "decifrar", "frase": ALICE,
              "msg": {"from_address": bob.address, "timestamp": ts, "encrypted": mexida}},
             {"op": "decifrar", "frase": ALICE,
              "msg": {"from_address": bob.address, "timestamp": ts, "encrypted": {**enc, "epoca": EPOCA + 1}}})
    assert res[0]["texto"] == "resposta do Bob" and res[0]["verificado"] is True, res[0]
    assert res[1]["verificado"] is False, "remetente inventado pelo nó passou como verificado"
    assert res[2]["verificado"] is False, "horário alterado passou como verificado"
    assert not res[3]["ok"], "pacote mexido abriu"
    assert not res[4]["ok"], "abriu com a matriz de outra época"
    print("  OK chat navegador<->Python nos dois sentidos; remetente ou horário forjados não verificam;"
          " pacote mexido ou época errada não abrem")


def test_navegador_recusa_cifrar_para_cartao_falso():
    if _sem_node():
        return
    bob = Wallet.from_seed(BOB)
    falso = {**_cartao(bob, BOB), "pubkey": _pub(ALICE)}
    r = js({"op": "cifrar", "frase": ALICE, "cartao": falso, "texto": "segredo"})[0]
    assert not r["ok"] and "prova válida" in r["erro"], r
    futuro = _cartao(bob, BOB, epoca_atual() + 5)
    r = js({"op": "cifrar", "frase": ALICE, "cartao": futuro, "texto": "segredo"})[0]
    assert not r["ok"] and "ainda não chegou" in r["erro"], r
    print("  OK navegador não cifra para uma chave de chat que o nó trocou, nem para uma época que ainda não chegou")


def test_assinatura_de_documento_nos_dois_sentidos():
    if _sem_node():
        return
    import hashlib
    from capsula.crypto import assinatura_documento as AD
    alice, bob = Wallet.from_seed(ALICE), Wallet.from_seed(BOB)
    doc = {"merkle_root": hashlib.sha256(b"m").hexdigest(), "file_hash": hashlib.sha256(b"f").hexdigest(),
           "dono_fingerprint": bob.fingerprint, "bid": 7}

    # navegador assina -> Python confere
    r = js({"op": "assinarDocumento", "frase": ALICE, "doc": {**doc, "papel": "cliente"}})[0]
    assert r["ok"], r
    entrada = {"formato": AD.FORMATO, "fingerprint": r["fingerprint"], "address": r["endereco"],
               "role": "cliente", "signature": r["assinatura"], "public_key": r["chave"]}
    campos = {k: doc[k] for k in ("merkle_root", "file_hash", "dono_fingerprint", "bid")}
    assert AD.conferir(entrada, **campos)["valida"]
    assert not AD.conferir({**entrada, "role": "advogado"}, **campos)["valida"]
    assert not AD.conferir(entrada, **{**campos, "bid": 8})["valida"]

    # Python assina -> navegador confere; e recusa as mesmas trocas
    py = {"formato": AD.FORMATO, "fingerprint": bob.fingerprint, "address": bob.address, "role": "advogado",
          "public_key": bob.auth_public_key,
          "signature": AD.assinar_com_carteira(bob, papel="advogado", **campos)}
    res = js({"op": "documentoValido", "entrada": py, "doc": doc},
             {"op": "documentoValido", "entrada": {**py, "role": "cliente"}, "doc": doc},
             {"op": "documentoValido", "entrada": {**py, "address": alice.address}, "doc": doc},
             {"op": "documentoValido", "entrada": py, "doc": {**doc, "file_hash": hashlib.sha256(b"outro").hexdigest()}},
             {"op": "documentoValido", "entrada": {k: v for k, v in py.items() if k != "formato"}, "doc": doc})
    assert [x["valida"] for x in res] == [True, False, False, False, False], res
    print("  OK assinatura de documento: navegador e Python conferem um ao outro; papel, dono, conteúdo e formato trocados falham")


def test_navegador_nao_assina_documento_que_nao_e_documento():
    if _sem_node():
        return
    import hashlib
    base = {"merkle_root": hashlib.sha256(b"m").hexdigest(), "file_hash": hashlib.sha256(b"f").hexdigest(),
            "dono_fingerprint": "0123abcd", "bid": 1, "papel": "cliente"}
    ataques = [
        {**base, "merkle_root": "capsula-req-v1\nPOST\n/token/transfer"},   # requisição disfarçada
        {**base, "file_hash": "x" * 64},
        {**base, "papel": "cliente\nadvogado"},
        {**base, "bid": -1},
        {**base, "dono_fingerprint": "../../"},
    ]
    res = js(*[{"op": "assinarDocumento", "frase": ALICE, "doc": d} for d in ataques])
    assert all(not r["ok"] for r in res), res
    print("  OK navegador se recusa a assinar um 'documento' cujos campos não são de documento")


def test_confirmacao_de_leitura_do_navegador_confere_no_python():
    if _sem_node():
        return
    ids = ["b" * 32, "a" * 32, "b" * 32]          # repetido e fora de ordem: normaliza igual
    r = js({"op": "confirmarChat", "frase": BOB, "ids": ids},
           {"op": "confirmarChat", "frase": BOB, "ids": ["../x"]},
           {"op": "confirmarChat", "frase": BOB, "ids": []})[0:3]
    assert r[0]["ok"] and r[0]["ids"] == ["a" * 32, "b" * 32], r[0]
    bob = Wallet.from_seed(BOB)
    assert CP.confirmacao_valida(bob.address, ids, r[0]["prova"])[0]
    assert CP.confirmacao_valida(bob.address, ["a" * 32, "b" * 32], r[0]["prova"])[0]
    assert not CP.confirmacao_valida(bob.address, ["a" * 32], r[0]["prova"])[0]
    assert not CP.confirmacao_valida(Wallet.from_seed(ALICE).address, ids, r[0]["prova"])[0]
    assert not r[1]["ok"] and not r[2]["ok"]
    print("  OK confirmação de leitura assinada no navegador confere no Python; outros ids ou endereço, não")


def test_desafio_do_websocket_respondido_no_navegador():
    if _sem_node():
        return
    desafio = "ab" * 32
    r = js({"op": "desafioChat", "frase": BOB, "desafio": desafio},
           {"op": "desafioChat", "frase": BOB, "desafio": "capsula-req-v1\nPOST\n/token/transfer"},
           {"op": "desafioChat", "frase": BOB, "desafio": "AB" * 32})
    assert r[0]["ok"], r[0]
    bob, alice = Wallet.from_seed(BOB), Wallet.from_seed(ALICE)
    resp = r[0]["resposta"]
    assert CP.ws_valido(bob.address, desafio, resp["chave"], resp["assinatura"])
    assert not CP.ws_valido(bob.address, "cd" * 32, resp["chave"], resp["assinatura"])
    assert not CP.ws_valido(alice.address, desafio, resp["chave"], resp["assinatura"])
    assert not r[1]["ok"] and not r[2]["ok"], "assinou um desafio que não é 64 hex"
    print("  OK desafio do WebSocket assinado no navegador confere no Python; desafio disfarçado é recusado")


if __name__ == "__main__":
    print("=== chaves: navegador x Python ===")
    for nome, fn in sorted(globals().items()):
        if nome.startswith("test_") and callable(fn):
            fn()
    print("\nTODOS OS TESTES PASSARAM")
