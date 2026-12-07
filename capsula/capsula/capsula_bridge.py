#!/usr/bin/env python3
"""
🔗 Capsula Bridge - SEM arquivo original (apenas 7 shards)
"""

import sys
from pathlib import Path

script_dir = Path(__file__).parent.resolve()
project_root = script_dir.parent
sys.path.insert(0, str(project_root))
sys.path.insert(0, str(script_dir / "wallet"))

import asyncio
import json
import hashlib
import click
import zlib
import struct
from typing import Optional, List
from enum import Enum

try:
    import blocks, capsula
    if not hasattr(capsula, 'blocks'):
        capsula.blocks = blocks
        sys.modules['capsula.blocks'] = blocks
except:
    pass

from capsula_wallet import Wallet, SessionManager


class BifrostColor(Enum):
    RED = 0; ORANGE = 1; YELLOW = 2; GREEN = 3; BLUE = 4; INDIGO = 5; VIOLET = 6


class RainbowShard:
    def __init__(self, color, payload, target_reino, source_reino, sequence=0):
        self.color = color
        self.payload = payload
        self.target_reino = target_reino
        self.source_reino = source_reino
        self.sequence = sequence
    
    def to_bytes(self) -> bytes:
        header = struct.pack('>BBIIf', 
            self.color.value, self.source_reino, self.target_reino, 
            self.sequence, 0.0
        )
        return header + self.payload
    
    @classmethod
    def from_bytes(cls, data: bytes):
        color, src, tgt, seq, ts = struct.unpack('>BBIIf', data[:14])
        return cls(BifrostColor(color), data[14:], tgt, src, seq)


