"""Cerimônia de chaves: cria a rede com consenso sem nunca mostrar chave privada.

    python -m capsula.consenso.ceremonia --validadores 4 --pasta C:\\rede-capsula

Gera uma chave por validador e uma do operador, e entrega **uma pasta pronta por
máquina**: dentro dela vão a chave daquele nó, o `rede.json` da rede e o `.bat`
que sobe o nó com as variáveis certas. Copie a pasta `validador0` para a máquina
do validador 0, a `validador1` para a do 1, e assim por diante.

A lista de validadores entra no bloco genesis: mudar a lista depois é criar
OUTRA rede. Faça a cerimônia uma vez, com a lista final.

Nada de chave privada é impresso na tela — o que aparece no terminal costuma
ficar no histórico, no scroll e nos logs.
"""

from __future__ import annotations

import argparse
import json
import os
import stat
from pathlib import Path

from capsula.consenso.config import SEGUNDOS_POR_RODADA_PADRAO

# o .bat procura o nó nesta ordem; o primeiro que existir é usado
EXE_INSTALADO = r"%LOCALAPPDATA%\CapsulaNode\capsula-node.exe"


def _so_o_dono_le(p: Path) -> None:
    try:                                  # onde o SO respeita (Windows ignora em parte)
        os.chmod(p, stat.S_IRUSR | stat.S_IWUSR)
    except Exception:
        pass


def _gravar_chave(destino: Path, chave_hex: str) -> None:
    """Só o hex, numa linha: é isto que o .bat lê para a variável de ambiente."""
    destino.write_text(chave_hex + "\n", encoding="utf-8")
    _so_o_dono_le(destino)


def _bat(papel: str, variavel: str, porta: int, rede: str) -> str:
    """Script que sobe o nó lendo a chave do arquivo ao lado (nunca dentro do .bat)."""
    return (
        "@echo off\r\n"
        "setlocal\r\n"
        f"title Capsula {papel} — rede {rede}\r\n"
        "cd /d \"%~dp0\"\r\n"
        "set CAPSULA_REDE_CONFIG=%~dp0rede.json\r\n"
        "if not exist \"%~dp0chave.txt\" (\r\n"
        "  echo Falta o arquivo chave.txt nesta pasta.\r\n"
        "  pause & exit /b 1\r\n"
        ")\r\n"
        f"set /p {variavel}=<\"%~dp0chave.txt\"\r\n"
        f"set PORTA={porta}\r\n"
        "if not \"%~1\"==\"\" set PORTA=%~1\r\n"      "rem  'iniciar.bat 8002' sobe noutra porta\r\n"
        "set CAPSULA_PEERS_PERMITIR_LOCAL=1\r\n"
        "rem  peers: edite peers.json com os endereços das OUTRAS máquinas da rede\r\n"
        f"set NO=\"{EXE_INSTALADO}\"\r\n"
        f"if exist \"%~dp0capsula-node.exe\" set NO=\"%~dp0capsula-node.exe\"\r\n"
        "if not exist %NO% (\r\n"
        "  echo Nao achei o programa do no. Instale com o CapsulaNodeSetup.exe\r\n"
        "  echo ou copie capsula-node.exe para esta pasta.\r\n"
        "  pause & exit /b 1\r\n"
        ")\r\n"
        "echo.\r\n"
        f"echo   Capsula {papel} — rede {rede} — porta %PORTA%\r\n"
        "echo   Enquanto esta janela estiver aberta, este no participa da rede.\r\n"
        "echo.\r\n"
        "%NO% --run-node --port %PORTA% --host 0.0.0.0\r\n"
        "echo.\r\n"
        "echo  O no parou. Veja a mensagem acima.\r\n"
        "pause\r\n"
    )


