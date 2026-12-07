"""Assinatura de documento: feita no navegador, conferível por qualquer um.

Cobre o fluxo (dono assina, gera link, outra pessoa assina, contrato sela) e,
principalmente, o que antes passava:
  - a seed de quem assina ia para o nó do dono do documento;
  - uma entrada escrita à mão no manifesto contava como assinatura válida;
  - o mesmo endereço assinava como advogado e cliente e selava sozinho;
e o que a assinatura nova precisa barrar: trocar o papel, mover a assinatura
para outro documento, e usar o "documento" para obter a assinatura de outra coisa.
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

_TMP = Path(tempfile.mkdtemp(prefix="capsula_doc_"))
os.environ.update({
    "CAPSULA_HOME": str(_TMP / "home"), "CAPSULA_LEDGER_DIR": str(_TMP / "ledger"),
    "CAPSULA_SHARDS_DIR": str(_TMP / "shards"), "CAPSULA_SYNC": "0", "CAPSULA_SPAM_ENABLED": "0",
    "CAPSULA_SELF_URL": "https://no.exemplo.com",
})

from fastapi.testclient import TestClient  # noqa: E402

import capsula.api.main as API  # noqa: E402
from capsula.auth import requisicao_assinada as RA  # noqa: E402
from capsula.crypto import assinatura_documento as AD  # noqa: E402
from capsula.wallet.capsula_wallet import Wallet  # noqa: E402

DONO = Wallet.from_seed("camera current regret cable negative control erode movie sponsor large roast regular")
CLIENTE = Wallet.from_seed("abandon abandon abandon abandon abandon abandon abandon abandon abandon abandon abandon about")
ADVOGADO = Wallet.from_seed("zoo zoo zoo zoo zoo zoo zoo zoo zoo zoo zoo wrong")
REMOTO = TestClient(API.app, client=("200.100.50.25", 5555))
LOCAL = TestClient(API.app)

_bid = 0


def novo_documento(dono=DONO, **extra) -> tuple[int, dict]:
    global _bid
    _bid += 1
    conteudo = f"contrato de prestação de serviços nº {_bid}".encode()
    manifest = {"filename": f"contrato{_bid}.txt", "access_mode": "public", "owner": dono.address,
                "file_hash": hashlib.sha256(conteudo).hexdigest(),
                "merkle_root": hashlib.sha256(b"shards" + conteudo).hexdigest(), "signatures": [], **extra}
    pasta = Path(os.environ["CAPSULA_SHARDS_DIR"]) / f"wallet_{dono.fingerprint}" / f"bid_{_bid:06d}"
    pasta.mkdir(parents=True, exist_ok=True)
    (pasta / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
    return _bid, manifest


def ler_manifesto(bid, dono=DONO):
    p = Path(os.environ["CAPSULA_SHARDS_DIR"]) / f"wallet_{dono.fingerprint}" / f"bid_{bid:06d}" / "manifest.json"
    return json.loads(p.read_text(encoding="utf-8"))


def post(carteira, caminho, dados, cliente=None):
    corpo = json.dumps(dados).encode()
    ts, nonce = str(int(time.time())), secrets.token_hex(16)
    assinatura = carteira._auth_signing_key().sign(RA.mensagem("POST", caminho, ts, nonce, corpo)).signature.hex()
    return (cliente or REMOTO).post(caminho, content=corpo, headers={
        "X-Capsula-Chave": carteira.auth_public_key, "X-Capsula-Ts": ts, "X-Capsula-Nonce": nonce,
        "X-Capsula-Assinatura": assinatura, "Content-Type": "application/json"})


def assinar(carteira, manifest, papel, bid, dono=DONO):
    """O que o navegador faz: assina a mensagem do documento com a chave do endereço."""
    return AD.assinar_com_carteira(carteira, merkle_root=manifest["merkle_root"], file_hash=manifest["file_hash"],
                                   papel=papel, dono_fingerprint=dono.fingerprint, bid=bid)


def link(bid, papel="cliente"):
    r = post(DONO, "/sign/link", {"bid": bid, "role": papel})
    assert r.status_code == 200, r.text
    return r.json()


# ---------------------------------------------------------------------------

def test_fluxo_completo_ate_selar():
    bid, m = novo_documento()
    j = link(bid, "cliente")
    assert j["sign_url"] == f"https://no.exemplo.com/#assinar={j['token']}", j
    assert j["aviso"] is None and j["papel"] == "cliente"

    r = post(CLIENTE, f"/sign/by-token?token={j['token']}", {"role": "cliente", "assinatura": assinar(CLIENTE, m, "cliente", bid)})
    assert r.status_code == 200 and r.json()["contract_status"] == "pending", r.text

    j2 = link(bid, "advogado")
    r = post(ADVOGADO, f"/sign/by-token?token={j2['token']}", {"role": "advogado", "assinatura": assinar(ADVOGADO, m, "advogado", bid)})
    assert r.status_code == 200 and r.json()["contract_status"] == "sealed", r.text

    st = LOCAL.get(f"/contract/status?fingerprint={DONO.fingerprint}&bid={bid}").json()
    assert st["status"] == "valid" and sorted(st["roles_signed"]) == ["advogado", "cliente"], st
    prova = LOCAL.get(f"/contract/proof?fingerprint={DONO.fingerprint}&bid={bid}").json()
    assert all(s["conferencia"]["valida"] for s in prova["signatures"]), prova
    print("  OK link na interface verificada -> cliente e advogado assinam no navegador -> contrato selado e conferível")


def test_link_de_uso_unico():
    bid, m = novo_documento()
    t = link(bid)["token"]
    assert post(CLIENTE, f"/sign/by-token?token={t}", {"role": "cliente", "assinatura": assinar(CLIENTE, m, "cliente", bid)}).status_code == 200
    r = post(ADVOGADO, f"/sign/by-token?token={t}", {"role": "advogado", "assinatura": assinar(ADVOGADO, m, "advogado", bid)})
    assert r.status_code == 404, r.text
    print("  OK link já usado não serve para uma segunda assinatura")


def test_dono_assina_direto_no_navegador():
    bid, m = novo_documento()
    r = post(DONO, "/sign/merkle", {"bid": bid, "role": "advogado", "assinatura": assinar(DONO, m, "advogado", bid)})
    assert r.status_code == 200, r.text
    e = ler_manifesto(bid)["signatures"][0]
    assert e["formato"] == AD.FORMATO and e["address"] == DONO.address and e["method"] == "direct"
    print("  OK dono assina o próprio documento sem mandar a seed")


def test_golpe_mesmo_endereco_nos_dois_papeis():
    bid, m = novo_documento()
    assert post(DONO, "/sign/merkle", {"bid": bid, "role": "advogado", "assinatura": assinar(DONO, m, "advogado", bid)}).status_code == 200
    r = post(DONO, "/sign/merkle", {"bid": bid, "role": "cliente", "assinatura": assinar(DONO, m, "cliente", bid)})
    assert r.status_code == 400 and "já assinou" in r.json()["detail"], r.text
    assert ler_manifesto(bid).get("contract_status") != "sealed"
    print("  OK o mesmo endereço não assina como advogado E cliente (antes selava sozinho)")


def test_golpe_trocar_o_papel_depois():
    bid, m = novo_documento()
    t = link(bid, "cliente")["token"]
    # pede outro papel no corpo
    r = post(CLIENTE, f"/sign/by-token?token={t}", {"role": "advogado", "assinatura": assinar(CLIENTE, m, "advogado", bid)})
    assert r.status_code == 400 and "este link é para assinar como cliente" in r.json()["detail"], r.text
    # não pede, mas assina como advogado: a assinatura não confere com o papel do link
    r = post(CLIENTE, f"/sign/by-token?token={t}", {"assinatura": assinar(CLIENTE, m, "advogado", bid)})
    assert r.status_code == 400 and "não confere" in r.json()["detail"], r.text
    print("  OK link de cliente não aceita assinatura como advogado, nem pedindo nem assinando com outro papel")


def test_link_fixa_o_papel():
    bid, m = novo_documento()
    t = link(bid, "advogado")["token"]
    assert LOCAL.get("/sign/resolve", params={"token": t}).json()["papel"] == "advogado"
    # a tentativa recusada não gasta o link
    r = post(ADVOGADO, f"/sign/by-token?token={t}", {"role": "cliente", "assinatura": assinar(ADVOGADO, m, "cliente", bid)})
    assert r.status_code == 400, r.text
    r = post(ADVOGADO, f"/sign/by-token?token={t}", {"assinatura": assinar(ADVOGADO, m, "advogado", bid)})
    assert r.status_code == 200 and r.json()["role"] == "advogado", r.text
    assert ler_manifesto(bid)["signatures"][0]["role"] == "advogado"
    print("  OK o papel sai do link gravado no nó; quem assina não escolhe")


def test_nao_gera_link_para_papel_ja_assinado():
    bid, m = novo_documento()
    t = link(bid, "cliente")["token"]
    assert post(CLIENTE, f"/sign/by-token?token={t}", {"assinatura": assinar(CLIENTE, m, "cliente", bid)}).status_code == 200
    r = post(DONO, "/sign/link", {"bid": bid, "role": "cliente"})
    assert r.status_code == 400 and "já foi assinado" in r.json()["detail"], r.text
    assert link(bid, "advogado")["papel"] == "advogado"
    print("  OK não gera link para um papel obrigatório que já foi assinado")


def test_papel_invalido_no_link():
    bid, _ = novo_documento()
    for papel in ("", "cliente\nadvogado", "../x", "a" * 41, "1cliente"):
        r = post(DONO, "/sign/link", {"bid": bid, "role": papel})
        assert r.status_code == 400, (papel, r.text)
    # maiúsculas e espaços são normalizados, não recusados
    assert link(bid, " Cliente ")["papel"] == "cliente"
    print("  OK papel vazio, com quebra de linha, caminho ou longo demais: recusado; ' Cliente ' vira 'cliente'")


def test_link_antigo_sem_papel_continua_valendo():
    from capsula.services.sign_link_service import create_sign_token
    bid, m = novo_documento()
    t = create_sign_token(DONO.fingerprint, bid)        # como era gerado antes
    assert LOCAL.get("/sign/resolve", params={"token": t}).json()["papel"] is None
    r = post(ADVOGADO, f"/sign/by-token?token={t}", {"role": "advogado", "assinatura": assinar(ADVOGADO, m, "advogado", bid)})
    assert r.status_code == 200 and r.json()["role"] == "advogado", r.text
    print("  OK link gerado antes da mudança (sem papel) continua valendo, com o papel escolhido")


def test_golpe_levar_assinatura_para_outro_documento():
    bid_a, m_a = novo_documento()
    bid_b, _ = novo_documento()
    t = link(bid_b)["token"]
    r = post(CLIENTE, f"/sign/by-token?token={t}", {"role": "cliente", "assinatura": assinar(CLIENTE, m_a, "cliente", bid_a)})
    assert r.status_code == 400, r.text
    print("  OK assinatura do documento A não serve no documento B")


def test_golpe_assinar_com_a_chave_de_outro():
    bid, m = novo_documento()
    t = link(bid)["token"]
    # o advogado manda a assinatura feita pelo cliente, com a identidade dele
    r = post(ADVOGADO, f"/sign/by-token?token={t}", {"role": "cliente", "assinatura": assinar(CLIENTE, m, "cliente", bid)})
    assert r.status_code == 400, r.text
    print("  OK assinatura de outra pessoa não vale com a identidade de quem enviou")


def test_golpe_entrada_escrita_a_mao_no_manifesto():
    bid, m = novo_documento()
    falsas = [
        {"fingerprint": "aaaaaaaa", "address": "CAPSfalso", "role": "advogado", "signature": "00" * 64, "public_key": "11" * 32},
        {"formato": AD.FORMATO, "fingerprint": CLIENTE.fingerprint, "address": CLIENTE.address, "role": "cliente",
         "signature": "00" * 64, "public_key": CLIENTE.auth_public_key},
    ]
    p = Path(os.environ["CAPSULA_SHARDS_DIR"]) / f"wallet_{DONO.fingerprint}" / f"bid_{bid:06d}" / "manifest.json"
    p.write_text(json.dumps({**m, "signatures": falsas}), encoding="utf-8")
    st = LOCAL.get(f"/contract/status?fingerprint={DONO.fingerprint}&bid={bid}").json()
    assert st["status"] == "pending" and st["roles_signed"] == [], st
    assert sorted(st["assinaturas_nao_conferidas"]) == ["advogado", "cliente"]
    prova = LOCAL.get(f"/contract/proof?fingerprint={DONO.fingerprint}&bid={bid}").json()
    motivos = [s["conferencia"]["motivo"] for s in prova["signatures"]]
    assert "formato antigo" in motivos[0] and not any(s["conferencia"]["valida"] for s in prova["signatures"]), motivos
    print("  OK entradas forjadas no manifesto não contam (antes o status dizia 'valid')")


def test_golpe_documento_que_na_verdade_e_uma_transferencia():
    # um nó malicioso põe no "merkle_root" o texto de uma requisição, para
    # obter a assinatura dela. O formato fixo impede antes de assinar.
    bid, m = novo_documento(merkle_root="capsula-req-v1\nPOST\n/token/transfer")
    t = link(bid)["token"]
    try:
        AD.mensagem(merkle_root=m["merkle_root"], file_hash=m["file_hash"], papel="cliente",
                    dono_fingerprint=DONO.fingerprint, bid=bid)
        raise AssertionError("aceitou montar mensagem com merkle_root que não é hash")
    except AD.ErroDocumento:
        pass
    r = post(CLIENTE, f"/sign/by-token?token={t}", {"role": "cliente", "assinatura": "00" * 64})
    assert r.status_code == 400 and "merkle_root" in r.json()["detail"], r.text
    print("  OK 'documento' que não tem hash de documento é recusado antes de qualquer assinatura")


def test_seed_de_quem_assina_nao_passa_pela_rede():
    bid, _ = novo_documento()
    t = link(bid)["token"]
    r = REMOTO.post(f"/sign/by-token?token={t}", json={"mnemonic": "abandon " * 11 + "about", "role": "cliente"})
    assert r.status_code == 403, r.text
    print("  OK assinar por link mandando a seed pela internet: 403")


def test_golpe_token_com_caminho():
    for t in ("../../home/node/node.json", "..%2F..%2Fx", "a" * 5):
        assert LOCAL.get("/sign/resolve", params={"token": t}).status_code == 404
    print("  OK token com '../' ou formato estranho não vira caminho de arquivo")


def test_link_de_no_local_avisa():
    bid, _ = novo_documento()
    no_local = TestClient(API.app, base_url="http://localhost:8001", client=("200.100.50.25", 5555))
    antigo = os.environ.pop("CAPSULA_SELF_URL")
    try:
        r = post(DONO, "/sign/link", {"bid": bid}, cliente=no_local)
    finally:
        os.environ["CAPSULA_SELF_URL"] = antigo
    j = r.json()
    assert r.status_code == 200 and j["sign_url"].startswith("http://localhost:8001/#assinar="), j
    assert j["aviso"] and "CAPSULA_SELF_URL" in j["aviso"], j
    print("  OK link gerado num nó sem endereço público avisa que só abre neste computador")


if __name__ == "__main__":
    print("=== assinatura de documento ===")
    for nome, fn in list(globals().items()):
        if nome.startswith("test_") and callable(fn):
            fn()
    print("\nTODOS OS TESTES PASSARAM")
