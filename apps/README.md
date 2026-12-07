# Carteira Capsula (apps nativos)

Carteira de CEDUCOIN para iPhone e Android, com a assinatura da Capsula feita
no próprio aparelho. É um projeto separado dos outros apps: pasta, bundle id
(`app.capsula.carteira`) e chave de assinatura próprios.

**Estudo.** Desenho sem revisão de especialista, rede de teste, moedas sem valor.

## O que tem

| Pasta | O que é |
|---|---|
| `ios-native/CapsulaCore` | Núcleo em Swift (pacote SPM, sem dependências) |
| `ios-native/App` | Telas em SwiftUI |
| `ios-native/UITests` | Robô de telas (XCUITest) |
| `ios-native/project.yml` | Configuração do XcodeGen (o `.xcodeproj` é gerado) |
| `android-native/core` | Núcleo em Kotlin puro |
| `android-native/app` | Telas em Jetpack Compose e robô de telas |
| `../codemagic.yaml` | Fluxos `capsula-ios-robo` e `capsula-ios-testflight` |

Telas: criar carteira (24 palavras em inglês; números de 1 a 2048 opcionais),
entrar com as 24 palavras em 24 caixinhas (ou números), saldo, enviar, receber (QR) e histórico. Em Ajustes
fica o endereço do nó.

## A mesma carteira do site

    números 1..2048 = posição da palavra BIP-39 em inglês + 1
    seed            = PBKDF2-HMAC-SHA512(frase, "mnemonic", 2048)
    semente         = SHA-256("capsula_auth_v1:" + seed)
    chave           = assinatura da Capsula (crypto/capsula_assinatura.py), 2 camadas
    endereço        = "CAPS" + 40 hex de SHA-256("capsula_endereco_v3:" + pública)

## Guardar e entrar

As 24 palavras aparecem só na tela (print bloqueado no Android, nada é salvo).
A única outra saída é **imprimir** uma folha com o QR (`CAPSULA-24:0001 0065 ...`,
os mesmos números). Na entrada: 24 caixinhas, sem pulo automático e sem aviso de
erro por caixa (a conferência é uma só, ao tocar em Entrar), ou "Ler o QR impresso".

## O sorteio

A carteira nasce de 32 bytes do gerador seguro do aparelho. Na criação dá para
tirar uma foto, opcional: `SHAKE-256("sorteio" + 32 bytes do sistema + SHA-256 dos pixels)`.
A foto entra somando, nunca no lugar do sorteio do aparelho; não é salva nem
enviada, e não recupera a carteira (só as 24 palavras recuperam). No Android a
foto vem do app de câmera do aparelho, sem pedir permissão de câmera.

## Assinatura sem contador

A assinatura é a do nó (`capsula/ASSINATURA.md`, nível **forte**: 49.925 bytes),
escrita de novo em Swift e em Kotlin e conferida byte a byte com
`capsula/tests/vetores_assinatura.json`.

- Não existe vez, faixa nem contador: além das 24 palavras, o app não guarda nada.
  A mesma carteira pode estar em mais de um aparelho.
- Cada envio leva 2 assinaturas (pedido + débito). Elas não cabem em cabeçalho:
  vão na frente do corpo (`Pedido.embrulhar`), com `X-Capsula-Assinatura: corpo`.
- Saldo e histórico são leituras públicas, sem assinatura.
- `python apps/confere_com_o_no.py` confere um pedido do app com o código do nó.

## Testes

    cd ios-native/CapsulaCore && swift test -c release -Xswiftc -enable-testing
    cd android-native && ./gradlew :core:test                 # núcleo
    cd android-native && ./gradlew :app:recordRoborazziDebug  # robô de telas, fotos em app/build/outputs/roborazzi
    python apps/confere_com_o_no.py                           # o nó confere um pedido montado pelo app

Os dois núcleos passam nos vetores do nó (`capsula/tests/vetores_assinatura.json`,
cópia nas pastas de teste) e em `vetores_carteira.json` (números → endereço).

## Montar

Android (precisa do Android SDK; `local.properties` com `sdk.dir=`):

    ./gradlew :app:assembleDebug        # APK de teste
    ./gradlew :app:bundleRelease        # .aab da loja, com as variáveis abaixo

    CAPSULA_KEYSTORE=caminho\capsula.keystore   CAPSULA_KEYSTORE_SENHA=...
    CAPSULA_KEY_ALIAS=capsula   CAPSULA_VERSION_CODE=1   CAPSULA_NO=https://...

iPhone: `xcodegen generate` em `ios-native/` e o fluxo `capsula-ios-testflight`
do Codemagic (grupo de variáveis `capsula_appstore`, ver `codemagic.yaml`).
