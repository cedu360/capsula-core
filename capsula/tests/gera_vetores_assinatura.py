"""Gera tests/vetores_assinatura.json: respostas certas da assinatura da Capsula (sem contador).

Serve para qualquer implementação nova (app, outra linguagem) conferir, byte a byte,
se chegou no mesmo resultado que o Python. As sementes são de teste e públicas.
Rodar de novo só quando o desenho da assinatura mudar de propósito.
"""
import hashlib
import json
import sys
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAIZ))

from capsula.auth.requisicao_assinada import embrulhar  # noqa: E402
from capsula.crypto import capsula_assinatura as S  # noqa: E402
from capsula.wallet.endereco import endereco_de_chave  # noqa: E402

MENSAGENS = [b"", b"capsula"]
OUTRAS = ["pão de açúcar".encode("utf-8"), b"x" * 500]


def _seq(n: int) -> bytes:
    return bytes(i % 256 for i in range(n))


def _chave(sem_hex: str, nivel: S.Nivel, mensagens: list, inteira: bool) -> dict:
    c = S.Chave(bytes.fromhex(sem_hex), nivel)
    chave = {"semente": sem_hex, "nivel": nivel.nome, "ident": c.ident.hex(), "topo": c.topo.hex(),
             "publica": c.publica.hex(), "endereco": endereco_de_chave(c.publica)[0], "assinaturas": []}
    for n, msg in enumerate(mensagens):
        a = c.assinar(msg)
        assert S.conferir(c.publica, msg, a) and c.assinar(msg) == a and len(a) == nivel.tamanho
        R = a[5 + 2 * nivel.n:5 + 3 * nivel.n]
        indices, arvore, folha = c._m.sortear(R, c.topo, msg)
        item = {"mensagem": msg.hex(), "R": R.hex(), "floresta": indices, "arvore": str(arvore), "folha": folha,
                "sha256_da_assinatura": hashlib.sha256(a).hexdigest()}
        if inteira and n == 0:
            item["assinatura"] = a.hex()          # inteira só em uma por nível, para o arquivo não ficar enorme
        chave["assinaturas"].append(item)
    return chave


def gerar() -> dict:
    out = {"descricao": "Vetores da assinatura da Capsula sem contador (crypto/capsula_assinatura.py). Tudo em hex; "
                        "'arvore' em decimal (passa de 2^53). O nível da rede é o de 'nivel_da_rede'.",
           "nivel_da_rede": S.PADRAO.nome,
           "niveis": [{"nome": x.nome, "n": x.n, "h": x.h, "d": x.d, "a": x.a, "k": x.k,
                       "cabecalho": x.cabecalho.hex(), "tamanho_da_assinatura": x.tamanho}
                      for x in (S.RAPIDA, S.MEDIA, S.FORTE)],
           "mistura": [{"entrada": _seq(n).hex(), "saida": t, "shake256": hashlib.shake_256(_seq(n)).hexdigest(t)}
                       for n, t in ((0, 32), (1, 16), (135, 24), (136, 32), (137, 49), (300, 16))],
           "embrulho": {"assinatura": "010203", "assinatura_tx": "", "corpo": b'{"a":1}'.hex(),
                        "viaja": embrulhar(bytes.fromhex("010203"), b'{"a":1}').hex()},
           "chaves": []}
    for nivel in (S.RAPIDA, S.MEDIA, S.FORTE):
        out["chaves"].append(_chave("00" * 32, nivel, MENSAGENS, inteira=True))
        out["chaves"].append(_chave(bytes(range(32)).hex(), nivel, OUTRAS, inteira=False))
    out["chaves"].append(_chave("ff" * 32, S.PADRAO, [b"validador"], inteira=False))
    return out


if __name__ == "__main__":
    destino = Path(__file__).with_name("vetores_assinatura.json")
    destino.write_text(json.dumps(gerar(), indent=1) + "\n", encoding="utf-8", newline="\n")
    print(f"gravado: {destino}")
