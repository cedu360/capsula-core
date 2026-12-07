# Chave de trancar da Capsula e mensagens entre carteiras: formato exato

Para quem vai escrever a mesma conta em outra linguagem (o app, por exemplo). A referência é
`capsula/crypto/capsula_tranca.py` (a chave) com `capsula/crypto/chat_crypto.py` e
`capsula/crypto/chat_provas.py` (as mensagens); `capsula/frontend/chaves.js` faz o mesmo no
navegador; `tests/vetores_tranca.json` tem as respostas certas.

ESTUDO: desenho, parâmetros e código sem revisão de especialista. A conta não é de tempo
constante. Rede de teste, moedas sem valor.

## O que mudou

As mensagens usavam X25519 (curva elíptica) para combinar o segredo. Agora usam a chave de
trancar da Capsula, a mesma do estudo público `capsula-key` (`capsula_ref.py`, nível 640, sem
blocos), com a troca de matriz por época (`capsula_v6`). O nó só aceita o formato novo.

Continuam iguais: HKDF-SHA256 e AES-256-GCM para cifrar o texto, a assinatura da Capsula para
provar quem publicou a chave e quem mandou a mensagem, e as rotas.

## Peças

- `M(x, t)` = SHAKE-256 de `x` com saída de `t` bytes (aqui `t` passa de 136: é preciso espremer vários blocos).
- `H(p1, p2, ..., t)` = `M(p1 | "|" | p2 | "|" | ..., t)`: as partes coladas com o byte `7c` entre elas. Etiquetas em ASCII.
- `u16(v)` = cada número em 2 bytes, byte mais alto primeiro.
- Constantes: `N = 640`, `NB = 8`, `Q = 32768`, `LEN = 16`.
- `MAPA` = 100 bytes: para `i` e `j` de 0 a 9, a raiz digital de `i*j` (9 quando `i*j` é múltiplo de 9, inclusive zero; senão `i*j mod 9`).
- `T_RUIDO = [4643, 13363, 20579, 25843, 29227, 31145, 32103, 32525, 32688, 32744, 32761, 32766]`.

## Tabela pública A

Igual para todos. `A` tem 640 linhas por 640 colunas:

```
fluxo = M("capsula-ref-640" | MAPA, 2 * 640 * 640)        (sem o "|" de H: é concatenação direta)
A[i][j] = u16 na posição (i*640 + j) do fluxo, com o bit mais alto zerado (AND 32767)
```

## Ruído

`ruido(etiqueta, semente, n)` devolve `n` números de -12 a 12:

```
r = os n números u16 de H(etiqueta, semente, 2*n)
para cada r:  t = r >> 1;  tam = quantos limites de T_RUIDO são menores que t (t > limite)
              valor = -tam se o bit mais baixo de r é 1, senão +tam
```

## Chave de uma semente

Entrada: `semente` de 32 bytes.

```
bits   = H("matriz", semente, 640)                 (640 bytes = 5.120 bits)
S[k][j] = bit número (k*8 + j) de bits, contando do bit mais alto de cada byte      (640 x 8, zeros e uns)
E      = ruido("e", semente, 640*8)                 (E[i][j] na posição i*8 + j)
B      = (A · S + E) mod 32768                      (640 x 8)
publica = u16(B), linha por linha                   (10.240 bytes)
recusa  = H("recusa", semente, 16)
digital(publica) = H("digital", publica, 32)
```

A privada é `S` e `recusa` (e a própria `publica`, que entra na conta de abrir). Uma pública só
é válida com 10.240 bytes e todo número abaixo de 32.768 (bit mais alto de cada par zerado).

## Trancar

Entrada: `publica` e `mu`, 16 bytes sorteados. Saída: `segredo` (16 bytes) e `pacote` (10.368 bytes).

