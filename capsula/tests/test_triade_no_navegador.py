"""A carteira do site é a tríade: o navegador (frontend/chaves.js) e o Python fazem a mesma conta.

tests/vetores_triade_rede.json é o que uma implementação nova (o app) usa para saber se acertou:
das 24 palavras ao centro, ao endereço e à assinatura, byte a byte.
"""
import hashlib
import json
import shutil
import subprocess
import sys
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAIZ))

from mnemonic import Mnemonic  # noqa: E402

from capsula.auth import requisicao_assinada as RA  # noqa: E402
from capsula.crypto import chat_provas as CP  # noqa: E402
from capsula.crypto import triade as T  # noqa: E402
from capsula.crypto.assinatura_dono import eh_triade  # noqa: E402
from capsula.crypto.chat_crypto import decrypt_message, epoca_atual, publica_da_epoca, semente_do_chat  # noqa: E402
from capsula.wallet.capsula_wallet import Wallet  # noqa: E402

AQUI = Path(__file__).parent
NODE = shutil.which("node")
VETORES = json.loads((AQUI / "vetores_triade_rede.json").read_text(encoding="utf-8"))["casos"]
ALICE = "camera current regret cable negative control erode movie sponsor large roast regular"
BOB = "abandon abandon abandon abandon abandon abandon abandon abandon abandon abandon abandon about"


def _seed(frase, senha=""):
    return Mnemonic("english").to_seed(frase, senha)


def _js(*passos):
    r = subprocess.run([NODE, str(AQUI / "chaves_harness.mjs")], input=json.dumps(list(passos)),
                       capture_output=True, text=True, encoding="utf-8", timeout=180)
    assert r.stdout, r.stderr
    return json.loads(r.stdout)


def test_python_refaz_os_vetores():
    for c in VETORES:
        seed = _seed(c["palavras"], c["senha_extra"])
        f = T.criar_da_seed(seed)
        assert seed.hex() == c["seed"] and [p.hex() for p in T.pontas_da_seed(seed)] == c["pontas"]
        assert (f.ident.hex(), f.centro.hex(), f.endereco, f.texto()) == (c["ident"], c["centro"], c["endereco"], c["ficha"])
        s = T.assinar_da_seed(seed, bytes.fromhex(c["mensagem_hex"]))
        assert hashlib.sha256(s).hexdigest() == c["assinatura_sha256"] and len(s) == c["assinatura_tamanho"]
        assert Wallet.from_seed(c["palavras"], passphrase=c["senha_extra"]).address == c["endereco_antigo"]
    print(f"  OK Python refaz os {len(VETORES)} vetores: pontas, ident, centro, endereço, ficha e assinatura")


def test_navegador_bate_com_os_vetores():
    if NODE is None:
        print("  PULADO: node não instalado")
        return
    r = subprocess.run([NODE, str(AQUI / "vetores_triade_harness.mjs")], capture_output=True, text=True,
                       encoding="utf-8", timeout=180)
    assert r.stdout, r.stderr
    saida = json.loads(r.stdout)
    assert saida == {"casos": len(VETORES), "erros": []}, saida
    print("  OK navegador: mesmo centro, mesmo endereço e a mesma assinatura, byte a byte; endereço antigo igual")


