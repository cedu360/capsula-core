"""Confere, com o código do próprio nó, um pedido de transferência montado pelo app.

1. cd apps/android-native && gradle :core:test --rerun-tasks   (grava core/build/pedido_para_o_no.json; vale 5 minutos)
2. python apps/confere_com_o_no.py [pasta do repositório na branch do nó]

Usa auth/requisicao_assinada.py: é o mesmo caminho que o pedido faz ao chegar no nó
(tira as assinaturas da frente do corpo, confere o pedido e depois o débito).
"""
import json
import sys
from pathlib import Path

aqui = Path(__file__).resolve().parent.parent
raiz = Path(sys.argv[1]).resolve() if len(sys.argv) > 1 else aqui
sys.path.insert(0, str(raiz / "capsula"))
from capsula.auth import requisicao_assinada as ra  # noqa: E402

p = json.loads((aqui / "apps/android-native/core/build/pedido_para_o_no.json").read_text())
h = {k.lower(): v for k, v in p["cabecalhos"].items()}
assert h["x-capsula-assinatura"] == "corpo"
a_req, a_tx, corpo = ra.desembrulhar(bytes.fromhex(p["viaja"]))
ident = ra.verificar(p["metodo"], p["caminho"], h, corpo, assinatura=a_req)
assert ident.address == p["endereco"], "endereço diferente"
tx = ra._ler_tx(h.get("x-capsula-tx"), ident, h, a_tx)
print("pedido conferido pelo nó:", ident.address, "| corpo:", corpo.decode())
print("débito conferido pelo nó:", tx["para"], tx["valor"], tx["token"])
