"""Assinatura de documento que qualquer um consegue conferir.

Como era:
  - a chave saía de sha256(mnemonic + senha): nem o BIP-39, e sem ligação com o
    endereço de quem assinava;
  - quem assinava por link colava a seed na página, e ela ia para o nó do DONO
    do documento;
  - nada no sistema conferia as assinaturas. /contract/status dizia "valid" só
    por existirem entradas com os papéis certos, e um mesmo endereço podia assinar
    como advogado E cliente e selar o contrato sozinho.

Como é:
  - assina a chave Ed25519 do endereço (a mesma das requisições), no navegador;
  - a mensagem assinada amarra o documento inteiro:
        capsula-doc-v1
        <merkle_root>        o que está guardado
        <file_hash>          o conteúdo original (sha256 do arquivo)
        <papel>              não dá para trocar "cliente" por "advogado" depois
        <fingerprint do dono>
        <bid>                não dá para mover a assinatura para outro documento
  - o prefixo e os campos em hex de tamanho fixo impedem que um nó malicioso faça
    alguém assinar, como "documento", uma requisição de transferência;
  - só assinatura conferida conta para o contrato, e cada endereço assina um
    papel só.

O mesmo formato está em frontend/chaves.js (assinarDocumento).
"""

from __future__ import annotations

import re

from capsula.wallet.endereco import endereco_de_chave

FORMATO = "capsula-doc-v1"
_HEX64 = re.compile(r"^[0-9a-f]{64}$")
_PAPEL = re.compile(r"^[a-z][a-z0-9_-]{0,39}$")


class ErroDocumento(ValueError):
    pass


def papel_valido(papel: str) -> bool:
    return bool(_PAPEL.match(str(papel or "")))


def conferir_campos(*, merkle_root: str, file_hash: str, papel: str, dono_fingerprint: str, bid) -> None:
    if not _HEX64.match(str(merkle_root or "")):
        raise ErroDocumento("merkle_root do documento precisa ter 64 caracteres hex")
    if not _HEX64.match(str(file_hash or "")):
        raise ErroDocumento("file_hash do documento precisa ter 64 caracteres hex")
    if not _PAPEL.match(str(papel or "")):
        raise ErroDocumento("papel inválido (use letras minúsculas, ex.: cliente)")
    if not re.match(r"^[0-9a-f]{8}$", str(dono_fingerprint or "")):
        raise ErroDocumento("fingerprint do dono inválido")
    if not isinstance(bid, int) or bid < 0:
        raise ErroDocumento("bid inválido")


def mensagem(*, merkle_root: str, file_hash: str, papel: str, dono_fingerprint: str, bid: int) -> bytes:
    conferir_campos(merkle_root=merkle_root, file_hash=file_hash, papel=papel,
                    dono_fingerprint=dono_fingerprint, bid=bid)
    return "\n".join([FORMATO, merkle_root, file_hash, papel, dono_fingerprint, str(bid)]).encode("utf-8")


def conferir(entrada: dict, *, merkle_root: str, file_hash: str, dono_fingerprint: str, bid: int) -> dict:
    """{"valida": bool, "motivo": str} para uma assinatura gravada no manifesto."""
    if entrada.get("formato") != FORMATO:
        return {"valida": False, "motivo": "formato antigo: a chave não é ligada ao endereço e não pode ser conferida"}
    try:
        endereco, fingerprint = endereco_de_chave(str(entrada.get("public_key") or ""))
    except (ValueError, TypeError):
        return {"valida": False, "motivo": "chave pública inválida"}
    if endereco != entrada.get("address") or fingerprint != entrada.get("fingerprint"):
        return {"valida": False, "motivo": "a chave não é do endereço que diz ter assinado"}
    try:
        from capsula.crypto.capsula_assinatura import BadSignatureError
        from capsula.crypto.capsula_assinatura import VerifyKey
        dados = mensagem(merkle_root=merkle_root, file_hash=file_hash, papel=str(entrada.get("role") or ""),
                         dono_fingerprint=dono_fingerprint, bid=int(bid))
        VerifyKey(bytes.fromhex(entrada["public_key"])).verify(dados, bytes.fromhex(str(entrada.get("signature") or "")))
    except ErroDocumento as e:
        return {"valida": False, "motivo": str(e)}
    except (BadSignatureError, ValueError, TypeError, KeyError):
        return {"valida": False, "motivo": "assinatura não confere com este documento e este papel"}
    return {"valida": True, "motivo": "ok"}


def assinaturas_conferidas(manifest: dict, *, dono_fingerprint: str, bid: int) -> list[dict]:
    """Cada assinatura do manifesto com o resultado da conferência anexado."""
    saida = []
    for s in manifest.get("signatures") or []:
        if not isinstance(s, dict):
            continue
        r = conferir(s, merkle_root=str(manifest.get("merkle_root") or ""),
                     file_hash=str(manifest.get("file_hash") or ""),
                     dono_fingerprint=dono_fingerprint, bid=bid)
        saida.append({**s, "conferencia": r})
    return saida


def papeis_validos(manifest: dict, *, dono_fingerprint: str, bid: int) -> set[str]:
    return {s.get("role") for s in assinaturas_conferidas(manifest, dono_fingerprint=dono_fingerprint, bid=bid)
            if s["conferencia"]["valida"]}


def assinar_com_carteira(wallet, *, merkle_root: str, file_hash: str, papel: str, dono_fingerprint: str, bid: int) -> str:
    """Só no próprio nó (seed local): o nó assina em nome do dono dele."""
    dados = mensagem(merkle_root=merkle_root, file_hash=file_hash, papel=papel,
                     dono_fingerprint=dono_fingerprint, bid=bid)
    return wallet._auth_signing_key().sign(dados).signature.hex()