def test_pedido_e_transacao_da_triade_do_navegador_conferem_no_servidor():
    if NODE is None:
        return
    from capsula.consenso import autorizacao as A

    alice = T.criar_da_seed(_seed(ALICE))
    bob = T.criar_da_seed(_seed(BOB)).endereco
    corpo = json.dumps({"to": bob, "amount": 2.5, "token": "CEDUCOIN"})
    tx = {"para": bob, "valor": A.para_micro(2.5), "token": "CEDUCOIN"}
    r = _js({"op": "pedido", "frase": ALICE, "metodo": "POST", "caminho": "/token/transfer", "corpo": corpo,
             "tx": tx, "triade": True})[0]
    assert r["ok"], r
    h = {k.lower(): v for k, v in r["headers"].items()}
    viaja = bytes.fromhex(r["viaja"])
    n1 = int.from_bytes(viaja[:4], "big"); a = viaja[4:4 + n1]
    n2 = int.from_bytes(viaja[4 + n1:8 + n1], "big"); a_tx = viaja[8 + n1:8 + n1 + n2]
    assert viaja[8 + n1 + n2:] == corpo.encode() and eh_triade(a) and eh_triade(a_tx)
    assert h["x-capsula-chave"] == alice.centro.hex()

    ident = RA.verificar("POST", "/token/transfer", h, corpo.encode(), nonces=RA.Nonces(), assinatura=a)
    assert ident.address == alice.endereco != Wallet.from_seed(ALICE).address
    try:
        RA.verificar("POST", "/token/transfer", h, corpo.replace("2.5", "9.5").encode(), nonces=RA.Nonces(), assinatura=a)
        raise AssertionError("aceitou com o corpo trocado")
    except RA.ErroAssinatura:
        pass

    prova = {"chave": ident.chave_publica, "nonce": h["x-capsula-nonce"]}
    completa = {"de": ident.address, "nonce": prova["nonce"], "chave": prova["chave"],
                **json.loads(h["x-capsula-tx"]), "assinatura": a_tx.hex()}
    ok, motivo = A.conferir_tx(completa, prova)
    assert ok, motivo
    for campo, valor in [("valor", 250000001), ("para", alice.endereco), ("token", "OUTRO")]:
        assert not A.conferir_tx({**completa, campo: valor}, prova)[0], f"aceitou com {campo} trocado"
    print("  OK pedido e transação assinados pela tríade no navegador conferem no servidor e nas regras do consenso")


def test_chat_da_triade_nos_dois_sentidos():
    if NODE is None:
        return
    alice = T.criar_da_seed(_seed(ALICE))
    bob_seed = _seed(BOB)
    bob = T.criar_da_seed(bob_seed)

    # cartão feito no navegador (tríade) confere no Python; a chave de trancar é a de sempre
    cartao = _js({"op": "cartao", "frase": ALICE, "triade": True})[0]["cartao"]
    assert cartao["address"] == alice.endereco and cartao["chave"] == alice.centro.hex()
    assert cartao["pubkey"] == publica_da_epoca(semente_do_chat(ALICE), epoca_atual())
    assert CP.cartao_valido(cartao) and not CP.cartao_valido({**cartao, "address": bob.endereco})

    # cartão de tríade assinado no Python confere no navegador; trocado, não
    epoca = epoca_atual()
    pub = publica_da_epoca(semente_do_chat(BOB), epoca)
    dados = CP.mensagem_cartao(bob.endereco, epoca, pub)
    py = {"address": bob.endereco, "epoca": epoca, "pubkey": pub, "chave": bob.centro.hex(),
          "assinatura": T.assinar_da_seed(bob_seed, dados).hex()}
    assert CP.cartao_valido(py)
    falso = {**py, "pubkey": cartao["pubkey"]}
    res = _js({"op": "cartaoValido", "cartao": py}, {"op": "cartaoValido", "cartao": falso})
    assert [x["valido"] for x in res] == [True, False], res

    # mensagem do navegador (tríade) para o Bob: abre no Python e o remetente confere
    r = _js({"op": "cifrar", "frase": ALICE, "cartao": py, "texto": "oi Bob ✓", "triade": True})[0]
    assert r["ok"], r
    assert decrypt_message(r["encrypted"], semente_do_chat(BOB)) == "oi Bob ✓"
    assert CP.remetente_valido(alice.endereco, bob.endereco, r["timestamp"], r["encrypted"])
    assert not CP.remetente_valido(bob.endereco, bob.endereco, r["timestamp"], r["encrypted"])
    print("  OK chat com carteiras em tríade: cartão e remetente conferem nos dois lados; cartão trocado é recusado")


if __name__ == "__main__":
    for nome, f in list(globals().items()):
        if nome.startswith("test_") and callable(f):
            print(nome)
            f()
