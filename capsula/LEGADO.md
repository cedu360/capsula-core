# O que ainda é antigo no core, e por que ficou

Levantado na revisão de 2026-12-07. Uma implementação por função é o objetivo; o
que está abaixo não pôde sair ainda porque código vivo depende dele.

| Caminho | O que é | Por que ficou |
|---|---|---|
| `capsula/consensus/block_validator.py` | hash e estrutura do bloco | usado por `consenso/regras.py`, `consenso/bft.py`, `node/genesis.py` e a API. Não tem assinatura. Mudar de pasta é só renomear, mas mexe em muitos imports. |
| `capsula/consensus/signing.py`, `node_registry.py`, `client.py` | canal entre nós (corpo assinado com **Ed25519**) e lista de nós | usado pela API (`/node/...`, `verify_body`) e por `storage/fs_event_ledger.py`. Trocar pela assinatura da Capsula exige trocar a chave de cada nó. |
| `capsula/consensus/validator.py` | validador antigo (prova de armazenamento) | só `network/full_node.py`, que é a rede P2P antiga. |
| `crypto/chat_crypto.py` | chat ponta a ponta com **X25519** | navegador e Python usam o mesmo; trocar mexe no frontend. |
| `Wallet.private_key`, `Wallet.public_hash` | `SHA256(seed)`: derivação antiga | **não** é a chave de assinatura (essa é `_auth_seed`). Ficou porque `wallet_recover` e `streaming/accessible_file.py` ainda leem. |
| `Wallet.htrfs_key` | chave que cifra arquivos (HTRFS) | **em uso**: uploader, materializer, cliente. Não é a de assinatura. |

Já tirados nesta revisão: `crypto/signature.py` e `services/document_signer.py`
(outra derivação de chave, sem uso), `streaming/accessible_file.py.py` (cópia),
`capsula/.venv`, pastas `shards/` com dados de teste, `test_stream_*`,
`test_future_*`, `test_loc_*`, `ledger_index.db` e os arquivos de carteira.

Testes: `python tests/rodar_todos.py` roda cada arquivo em processo próprio (em um
processo só, o primeiro arquivo fixa o `CAPSULA_HOME` de todos). Hoje só
`tests/test_verificador.py` falha, porque o manifesto da interface precisa ser
assinado de novo pelo mantenedor.
