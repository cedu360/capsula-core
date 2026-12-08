# Assinatura da Capsula (sem contador): formato exato

Para quem vai escrever a mesma conta em outra linguagem (o app, por exemplo). A
referência é `capsula/crypto/capsula_assinatura.py`; `capsula/frontend/chaves.js` faz o
mesmo no navegador; `tests/vetores_assinatura.json` tem as respostas certas.

ESTUDO: desenho e código sem revisão de especialista. Rede de teste, moedas sem valor.

## Peças

- `M(x, t)` = SHAKE-256 de `x` com saída de `t` bytes.
- `rot(r)` = 1 byte com o tamanho do rótulo, depois o rótulo em ASCII. Ex.: `rot("pai")` = `03 70 61 69`.
- `ender(camada, arvore, tipo, x, y, z)` = 22 bytes: camada (1), árvore (8), tipo (1), x (4), y (4), z (4). Inteiros com o byte mais alto primeiro. A árvore passa de 2^53: use inteiro de 64 bits sem sinal.
- Tipos: 0 corrente, 1 ponta, 2 pai, 3 segredo da floresta, 4 folha da floresta, 5 pai da floresta, 6 topo da floresta.

## Níveis

| nome | n | h | d | a | k | cabeçalho (hex) | assinatura |
|---|---|---|---|---|---|---|---|
| rapida | 16 | 66 | 22 | 6 | 33 | `1042160621` | 17.125 B |
| media | 24 | 66 | 22 | 8 | 33 | `1842160821` | 35.717 B |
| **forte** (o da rede) | 32 | 68 | 17 | 9 | 35 | `2044110923` | 49.925 B |

`hl = h / d` (altura de cada árvore de um andar). `correntes = 2n + 3`. `cab` = os 5 bytes `n h d a k`.
Só estes três conferem. As carteiras, o operador e os validadores usam o **forte**.

## Chave

Entrada: `semente` de 32 bytes (na carteira: `sha256("capsula_auth_v1:" + seed BIP39)`).

```
ident   = M(rot("id") | semente, n)
topo    = topo da árvore (camada d-1, árvore 0)        (ver "Árvore")
publica = M(rot("endereco") | cab | ident | topo, 32)
endereço = "CAPS" + 40 primeiros hex de sha256("capsula_endereco_v3:" | publica)
```

## Correntes (uso único), W = 16

```
segredo(camada, arvore, folha, i) = M(rot("segredo") | ident | ender(camada, arvore, 0, folha, i, 0) | semente, n)
passo j (de 0 a 14):   v[j+1] = M(rot("corrente") | ident | ender(camada, arvore, 0, folha, i, j) | v[j], n)
ponta da folha = M(rot("ponta") | ident | ender(camada, arvore, 1, folha, 0, 0) | v15 da corrente 0 | ... | v15 da corrente 2n+2, n)
```

`passos(dados de n bytes)`: os 2n algarismos de 4 bits (o alto de cada byte primeiro) e mais 3:
`s = soma de (15 - algarismo)`; acrescenta `(s >> 8) & 15`, `(s >> 4) & 15`, `s & 15`.

## Árvore de um andar (2^hl folhas)

```
pai = M(rot("pai") | ident | ender(camada, arvore, 2, altura, indice_do_pai, 0) | esquerdo | direito, n)
```

`altura` = 0 para os pais das folhas, 1 para os de cima, e assim por diante. O caminho de uma folha são
os `hl` irmãos, de baixo para cima.

## Floresta (k árvores de 2^a segredos), sempre com camada 0

```
fsegredo(t, i) = M(rot("fsegredo") | ident | ender(0, arvore, 3, folha, t, i) | semente, n)
ffolha(t, i)   = M(rot("ffolha")   | ident | ender(0, arvore, 4, folha, t, i) | fsegredo(t, i), n)
fpai           = M(rot("fpai")     | ident | ender(0, arvore, 5, folha, t*64 + altura, indice_do_pai) | esquerdo | direito, n)
ftopo          = M(rot("fraiz")    | ident | ender(0, arvore, 6, folha, 0, 0) | topo da árvore 0 | ... | topo da árvore k-1, n)
```

## Assinar `msg`

```
R  = M(rot("sorteio") | semente | ident | msg, n)
md = M(rot("msg") | cab | R | ident | topo | msg, ceil(k*a/8) + ceil(h/8))
```

- Os primeiros `k*a` bits de `md` (do bit mais alto para o mais baixo) são `k` índices de `a` bits: o segredo escolhido em cada árvore da floresta.
- Os últimos `ceil(h/8)` bytes de `md`, como inteiro, ficam só com os `h` bits de baixo: `lugar`. `folha = lugar & (2^hl - 1)`, `arvore = lugar >> hl`.

Assinatura, na ordem:

```
cab (5) | ident (n) | topo (n) | R (n)
para t de 0 a k-1:   fsegredo(t, indice[t]) (n) | os a irmãos do caminho, de baixo para cima (a*n)
raiz = ftopo
para camada de 0 a d-1:
    p = passos(raiz)
    para i de 0 a 2n+2:  o valor da corrente i depois de p[i] passos (n)
    os hl irmãos do caminho da folha nesta árvore (hl*n)
    raiz  = topo desta árvore
    folha = arvore & (2^hl - 1);  arvore = arvore >> hl
```

