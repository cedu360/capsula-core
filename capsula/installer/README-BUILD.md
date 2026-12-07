# Capsula Nó — Guia de Build do Instalador Windows

Este guia explica como gerar o instalador `CapsulaNó-Setup.exe` a partir do
código-fonte, usando **PyInstaller** (compilar o `.exe`) e **Inno Setup**
(criar o wizard de instalação).

---

## Pré-requisitos

| Ferramenta | Versão mínima | Onde baixar |
|---|---|---|
| Python | 3.10+ | https://python.org (marque "Add to PATH") |
| PyInstaller | 6.x | instalado pelo `build.bat` automaticamente |
| Inno Setup | 6.x | https://jrsoftware.org/isdl.php |
| NSSM | 2.24 | https://nssm.cc/release/nssm-2.24.zip |

> **Importante:** todo o processo precisa ser feito em **Windows** (não funciona
> no Linux/Mac porque o PyInstaller gera executáveis nativos da plataforma atual).

---

## Passo a passo

### 1. Clone / copie o projeto para o Windows

```
C:\Projetos\capsula\     ← raiz do projeto (contém capsula-node.py)
├── capsula-node.py
├── capsula\             ← pacote Python
├── requirements.txt
├── setup.py
└── installer\           ← esta pasta
    ├── capsula-node.spec
    ├── setup.iss
    ├── build.bat
    └── README-BUILD.md  ← você está aqui
```

### 2. Copie o NSSM para `installer\`

1. Baixe https://nssm.cc/release/nssm-2.24.zip
2. Extraia o arquivo
3. Copie `nssm-2.24\win64\nssm.exe` para `installer\nssm.exe`

### 3. Execute `build.bat`

Abra o **Prompt de Comando** (ou PowerShell) **na raiz do projeto** e execute:

```bat
installer\build.bat
```

O script irá:
- Instalar PyInstaller e dependências automaticamente
- Compilar `capsula-node.py` + pacote `capsula` em um único `.exe`
- Gerar `dist\capsula-node.exe` (~60-80 MB)

> Na primeira execução leva 2-4 minutos. Execuções seguintes são mais rápidas.

### 4. Compile o instalador no Inno Setup

1. Instale o **Inno Setup 6** (link na tabela acima)
2. Abra o arquivo `installer\setup.iss` no Inno Setup Compiler
3. Menu **Build → Compile** (ou `Ctrl+F9`)
4. O instalador final será gerado em `dist\installer\CapsulaNó-Setup-v1.0.0.exe`

---

## Verificação / Teste

Após gerar o instalador, teste em uma VM Windows limpa:

1. **Execute `CapsulaNó-Setup-v1.0.0.exe`** como Administrador
2. Clique em Avançar / Instalar (processo dura ~30 segundos)
3. Abra `services.msc` e verifique que `CapsulaNó` aparece como **Em Execução**
4. Aguarde ~60 segundos e verifique em:
   ```
   GET https://no-capsula-production.up.railway.app/nodes
   ```
   O novo node deve aparecer na lista.
5. **Reinicie a VM** → o serviço deve voltar automaticamente (auto-start)
6. **Desinstale** pelo Painel de Controle → o serviço deve ser removido e o node
   deve desaparecer de `/nodes` após ~5 minutos (TTL do tracker)

---

## Solução de problemas

### PyInstaller falha com `ModuleNotFoundError`

Adicione o módulo faltante em `hiddenimports` dentro de `capsula-node.spec` e
refaça o build.

### O serviço não inicia após instalação

Verifique o log em `%APPDATA%\CapsulaNó\node-error.log`.

Causas comuns:
- Porta 8001 já em uso por outro processo
- Firewall bloqueando a porta 8001 (adicione exceção no Windows Defender)

### O node não aparece em `/nodes`

- Confirme que a porta 8001 está liberada no roteador/firewall para tráfego
  de entrada (necessário para outros nodes alcançarem este)
- O registro inicial pode demorar até 60 segundos após o serviço subir

### `nssm.exe` não encontrado pelo instalador

Certifique-se de que `installer\nssm.exe` existe **antes** de compilar o
`setup.iss` no Inno Setup.

---

## Estrutura gerada após build

```
dist\
├── capsula-node.exe          ← executável standalone (~60-80 MB)
└── installer\
    └── CapsulaNó-Setup-v1.0.0.exe  ← instalador final para distribuição
```

---

## Fluxo do usuário final

```
Baixa CapsulaNó-Setup.exe
         ↓
Clica Avançar / Instalar (~30 segundos)
         ↓
Instalador roda: capsula-node.exe init
→ node_id criado em %USERPROFILE%\.capsula\
         ↓
NSSM registra "CapsulaNó" como Windows Service (auto-start no boot)
         ↓
Serviço sobe: POST https://no-capsula-production.up.railway.app/node/register
         ↓
Node aparece em GET https://no-capsula-production.up.railway.app/nodes
→ PC é um nó da rede Capsula
```

---

## Distribuição

Distribua **apenas** o arquivo `CapsulaNó-Setup-v1.0.0.exe` — ele contém tudo
que o usuário precisa. O código-fonte não é exposto.

Para atualizar a versão, altere `AppVersion` em `setup.iss` e o campo `name`
em `capsula-node.spec`, refaça o build e distribua o novo instalador.
