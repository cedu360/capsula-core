"""Gera tests/vetores_triade_rede.json a partir de crypto/triade.py (a referência)."""
import hashlib, json, sys, time
sys.path.insert(0, ".")
from mnemonic import Mnemonic
from capsula.crypto import capsula_assinatura as A
from capsula.crypto import triade as T
from capsula.wallet.endereco import endereco_de_chave

m = Mnemonic("english")
MSG = b"capsula-tx-v1\nvetor da triade na rede"
casos = []
for palavras, senha in [
    ("abandon abandon abandon abandon abandon abandon abandon abandon abandon abandon abandon abandon abandon abandon abandon abandon abandon abandon abandon abandon abandon abandon abandon art", ""),
    (m.to_mnemonic(bytes(range(32))), ""),
    (m.to_mnemonic(bytes(range(32))), "Café çã"),
]:
    seed = m.to_seed(palavras, senha)
    pontas = T.pontas_da_seed(seed)
    ident = T.ident_das_pontas(pontas)
    f = T.criar_da_seed(seed)
    selo = bytes(32)
    k = [T._segredo_da_ponta(ident, v, pontas[v], selo) for v in range(3)]
    pubs = [A.chave_de(T._semente_do_ramo(T.LADOS, ident, r, k)).publica for r in range(3)]
    t = time.time(); s = T.assinar_da_seed(seed, MSG); dt = time.time() - t
    assert T.conferir(f.centro, MSG, s) and len(s) == T.tamanho(T.LADOS)
    antiga = A.chave_de(hashlib.sha256(b"capsula_auth_v1:" + seed).digest()).publica
    casos.append({
        "palavras": palavras, "senha_extra": senha, "seed": seed.hex(),
        "base": hashlib.sha256(b"capsula_triade_v1:" + seed).hexdigest(),
        "pontas": [p.hex() for p in pontas], "ident": ident.hex(),
        "k": [x.hex() for x in k],
        "pub_dos_lados": [p.hex() for p in pubs], "marcas": [c.hex() for c in f.compromissos],
        "centro": f.centro.hex(), "endereco": f.endereco, "ficha": f.texto(),
        "chave_antiga": antiga.hex(), "endereco_antigo": endereco_de_chave(antiga.hex())[0],
        "semente_de_trancar": hashlib.sha256(b"capsula_tranca_v1:" + seed).hexdigest(),
        "mensagem_hex": MSG.hex(), "assinatura_tamanho": len(s), "assinatura_cabecalho": s[:4].hex(),
        "assinatura_sha256": hashlib.sha256(s).hexdigest(),
    })
    print(f.endereco, round(dt, 1), "s")
json.dump({"o_que_e": "Tríade na rede: das 24 palavras ao centro, ao endereço e à assinatura (modo lados, lado 0, nível forte, sem frase). Ver TRIADE.md.",
           "casos": casos}, open("tests/vetores_triade_rede.json", "w", encoding="utf-8"), ensure_ascii=False, indent=1)
