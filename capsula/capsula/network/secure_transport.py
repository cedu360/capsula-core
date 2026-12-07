#!/usr/bin/env python3
"""
🔒 SECURE TRANSPORT - X25519 + AES-GCM
"""

import asyncio
from cryptography.hazmat.primitives.asymmetric.x25519 import X25519PrivateKey, X25519PublicKey
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.kdf.hkdf import HKDF
from cryptography.hazmat.primitives import serialization


class EncryptedConnection:
    def __init__(self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter, 
                 shared_key: bytes, is_initiator: bool):
        self.reader = reader
        self.writer = writer
        
        if is_initiator:
            send_key = shared_key[:32]
            recv_key = shared_key[32:]
        else:
            recv_key = shared_key[:32]
            send_key = shared_key[32:]
        
        self.cipher_send = AESGCM(send_key)
        self.cipher_recv = AESGCM(recv_key)
        self.nonce_send = 0
        self.nonce_recv = 0
    
    async def read_message(self) -> bytes:
        try:
            len_bytes = await self.reader.readexactly(4)
            msg_len = int.from_bytes(len_bytes, 'big')
            
            if msg_len > 10 * 1024 * 1024:
                raise ValueError("Mensagem muito grande")
            
            payload = await self.reader.readexactly(msg_len)
            nonce = payload[:12]
            ciphertext = payload[12:]
            
            plaintext = self.cipher_recv.decrypt(nonce, ciphertext, None)
            self.nonce_recv += 1
            return plaintext
            
        except asyncio.IncompleteReadError:
            return b''
        except Exception as e:
            return b''
    
    async def write_message(self, data: bytes):
        nonce = self.nonce_send.to_bytes(12, 'little')
        ciphertext = self.cipher_send.encrypt(nonce, data, None)
        payload = nonce + ciphertext
        msg_len = len(payload).to_bytes(4, 'big')
        
        self.writer.write(msg_len + payload)
        await self.writer.drain()
        self.nonce_send += 1


class SecureHandshake:
    @staticmethod
    async def perform_handshake(reader: asyncio.StreamReader, 
                               writer: asyncio.StreamWriter,
                               is_initiator: bool) -> EncryptedConnection:
        private_key = X25519PrivateKey.generate()
        public_key = private_key.public_key()
        public_bytes = public_key.public_bytes(
            encoding=serialization.Encoding.Raw,
            format=serialization.PublicFormat.Raw
        )
        
        writer.write(len(public_bytes).to_bytes(4, 'big') + public_bytes)
        await writer.drain()
        
        len_bytes = await reader.readexactly(4)
        peer_len = int.from_bytes(len_bytes, 'big')
        peer_bytes = await reader.readexactly(peer_len)
        peer_key = X25519PublicKey.from_public_bytes(peer_bytes)
        
        shared_secret = private_key.exchange(peer_key)
        
        hkdf = HKDF(
            algorithm=hashes.SHA256(),
            length=64,
            salt=None,
            info=b'capsula_p2p_v1'
        )
        keys = hkdf.derive(shared_secret)
        
        return EncryptedConnection(reader, writer, keys, is_initiator)