A mesma mensagem dá sempre a mesma assinatura. Não há contador nem nada para guardar.

## Conferir

Ler `cab` (tem de ser um dos três níveis) e o tamanho exato. Conferir que
`M(rot("endereco") | cab | ident | topo, 32)` é a chave pública. Refazer `md`, subir a floresta a partir
dos segredos mostrados (irmão à direita quando o índice é par), terminar cada corrente com `15 - p[i]`
passos a partir do passo `p[i]`, subir cada árvore, e no fim a raiz tem de ser igual a `topo`.

## Como viaja num pedido HTTP

Cabeçalhos pequenos:

```
X-Capsula-Chave: <chave pública, hex>
X-Capsula-Ts: <unix em segundos>
X-Capsula-Nonce: <16 bytes, hex>
X-Capsula-Assinatura: corpo
X-Capsula-Tx: {"para": "...", "valor": <micro>, "token": "CEDUCOIN"}     (só quando há débito)
X-Capsula-Metodo: GET                                                    (só quando o pedido não teria corpo)
```

Corpo que viaja:

```
4 bytes  tamanho A | A bytes  assinatura do pedido
4 bytes  tamanho T | T bytes  assinatura da transação (T = 0 se não houver)
resto    o corpo de verdade
```

Pedido sem corpo (GET, DELETE) vai como POST com `X-Capsula-Metodo` dizendo o método de verdade.
As mensagens assinadas não mudaram:

```
pedido:     "capsula-req-v1\n<MÉTODO de verdade>\n<caminho com query>\n<ts>\n<nonce>\n<sha256 hex do corpo de verdade>"
transação:  "capsula-tx-v1\n<de>\n<nonce>\n<para>\n<valor>\n<token>"
```

Não existe mais `/consenso/vez`, nem faixa de vezes por lugar.

## O que as assinaturas cobrem, e o que fica de fora

Escrito a partir da revisão de 2026-12-07. Vale para a rede de teste de hoje.

**Taxa.** A taxa não entra na mensagem `capsula-tx-v1`, e isso foi mantido. Ela é um
evento `TOKEN_BURN` separado, e o consenso só aceita esse débito se ele for exatamente a
tarifa fixa da rota que o dono assinou na mensagem `capsula-req-v1` (o caminho está
assinado), uma vez por pedido (`consenso/regras.py`, `TARIFAS_FIXAS`). Na compra do
mercado, a taxa sai do valor da transação assinada (3% + 0,02). Ou seja: o dono não
assina o número da taxa, mas assina a rota, e a rota fixa a taxa na regra que todo nó
aplica. Quem mudar a tabela de tarifas muda o que vale para pedidos já assinados.
Se um dia a taxa tiver de ser escolhida pelo usuário, ela precisa entrar na `tx-v1` no
Python, no navegador e nos apps ao mesmo tempo, com vetores novos.

**Rede, horário e memo** também não entram na `tx-v1`. O horário entra na `req-v1`.

**Valor.** Sempre em micro-unidades inteiras (1 CEDU = 10^8). No Python,
`autorizacao.para_micro` converte com `Decimal`, sem float: até 8 casas é exato; mais
que isso arredonda a metade para cima, como o `Math.round` do navegador faz com valores
positivos.

**Repetição (replay).**
- No nó que recebe o pedido: janela de 5 minutos; o nonce fica em memória e em
  `CAPSULA_HOME/auth/nonces_http.log`, que volta na partida. Com consenso, o nó também
  recusa um nonce que já está na chain, venha o pedido de qual nó vier. O que um nó não
  sabe é o nonce de um pedido que outro nó atendeu e que não virou bloco (uma leitura).
- Na chain, para a rede inteira: o par (chave, nonce) entra uma vez, o mesmo evento
  entra uma vez, e a mesma `tx` não justifica dois débitos. Esse estado (`Estado.nonces`,
  `Estado.eventos`) é recalculado da chain a cada partida (`regras.estado_da_chain`),
  então sobrevive a reinício. É esta a proteção que vale.
- A prova também tem idade: o bloco recusa pedido assinado mais de 1 hora antes do
  horário do bloco, ou mais de 5,5 minutos à frente dele (`PROVA_IDADE_MAXIMA`,
  `PROVA_ADIANTADA_MAXIMA`). Assim um nó não guarda um pedido assinado para usar muito
  depois.

**Airdrop.** Tem regra própria, que todo nó confere sem o operador: a saída da pool
`CAPS_POOL_AIRDROP` só vale como airdrop de boas-vindas, de 5 CEDU, para um endereço de
usuário, uma vez por endereço; o registro `AIRDROP_GRANTED` só depois dessa saída. Nem
a assinatura do operador passa por cima disso. O limite por IP e por dia continua só no
nó que atende (não dá para conferir na chain).

**Autoridade do operador (limite conhecido).** Pix recebido e recompensa são
fatos que só o operador atesta (`mensagem_autoridade`). Os outros nós conferem que foi
o operador que assinou, mas não conseguem conferir o fato. Com um nó só, isso é o
desenho da rede de teste. Antes de haver mais de um nó de pessoas diferentes, esses
eventos precisam de uma regra que outro nó consiga repetir (ex.: limite por período,
prova do banco, ou vários operadores).
