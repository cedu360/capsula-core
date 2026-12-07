#!/usr/bin/env python3
"""capsula.services.materializer

Camada de serviço (core-orquestração) para materialização.

Regra: a API deve ser só adaptador HTTP ("garçom").
Este módulo contém o fluxo de materialização e é o único lugar que sabe:
- onde procurar shards
- quais formatos de BID existem
- como convergir Bifrost
- quando aplicar ZSTD
- quando chamar o Engine

IMPORTANTE: não importamos `capsula.network` como pacote, nem `capsula.tools.capsula_recover`,
porque ambos podem disparar side-effects/imports do FullNode no seu repo atual.

Suporta:
- Formato A (atual): 7 arquivos *.shard (RED.shard..)
- Formato B (bridge): 7 arquivos shard_*.bin
"""

from __future__ import annotations

import json
import os
import tempfile
from pathlib import Path
from typing import Iterable

from capsula.core.capsula_cm_engine import CapsulaCMEngine
from capsula.transport import zstd_codec
from capsula.wallet.capsula_wallet import Wallet
from capsula.services import shard_net

def normalize_mnemonic(m: str) -> str:
    # evita variações por newline/duplo espaço
    return " ".join((m or "").strip().lower().split())


_BIFROST_MOD = None

def _bifrost_key_for_manifest(w: Wallet, manifest: dict) -> str:
    """Define a chave usada na convergência Bifrost.

    - private (default): w.htrfs_key (derivada da seed)
    - public: sha256(owner_address) (leitura pública, determinística)
    """
    try:
        mode = str(manifest.get("access_mode") or manifest.get("access") or "private").lower()
    except Exception:
        mode = "private"
    if mode == "public":
        owner = str(manifest.get("owner") or "").strip()
        import hashlib as _hashlib
        return _hashlib.sha256(owner.encode()).hexdigest()
    return str(w.htrfs_key)



def _load_bifrost_module(pkg_dir: Path):
    """Carrega capsula/network/capsula_bifrost.py diretamente, sem executar capsula/network/__init__.py."""
    global _BIFROST_MOD
    if _BIFROST_MOD is not None:
        return _BIFROST_MOD

    import importlib.util

    mod_path = pkg_dir / "network" / "capsula_bifrost.py"
    spec = importlib.util.spec_from_file_location("capsula_network_capsula_bifrost", mod_path)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"Falha ao carregar módulo Bifrost: {mod_path}")

    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    _BIFROST_MOD = mod
    return mod


def find_bid_dir(shards_dirs: Iterable[Path], fingerprint: str, bid: int) -> Path:
    wanted = f"bid_{bid:06d}"
    for root in shards_dirs:
        p = root / f"wallet_{fingerprint}" / wanted
        if p.exists() and p.is_dir():
            return p
    return Path("")


