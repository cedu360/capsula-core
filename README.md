# Capsula OS

Sistema descentralizado de armazenamento, comércio e conversa. **Sem cadastro,
sem senha, sem servidor central** — sua conta são 24 palavras, e o programa
roda no seu próprio computador.

> **Estudo, em rede de teste.** A criptografia daqui (assinatura e chave de trancar da
> Capsula) não passou por revisão de especialista. As moedas da rede de teste não têm
> valor. Não use para proteger valor real. Achou um erro? Abra uma *issue*: é para isso
> que o código é aberto.

- Código público: **https://github.com/cedu360/capsula-core** (este repositório; o histórico
  começa limpo aqui).
- A chave do Mapa dos 9 Reinos e a assinatura, explicadas em separado:
  **https://github.com/cedu360/capsula-key**
- Nó da rede de teste: **https://no-capsula-production.up.railway.app**
- Rodar um nó: `capsula/Dockerfile` (ver `capsula/DEPLOY_RAILWAY.md`) ou, no computador,
  a seção "Baixar e instalar" abaixo.
- Formatos exatos, para outra implementação: `capsula/ASSINATURA.md`, `capsula/TRANCA.md`,
  com vetores em `capsula/tests/vetores_*.json`.
- Licença: MIT (`LICENSE`).

---

## Rede de teste: assinatura da Capsula sem contador (dezembro de 2026)

A rede anterior (genesis de 2026-09-01, assinaturas Ed25519) foi encerrada. A primeira
versão da assinatura da Capsula, com contador da *vez*, também saiu (PR 3, mesclada em
2026-12-06). O formato exato está em [`capsula/ASSINATURA.md`](capsula/ASSINATURA.md);
este resumo segue o código de hoje.

- **Toda assinatura da rede é a da Capsula** (`capsula/capsula/crypto/capsula_assinatura.py`):
  usuários, operador e validadores. Família SPHINCS+/SLH-DSA, com rótulos próprios (não é
  o padrão SLH-DSA do NIST e não é intercambiável com ele). Depende só do SHAKE-256; não
  há curva elíptica nas transações nem nos blocos.
- **Sem contador e sem limite prático de assinaturas.** Cada assinatura sorteia a folha a
  partir da mensagem; não existe número da vez, faixa por aparelho nem `/consenso/vez`. A
  mesma carteira pode assinar no navegador, no app e no nó ao mesmo tempo.
- **Nível forte é o da rede:** chave pública de 32 bytes, assinatura de **49.925 bytes**.
  Os níveis `media` (35.717 B) e `rapida` (17.125 B) existem, mas a rede usa o forte.
- **Endereço:** `CAPS` + 40 algarismos hexadecimais, calculado da chave pública.
- **Carteira:** 24 palavras BIP-39 em inglês (256 bits) no navegador, nos apps e no
  Python. Frases de 12 palavras de carteiras de teste antigas ainda entram.
- **Assinatura vai no corpo, não no cabeçalho:** o pedido leva ~50 KB de assinatura
  (~100 KB com transação), na frente do corpo (`X-Capsula-Assinatura: corpo`).
- **Chave antiga não é migrada.** Uma chave do formato com contador (texto `hex:3`) é
  recusada, e o nó para com uma mensagem dizendo o que trocar. Para recomeçar a rede de
  teste: `CAPSULA_HOME` numa pasta nova (chaves e chain novas).

A rede de teste no ar é de **um nó só** (`CAPSULA_REDE_PROPRIA=1`): o servidor sorteia a
chave do validador e a do operador no primeiro start e grava o `rede.json` com as
públicas. Ver [`capsula/DEPLOY_RAILWAY.md`](capsula/DEPLOY_RAILWAY.md).

O que ainda **não** está pronto:

- **O manifesto da interface precisa ser assinado de novo** pelo mantenedor
  (`python -m capsula.frontend_integrity` com a `CAPSULA_SIGNING_KEY` dele). Até lá
  `tests/test_verificador.py` falha e o verificador recusa a interface. A assinatura do
  manifesto ainda é Ed25519.
- **O `rede.json` do repositório está sem validadores.** Para uma rede de várias pessoas,
  rodar a cerimônia de chaves (seção Consenso).
- **Fatos do operador** (Pix, recompensa) são conferidos só pela assinatura dele,
  não pelo fato. Com um nó só isso é o desenho; com mais nós, precisa de regra própria.
