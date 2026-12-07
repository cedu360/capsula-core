# Subir um nó do Capsula no Railway

O Railway só hospeda o nó. O Capsula é um projeto separado dos outros da conta.

## 1. Serviço

- Projeto novo no Railway, com um serviço ligado ao repositório `capsula-core-private`.
- **Root Directory:** `capsula` (onde estão o `Dockerfile` e o `requirements.txt`).
- O Railway acha o `Dockerfile` sozinho. A porta vem da variável `PORT`, que ele define.
- **Volume:** montado em `/data`. É obrigatório: a chain e as chaves da rede de teste
  ficam lá. Sem volume, cada deploy apaga tudo.
- Gere um domínio público para o serviço (Settings > Networking).

## 2. Variáveis

| Variável | Valor |
|---|---|
| `CAPSULA_SELF_URL` | o endereço público do serviço, com `https://` |
| `CAPSULA_VALIDADOR_CHAVE` | a `chave.txt` do validador deste nó (só em nó validador) |
| `CAPSULA_OPERADOR_CHAVE` | a `chave.txt` do operador (só no nó do operador) |
| `CAPSULA_REDE_PROPRIA` | `1` para a rede de teste de um nó só (seção 3); dispensa as duas chaves acima |

As duas chaves são segredos. Cole direto no Railway; não mande por chat nem ponha no git.

## 3. Rede

### Caminho curto: rede de teste de um nó só

Ponha a variável `CAPSULA_REDE_PROPRIA=1` no serviço. No primeiro start o nó cria a
chave do validador e a do operador em `/data/chaves/`, grava `/data/rede.json` com as
chaves públicas e começa a fechar blocos sozinho. Nenhuma chave privada passa por chat,
tela ou variável digitada, e o log só mostra as públicas.

É rede de teste: um validador só decide tudo, e quem tem acesso ao disco do servidor
tem a chave. A pasta `/data/chaves` não pode sumir.

Para recomeçar a rede do zero sem apagar nada (por exemplo, quando a assinatura muda e
as chaves antigas deixam de valer), aponte `CAPSULA_HOME` para uma pasta nova dentro do
volume, como `/data/rede2`. O nó cria chaves, `rede.json` e chain novos ali; a pasta
antiga fica intocada.

### Caminho completo: cerimônia


O `capsula/node/rede.json` do repositório está sem validadores. Para a rede ter consenso:

```
python -m capsula.consenso.ceremonia --validadores 1 --pasta rede-capsula
```

Isso cria as chaves e um `rede.json` com as chaves **públicas**. Copie esse `rede.json`
para `capsula/capsula/node/rede.json`, faça o commit, e ponha as chaves privadas nas
variáveis acima. Com 1 validador a rede é de teste: aquele nó decide sozinho. Para ninguém
decidir sozinho são 4 validadores, em 4 serviços, cada um com seu volume e sua chave.

A lista de validadores entra no genesis. Trocar a lista depois é começar outra rede.

## 4. Conferir

- `https://<domínio>/consenso/status` mostra a altura, se o nó é validador e o último erro.
- `https://<domínio>/` abre a interface.