def materialize_bid_to_path(
    *,
    mnemonic: str,
    passphrase: str,
    bid: int,
    shards_dirs: list[Path],
    pkg_dir: Path,
    output_path: str,
    dono_fingerprint: str | None = None,
) -> dict:
    """Materializa um BID e escreve bytes finais em `output_path`.

    Retorna metadados (filename, format, route).

    `dono_fingerprint`: para documento PÚBLICO de outra pessoa. Sem ele, a busca
    usava a pasta da carteira de quem pedia — e o download público, que chama
    isto com uma seed fictícia, nunca achava o documento de ninguém.
    """

    w = Wallet.from_seed(normalize_mnemonic(mnemonic), passphrase=passphrase)
    fp = dono_fingerprint or w.fingerprint

    bid_dir = find_bid_dir(shards_dirs, fp, bid)
    if not bid_dir:
        raise FileNotFoundError("BID não encontrado")

    manifest_path = bid_dir / "manifest.json"
    if not manifest_path.exists():
        raise FileNotFoundError("manifest.json não encontrado")

    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    filename = manifest.get("filename") or f"bid_{bid:06d}.bin"

    # ================================
    # RESOLVER DUPLICATE BID (DEDUP)
    # ================================

    if manifest.get("duplicate_of"):
        original_bid = manifest["duplicate_of"]

        # evita loop infinito
        if original_bid == bid:
            raise RuntimeError("Manifest duplicate_of aponta para si mesmo")

        # procura diretório original
        original_dir = find_bid_dir(shards_dirs, fp, original_bid)

        if not original_dir:
            raise RuntimeError(f"BID original {original_bid} não encontrado para materialização")

        # carrega manifest original
        manifest_path = original_dir / "manifest.json"
        if not manifest_path.exists():
            raise RuntimeError("manifest do BID original não encontrado")

        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        bid_dir = original_dir
        filename = manifest.get("filename") or f"bid_{original_bid:06d}.bin"

    # ================================
    # FUTURO: ORIGEM EXTERNA (outra wallet)
    # ================================

    if manifest.get("origin_wallet") and manifest.get("origin_bid"):
        origin_wallet = manifest["origin_wallet"]
        origin_bid = manifest["origin_bid"]

        original_dir = None
        for root in shards_dirs:
            candidate = root / f"wallet_{origin_wallet}" / f"bid_{origin_bid:06d}"
            if candidate.exists():
                original_dir = candidate
                break

        if original_dir:
            manifest_path = original_dir / "manifest.json"
            manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
            bid_dir = original_dir    

    REMOTE_SHARD_FETCH = True

    # ===========================
    # PACK FORMAT (v17.2+): carrega shards do PackStore
    # RS (erasure): aceita parcial (qualquer K de N)
    # Non-RS:       precisa de todos os N shards
    # ===========================
    _pack_shards_bytes: list | None = None         # todos N (non-RS)
    _pack_shards_partial: list | None = None       # N slots, pode ter None (RS)

    if manifest.get("shards") and shards_dirs:
        try:
            from capsula.storage.pack_store import get_pack_store as _get_pack_store
            _ps = _get_pack_store(shards_dirs[0].parent / "node_storage")
            _entries = sorted(manifest["shards"], key=lambda x: x.get("sequence", 0))
            _partial = [_ps.fetch_shard(s["hash"]) for s in _entries]
            _n_avail = sum(1 for x in _partial if x is not None)

            if manifest.get("erasure", {}).get("codec") == "rs":
                # RS: basta ter K shards disponíveis
                from capsula.storage.erasure import K as _EC_K_chk
                if _n_avail >= _EC_K_chk:
                    _pack_shards_partial = _partial
            elif _n_avail == len(_entries):
                # Non-RS: precisa de todos
                _pack_shards_bytes = _partial
        except Exception:
            pass

    shard_files = sorted([p for p in bid_dir.iterdir() if p.is_file() and p.name.endswith(".shard")])
    legacy_bin_files = sorted([p for p in bid_dir.iterdir() if p.is_file() and p.name.startswith("shard_") and p.suffix == ".bin"])

    # Caso especial: BID "reference-only" (sem shards).
    # 1) Se apontar para original ainda no mempool: devolve aviso claro (aguardando mineração).
    # 2) Se apontar para outra wallet e o original for PRIVATE: não é materializável por referência.
    try:
        if len(shard_files) == 0 and len(legacy_bin_files) == 0 and manifest.get('reference'):
            o = (manifest.get('origin') or {}) if isinstance(manifest.get('origin'), dict) else {}
            orig = (o.get('original') or {}) if isinstance(o.get('original'), dict) else {}

            if orig.get('_pending_file'):
                raise RuntimeError(
                    "Atenção: este BID é uma referência e o registro original ainda está pendente no mempool "
                    "(aguardando mineração do lote). Tente novamente após minerar /ledger/mine. "
                    f"pending_file={orig.get('_pending_file')}"
                )

            # Se temos origin_wallet/origin_bid, tentamos ler o manifest do original e verificar access_mode.
            ow = manifest.get('origin_wallet')
            ob = manifest.get('origin_bid')
            if ow and ob:
                for root in shards_dirs:
                    cand = root / f"wallet_{ow}" / f"bid_{int(ob):06d}" / 'manifest.json'
                    if cand.exists():
                        try:
                            om = json.loads(cand.read_text(encoding='utf-8'))
                            am = str(om.get('access_mode') or om.get('storage_mode') or '').strip().lower()
                            if am and am != 'public':
                                raise RuntimeError(
                                    "Atenção: este BID é uma referência a um original PRIVATE em outra carteira; "
                                    "não é possível materializar por referência. Faça upload como cópia (criar shards) "
                                    "ou registre/represente o original como PUBLIC."
                                )
                        except RuntimeError:
                            raise
                        except Exception:
                            pass
    except RuntimeError:
        raise
    except Exception:
        pass

    if _pack_shards_partial is not None:
        selected_files = []
        bid_format = "rs-erasure"
    elif _pack_shards_bytes is not None:
        selected_files = []
        bid_format = "pack"
    elif len(shard_files) == 7:
        selected_files = shard_files
        bid_format = "bifrost-shard"
    elif len(legacy_bin_files) == 7:
        selected_files = legacy_bin_files
        bid_format = "legacy-bin"
    else:
        # Compat: alguns BIDs MVP guardam o arquivo original ao lado do manifest.
        # Se existir um arquivo que bate com manifest.file_hash, apenas servimos ele.
        expected = manifest.get("file_hash")
        fname = manifest.get("filename")
        if fname:
            candidate = bid_dir / fname
            if candidate.exists() and candidate.is_file() and expected:
                import hashlib as _hashlib
                h = _hashlib.sha256(candidate.read_bytes()).hexdigest()
                if h == expected:
                    Path(output_path).write_bytes(candidate.read_bytes())
                    return {"filename": fname, "format": "original-file", "route": "direct", "fingerprint": w.fingerprint}

        # fallback: resolve reference by file_hash (registry-style)
        # Se este BID é apenas manifest (referência) e não traz origin_wallet/origin_bid,
        # tentamos localizar um BID materializável pelo mesmo file_hash em qualquer wallet.
        expected = manifest.get("file_hash")
        if expected and len(shard_files) == 0 and len(legacy_bin_files) == 0:
            try:
                for root in shards_dirs:
                    for wdir in root.glob('wallet_*'):
                        if not wdir.is_dir():
                            continue
                        for cand in wdir.glob('bid_*'):
                            if not cand.is_dir():
                                continue
                            mp = cand / 'manifest.json'
                            if not mp.exists():
                                continue
                            try:
                                m2 = json.loads(mp.read_text(encoding='utf-8'))
                            except Exception:
                                continue
                            if str(m2.get('file_hash') or '') != str(expected):
                                continue
                            # precisa ter 7 shards de algum formato
                            sf = list(cand.glob('*.shard'))
                            lf = list(cand.glob('shard_*.bin'))
                            if len(sf) == 7 or len(lf) == 7:
                                bid_dir = cand
                                manifest = m2
                                filename = manifest.get('filename') or filename
                                shard_files = sorted([pp for pp in bid_dir.iterdir() if pp.is_file() and pp.name.endswith('.shard')])
                                legacy_bin_files = sorted([pp for pp in bid_dir.iterdir() if pp.is_file() and pp.name.startswith('shard_') and pp.suffix == '.bin'])
                                if len(shard_files) == 7:
                                    selected_files = shard_files
                                    bid_format = 'bifrost-shard'
                                elif len(legacy_bin_files) == 7:
                                    selected_files = legacy_bin_files
                                    bid_format = 'legacy-bin'
                                break
                        if len(shard_files) == 7 or len(legacy_bin_files) == 7:
                            break
                    if len(shard_files) == 7 or len(legacy_bin_files) == 7:
                        break
            except Exception:
                pass

        # Se o fallback resolveu (achou 7 shards), seguimos normal.
        if len(shard_files) == 7:
            selected_files = shard_files
            bid_format = "bifrost-shard"
        elif len(legacy_bin_files) == 7:
            selected_files = legacy_bin_files
            bid_format = "legacy-bin"
        else:
            all_files = sorted([p.name for p in bid_dir.iterdir() if p.is_file()])
            raise RuntimeError(
                "BID não está em formato materializável. "
                "Esperado 7 arquivos *.shard OU 7 arquivos shard_*.bin (ou arquivo original + manifest). "
                f"Encontrado: shard={len(shard_files)} legacy_bin={len(legacy_bin_files)}. "
                f"Arquivos presentes: {all_files}"
            )


    # fetch missing shards from network (modelo 1: nodes voluntários)
    # Apenas para legacy-bin por enquanto (shard_*.bin)
    if REMOTE_SHARD_FETCH and bid_format not in ("pack", "rs-erasure") and len(legacy_bin_files) < 7 and manifest.get('storage_nodes') and manifest.get('shards'):
        try:
            present = {p.name for p in legacy_bin_files}
            storage_nodes = manifest.get('storage_nodes') or {}
            for sh in (manifest.get('shards') or []):
                try:
                    fname = sh.get('filename')
                    shash = sh.get('hash')
                    color = sh.get('color')
                    if not fname or not shash or not color:
                        continue
                    if fname in present:
                        continue
                    peers = storage_nodes.get(color) or []
                    data = None
                    for peer in peers:
                        data = shard_net.fetch_shard(peer=peer, shard_hash=str(shash))
                        if data:
                            break
                    if data:
                        (bid_dir / fname).write_bytes(data)
                        present.add(fname)
                except Exception:
                    continue
            legacy_bin_files = sorted([p for p in bid_dir.iterdir() if p.is_file() and p.name.startswith('shard_') and p.suffix == '.bin'])
        except Exception:
            pass

    bifrost = _load_bifrost_module(pkg_dir)
    PrismRefractor = getattr(bifrost, "PrismRefractor")
    RainbowShard = getattr(bifrost, "RainbowShard")

    # ⭐ Reed-Solomon decode (retorna antes do prism.converge)
    if bid_format == "rs-erasure" and _pack_shards_partial is not None:
        import hashlib as _rs_h
        import struct as _rs_s

        erasure_meta = manifest.get("erasure", {})
        _K = erasure_meta.get("k", 4)
        _N = erasure_meta.get("n", 7)

        is_pub = str(manifest.get("access_mode") or "private").lower() == "public"
        # público: a chave vem do endereço do DONO (quem subiu), não de quem pede
        dono_endereco = str(manifest.get("owner") or w.address)
        base_key = (_rs_h.sha256(dono_endereco.encode()).hexdigest() if is_pub else str(w.htrfs_key))

        # Descriptografa cada shard disponível (XOR — mesmo algoritmo do uploader)
        rs_chunks: list[bytes | None] = [None] * _N
        shard_entries = sorted(manifest.get("shards", []), key=lambda x: x.get("sequence", 0))

        for entry, raw in zip(shard_entries, _pack_shards_partial):
            if raw is None:
                continue
            seq = entry.get("sequence", 0)
            color_name = entry.get("color", "")
            try:
                _shard = RainbowShard.from_bytes(raw)
                orig_len, _seq = _rs_s.unpack('>II', _shard.payload[:8])
                encrypted = _shard.payload[8:]
                chroma_base = f"{color_name}:{seq}:{base_key or 'public'}"
                chroma = _rs_h.sha256(chroma_base.encode()).digest()
                key_stream = (chroma * ((len(encrypted) // 32) + 1))[:len(encrypted)]
                decrypted = bytes(a ^ b for a, b in zip(encrypted, key_stream))
                rs_chunks[seq] = decrypted[:orig_len]
            except Exception:
                pass

        from capsula.storage.erasure import rs_decode
        original_size = manifest.get("size_original", 0)
        payload_rs = rs_decode(rs_chunks, original_size)

        # Verifica integridade
        rs_hash = _rs_h.sha256(payload_rs).hexdigest()
        expected = manifest.get("file_hash")
        if expected and rs_hash != expected:
            raise RuntimeError(
                f"RS decode: hash diverge. "
                f"Esperado={expected[:16]}... Obtido={rs_hash[:16]}... "
                f"Shards usados={sum(1 for c in rs_chunks if c is not None)}/{_N}"
            )

        n_usados = sum(1 for c in rs_chunks if c is not None)
        Path(output_path).write_bytes(payload_rs)
        return {
            "filename": filename,
            "format": "rs-erasure",
            "route": f"rs-{_K}of{_N}",
            "fingerprint": w.fingerprint,
            "shards_used": n_usados,
            "shards_available": n_usados,
            "shards_total": _N,
        }

    if _pack_shards_bytes is not None:
        shards = [RainbowShard.from_bytes(b) for b in _pack_shards_bytes]
    else:
        shards = [RainbowShard.from_bytes(p.read_bytes()) for p in selected_files]

    prism_key = _bifrost_key_for_manifest(w, manifest)
    prism = PrismRefractor(prism_key)
    payload_primary = prism.converge(shards)

    # Para legacy-bin e pack, calculamos o payload pelo algoritmo XOR (bridge shards-only)
    # e tentamos múltiplas chaves (robustez contra manifests antigos/inconsistentes).
    # O formato "pack" usa a mesma criptografia XOR do legacy-bin (uploader._derive_key).
    legacy_payload = None
    legacy_payload_candidates: list[tuple[str, bytes]] = []
    if bid_format in ("legacy-bin", "pack"):
        import hashlib as _hashlib
        import struct as _struct

        owner_addr = str(manifest.get('owner') or '')
        keys: list[tuple[str, str]] = []
        # 1) chave escolhida pelo manifest (prism_key)
        keys.append(("manifest", prism_key))
        # 2) chave private (seed-bound)
        keys.append(("private(htrfs_key)", str(w.htrfs_key)))
        # 3) chave public (owner address)
        if owner_addr:
            keys.append(("public(sha256(owner))", _hashlib.sha256(owner_addr.encode()).hexdigest()))

        # dedup keys preserving order
        seen: set[str] = set()
        uniq: list[tuple[str, str]] = []
        for label, k in keys:
            if k and k not in seen:
                seen.add(k)
                uniq.append((label, k))

        shards_sorted = sorted(shards, key=lambda s: s.sequence)

        def _compute_legacy_payload(k: str) -> bytes:
            def _legacy_derive_key(color_name: str, seq: int) -> bytes:
                base = f"{color_name}:{seq}:{k or 'public'}"
                return _hashlib.sha256(base.encode()).digest()

            out = bytearray()
            for shard in shards_sorted:
                original_len, seq = _struct.unpack('>II', shard.payload[:8])
                encrypted = shard.payload[8:]
                chroma = _legacy_derive_key(shard.color.name, seq)
                key_stream = (chroma * ((len(encrypted) // 32) + 1))[:len(encrypted)]
                decrypted = bytes(a ^ b for a, b in zip(encrypted, key_stream))
                out.extend(decrypted[:original_len])
            return bytes(out)

        for label, k in uniq:
            try:
                legacy_payload_candidates.append((label, _compute_legacy_payload(k)))
            except Exception:
                continue

        if legacy_payload_candidates:
            legacy_payload = legacy_payload_candidates[0][1]

    # escolhe payload inicial (pode ser trocado mais adiante pela verificação de hash)
    payload = payload_primary if payload_primary is not None else legacy_payload

    expected_file_hash = manifest.get("file_hash")

    # Se for legacy-bin/pack e já temos file_hash, escolhemos o payload que bater no hash.
    if bid_format in ("legacy-bin", "pack") and expected_file_hash:
        try:
            import hashlib as _hashlib
            def _h(b: bytes) -> str: return _hashlib.sha256(b).hexdigest()

            # 1) se algum legacy_payload candidato bater no hash, usa ele
            for label, lp in (legacy_payload_candidates or []):
                if lp is not None and _h(lp) == expected_file_hash:
                    payload = lp
                    break

            # 2) senão tenta payload_primary (já calculado com prism_key)
            if payload_primary is not None and _h(payload_primary) == expected_file_hash:
                payload = payload_primary
        except Exception:
            pass


    def _looks_like_caps(data: bytes) -> bool:
        """Detecta container CAPS/CAPX com checagem extra para evitar falso positivo
        quando um arquivo de texto começa com 'CAPS'.
        """
        if len(data) < 4 or data[:4] not in (b"CAPS", b"CAPX"):
            return False
        if len(data) < 4 + 13:
            return False
        try:
            import struct as _struct
            file_size, num_blocks, ver = _struct.unpack('>QIB', data[4:17])
            # versão no engine atual: 1 (public) ou 4 (private)
            if ver not in (1, 4):
                return False
            if num_blocks <= 0:
                return False
            # sanity: file_size não pode ser absurdo comparado ao payload
            if file_size > 10_000_000_000:
                return False
            return True
        except Exception:
            return False

    def _looks_like_zstd(data: bytes) -> bool:
        return len(data) >= 4 and data[:4] in (b"\x28\xB5\x2F\xFD", b"\x22\xB5\x2F\xFD")

    def _sha256_file(path: str) -> str:
        import hashlib as _hashlib
        h = _hashlib.sha256()
        with open(path, "rb") as f:
            for chunk in iter(lambda: f.read(1024 * 1024), b""):
                h.update(chunk)
        return h.hexdigest()

    def _sha256_bytes(b: bytes) -> str:
        import hashlib as _hashlib
        return _hashlib.sha256(b).hexdigest()

    # candidatos de payload
    candidates: list[tuple[str, bytes]] = [("raw", payload)]

    # regra explícita
    if manifest.get("transport") == "zstd" and not _looks_like_caps(payload):
        try:
            candidates.insert(0, ("zstd(manifest)", zstd_codec.decompress(payload)))
        except Exception:
            pass

    # sniff
    if _looks_like_zstd(payload):
        try:
            candidates.append(("zstd(sniff)", zstd_codec.decompress(payload)))
        except Exception:
            pass

    # tentativa cega (compat)
    if not _looks_like_caps(payload) and not _looks_like_zstd(payload):
        try:
            candidates.append(("zstd(blind)", zstd_codec.decompress(payload)))
        except Exception:
            pass

    strict_legacy = os.environ.get("CAPSULA_LEGACY_STRICT", "0") in ("1", "true", "True")
    errors: list[str] = []

    for label, cand in candidates:
        # rota engine
        if _looks_like_caps(cand):
            tmp_out = tempfile.NamedTemporaryFile(prefix="capsula_mat_", suffix=".out", delete=False)
            tmp_out_path = tmp_out.name
            tmp_out.close()
            try:
                engine = CapsulaCMEngine(w.htrfs_key)
                ok, msg = engine.decompress(cand, tmp_out_path)
                if not ok:
                    errors.append(f"{label}: engine.decompress falhou: {msg}")
                    try: os.remove(tmp_out_path)
                    except: pass
                    continue

                if expected_file_hash:
                    out_hash = _sha256_file(tmp_out_path)
                    if out_hash != expected_file_hash:
                        errors.append(f"{label}: engine ok mas sha256(output) != file_hash")
                        try: os.remove(tmp_out_path)
                        except: pass
                        continue

                Path(output_path).write_bytes(Path(tmp_out_path).read_bytes())

                try: os.remove(tmp_out_path)
                except: pass

                return {"filename": filename, "format": bid_format, "route": f"engine:{label}", "fingerprint": w.fingerprint}
            except Exception as e:
                errors.append(f"{label}: exceção engine: {e}")
                try: os.remove(tmp_out_path)
                except: pass
                continue

        # rota raw bytes
        if expected_file_hash:
            if _sha256_bytes(cand) != expected_file_hash:
                errors.append(f"{label}: sha256(payload) != file_hash")
                continue
            Path(output_path).write_bytes(cand)
            return {"filename": filename, "format": bid_format, "route": f"raw:{label}", "fingerprint": w.fingerprint}

        # sem hash: MVP
        if not strict_legacy:
            Path(output_path).write_bytes(cand)
            return {"filename": filename, "format": bid_format, "route": f"raw:{label}", "fingerprint": w.fingerprint}

    raise RuntimeError(
        "Materialização falhou (nenhuma rota inversa bateu com o manifesto). "
        f"format={bid_format} expected_file_hash={'yes' if expected_file_hash else 'no'} "
        f"tentativas={len(candidates)} detalhes={errors}"
    )