- **O canal entre nós ainda assina com Ed25519** (`consensus/signing.py`, curva elíptica). O chat já tranca com a chave de trancar da Capsula (`capsula/TRANCA.md`).
- **Bloco com uma transferência ocupa ~700 KB na chain** (assinaturas em hex, repetidas no evento da taxa).

**Estudo.** A assinatura e o desenho não passaram por revisão de especialista. As moedas
desta rede são de teste e não têm valor. Não use para proteger valor real.

---

## Baixar e instalar

### Windows

1. Baixe o instalador: **[CapsulaNodeSetup.exe](../../releases/latest)**
2. Dê dois cliques. Não precisa ter Python nem nada instalado — vai tudo dentro.
3. O instalador pergunta três coisas:
   - **Sua carteira** — cria uma nova (mostra as 24 palavras) ou importa a sua
   - **Onde guardar** — a pasta e quantos GB você quer emprestar à rede
   - **Pronto** — ele cria um atalho no seu Desktop
4. Clique em **Ligar o nó agora**. A interface abre sozinha no navegador.

> ⚠️ **Anote as 24 palavras em papel.** Elas são a única forma de entrar na sua
> conta. Não existe "esqueci minha senha" — perdeu, perdeu.

### Linux / Mac / a partir do código

```bash
git clone https://github.com/cedu360/capsula-core.git
cd capsula-core/capsula
pip install -e .
python installer/install_node.py     # instalador de linha de comando
```

---

## Como funciona

Depois de instalado, o Capsula roda **no seu computador**:

```
http://localhost:8001
```

Esse endereço é a sua máquina. Não é um site que alguém hospeda — é o seu nó
servindo a interface. Enquanto ele estiver ligado, o sistema funciona, mesmo que
todos os outros caiam.

Você pode:

| | |
|---|---|
| 📁 **Guardar arquivos** | cifrados e quebrados em pedaços antes de sair do seu PC |
| 🛒 **Comprar e vender** | com escrow: o dinheiro só sai quando você confirma a entrega |
| 💬 **Conversar** | mensagens cifradas ponta a ponta, usando só o endereço da pessoa |
| 📰 **Publicar** | feed com posts, curtidas e comentários |
| 🖥️ **Emprestar disco** | guardar pedaços de arquivos de outros e receber créditos |

---

## Conectar com outros nós

**Não precisa configurar nada.** O programa já vem com uma lista de nós-semente
([`capsula/capsula/node/sementes.json`](capsula/capsula/node/sementes.json)) e, a
partir deles, **aprende sozinho** os outros: cada nó conta aos outros quem ele
conhece. Basta **um** endereço vivo, de qualquer origem, para reencontrar a rede.

Para adicionar um nó que você conhece (de um amigo, por exemplo), coloque o
endereço em:

```
~/.capsula/node/peers.json
```

```json
[
  "http://177.0.0.1:8001"
]
```

Esse arquivo é **seu**: o programa lê, mas nunca reescreve.

### Ver o estado da rede do seu nó

```
http://localhost:8001/node/sync
```

Mostra quantos nós você conhece, quais responderam, a altura da sua chain e se
ela está igual à dos outros.

### Como os blocos chegam até você

- Todo nó começa do **mesmo bloco genesis**. As 10 milhões de moedas são criadas
  nele, uma única vez para a rede inteira.
- A cada 30 segundos o nó compara a chain com os peers e **baixa todos os blocos
  que faltam**, conferindo cada um antes de gravar. Ficou uma semana desligado?
  Ao ligar, ele alcança.
- **Blocos só vêm de nós confiáveis:** as sementes e os que você pôs no
  `peers.json`. Nós descobertos servem para achar outros nós, para o chat e para
  guardar arquivos, mas não escrevem na sua chain (motivo na seção Segurança).
- Se a sua chain e a de um peer **discordam**, o nó avisa em `/node/sync` e **não
  mexe em nada**.

### Quer ajudar a rede a não depender de ninguém?

Se o seu nó é **servidor** (veja abaixo), ele se anuncia sozinho aos outros.
Para entrar na lista de sementes que vai junto com o programa, abra uma issue
com o endereço do seu nó.

### Cliente ou servidor? Confira o seu caso

Abra no navegador, com o nó ligado:

```
http://localhost:8001/node/visibilidade
```

Ele responde uma de duas coisas:

**🟢 NÓ CLIENTE** — funciona atrás de qualquer roteador, sem configurar nada.
Você usa **tudo**: chat, loja, arquivos, feed. Mas ainda não recebe créditos por
guardar dados de outros.

