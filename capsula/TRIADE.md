# Tríade da Capsula na rede: formato exato

Para quem vai escrever a mesma conta em outra linguagem (o app, por exemplo). A referência é
`capsula/crypto/triade.py`; quem decide entre carteira comum e tríade no nó é
`capsula/crypto/assinatura_dono.py`. Testes: `tests/test_triade.py` e `tests/test_triade_na_rede.py`.

ESTUDO: desenho e código sem revisão de especialista. Rede de teste, moedas sem valor.

## A ideia

Três pontas secretas. De cada ramo do triângulo nasce uma árvore de assinatura inteira, igual à
carteira comum (`ASSINATURA.md`). Os três topos se misturam num centro de 32 bytes, que faz o
papel da chave pública. Dois modos:

- **lados** (modo 2, o padrão): cada árvore nasce de um lado, isto é, de duas pontas juntas.
  Quaisquer duas pontas assinam. Assinatura de 50.057 bytes (nível forte).
- **pontas** (modo 1): cada árvore nasce de uma ponta. As três assinam juntas. 149.907 bytes.

## Peças

`M(rótulo, partes..., n)` = SHAKE-256 de `rot(rótulo) | partes`, com `n` bytes de saída (padrão 32).
`rot(r)` = 1 byte com o tamanho do rótulo e o rótulo em ASCII, como em `ASSINATURA.md`.
`medido(x)` = tamanho de `x` em 4 bytes (byte mais alto primeiro) e depois `x`.

```
ident      = 32 bytes públicos da tríade
selo       = 32 zeros sem frase; com frase:
             x = M("triade-frase", ident, medido(frase normalizada em UTF-8))
             1.048.576 vezes: x = SHAKE-256(rot("triade-volta") | ident | x, 32)
k[v]       = M("triade-ponta", ident, v (1 byte), medido(ponta v), selo)          v = 0, 1, 2
semente[r] = lados:  M("triade-lado", ident, r, k[i], k[j])   lado 0 = (0,1), 1 = (1,2), 2 = (2,0)
             pontas: M("triade-so",   ident, r, k[r])
pub[r]     = chave pública da assinatura comum criada com semente[r] (nível forte)
c[r]       = M("triade-ramo", ident, r, pub[r])
centro     = M("triade-centro", modo, cab do nível (5 bytes), tem_frase (0 ou 1), ident, c[0], c[1], c[2])
endereço   = "CAPS" + 40 primeiros hex de sha256("capsula_endereco_v3:" | centro)
```

A frase é normalizada juntando os pedaços separados por espaço com um espaço só.

## O que cada ramo assina

```
rot("triade-msg") | 01 | modo | ramo | ident | centro | dados
```

## A assinatura

```
lados:   01 | 02 | ramo | tem_frase | ident | pub[ramo] | c dos outros dois ramos, em ordem | assinatura comum do ramo
pontas:  01 | 01 | ff   | tem_frase | ident | pub[0] | pub[1] | pub[2] | as três assinaturas comuns, em ordem
```

Conferir com o centro: ler o cabeçalho; refazer `c[ramo]` a partir de `pub[ramo]` (lados) ou os três
(pontas); recalcular o centro com o nível lido da assinatura comum; comparar com o centro público;
conferir cada assinatura comum pela regra de `ASSINATURA.md`, sobre a mensagem acima.

## Na rede

Nada muda no formato dos pedidos, das transações, do cartão do chat nem das provas na chain:

- o campo da chave (`X-Capsula-Chave`, `prova.chave`, `tx.chave`, `cartao.chave`, `remetente.chave`)
  leva o **centro**, em hex;
- o endereço sai do centro pela mesma conta das carteiras comuns;
- o nó separa as duas assinaturas pelo **primeiro byte**: `01` é tríade; `10`, `18` e `20` são o
  `n` da assinatura comum. Nenhuma assinatura comum começa com `01`, então a chain de antes vale igual;
- a assinatura pode ter até 160 KiB na frente do corpo (`MAX_ASSINATURA`).

Validadores e operador continuam com a assinatura comum.

## Das 24 palavras às três pontas

A carteira da rede é só as 24 palavras do BIP-39. Não há papéis nem nada a mais para guardar.
Da seed do BIP-39 (64 bytes, com a senha extra se houver) saem as três pontas, e das pontas o ident:

```
base     = sha256("capsula_triade_v1:" + seed)
ponta[v] = M("triade-origem" | base | v)                   v = 0, 1, 2   (32 bytes)
ident    = M("triade-ident" | medido(ponta[0]) | medido(ponta[1]) | medido(ponta[2]))
```

`M` e `medido` são os mesmos do resto deste documento. Daí em diante vale a conta de cima, com:

- **modo lados** (`0x02`), nível forte, **sem frase** (`tem_frase = 0`, selo = 32 zeros);
- a carteira calcula os três lados para chegar ao centro e **assina sempre com o lado 0**
  (pontas 0 e 1); os lados 1 e 2 entram na assinatura só como marcas;
- chave pública da carteira = **centro**; endereço = `"CAPS" + sha256("capsula_endereco_v3:" + centro)[:40]`.

Nada é sorteado: as mesmas palavras dão sempre o mesmo centro e o mesmo endereço. No código:
`pontas_da_seed`, `ident_das_pontas`, `criar_da_seed` e `assinar_da_seed`, em `crypto/triade.py`;
no navegador, `abrirTriade` em `frontend/chaves.js`.

Aberta com as 24 palavras, a tríade tem a mesma força da carteira comum: é a estrutura da carteira,
não um reforço. Cada lado nasce de duas pontas de 32 bytes tiradas da seed, então nenhum lado é
mais fraco que as 24 palavras. Dividir as 24 palavras em 3 grupos de 8, como fazia o protótipo,
foi descartado: um lado guardaria só cerca de 176 bits, que um computador quântico (Grover)
reduziria a 88.

## O que continua igual

- **Chave de trancar das mensagens**: `sha256("capsula_tranca_v1:" + seed)`, como antes. O cartão
  de chat e a prova do remetente passam a ser assinados pela tríade (campo `chave` = centro).
- **Pedidos, transações, login e documentos**: mesmos formatos; só mudam o campo da chave (centro)
  e a assinatura (tríade).
- **Carteira comum**: a rede continua aceitando. As mesmas 24 palavras ainda abrem o endereço
  antigo (`sha256("capsula_auth_v1:" + seed)` como semente de uma árvore só).

## Trazer o saldo do endereço antigo

Uma transferência comum, do endereço antigo para o endereço novo da mesma carteira, com o pedido e
a transação assinados pela chave antiga (assinatura comum, primeiro byte `0x20`). O valor é o saldo
inteiro do endereço antigo; a rota de envio é a mesma de qualquer transferência.

## Vetores

`tests/vetores_triade_rede.json`: 24 palavras, seed, pontas, ident, chaves públicas e marcas dos
três lados, centro, endereço novo, endereço antigo e, para uma mensagem fixa, o sha256 da
assinatura (a assinatura não tem sorteio: sai sempre igual).
