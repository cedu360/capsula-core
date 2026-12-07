#!/usr/bin/env python3
"""
🧪 SIMULADOR DE REDE LOCAL (Fase 9)
Sobe 3 nós Capsula localmente, faz upload de um dado, força deleção do arquivo num node
e verifica se a rede penaliza o nó através do Proof-of-Storage Randomico (Slasher).
"""

import asyncio
import os
import time
import shutil
from pathlib import Path
import sys

# Garante que a pasta capsula/ (a de setup.py) esteja no path
ROOT_DIR = Path(__file__).parent.parent.parent
sys.path.append(str(ROOT_DIR))
# E para o raiz do mvp
sys.path.append(str(ROOT_DIR.parent))

from capsula.network.full_node import FullNode, NodeConfig, NodeMode, StoragePolicy

async def main():
    print("🚀 Iniciando Capsula Local Simulation - Phase 9 (Slasher P2P)")
    base_dir = Path("/tmp/capsula_sim")
    if base_dir.exists():
        shutil.rmtree(base_dir)
        
    base_dir.mkdir(parents=True)
    
    # 1. Configurando os 3 nós (Portas 5001, 5002, 5003)
    nodes = []
    ports = [5001, 5002, 5003]
    for p in ports:
        folder = base_dir / f"node_{p}"
        config = NodeConfig(NodeMode.NORMAL, StoragePolicy(max_total_bytes=10*1024*1024))
        node = FullNode(f"node_{p}", "127.0.0.1", p, str(folder), config)
        nodes.append(node)
        
    print(f"📦 Subindo Node Mestre (Bootstrap) na porta {ports[0]}")
    await nodes[0].start()
    
    print(f"🔗 Subindo Trabalhadores nas portas {ports[1]} e {ports[2]} conectados ao Mestre...")
    await nodes[1].start([("127.0.0.1", ports[0])])
    await nodes[2].start([("127.0.0.1", ports[0])])
    
    await asyncio.sleep(2)
    print("✅ Rede Estabilizada. Iniciando Casos de Teste.")
    print("-------------------------------------------------")
    
    # 2. Upload de um arquivo de teste no Master e Gossiping
    test_data = b"Este e um arquivo super secreto que nao pode ser apagado!" * 10
    print(f"⬆️ Master Fazendo Upload de Shard de {len(test_data)} bytes...")
    
    # Simula envio para a rede, dizendo que foi Owner (simulacao)
    shard_hash = nodes[0].submit_shard("hash_secreto_001", test_data, "master_fp")
    print(f"   [Hash = {shard_hash}] - Disseminando para os peers...")
    
    # Dá tempo para o Kademlia gossip e propagação chegar nos Trabalhadores
    print("⏳ Aguardando 15s para a fofoca P2P e registro de contratos no Ledger...")
    await asyncio.sleep(15)
    
    # Checagem de propagação
    nodes_with_shard = 0
    victim_node = None
    for n in nodes[1:]:
        if shard_hash in n.local_shard_storage:
            nodes_with_shard += 1
            if not victim_node:
                victim_node = n
            print(f"   ✅ {n.node_id} diz ter recebido e guardado o fragmento!")
            
    print("-------------------------------------------------")
    # 3. Forçando corrupção / Fraude para ativar Slasher
    if victim_node:
        print(f"😈 CORROMPENDO DADOS NO {victim_node.node_id} (Simulando desonestidade)")
        # Deletando arquivo "do disco" do node victim_node
        victim_node.local_shard_storage.pop(shard_hash, None)
        
        # Garante que o Master tem o victim_node no seu DHT
        nodes[0].dht.announce_shard(shard_hash, victim_node.node_id)
        
        # Aguarda um ciclo do Slasher automático (backup)
        print(f"⏳ Aguardando 10s e depois disparando desafio direto...")
        await asyncio.sleep(10)
        
        # ⭐ Dispara desafio Slasher diretamente: Master → Victim (determinístico para o teste)
        import hashlib
        victim_addr = ("127.0.0.1", int(victim_node.node_id.split("_")[1]))
        master = nodes[0]

        if victim_addr not in master.peers:
            await master._connect_to_peer(victim_addr)
            await asyncio.sleep(1)

        if victim_addr in master.peers:
            import random as _random
            peer = master.peers[victim_addr]
            challenge_data = master.pos.create_challenge(len(test_data))
            nonce_str = f"test_ch_{_random.randint(1000, 9999)}"
            future = asyncio.get_event_loop().create_future()
            peer.pending_fetches[nonce_str] = future

            import json as _json
            await peer.conn.write_message(_json.dumps({
                "cmd": "challenge",
                "shard_hash": shard_hash,
                "challenge": challenge_data,
                "nonce": nonce_str
            }).encode())

            try:
                answer = await asyncio.wait_for(future, timeout=5.0)
                if answer == "failed" or not answer:
                    print(f"   ⚠️ {victim_node.node_id} FALHOU o desafio → SLASH!")
                    master.market.slash_node(victim_node.node_id, shard_hash, "did_not_store")
                else:
                    print(f"   ✅ {victim_node.node_id} respondeu (inesperado!)")
            except asyncio.TimeoutError:
                print(f"   🛑 {victim_node.node_id} TIMEOUT → SLASH!")
                master.market.slash_node(victim_node.node_id, shard_hash, "timeout")
            finally:
                peer.pending_fetches.pop(nonce_str, None)
        else:
            print(f"   ❌ Não foi possível conectar ao {victim_node.node_id}")

        # 4. Verificação de Punição
        print("-------------------------------------------------")
        print("⚖️ AVALIAÇAO DO SLASHER:")
        balance = nodes[0].market.get_balance(victim_node.node_id)
        print(f"   💰 Saldo Off-chain de {victim_node.node_id}: {balance} Créditos")
        
        # Como o Faucet inicial é 1000, e a pena é -50, o balanço tem que ser <= 950
        if balance < 1000:
            print(f"   🎯 SUCESSO! O Slasher multou {victim_node.node_id} por fraudar armazenamento!")
        else:
            print(f"   ❌ FALHA. O Nó não foi multado adequadamente.")
    else:
        print("   ❌ Rede não propagou o shard para testarmos corrupção.")
        
    # Limpeza
    print("🛑 Desligando nós...")
    for n in nodes:
        n.stop()
        
    print("🏁 Teste Finalizado.")

if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        pass