**🔵 NÓ SERVIDOR** — outros nós conseguem te alcançar. Além de usar tudo, você
**guarda dados de terceiros e recebe créditos** por isso.

### Para virar servidor

Roteador de casa bloqueia conexões vindas de fora (é o NAT). Para receber:

1. **Firewall do Windows** — libere o Python na rede privada (ele pergunta na
   primeira execução; se disse "não", libere em Configurações → Firewall)
2. **Redirecionamento de porta no roteador** — encaminhe a porta `8001` para o
   IP local deste computador. Procure por *"port forwarding"* ou
   *"redirecionamento de portas"* no painel do seu roteador
   (geralmente `192.168.0.1` ou `192.168.1.1`)
3. Confira de novo em `/node/visibilidade` — deve mudar para **servidor**

> Sem isso, o sistema **funciona igual** para você. A diferença é só receber ou
> não créditos por guardar dados dos outros.

---

## Verificar se a interface é a oficial

Qualquer pessoa pode rodar um nó, inclusive alguém que sirva uma tela adulterada
para roubar a sua seed. E perguntar ao próprio nó se ele é oficial não adianta:
um nó malicioso mente na resposta.

Por isso a conferência é feita **no seu computador**, com o
[**verificador**](capsula/verificador/capsula-verificador.html): um arquivo HTML
único, sem dependências.

1. Baixe `capsula-verificador.html` **deste repositório** (nunca de um nó) e
   confira o SHA-256:

   ```
   82eb126da275a50e831516741e7ca166f82ccddda08f6b37442057ad255b9163
   ```

   No Windows: `certutil -hashfile capsula-verificador.html SHA256`

2. Abra o arquivo com dois cliques, digite o endereço do nó e clique em
   **Verificar e abrir**.

Ele baixa o manifesto, confere a assinatura Ed25519 com a chave do projeto
(escrita dentro do verificador, não no nó), confere o SHA-256 de cada arquivo e
monta a tela com **exatamente os bytes conferidos**. Se qualquer byte não bater,
a tela não abre.

### Nó seu × nó de outra pessoa

A seed **não sai do navegador**: as chaves são calculadas nele, contas novas
nascem nele, e cada operação vai **assinada**. O nó recebe só a chave pública e a
assinatura, e confere que quem assinou é o dono do endereço.

| | Uso |
|---|---|
| **Nó no seu computador** (`localhost`) | completo |
| **Nó de outra pessoa** | login, loja, feed, chat, moedas, escrow, contratos e assinatura de documento |

Uma função ainda precisa da seed **dentro do nó**, porque a cifra roda lá:
**arquivos cifrados** (enviar e abrir). Ela só funciona no seu próprio nó. Num nó
alheio, o verificador bloqueia no navegador qualquer requisição que leve a seed, e
o próprio nó também recusa receber a seed pela rede.

### Assinar um documento que alguém te mandou

1. Quem é dono do documento gera o **link de assinatura** (aba de contratos),
   escolhendo o papel de quem vai assinar. O papel fica gravado no nó, não na
   URL: quem recebe o link não consegue trocá-lo.
2. Você abre o **verificador**, cola o link no campo do nó e clica em *Verificar e
   abrir*. A interface conferida abre direto no documento.
3. Se o documento for público, clique em **Baixar e conferir**: o navegador calcula
   o hash do arquivo e compara com o que vai ser assinado. Se for privado e você
   recebeu o arquivo por outro meio, escolha o arquivo para conferir; ele não sai
   do seu computador.
4. Entre com a sua carteira e assine. A assinatura é feita no navegador e amarra
   o conteúdo, o seu papel (cliente, advogado…) e aquele documento específico.

Qualquer pessoa confere a assinatura depois, porque o endereço sai da chave
pública. O contrato só é selado com assinaturas **conferidas**, cada endereço
assina um papel só, e não se gera link para um papel obrigatório já assinado.
Links antigos (`/sign.html?token=…`) continuam funcionando: cole-os no
verificador do mesmo jeito. Os gerados antes de o papel ficar gravado no link
deixam quem assina escolher o papel.

---

## Segurança — o que o sistema faz e o que não faz

> **Mudança de endereço.** A partir desta versão o endereço CAPS é calculado da
> chave pública, não direto da seed. A mesma seed gera um endereço **diferente**
> do das versões antigas. Saldos e histórico de testes em chains antigas ficam
> no endereço antigo.

