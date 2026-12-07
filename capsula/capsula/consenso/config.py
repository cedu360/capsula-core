"""Configuração da rede: validadores e operador.

Fica em capsula/node/rede.json (vai junto com o programa) e entra no bloco
genesis. Por isso mudar a lista de validadores é criar OUTRA rede: um nó com outra
lista nunca aceita blocos certificados por esta, e vice-versa.

  validadores  chaves públicas Ed25519 que assinam blocos. Um bloco vale com
               assinatura de mais de 2/3 deles (quórum). Com n validadores a rede
               aguenta f = (n-1)//3 validadores maliciosos ou fora do ar sem
               perder segurança; para aguentar 1, são necessários 4.
  operador     chave que atesta fatos que nenhum nó consegue verificar sozinho:
               Pix recebido, recompensa de armazenamento, airdrop. Sem ela, esses
               eventos não entram em bloco.

CAPSULA_REDE_CONFIG aponta para outro arquivo (testes e redes locais).
"""

from __future__ import annotations

import json
import os
import re
from dataclasses import dataclass, field
from pathlib import Path

_HEX32 = re.compile(r"^[0-9a-f]{64}$")
ARQUIVO_PADRAO = Path(__file__).resolve().parents[1] / "node" / "rede.json"

# duração de cada rodada de proposta: se o propositor da vez não entregar um bloco
# nesse tempo, a vez passa para o próximo validador
SEGUNDOS_POR_RODADA_PADRAO = 4.0


@dataclass(frozen=True)
class RedeConfig:
    validadores: tuple[str, ...] = ()
    operador: str = ""
    segundos_por_rodada: float = SEGUNDOS_POR_RODADA_PADRAO
    nome: str = "capsula"
    origem: str = field(default="", compare=False)

    @property
    def ativo(self) -> bool:
        return len(self.validadores) > 0

    @property
    def n(self) -> int:
        return len(self.validadores)

    @property
    def quorum(self) -> int:
        """Mais de 2/3: dois quóruns quaisquer sempre têm um validador honesto em comum."""
        return (2 * self.n) // 3 + 1

    @property
    def tolera(self) -> int:
        return (self.n - 1) // 3 if self.n else 0

    def eh_validador(self, chave_publica: str) -> bool:
        return str(chave_publica or "").lower() in self.validadores

    def propositor(self, altura: int, rodada: int) -> str:
        """Rodízio: quem propõe o bloco desta altura nesta rodada."""
        return self.validadores[(int(altura) + int(rodada)) % self.n]

    def para_genesis(self) -> dict:
        """O que entra no evento de configuração do bloco 1."""
        return {"nome": self.nome, "validadores": list(self.validadores), "operador": self.operador,
                "segundos_por_rodada": self.segundos_por_rodada}


def _normalizar(dados: dict, origem: str) -> RedeConfig:
    vals = [str(v).strip().lower() for v in (dados.get("validadores") or [])]
    for v in vals:
        if not _HEX32.match(v):
            raise ValueError(f"validador com chave inválida em {origem}: {v!r}")
    if len(set(vals)) != len(vals):
        raise ValueError(f"validador repetido em {origem}")
    operador = str(dados.get("operador") or "").strip().lower()
    if operador and not _HEX32.match(operador):
        raise ValueError(f"chave do operador inválida em {origem}")
    if vals and not operador:
        raise ValueError(f"rede com validadores precisa de operador ({origem})")
    return RedeConfig(validadores=tuple(vals), operador=operador,
                      segundos_por_rodada=float(dados.get("segundos_por_rodada") or SEGUNDOS_POR_RODADA_PADRAO),
                      nome=str(dados.get("nome") or "capsula"), origem=origem)


def carregar() -> RedeConfig:
    caminho = os.environ.get("CAPSULA_REDE_CONFIG") or str(ARQUIVO_PADRAO)
    p = Path(caminho)
    if not p.exists():
        return RedeConfig(origem=str(p))
    return _normalizar(json.loads(p.read_text(encoding="utf-8")), str(p))