class PrismRefractor:
    def __init__(self, wallet_key=None):
        self.wallet_key = wallet_key
        self.colors = list(BifrostColor)
    
    def derive_key(self, color_name: str, seq: int) -> bytes:
        base = f"{color_name}:{seq}:{self.wallet_key or 'public'}"
        return hashlib.sha256(base.encode()).digest()
    
    def refract(self, caps_data: bytes, source_reino: int) -> List['RainbowShard']:
        shards = []
        chunk_size = max(1, len(caps_data) // 7)
        
        for i, color in enumerate(self.colors):
            target_reino = ((source_reino + i) % 9) + 1
            start = i * chunk_size
            end = start + chunk_size if i < 6 else len(caps_data)
            chunk = caps_data[start:end]
            original_len = len(chunk)
            
            if len(chunk) < chunk_size:
                chunk = chunk.ljust(chunk_size, b'\x00')
            
            chroma_key = self.derive_key(color.name, i)
            key_stream = (chroma_key * ((len(chunk) // 32) + 1))[:len(chunk)]
            encrypted = bytes(a ^ b for a, b in zip(chunk, key_stream))
            
            payload = struct.pack('>II', original_len, i) + encrypted
            
            shard = RainbowShard(
                color=color,
                payload=payload,
                target_reino=target_reino,
                source_reino=source_reino,
                sequence=i
            )
            shards.append(shard)
        
        return shards
    
    def converge(self, shards: List['RainbowShard']) -> Optional[bytes]:
        if len(shards) != 7:
            return None
        
        shards.sort(key=lambda x: x.sequence)
        result = bytearray()
        
        for shard in shards:
            original_len, seq = struct.unpack('>II', shard.payload[:8])
            encrypted = shard.payload[8:]
            
            chroma_key = self.derive_key(shard.color.name, seq)
            key_stream = (chroma_key * ((len(encrypted) // 32) + 1))[:len(encrypted)]
            decrypted = bytes(a ^ b for a, b in zip(encrypted, key_stream))
            
            result.extend(decrypted[:original_len])
        
        return bytes(result)


class CapsulaSystem:
    def __init__(self, wallet_path: Optional[str] = None):
        try:
            path = SessionManager.require_wallet(wallet_path)
            self.wallet = Wallet.load(path)
            print(f"   📂 Wallet: {self.wallet.fingerprint}")
        except RuntimeError:
            print("❌ Crie uma wallet primeiro")
            raise
        
        self.wallet_fp = self.wallet.fingerprint
        self.shards_base = project_root / "shards" / f"wallet_{self.wallet_fp}"
        self.prism = PrismRefractor(wallet_key=self.wallet.htrfs_key)
    
    def upload_file(self, file_path: str) -> dict:
        """Upload APENAS os 7 shards (sem arquivo original)"""
        file_path = Path(file_path)
        if not file_path.exists():
            raise FileNotFoundError(f"Arquivo não encontrado: {file_path}")
        
        print(f"\n📦 Upload: {file_path.name}")
        
        with open(file_path, 'rb') as f:
            original_data = f.read()
        
        original_size = len(original_data)
        print(f"   📊 Tamanho: {original_size} bytes")
        
        # Bifrost
        source_reino = int(self.wallet_fp[:2], 16) % 9 + 1
        rainbow_shards = self.prism.refract(original_data, source_reino)
        
        print(f"   ✨ Criados {len(rainbow_shards)} shards cromáticos")
        
        # Cria BID
        bid = self.wallet.get_next_bid()
        bid_dir = self.shards_base / f"bid_{bid:06d}"
        bid_dir.mkdir(parents=True, exist_ok=True)
        
        # Salva APENAS os 7 shards (nada mais!)
        shards_manifest = []
        for i, shard in enumerate(rainbow_shards):
            shard_bytes = shard.to_bytes()
            shard_hash = hashlib.sha256(shard_bytes).hexdigest()
            
            shard_filename = f"shard_{shard.color.name}_{i:02d}_{shard_hash[:8]}.bin"
            shard_path = bid_dir / shard_filename
            
            with open(shard_path, 'wb') as f:
                f.write(shard_bytes)
            
            shards_manifest.append({
                'hash': shard_hash,
                'color': shard.color.name,
                'sequence': shard.sequence,
                'target_reino': shard.target_reino,
                'filename': shard_filename,
                'size': len(shard_bytes)
            })
            
            print(f"   🌈 {shard.color.name:7} (Reino {shard.target_reino}): {len(shard_bytes)} bytes")
        
        # Salva APENAS o manifesto (nada mais!)
        manifest = {
            'filename': file_path.name,
            'file_hash': hashlib.sha256(original_data).hexdigest(),
            'size_original': original_size,
            'shards_count': len(rainbow_shards),
            'shards': shards_manifest,
            'bifrost': {
                'source_reino': source_reino,
                'prism_version': '2.0',
                'colors': [s['color'] for s in shards_manifest]
            },
            'owner': self.wallet.address,
            'fingerprint': self.wallet.fingerprint,
            'bid': bid,
            'version': '3.0-bifrost'
        }
        
        with open(bid_dir / "manifest.json", 'w') as f:
            json.dump(manifest, f, indent=2)
        
        # ATUALIZA WALLET (salva o novo bid_counter)
        self.wallet.save()
        
        print(f"\n✅ BID {bid} criado!")
        print(f"   📁 Apenas {len(rainbow_shards)} shards + manifesto")
        print(f"   🚫 Arquivo original NÃO salvo (só reconstruível pelos 7 shards)")
        
        return {'bid': bid, 'shards': len(rainbow_shards)}
    
    def download_file(self, bid: int, output_path: str) -> bool:
        """Download reconstruindo dos shards APENAS"""
        bid_dir = self.shards_base / f"bid_{bid:06d}"
        
        if not bid_dir.exists():
            print(f"❌ BID {bid} não existe")
            return False
        
        manifest_path = bid_dir / "manifest.json"
        if not manifest_path.exists():
            return False
        
        with open(manifest_path, 'r') as f:
            manifest = json.load(f)
        
        filename = manifest.get('filename', f'arquivo_{bid}')
        print(f"\n⬇️  Download: {filename}")
        
        if 'shards' not in manifest:
            print(f"   ❌ Formato inválido")
            return False
        
        print(f"   🧩 Reconstruindo {manifest['shards_count']} shards...")
        
        rainbow_shards = []
        shards_info = manifest['shards']
        
        for shard_info in shards_info:
            shard_file = bid_dir / shard_info['filename']
            
            if not shard_file.exists():
                print(f"   ❌ Shard não encontrado: {shard_info['filename']}")
                return False
            
            with open(shard_file, 'rb') as f:
                shard_bytes = f.read()
            
            shard = RainbowShard.from_bytes(shard_bytes)
            rainbow_shards.append(shard)
            print(f"   🌈 {shard.color.name:7} OK")
        
        print(f"   🔮 Convergindo prisma...")
        reconstructed = self.prism.converge(rainbow_shards)
        
        if not reconstructed:
            print(f"   ❌ Falha na convergência!")
            return False
        
        if hashlib.sha256(reconstructed).hexdigest() != manifest['file_hash']:
            print(f"   ❌ Arquivo corrompido!")
            return False
        
        with open(output_path, 'wb') as f:
            f.write(reconstructed)
        
        print(f"✅ Reconstruído: {output_path} ({len(reconstructed)} bytes)")
        return True
    
    def inspect_bid(self, bid: int):
        """Inspeciona apenas shards (sem arquivo original)"""
        bid_dir = self.shards_base / f"bid_{bid:06d}"
        
        if not bid_dir.exists():
            print(f"❌ BID {bid} não existe")
            return
        
        print(f"\n🔍 BID {bid}:")
        print(f"📁 {bid_dir}")
        
        # Lista APENAS shards e manifesto
        items = list(bid_dir.iterdir())
        shards_files = [i for i in items if i.name.startswith('shard_') and i.name.endswith('.bin')]
        manifest_file = bid_dir / "manifest.json"
        
        print(f"\n   🧩 {len(shards_files)} shard(s):")
        for sf in sorted(shards_files):
            print(f"      📄 {sf.name} ({sf.stat().st_size} bytes)")
        
        if manifest_file.exists():
            print(f"   📋 manifest.json")
            with open(manifest_file, 'r') as f:
                data = json.load(f)
            print(f"      └─ Arquivo original: {data.get('filename')}")
            print(f"      └─ Hash: {data.get('file_hash', 'N/A')[:16]}...")
            print(f"      └─ Reconstruível: Sim (7 shards necessários)")
        
        # Verifica se tem arquivo original (não deveria ter!)
        originals = [i for i in items if i.is_file() and not i.name.startswith('shard_') and i.name != 'manifest.json']
        if originals:
            print(f"\n   ⚠️  AVISO: Arquivos extras encontrados (não deveria existir):")
            for o in originals:
                print(f"      🗑️  {o.name}")


@click.group()
def cli():
    """🧊 Capsula Bridge - Apenas Shards (Sem Original)"""
    pass


@cli.command()
def create():
    """🆕 Nova wallet"""
    w = Wallet()
    w.save()
    print(f"✅ {w.fingerprint}")
    print(f"📝 {' '.join(w.get_seed_words())}")


@cli.command()
@click.argument('arquivo')
@click.option('--wallet', '-w', help='Wallet')
def upload(arquivo, wallet):
    """📤 Upload (apenas 7 shards, sem arquivo original)"""
    async def _up():
        try:
            capsula = CapsulaSystem(wallet_path=wallet)
            result = capsula.upload_file(arquivo)
            print(f"\n🎉 BID {result['bid']} criado com {result['shards']} shards!")
            print(f"   💡 Para recuperar: download {result['bid']} --output ./arquivo")
        except Exception as e:
            print(f"❌ {e}")
    asyncio.run(_up())


@cli.command()
@click.argument('bid', type=int)
@click.option('--output', '-o', required=True)
@click.option('--wallet', '-w', help='Wallet')
def download(bid, output, wallet):
    """⬇️  Download (reconstrói dos 7 shards)"""
    try:
        capsula = CapsulaSystem(wallet_path=wallet)
        success = capsula.download_file(bid, output)
        if not success:
            print("❌ Falhou")
    except Exception as e:
        print(f"❌ {e}")


@cli.command()
@click.argument('bid', type=int)
@click.option('--wallet', '-w', help='Wallet')
def inspect(bid, wallet):
    """🔍 Inspeciona (verifica se tem arquivos extras)"""
    try:
        capsula = CapsulaSystem(wallet_path=wallet)
        capsula.inspect_bid(bid)
    except Exception as e:
        print(f"❌ {e}")


if __name__ == '__main__':
    cli()