```
g   = H("g", digital(publica), mu, 48);   sem = g[0..32],  k = g[32..48]
S1  = ruido("s1", sem, 8*640)             (8 x 640, posição i*640 + x)
E1  = ruido("e1", sem, 8*640)
E2  = ruido("e2", sem, 8*8)               (8 x 8, posição i*8 + j)
m[i][j] = os 2 bits de mu na posição 2*(i*8 + j), lendo mu como um número de 128 bits com o byte mais alto primeiro
C1  = (S1 · A + E1) mod 32768             (8 x 640)
C2  = (S1 · B + E2 + m * 8192) mod 32768  (8 x 8)
pacote  = u16(C1) | u16(C2)
segredo = H("ss", pacote, k, 16)
```

## Abrir

Entrada: a chave (`S`, `recusa`, `publica`) e o `pacote`.

```
C1, C2 = as duas partes do pacote
d[i][j] = (C2[i][j] - soma em x de C1[i][x] * S[x][j]) mod 32768
m[i][j] = ((d[i][j] + 4096) >> 13) AND 3
mu      = os 64 valores m de volta num número de 128 bits (mesma posição de "Trancar"), em 16 bytes
(pacote2, k) = refazer "Trancar" com esta publica e este mu
segredo = H("ss", pacote, k, 16)        se pacote2 == pacote
segredo = H("ss", pacote, recusa, 16)   se não (pacote mexido: sai um segredo que não serve)
```

## Épocas

A matriz troca a cada 7 dias; a semente não troca.

```
epoca            = parte inteira de (segundos desde 1970 em UTC / 604800)
semente_da_epoca = H("epoca", semente_do_chat, <epoca em decimal ASCII>, 32)
chave da época   = "Chave de uma semente" aplicada à semente_da_epoca
```

O estudo `capsula_v6` amarrava as épocas ao dono por uma árvore de impressões digitais. Aqui
quem amarra é a assinatura do endereço no cartão (abaixo), e por isso não há limite de épocas.

O que a troca dá: cada matriz fica exposta por pouco tempo e descobrir a de uma época não revela
a semente nem as outras. O que ela não dá: quem tem as 24 palavras refaz todas as épocas, então
mensagens antigas guardadas por alguém seriam abertas se as palavras vazassem.

## Na carteira

```
seed            = seed BIP-39 de 64 bytes (PBKDF2 das palavras, com a senha extra)
semente_do_chat = sha256("capsula_tranca_v1:" | seed)
```

A semente da assinatura continua `sha256("capsula_auth_v1:" | seed)`: as duas chaves saem das
mesmas palavras e uma não revela a outra.

## Cartão (a chave pública da época, com a prova do dono)

```json
{ "address": "CAPS...", "epoca": 2976, "pubkey": "<20.480 hex>", "chave": "<chave pública da assinatura, 64 hex>", "assinatura": "<hex>" }
```

A assinatura da Capsula (nível forte) é sobre o texto UTF-8:

```
capsula-chat-chave-v2\n<address>\n<epoca em decimal>\n<pubkey em hex minúsculo>
```

Conferir antes de trancar: `epoca` é inteiro de 0 a 2^31-1; `pubkey` é válida; o endereço que sai
de `chave` é `address`; a assinatura confere; `epoca` não passa da época de agora mais 1.

- `POST /chat/pubkey/register` (pedido assinado): corpo `{ "epoca", "pubkey", "assinatura" }`. O nó
  só aceita a época de agora, a anterior ou a seguinte. Resposta: `{ ok, address, epoca, publicada_em_nos }`.
- `GET /chat/pubkey/{address}`: devolve o cartão.
- O nó guarda um cartão por endereço e só troca por outro da mesma época ou de uma mais nova.

A carteira publica o cartão da época de agora ao abrir, e de novo quando a época vira.

Limite: um nó desonesto pode continuar entregando um cartão antigo (e verdadeiro) de alguém. A
mensagem ainda só é aberta pelo dono; o que se perde é a troca de matriz naquele envio.

## Mensagem

Quem escreve, com o cartão do destinatário já conferido:

```
(segredo, pacote) = Trancar(pubkey do cartão, mu sorteado)
chave_aes  = HKDF-SHA256(entrada = segredo, salt = 32 zeros, info = "CAPSULA_CHAT_AES_v2", 32 bytes)
nonce      = 12 bytes sorteados
ciphertext = AES-256-GCM(chave_aes, nonce, texto em UTF-8, sem dados extras)      (texto cifrado | etiqueta de 16 bytes)
```

