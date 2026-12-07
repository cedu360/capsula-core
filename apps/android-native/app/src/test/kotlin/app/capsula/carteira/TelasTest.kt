package app.capsula.carteira

import androidx.activity.ComponentActivity
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.test.assertIsDisplayed
import androidx.compose.ui.test.assertIsEnabled
import androidx.compose.ui.test.assertIsNotEnabled
import androidx.compose.ui.test.junit4.createAndroidComposeRule
import androidx.compose.ui.test.onNodeWithTag
import androidx.compose.ui.test.onNodeWithText
import androidx.compose.ui.test.onRoot
import androidx.compose.ui.test.performClick
import androidx.compose.ui.test.performTouchInput
import androidx.compose.ui.test.performTextInput
import androidx.compose.ui.test.performScrollTo
import androidx.compose.ui.test.performTextClearance
import androidx.compose.ui.test.assertTextEquals
import capsula.core.Carteira
import capsula.core.Frase
import com.github.takahirom.roborazzi.captureRoboImage
import org.junit.Assert.*
import org.junit.Rule
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.annotation.Config
import org.robolectric.annotation.GraphicsMode

/**
 * Robô de telas: abre cada tela sem aparelho, confere o que aparece e grava a
 * imagem em app/build/outputs/roborazzi. Rodar: gradle :app:recordRoborazziDebug
 */
@RunWith(RobolectricTestRunner::class)
@GraphicsMode(GraphicsMode.Mode.NATIVE)
@Config(sdk = [34], qualifiers = "w411dp-h891dp-xxhdpi")
class TelasTest {
    @get:Rule val regra = createAndroidComposeRule<ComponentActivity>()

    private val frase = Frase.deEntropia(ByteArray(32) { it.toByte() })

    private fun abrir(tela: Tela, comCarteira: Boolean = true): Estado {
        val e = Estado(regra.activity, lerCofre = false)
        if (comCarteira) {
            e.carteira = Carteira.deFrase(frase)
            e.saldo = 1250.5
            e.historico = listOf(
                Movimento(true, "CAPS" + "3f".repeat(20), 1000.0, 1796583000.0),
                Movimento(false, "CAPS" + "a1".repeat(20), 49.5, 1796586600.0),
                Movimento(true, "CAPS_POOL_AIRDROP", 300.0, 1796500000.0),
            )
        }
        e.tela = tela
        e.aviso = null
        regra.setContent { App(e, animado = false) }   // pontos do fundo parados, para a foto sair sempre igual
        regra.waitForIdle()
        return e
    }

    private fun foto(nome: String) = regra.onRoot().captureRoboImage("build/outputs/roborazzi/$nome.png")

    @Test fun boasVindas() {
        abrir(Tela.BOAS_VINDAS, comCarteira = false)
        regra.onNodeWithText("Criar carteira nova").assertIsDisplayed()
        regra.onNodeWithText("Já tenho minhas 24 palavras").assertIsDisplayed()
        foto("1-boas-vindas")
    }

    /** Saldo que ficou no endereço de antes da tríade: o cartão aparece com o botão de trazer. */
    @Test fun saldoNoEnderecoAntigo() {
        val e = abrir(Tela.INICIO)
        e.antigoLivre = 4.98
        regra.waitForIdle()
        regra.onNodeWithTag("antigo").assertTextEquals("4,98 CEDU para trazer")
        regra.onNodeWithTag("trazer").assertIsEnabled()
        foto("2b-endereco-antigo")
    }

    /** Sessão fechada: a tela pede o desbloqueio, e bloquear tira a carteira da memória. */
    @Test fun bloqueada() {
        val e = abrir(Tela.BLOQUEADA, comCarteira = false)
        var pedidos = 0
        e.pedirDesbloqueio = { pedidos++ }
        regra.onNodeWithText("Carteira bloqueada").assertIsDisplayed()
        regra.onNodeWithTag("desbloquear").performClick()
        assertEquals(1, pedidos)
        foto("0-bloqueada")
    }

    @Test fun bloquearLimpaASessao() {
        val e = abrir(Tela.AJUSTES)
        // o Keystore não existe neste robô: basta haver uma carteira guardada para o bloqueio valer
        regra.activity.getSharedPreferences("capsula_cofre", 0).edit().putString("frase", "x").commit()
        regra.onNodeWithTag("bloquear").performScrollTo().performClick()
        regra.waitForIdle()
        assertEquals(Tela.BLOQUEADA, e.tela)
        assertNull(e.carteira); assertNull(e.saldo); assertTrue(e.historico.isEmpty())
        e.cofre.apagarCarteira()
    }

