"""Gera tests/vetores_tranca.json: respostas certas da chave de trancar da Capsula e das mensagens.

Serve para qualquer implementação nova (app, outra linguagem) conferir, byte a byte, se
chegou no mesmo resultado que o Python. As sementes e frases são de teste e públicas.
Rodar de novo só quando o formato mudar de propósito.
"""
import hashlib
import json
import sys
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAIZ))

from capsula.crypto import capsula_tranca as T  # noqa: E402
from capsula.crypto import chat_crypto as C  # noqa: E402
from capsula.crypto import chat_provas as CP  # noqa: E402
from capsula.wallet.capsula_wallet import Wallet  # noqa: E402

ALICE = "camera current regret cable negative control erode movie sponsor large roast regular"
BOB = "abandon abandon abandon abandon abandon abandon abandon abandon abandon abandon abandon about"
_sha = lambda b: hashlib.sha256(b).hexdigest()


def _seq(n: int, de: int = 0) -> bytes:
    return bytes((de + i) % 256 for i in range(n))


def _chave(semente: bytes, mu: bytes, inteira: bool) -> dict:
    ch = T.da_semente(semente)
    segredo, pacote = T.tranca(ch.publica, mu)
    assert T.abre(ch, pacote) == segredo
    mexido = bytearray(pacote)
    mexido[77] ^= 4
    d = {"semente": semente.hex(), "sha256_da_publica": _sha(ch.publica), "digital": T.digital(ch.publica).hex(),
         "recusa": ch.recusa.hex(), "mu": mu.hex(), "sha256_do_pacote": _sha(pacote), "segredo": segredo.hex(),
         "segredo_do_pacote_mexido_no_byte_77": T.abre(ch, bytes(mexido)).hex()}
    if inteira:
        d["publica"] = ch.publica.hex()
        d["pacote"] = pacote.hex()
    return d


def gerar() -> dict:
    linhas, _ = T.tabela()
    primeira = T._casas(linhas[0], T.N)
    tabela_bytes = b"".join(T._bytes16(T._casas(l, T.N)) for l in linhas)

    alice, bob = Wallet.from_seed(ALICE), Wallet.from_seed(BOB)
    epoca = 2976                                   # 2027-01-14 a 2027-01-21
    sem_bob = C.semente_do_chat(BOB)
    pub_bob = C.publica_da_epoca(sem_bob, epoca)
    ts = "2027-01-15T12:00:00.000Z"
    texto = "oi Bob, tudo certo? ✓ çã"
    mu, nonce = _seq(16, 200), _seq(12, 50)
    enc = C.encrypt_message(texto, pub_bob, epoca, mu=mu, nonce=nonce)
    assert C.decrypt_message(enc, sem_bob) == texto
    segredo, _ = T.tranca(bytes.fromhex(pub_bob), mu)

    return {
        "descricao": "Vetores da chave de trancar da Capsula (crypto/capsula_tranca.py) e das mensagens "
                     "(crypto/chat_crypto.py, crypto/chat_provas.py). Tudo em hex. Formato em capsula/TRANCA.md. "
                     "ESTUDO: sem revisão de especialista.",
        "parametros": {"N": T.N, "NB": T.NB, "Q": T.Q, "LEN": T.LEN, "tabela_do_ruido": list(T.T_RUIDO),
                       "bytes_da_publica": T.TAM_PUBLICA, "bytes_do_pacote": T.TAM_PACOTE,
                       "bytes_do_segredo": T.TAM_SEGREDO, "segundos_da_epoca": T.SEGUNDOS_DA_EPOCA},
        "mistura": [{"partes": [p.hex() for p in partes], "saida": n, "shake256": T.H(*partes, n=n).hex()}
                    for partes, n in (((b"teste",), 16), ((b"a", b"b"), 200), ((b"epoca", _seq(32), b"7"), 300))],
        "tabela": {"mapa": T.MAPA.hex(), "primeiros_8": primeira[:8], "sha256": _sha(tabela_bytes)},
        "ruido": [{"etiqueta": "e", "semente": _seq(32).hex(), "primeiros_24": T.ruido(b"e", _seq(32), 24)}],
        "chaves": [_chave(_seq(32), _seq(16, 100), True),
                   _chave(bytes(32), bytes(16), False),
                   _chave(b"\xff" * 32, b"\xff" * 16, False),
                   _chave(hashlib.sha256(b"capsula").digest(), hashlib.sha256(b"mu").digest()[:16], False)],
        "epocas": [{"horario_unix": u, "epoca": T.epoca_de(u)} for u in (0, 604799, 604800, 1800000000)]
                  + [{"semente": _seq(32).hex(), "epoca": t, "semente_da_epoca": T.semente_da_epoca(_seq(32), t).hex()}
                     for t in (0, 1, 2976)],
        "carteiras": [{"frase": f, "senha_extra": s, "endereco": Wallet.from_seed(f, passphrase=s).address,
                       "semente_do_chat": C.semente_do_chat(f, s).hex(), "epoca": epoca,
                       "sha256_da_publica_da_epoca": _sha(bytes.fromhex(C.publica_da_epoca(C.semente_do_chat(f, s), epoca)))}
                      for f, s in ((ALICE, ""), (BOB, ""), (BOB, "senha extra"), (ALICE, "Café çã"))],
        "cartao": {"endereco": bob.address, "epoca": epoca, "pubkey": pub_bob,
                   "sha256_do_texto_assinado": _sha(CP.mensagem_cartao(bob.address, epoca, pub_bob))},
        "mensagem": {"de": alice.address, "para": bob.address, "frase_de_quem_recebe": BOB, "timestamp": ts,
                     "texto": texto, "mu": mu.hex(), "segredo": segredo.hex(), "chave_aes": C._chave_aes(segredo).hex(),
                     "encrypted": enc,
                     "sha256_do_texto_assinado_pelo_remetente":
                         _sha(CP.mensagem_remetente(alice.address, bob.address, ts, enc))},
    }


if __name__ == "__main__":
    destino = Path(__file__).with_name("vetores_tranca.json")
    destino.write_text(json.dumps(gerar(), indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"gravado {destino} ({destino.stat().st_size} bytes)")