**Faz:**
- Sua seed **fica no navegador**. As chaves são derivadas nele e cada operação
  vai assinada (assinatura da Capsula). O endereço CAPS é calculado a partir da chave pública,
  e é isso que permite a qualquer nó conferir uma assinatura sem conhecer a seed
- Arquivos são cifrados antes de sair; quem guarda não consegue ler
- Mensagens são cifradas **no navegador**, ponta a ponta (chave de trancar da Capsula, matriz trocada a cada 7 dias, + AES-GCM; ver `capsula/TRANCA.md`). O nó
  transporta pacote fechado, não consegue trocar a chave de ninguém (ela é
  publicada com assinatura do dono) e não consegue inventar remetente (cada
  mensagem é assinada por quem enviou). Mensagens pendentes só são apagadas com
  a confirmação assinada do destinatário, depois que o navegador dele as abriu.
  Os avisos em tempo real e a contagem de mensagens só vão para o dono do
  endereço, que responde a um desafio assinado
- A interface é assinada, e o verificador confere isso no seu computador, não no nó

**Não faz:**
- **Não é anônimo, é pseudônimo.** Seu endereço e tudo que ele fez ficam no
  registro público. Se você ligar o endereço a você (recebendo uma encomenda em
  casa, postando algo que te identifica), o histórico inteiro passa a ser seu.
- **Não esconde seu IP.** Anonimato de rede exigiria Tor — não está incluído.
- **Não recupera conta perdida.** Sem as 24 palavras, não há acesso.
- **Arquivos cifrados só no seu nó.** Enviar e abrir arquivo cifrado ainda
  acontece dentro do nó, com a seed.
- **Não mostra documento privado a quem vai assinar.** Só o dono abre; quem
  assina confere pelo hash do arquivo que recebeu por outro meio, ou assina sem
  conferir (a interface avisa antes).
- **Sem consenso, outro nó pode repetir uma operação sua por 5 minutos.** Cada
  operação assinada vale uma vez em cada nó (também depois de o nó reiniciar:
  os nonces ficam em disco); numa rede com consenso (abaixo) o par (chave, nonce)
  só entra na chain uma vez, e todo nó recusa na porta um nonce que já está lá.
- **Não esconde de um nó quando você lê o chat.** A caixa de entrada é pedida com
  a sua assinatura; o conteúdo segue fechado, mas o nó sabe que o endereço leu.
- **A rede depende dos validadores estarem no ar.** O programa vem com a rede
  `capsula` e seus validadores (abaixo). Se eles não estiverem acessíveis, seu nó
  guarda as operações na fila e não decide nada — nenhum bloco é fechado. É o
  preço de ninguém poder decidir sozinho: parar é seguro, inventar não.
- **Poucos validadores = confiança concentrada.** Com 2 validadores, os dois
  precisam assinar cada bloco: nenhum age sozinho, mas qualquer um dos dois fora
  do ar para a rede. Aguentar um validador fora do ar (ou malicioso) exige 4.
- **Sem validadores configurados, um nó só acredita em si mesmo.** Se você montar
  uma rede sem validadores, cada nó minera a própria chain, o bloco é conferido só
  por hash e encadeamento, e um nó malicioso consegue montar um bloco coerente que
  cria moedas para si. Aí a defesa volta a ser baixar blocos só de nós confiáveis.

---

## Consenso (rede com validadores)

Sem validadores, cada nó é dono da própria verdade. Com eles, um bloco só passa a
existir com assinatura de **mais de 2/3** dos validadores, e todo nó — validador
ou não — confere as regras antes de gravar.

A rede que vai no programa (`capsula/node/rede.json`) **tem validadores**: quem
instala entra nela como nó comum, confere tudo e segue os blocos certificados —
não minera sozinho. Enquanto os validadores estiverem fora do ar, a rede não
fecha bloco nenhum: as operações ficam na fila e nada é decidido errado.

### Montar a rede

```
python -m capsula.consenso.ceremonia --validadores 4 --pasta rede-capsula
```

Gera uma chave por validador e a chave do operador. As **privadas** ficam em
arquivos separados (uma por máquina, nunca aparecem na tela); as **públicas** vão
para o `rede.json`. Em cada nó:

```
copie rede.json para capsula/node/rede.json   (ou aponte CAPSULA_REDE_CONFIG)
CAPSULA_VALIDADOR_CHAVE=<privada daquele validador>   # só nos validadores
CAPSULA_OPERADOR_CHAVE=<privada do operador>          # só no nó do operador
```