    /** Fundo de pontos: com o relógio andando e o dedo na tela, os pontos perto do dedo acendem e os botões seguem funcionando. */
    @Test fun pontosReagemAoToque() {
        regra.mainClock.autoAdvance = false
        val e = Estado(regra.activity, lerCofre = false)
        e.tela = Tela.BOAS_VINDAS
        regra.setContent { App(e, animado = true) }
        regra.mainClock.advanceTimeBy(2_000)
        regra.onRoot().performTouchInput { down(Offset(width * 0.5f, height * 0.2f)) }
        regra.mainClock.advanceTimeBy(600)
        foto("1b-pontos-com-toque")
        regra.onRoot().performTouchInput { up() }
        regra.mainClock.advanceTimeBy(1_500)
        regra.onNodeWithText("Criar carteira nova").performClick()
        regra.mainClock.advanceTimeBy(500)
        assertEquals(Tela.CRIAR, e.tela)
    }

    @Test fun criarSoLiberaDepoisDeAnotar() {
        abrir(Tela.CRIAR, comCarteira = false)
        // Primeiro a escolha (com ou sem foto); as palavras só aparecem depois.
        regra.onNodeWithTag("foto").assertIsDisplayed()
        regra.onNodeWithTag("Criar carteira").assertDoesNotExist()
        foto("2a-criar-escolha")
        regra.onNodeWithTag("semfoto").performClick()
        regra.onNodeWithTag("foto").assertDoesNotExist()                   // depois das palavras não há mais foto
        regra.onNodeWithTag("Criar carteira").assertIsNotEnabled()
        regra.onNodeWithTag("imprimir").assertIsDisplayed()
        regra.onNodeWithTag("Criar carteira").assertIsDisplayed()          // tudo cabe na tela, sem rolar
        foto("2-criar")
        regra.onNodeWithTag("anotei").performScrollTo().performClick()
        regra.onNodeWithTag("Criar carteira").assertIsEnabled()
    }

    @Test fun importarEmBlocos() {
        abrir(Tela.IMPORTAR, comCarteira = false)
        regra.onNodeWithTag("lerqr").assertExists()
        regra.onNodeWithTag("Entrar").assertIsNotEnabled()
        // palavras são o padrão: 23 caixas não bastam
        val palavras = frase.split(" ")
        for (i in 1..23) regra.onNodeWithTag("n$i").performTextInput(palavras[i - 1])
        regra.onNodeWithTag("Entrar").assertIsNotEnabled()
        regra.onNodeWithTag("n24").performTextInput("zoo")          // palavra da lista, mas não é a certa
        foto("3-importar")
        // só avisa no fim, ao tocar em Entrar
        regra.onNodeWithTag("Entrar").assertIsDisplayed().assertIsEnabled().performClick()   // cabe na tela, sem rolar
        regra.onNodeWithTag("aviso").assertIsDisplayed()
    }

    @Test fun importarColandoTudoNumaCaixa() {
        val e = abrir(Tela.IMPORTAR, comCarteira = false)
        regra.onNodeWithTag("n1").performTextInput(frase)
        regra.onNodeWithTag("n24").assertTextEquals(frase.split(" ")[23])
        regra.onNodeWithTag("Entrar").assertIsEnabled()
        // e também pelos números, que ficaram opcionais
        regra.onNodeWithTag("trocar").performScrollTo().performClick()
        regra.onNodeWithTag("Entrar").assertIsNotEnabled()
        regra.onNodeWithTag("n1").performTextInput(Frase.numeros(frase).joinToString(" "))
        regra.onNodeWithTag("n24").assertTextEquals(Frase.numeros(frase)[23].toString())
        regra.onNodeWithTag("Entrar").assertIsEnabled()
        foto("3b-importar-numeros")
        assertEquals(Tela.IMPORTAR, e.tela)
    }

    @Test fun inicio() {
        val e = abrir(Tela.INICIO)
        regra.onNodeWithTag("saldo").assertIsDisplayed()
        regra.onNodeWithText("1250,5").assertIsDisplayed()
        foto("4-inicio")
        regra.onNodeWithTag("Enviar").performClick()
        assertEquals(Tela.ENVIAR, e.tela)
    }