def _leia_me(nome: str, papel: str, variavel: str, porta: int, quorum: int, n: int) -> str:
    return (
        f"Cápsula — {papel} da rede '{nome}'\r\n"
        "=========================================\r\n\r\n"
        "Nesta pasta:\r\n"
        "  rede.json    quem são os validadores desta rede (público)\r\n"
        "  chave.txt    A CHAVE PRIVADA deste nó — quem tem este arquivo É este nó\r\n"
        "  peers.json   endereços das outras máquinas da rede (edite)\r\n"
        "  iniciar.bat  sobe o nó com tudo configurado\r\n\r\n"
        "Passos:\r\n"
        "  1. copie esta pasta para a máquina deste nó (e só para ela);\r\n"
        "  2. instale o Cápsula nessa máquina (CapsulaNodeSetup.exe) ou copie\r\n"
        "     capsula-node.exe para dentro desta pasta;\r\n"
        "  3. escreva em peers.json os endereços das outras máquinas, assim:\r\n"
        '     ["http://ip-da-outra:8001", "http://ip-da-terceira:8001"]\r\n'
        "  4. dois cliques em iniciar.bat.\r\n\r\n"
        f"A rede fecha um bloco quando {quorum} dos {n} validadores assinam. Se menos "
        f"que isso estiverem no ar, a rede PARA (não aceita bloco errado, espera).\r\n\r\n"
        "A chave.txt não tem cópia: perdeu, este validador sai da rede (e a lista de\r\n"
        "validadores não pode ser trocada sem criar outra rede). Guarde um backup\r\n"
        "offline, e não mande por chat, e-mail ou nuvem.\r\n\r\n"
        "Nunca ligue a mesma chave em duas máquinas ao mesmo tempo: dois nós com a\r\n"
        "mesma chave votariam em blocos diferentes na mesma rodada.\r\n\r\n"
        f"A variável que o iniciar.bat preenche com essa chave é {variavel}.\r\n"
    )


def criar(pasta: Path, quantidade: int, nome: str = "capsula",
          segundos_por_rodada: float = SEGUNDOS_POR_RODADA_PADRAO,
          porta: int = 8001) -> dict:
    """Cria as chaves e as pastas por máquina. Devolve só informação pública."""
    from capsula.crypto.capsula_assinatura import SigningKey

    if quantidade < 1:
        raise ValueError("a rede precisa de pelo menos 1 validador")
    pasta = Path(pasta)
    pasta.mkdir(parents=True, exist_ok=True)

    chaves = [SigningKey.generate() for _ in range(quantidade)]
    operador = SigningKey.generate()
    config = {"nome": nome,
              "validadores": [k.verify_key.encode().hex() for k in chaves],
              "operador": operador.verify_key.encode().hex(),
              "segundos_por_rodada": float(segundos_por_rodada)}
    texto_config = json.dumps(config, indent=2)
    (pasta / "rede.json").write_text(texto_config, encoding="utf-8")

    quorum = (2 * quantidade) // 3 + 1
    pastas = []
    for i, sk in enumerate(chaves):
        d = pasta / f"validador{i}"
        d.mkdir(exist_ok=True)
        (d / "rede.json").write_text(texto_config, encoding="utf-8")
        _gravar_chave(d / "chave.txt", sk.texto())
        (d / "peers.json").write_text("[]\n", encoding="utf-8")
        (d / "iniciar.bat").write_text(_bat(f"validador {i}", "CAPSULA_VALIDADOR_CHAVE", porta, nome),
                                       encoding="utf-8")
        (d / "LEIA-ME.txt").write_text(
            _leia_me(nome, f"validador {i}", "CAPSULA_VALIDADOR_CHAVE", porta, quorum, quantidade),
            encoding="utf-8")
        pastas.append(d)

    d = pasta / "operador"
    d.mkdir(exist_ok=True)
    (d / "rede.json").write_text(texto_config, encoding="utf-8")
    _gravar_chave(d / "chave.txt", operador.texto())
    (d / "peers.json").write_text("[]\n", encoding="utf-8")
    (d / "iniciar.bat").write_text(_bat("operador", "CAPSULA_OPERADOR_CHAVE", porta, nome), encoding="utf-8")
    (d / "LEIA-ME.txt").write_text(
        _leia_me(nome, "operador", "CAPSULA_OPERADOR_CHAVE", porta, quorum, quantidade)
        + "\r\nO operador não vota em bloco: ele assina os fatos que nenhum nó consegue\r\n"
          "conferir sozinho (Pix recebido, recompensa de armazenamento, airdrop).\r\n",
        encoding="utf-8")
    pastas.append(d)

    from capsula.consenso.config import RedeConfig
    from capsula.node.genesis import hash_esperado
    cfg = RedeConfig(validadores=tuple(config["validadores"]), operador=config["operador"],
                     segundos_por_rodada=config["segundos_por_rodada"], nome=nome)
    genesis = hash_esperado(cfg)

    # resumo na raiz: só informação pública, para conferir o que foi montado
    (pasta / "LEIA-ME.txt").write_text(
        f"Rede Cápsula '{nome}' — criada pela cerimônia de chaves\r\n"
        "=========================================================\r\n\r\n"
        f"validadores : {quantidade} (quórum {quorum}; aguenta {(quantidade - 1) // 3} fora do ar)\r\n"
        f"genesis     : {genesis}\r\n"
        f"rodada      : {segundos_por_rodada:g}s\r\n\r\n"
        "Chaves PÚBLICAS (podem ser divulgadas — é o que identifica cada validador):\r\n"
        + "".join(f"  validador{i}: {v}\r\n" for i, v in enumerate(config["validadores"]))
        + f"  operador  : {config['operador']}\r\n\r\n"
        "Uma pasta por máquina. A chave.txt de dentro de cada pasta é PRIVADA:\r\n"
        "vai só para a máquina daquele nó, por um canal seguro, e nunca para o git,\r\n"
        "nuvem, e-mail ou chat.\r\n\r\n"
        "Enquanto o rede.json da raiz não for copiado para capsula/node/rede.json (e o\r\n"
        "instalador refeito), o programa continua na rede antiga: esta aqui só existe\r\n"
        "nas máquinas que rodarem estas pastas. Trocar o rede.json muda o genesis —\r\n"
        "é OUTRA rede, e as chains antigas não conversam mais com ela.\r\n",
        encoding="utf-8")

    return {"config": pasta / "rede.json", "validadores": config["validadores"],
            "operador": config["operador"], "quorum": quorum,
            "tolera": (quantidade - 1) // 3, "pastas": pastas,
            "genesis": genesis}