```json
{ "epoca": 2976, "token": "<pacote, 20.736 hex>", "nonce": "<24 hex>", "ciphertext": "<hex>",
  "remetente": { "chave": "<chave pública da assinatura>", "assinatura": "<hex>" } }
```

`epoca` é a do cartão usado. A assinatura do remetente é sobre o texto UTF-8:

```
capsula-chat-msg-v2\n<de>\n<para>\n<timestamp>\n<epoca>\n<token>\n<nonce>\n<ciphertext>
```

(hex em minúsculo; `timestamp` em ISO 8601 com fuso, o mesmo texto enviado no pedido.)

- `POST /chat/send` (pedido assinado): corpo `{ "to_address", "timestamp", "encrypted" }`. O nó confere
  o formato (época inteira, token de 20.736 hex, nonce de 24 hex, texto cifrado de até 32.800 hex),
  o horário (até 10 minutos de diferença) e a assinatura do remetente. Formato antigo: erro 400.
- `POST /chat/inbox` (pedido assinado): devolve as mensagens ainda fechadas.

Quem recebe: refaz a chave da época escrita em `encrypted.epoca`, abre o `token`, deriva a
`chave_aes`, decifra e confere a assinatura do remetente. Não mudaram: a confirmação
(`capsula-chat-ack-v1`, `POST /chat/confirmar`) e o desafio do aviso em tempo real (`capsula-chat-ws-v1`).

## Tamanhos

| peça | bytes |
|---|---|
| chave pública de trancar (uma por época) | 10.240 |
| pacote (`token`) | 10.368 |
| segredo | 16 |
| assinatura que acompanha o cartão e cada mensagem | 49.925 |

Os números 9.600 e 9.720 que aparecem no estudo são os mesmos dados com 15 bits por número.
Aqui cada número ocupa 2 bytes inteiros, como em `capsula_ref.py`, para a conta ser igual em
todas as linguagens.

## Limites, ditos de uma vez

- A chave de trancar é um estudo. Ninguém de fora analisou o desenho nem os parâmetros (640, 8,
  ruído de desvio 2,8, segredo de zeros e uns). O alvo é 128 bits e não há prova disso.
- O segredo tem 16 bytes: a chave AES de 256 bits não vale mais que 128 bits.
- Sair do X25519 troca uma peça revisada pelo mundo por uma que não foi. Em rede de teste é uma
  escolha aceitável; para guardar segredo de verdade, não.
- A conta não esconde tempo de execução.
- A troca de matriz por época não protege mensagens antigas se as 24 palavras vazarem.

## Vetores

`tests/vetores_tranca.json` (gerado por `tests/gera_vetores_tranca.py`):

- `mistura`: saídas longas do SHAKE-256 com partes separadas por `|`.
- `tabela`: os 8 primeiros números de `A` e o sha256 da tabela inteira em `u16`.
- `ruido`: os 24 primeiros números de `ruido("e", 00..1f)`.
- `chaves`: 4 sementes com `mu` fixo: digital, recusa, sha256 da pública e do pacote, segredo, e o
  segredo que sai quando o byte 77 do pacote é mexido (XOR 4). A primeira traz a pública e o pacote
  inteiros, e é a mesma de `capsula-key/vetor_de_teste.json`.
- `epocas`: horário para época, e semente da época.
- `carteiras`: 4 frases de teste com a semente do chat e o sha256 da pública de uma época.
- `cartao`: um cartão sem a assinatura, com o sha256 do texto que se assina.
- `mensagem`: uma mensagem completa com `mu` e `nonce` fixos: segredo, chave AES, `encrypted` e o
  sha256 do texto que o remetente assina. Quem tem a frase de quem recebe consegue abrir.

Conferem: `python tests/test_vetores_tranca.py` (Python e JavaScript) e
`python tests/test_chaves_navegador.py` (navegador e Python trocando mensagens nos dois sentidos).