    @Test fun enviarSoLiberaComDestinoEValorBons() {
        val e = abrir(Tela.ENVIAR)
        regra.onNodeWithTag("Continuar").assertIsNotEnabled()
        regra.onNodeWithTag("destino").performTextInput("CAPS" + "a1".repeat(20))
        regra.onNodeWithTag("valor").performTextInput("abc")
        regra.onNodeWithTag("Continuar").assertIsNotEnabled()
        e.tela = Tela.INICIO; regra.waitForIdle(); e.tela = Tela.ENVIAR; regra.waitForIdle()
        regra.onNodeWithTag("destino").performTextInput("CAPS" + "a1".repeat(20))
        regra.onNodeWithTag("valor").performTextInput("12,5")
        regra.onNodeWithTag("Continuar").assertIsEnabled()
        foto("5-enviar")
        regra.onNodeWithTag("Continuar").performClick()
        regra.onNodeWithText("Confirmar envio").assertIsDisplayed()
    }

    @Test fun naoEnviaParaSiMesmo() {
        val e = abrir(Tela.ENVIAR)
        regra.onNodeWithTag("destino").performTextInput(e.carteira!!.endereco)
        regra.onNodeWithTag("valor").performTextInput("1")
        regra.onNodeWithTag("Continuar").assertIsNotEnabled()
    }

    @Test fun receber() {
        val e = abrir(Tela.RECEBER)
        regra.onNodeWithText(e.carteira!!.endereco).assertIsDisplayed()
        foto("7-receber")
    }

    @Test fun ajustes() {
        abrir(Tela.AJUSTES)
        regra.onNodeWithTag("no").assertIsDisplayed()
        foto("8-ajustes")
    }

    private val blocosDeTeste = listOf(
        Bloco(7, "dbafbd330aafa401a1549d37fbdf0c0c8a40d850ac77c09236d2ada0bfe4b42e", "8af8ed2717f1f810b072adea04d7631b239f4afa8442f2edbec59822e148551d", 1796594022.0, 2, "b7"),
        Bloco(6, "8af8ed2717f1f810b072adea04d7631b239f4afa8442f2edbec59822e148551d", "1e89f7f89dd16c9f7ae5efd7fdbd99ea97d53e88a67b25ed6149a4db3735ca1f", 1796594017.0, 2, "b6"),
        Bloco(5, "1e89f7f89dd16c9f7ae5efd7fdbd99ea97d53e88a67b25ed6149a4db3735ca1f", "77" + "0".repeat(62), 1796590000.0, 3, "b5"),
    )

    @Test fun inicioTemMensagensEBlockchain() {
        abrir(Tela.INICIO)
        regra.onNodeWithTag("Mensagens").assertIsDisplayed()
        regra.onNodeWithTag("Blockchain").assertIsDisplayed()
        foto("9-inicio-com-atalhos")
    }

    @Test fun explorador() {
        val e = abrir(Tela.EXPLORADOR)
        e.resumo = Resumo(7, 17, 3, 0); e.blocos = blocosDeTeste; e.totalDeBlocos = 7
        regra.waitForIdle()
        regra.onNodeWithText("#7").assertIsDisplayed()
        regra.onNodeWithTag("mais-blocos").assertIsDisplayed()
        foto("10-explorador")
    }

    @Test fun blocoAberto() {
        val e = abrir(Tela.BLOCO)
        val eu = e.carteira!!.endereco
        e.blocoAberto = DetalheDoBloco(blocosDeTeste[0], "bebfe5884a687a324c304446db8db7165be008fed37f1be317426d8a9603480a", 1, listOf(
            EventoDoBloco("TOKEN_TRANSFER", eu, "CAPS" + "db".repeat(20), 1.5),
            EventoDoBloco("TOKEN_BURN", eu, "", 0.02),
        ))
        regra.waitForIdle()
        regra.onNodeWithText("Transferência").assertIsDisplayed()
        regra.onNodeWithText("Taxa queimada").assertIsDisplayed()
        foto("11-bloco")
    }

    @Test fun mensagens() {
        val e = abrir(Tela.MENSAGENS)
        e.conversas = listOf(
            Conversa(false, "CAPS" + "3f".repeat(20), "Oi! Recebi as moedas, obrigado.", "2026-12-07T03:10:00Z", true),
            Conversa(true, "CAPS" + "3f".repeat(20), "Que bom. Qualquer coisa me chama por aqui.", "2026-12-07T03:12:00Z", true),
        )
        regra.waitForIdle()
        regra.onNodeWithTag("msg-enviar").assertIsNotEnabled()
        regra.onNodeWithTag("msg-para").performTextInput("CAPS" + "3f".repeat(20))
        regra.onNodeWithTag("msg-texto").performTextInput("olá")
        regra.onNodeWithTag("msg-enviar").assertIsEnabled()
        regra.onNodeWithText("Remetente confirmado pela assinatura").performScrollTo().assertIsDisplayed()
        foto("12-mensagens")
    }
}
