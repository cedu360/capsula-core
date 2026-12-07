from __future__ import annotations

import base64
import hashlib
import json
from dataclasses import dataclass
from typing import Any


def canonical_json_bytes(obj: Any) -> bytes:
    s = json.dumps(obj, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return s.encode("utf-8")


def sha256_hex(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


@dataclass
class IcpCertInfo:
    subject: str
    issuer: str
    serial: str
    not_valid_before: str
    not_valid_after: str


def _load_crypto():
    # Import lazy para não quebrar import do sistema se dependency faltar.
    from cryptography import x509  # noqa: F401
    from cryptography.hazmat.primitives import hashes  # noqa: F401
    from cryptography.hazmat.primitives.asymmetric import padding  # noqa: F401
    from cryptography.hazmat.primitives.serialization import pkcs12  # noqa: F401


def load_pkcs12(pfx_bytes: bytes, password: str):
    _load_crypto()
    from cryptography.hazmat.primitives.serialization import pkcs12

    pw = password.encode("utf-8") if password is not None else None
    key, cert, addl = pkcs12.load_key_and_certificates(pfx_bytes, pw)
    if key is None or cert is None:
        raise ValueError("PFX inválido: chave privada ou certificado não encontrados")
    return key, cert, addl


def cert_info(cert) -> IcpCertInfo:
    _load_crypto()
    # cryptography.x509.Certificate
    subj = cert.subject.rfc4514_string()
    iss = cert.issuer.rfc4514_string()
    serial = hex(int(cert.serial_number))[2:]
    nvb = cert.not_valid_before_utc.isoformat()
    nva = cert.not_valid_after_utc.isoformat()
    return IcpCertInfo(subject=subj, issuer=iss, serial=serial, not_valid_before=nvb, not_valid_after=nva)


def sign_hash_sha256(private_key, signed_payload_hash_hex: str) -> str:
    """Assina um hash hex (sha256) com RSA-PKCS1v15 + SHA256.

    Retorna base64(signature).

    Nota: no MVP assumimos chave RSA. (A1 no Brasil quase sempre RSA.)
    """
    _load_crypto()
    from cryptography.hazmat.primitives import hashes
    from cryptography.hazmat.primitives.asymmetric import padding

    msg = bytes.fromhex(signed_payload_hash_hex)
    sig = private_key.sign(msg, padding.PKCS1v15(), hashes.SHA256())
    return base64.b64encode(sig).decode("ascii")


def verify_hash_sha256(public_cert, signed_payload_hash_hex: str, signature_b64: str) -> bool:
    _load_crypto()
    from cryptography.hazmat.primitives import hashes
    from cryptography.hazmat.primitives.asymmetric import padding

    pub = public_cert.public_key()
    msg = bytes.fromhex(signed_payload_hash_hex)
    sig = base64.b64decode(signature_b64.encode("ascii"))
    try:
        pub.verify(sig, msg, padding.PKCS1v15(), hashes.SHA256())
        return True
    except Exception:
        return False