def main(argv=None) -> int:
    p = argparse.ArgumentParser(description="Cria as chaves de uma rede Cápsula com consenso.")
    p.add_argument("--validadores", type=int, default=4,
                   help="quantos validadores (4 é o mínimo para aguentar 1 malicioso)")
    p.add_argument("--pasta", default="rede-capsula", help="onde gravar as pastas por máquina")
    p.add_argument("--nome", default="capsula", help="nome da rede (entra no genesis)")
    p.add_argument("--porta", type=int, default=8001, help="porta que cada nó vai escutar")
    p.add_argument("--segundos-por-rodada", type=float, default=SEGUNDOS_POR_RODADA_PADRAO)
    a = p.parse_args(argv)

    r = criar(Path(a.pasta), a.validadores, a.nome, a.segundos_por_rodada, a.porta)
    raiz = Path(a.pasta).resolve()
    print(f"rede '{a.nome}': {a.validadores} validadores, quórum {r['quorum']}, "
          f"aguenta {r['tolera']} fora do ar ou malicioso(s)")
    print(f"genesis desta rede : {r['genesis']}")
    print(f"pastas por máquina : {raiz}")
    for d in r["pastas"]:
        print(f"  {d.name}/  (rede.json, chave.txt, peers.json, iniciar.bat, LEIA-ME.txt)")
    print()
    print("Cada pasta vai para UMA máquina. Escreva os endereços das outras em peers.json,")
    print("instale o Cápsula lá (CapsulaNodeSetup.exe) e rode o iniciar.bat.")
    print()
    print("Para esta virar a rede padrão do programa, copie o rede.json da raiz para")
    print("capsula/node/rede.json e gere o instalador de novo — isso muda o genesis,")
    print("ou seja, é OUTRA rede: chains antigas não conversam mais com ela.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