A lista de validadores entra no **bloco genesis**: mudá-la depois é criar outra
rede — nós com listas diferentes nunca aceitam os blocos uns dos outros.

Com 4 validadores o quórum é 3 e a rede aguenta 1 validador malicioso ou fora do
ar. Com n validadores, aguenta `(n-1)//3`.

### O que cada nó confere em cada bloco (`capsula/consenso/regras.py`)

- **moeda só nasce no genesis**; nenhum saldo fica negativo (contas em
  micro-unidades inteiras, sem float);
- **tirar dinheiro de um usuário** exige a requisição assinada por ele **e** uma
  justificativa: a taxa exata da rota pedida, ou a transação que o navegador
  assinou (`capsula-tx-v1`: destino, valor e token, preso ao mesmo nonce). Sem
  isso, o nó que atende o pedido poderia escrever outro valor ou outro destino
  com a assinatura (verdadeira) do usuário;
- **saída de escrow** segue a máquina de estados da ordem, recalculada da chain:
  paga a quem o estado manda, o valor da ordem, uma vez;
- **saída das pools e do escrow de contrato** exige assinatura do operador;
- **ação em nome de alguém** (post, anúncio, disputa) exige a prova daquele
  endereço;
- **(chave, nonce) só entra uma vez na chain** — a repetição da mesma operação em
  outro nó morre aqui. Esse estado é refeito da chain a cada partida do nó;
- **a requisição assinada tem idade**: mais de 1 hora antes do bloco (ou mais de
  5,5 minutos à frente dele) é recusada, para nenhum nó guardar um pedido e
  usá-lo muito depois;
- airdrop tem regra própria: 5 CEDU da pool de airdrop, para endereço de usuário,
  uma vez por endereço (nem o operador passa disso);
- fatos que nenhum nó consegue conferir sozinho (Pix recebido, recompensa) só
  entram com a assinatura do **operador**.

Os eventos de uma mesma requisição entram no bloco **juntos ou não entram** (a
transferência e a taxa, a compra e a baixa de estoque).

### Empate de votos, e o limite que sobra

Cada validador assina **um** bloco por altura. Isso é o que impede fork — e, por
si só, trava a rede quando dois propositores honestos (rodadas vizinhas, cada um
olhando o próprio relógio) propõem blocos diferentes na mesma altura: metade dos
votos vai para cada um e ninguém alcança o quórum.

O nó sai desse empate sem abrir mão da segurança: antes de mudar de voto, ele
pergunta a todos os validadores o que cada um já assinou naquela altura e conta
quantos **ainda podem** ter assinado o bloco antigo — quem diz ter assinado, ele
mesmo, e todos os que não responderam. Se esse total já é menor que o quórum,
aquele bloco não vira certificado nunca, e trocar é seguro. Só então o voto muda,
e só para uma rodada maior.

O limite que sobra: se validadores suficientes estiverem **fora do ar**, os
calados contam como possíveis assinantes e a troca é recusada — a altura fica
parada até eles voltarem. Nada é finalizado errado; a rede espera.

Testes: `python tests/test_consenso_regras.py`, `tests/test_consenso_bft.py` e
`tests/test_consenso_rede.py` (este sobe 4 nós de verdade, em processos
separados, e conversa com eles por HTTP).

---

## Rodar em modo apresentação

Para mostrar o sistema a outras pessoas na mesma rede, sem tocar nos seus dados:

```
capsula/demo.bat
```

Sobe com um ledger separado (`~/.capsula-demo`) e mostra o endereço que os
convidados devem acessar no Wi-Fi.

---

## Estrutura

```
capsula/
├── capsula/
│   ├── api/            API HTTP (FastAPI) — 159 rotas
│   ├── auth/           login por desafio-resposta (a seed não trafega)
│   ├── core/           motor de compressão (zstd rápido / capsula_cm máximo)
│   ├── marketplace/    anúncios + escrow de entrega
│   ├── social/         feed de posts
│   ├── services/       chat P2P, indexador, economia, antispam
│   ├── wallet/         carteira BIP-39 (128 bits, secrets.token_bytes)
│   └── frontend/       a interface servida pelo nó
├── installer/          instalador gráfico (.exe) e de linha de comando
└── tests/              testes de escrow, anúncios e feed
```

---

## Licença

Experimental / Proprietário. Confira os termos antes de usar.
