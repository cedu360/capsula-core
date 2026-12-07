package app.capsula.carteira

import android.content.Context
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.setValue
import capsula.core.Carteira
import capsula.core.Frase
import capsula.core.Pedido
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.SupervisorJob
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext
import java.security.SecureRandom

enum class Tela { ABRINDO, BLOQUEADA, BOAS_VINDAS, CRIAR, IMPORTAR, INICIO, ENVIAR, RECEBER, AJUSTES, EXPLORADOR, BLOCO, MENSAGENS }

/** Mensagem já aberta, guardada neste aparelho. `minha` = fui eu que mandei. */
data class Conversa(val minha: Boolean, val outro: String, val texto: String, val quando: String, val verificado: Boolean)

/** Estado do app inteiro. As contas pesadas (abrir a chave, assinar) e a rede rodam fora da tela. */
class Estado(ctx: Context, lerCofre: Boolean = true) {
    val cofre = Cofre(ctx.applicationContext)
    private val escopo = CoroutineScope(SupervisorJob() + Dispatchers.Main)

    var tela by mutableStateOf(Tela.ABRINDO)
    var carteira by mutableStateOf<Carteira?>(null)
    var saldo by mutableStateOf<Double?>(null)
    /** Moedas travadas pelo nó (ex.: airdrop) e por quantos dias ainda. */
    var preso by mutableStateOf(0.0)
    var diasPreso by mutableStateOf(0)
    var historico by mutableStateOf<List<Movimento>>(emptyList())
    /** Moedas que ficaram no endereço antigo (carteira de uma árvore só) e já dá para trazer; e as que ainda estão presas lá. */
    var antigoLivre by mutableStateOf(0.0)
    var antigoPreso by mutableStateOf(0.0)
    var aviso by mutableStateOf<String?>(null)          // erro ou recado da última operação
    var ocupado by mutableStateOf(false)
    var no by mutableStateOf(cofre.no)

    // explorador
    var resumo by mutableStateOf<Resumo?>(null)
    var blocos by mutableStateOf<List<Bloco>>(emptyList())
    var totalDeBlocos by mutableStateOf(0)
    var blocoAberto by mutableStateOf<DetalheDoBloco?>(null)

    // mensagens
    var conversas by mutableStateOf<List<Conversa>>(emptyList())
    /** Época em que a chave de mensagens foi publicada nesta sessão (-1 = ainda não). */
    private var epocaPublicada = -1

    init {
        // o robô de telas passa lerCofre = false e escolhe a tela ele mesmo
        // a frase guardada só é lida depois da biometria ou da senha do aparelho (ver MainActivity)
        tela = if (lerCofre && cofre.temCarteira()) Tela.BLOQUEADA else Tela.BOAS_VINDAS
    }

    /** Posto pela tela principal: mostra o pedido de biometria ou senha do aparelho. */
    var pedirDesbloqueio: (() -> Unit)? = null
    /** Quando o app saiu da frente (0 = está na frente). */
    private var saiuEm = 0L

    /** Chamado só depois de o aparelho confirmar a pessoa: lê a frase do cofre e abre a sessão. */
    fun desbloquear() {
        if (tela != Tela.BLOQUEADA) return
        tela = Tela.ABRINDO
        escopo.launch {
            val frase = withContext(Dispatchers.IO) { runCatching { cofre.lerFrase() }.getOrNull() }
            if (frase == null) { aviso = "Não consegui ler a carteira guardada."; tela = Tela.BLOQUEADA }
            else abrir(frase, nova = false, importada = false)
        }
    }

    /** Fecha a sessão: a chave e os dados saem da memória. A frase continua cifrada no cofre. */
    fun bloquear() {
        if (carteira == null || !cofre.temCarteira()) return
        limparSessao()
        tela = Tela.BLOQUEADA
    }

    fun saiuDaFrente() { saiuEm = System.currentTimeMillis() }

    /** Voltou para a frente: depois de um minuto fora, a sessão fecha sozinha. */
    fun voltouParaFrente() {
        val fora = if (saiuEm == 0L) 0L else System.currentTimeMillis() - saiuEm
        saiuEm = 0L
        if (fora > MINUTO_FORA) bloquear()
    }

    private fun limparSessao() {
        carteira = null; saldo = null; preso = 0.0; diasPreso = 0; historico = emptyList(); aviso = null; antigoLivre = 0.0; antigoPreso = 0.0
        conversas = emptyList(); epocaPublicada = -1; blocos = emptyList(); resumo = null; blocoAberto = null
    }

    /** Frase nova. Com foto, os pixels entram na mistura junto com o sorteio do aparelho (nunca no lugar dele). */
    fun novaFrase(resumoDaFoto: ByteArray? = null): String {
        val doSistema = ByteArray(32).also { SecureRandom().nextBytes(it) }
        return Frase.deEntropia(if (resumoDaFoto == null) doSistema else capsula.core.Sorteio.misturar(doSistema, resumoDaFoto))
    }

    /** Abre a carteira. `nova`/`importada` gravam a frase no cofre antes. */
    fun abrir(frase: String, nova: Boolean, importada: Boolean) {
        tela = Tela.ABRINDO
        escopo.launch {
            try {
                val c = withContext(Dispatchers.Default) {
                    if (nova || importada) cofre.guardarFrase(Frase.normalizar(frase))
                    Carteira.deFrase(frase)
                }
                carteira = c
                tela = Tela.INICIO
                atualizar()
            } catch (e: Exception) {
                aviso = e.message ?: "Não consegui abrir a carteira."
                tela = Tela.BOAS_VINDAS
            }
        }
    }

    fun atualizar() {
        val c = carteira ?: return
        escopo.launch {
            ocupado = true
            try {
                val n = No(cofre.no)
                val (s, h) = withContext(Dispatchers.IO) { n.saldo(c.endereco) to n.historico(c.endereco) }
                saldo = s.livre; preso = s.preso; diasPreso = s.dias; historico = h; if (aviso != "Enviado." && aviso != TRAZIDO) aviso = null
                // endereço antigo das mesmas palavras: o nó cobra 0,02 de gas além do valor enviado
                val a = withContext(Dispatchers.IO) { runCatching { c.antiga?.let { n.saldo(it.endereco) } }.getOrNull() }
                antigoLivre = if (a == null) 0.0 else minOf(a.livre, a.livre + a.preso - GAS).coerceAtLeast(0.0)
                antigoPreso = a?.preso ?: 0.0
            } catch (e: Exception) {
                aviso = e.message
            }
            ocupado = false
        }
    }

    /** Manda para o endereço novo (tríade) tudo o que dá para enviar do endereço antigo. Assina a carteira antiga. */
    fun trazerSaldoAntigo() {
        val c = carteira ?: return
        val antiga = c.antiga ?: return
        val micro = java.math.BigDecimal.valueOf(antigoLivre).setScale(8, java.math.RoundingMode.DOWN).movePointRight(8).toLong()
        if (micro <= 0) return
        escopo.launch {
            ocupado = true
            try {
                withContext(Dispatchers.Default) {
                    val nonce = capsula.core.hex(ByteArray(16).also { SecureRandom().nextBytes(it) })
                    No(cofre.no).enviar(Pedido.transferencia(antiga, c.endereco, micro, System.currentTimeMillis() / 1000, nonce))
                }
                antigoLivre = 0.0
                aviso = TRAZIDO
                atualizar()
                kotlinx.coroutines.delay(6000)
                atualizar()
            } catch (e: Exception) {
                aviso = e.message ?: "Não consegui trazer o saldo."
            }
            ocupado = false
        }
    }

    fun enviar(para: String, micro: Long, feito: () -> Unit) {
        val c = carteira ?: return
        escopo.launch {
            ocupado = true
            try {
                withContext(Dispatchers.Default) {
                    val n = No(cofre.no)
                    val nonce = capsula.core.hex(ByteArray(16).also { SecureRandom().nextBytes(it) })
                    n.enviar(Pedido.transferencia(c, para, micro, System.currentTimeMillis() / 1000, nonce))
                }
                aviso = "Enviado."
                feito()
                atualizar()
                // o bloco fecha alguns segundos depois do "ok" do nó: olha o saldo de novo
                escopo.launch { kotlinx.coroutines.delay(6000); atualizar() }
            } catch (e: Exception) {
                aviso = e.message ?: "Não consegui enviar."
            }
            ocupado = false
        }
    }

    private fun nonce() = capsula.core.hex(ByteArray(16).also { SecureRandom().nextBytes(it) })
    private fun agora() = System.currentTimeMillis() / 1000

    private fun tarefa(falha: String, bloco: suspend () -> Unit) {
        escopo.launch {
            ocupado = true
            try { bloco(); } catch (e: Exception) { aviso = e.message ?: falha }
            ocupado = false
        }
    }

    // ---- explorador ----

    fun abrirExplorador() { tela = Tela.EXPLORADOR; carregarBlocos(doComeco = true) }

    fun carregarBlocos(doComeco: Boolean) = tarefa("Não consegui ler a blockchain.") {
        val n = No(cofre.no)
        val pular = if (doComeco) 0 else blocos.size
        val (r, pagina) = withContext(Dispatchers.IO) { (if (doComeco) n.resumo() else resumo) to n.blocos(pular) }
        resumo = r
        blocos = if (doComeco) pagina.first else blocos + pagina.first
        totalDeBlocos = pagina.second
        aviso = null
    }

    fun abrirBloco(b: Bloco) = tarefa("Não consegui abrir o bloco.") {
        blocoAberto = withContext(Dispatchers.IO) { No(cofre.no).bloco(b) }
        aviso = null
        tela = Tela.BLOCO
    }

    // ---- mensagens ----

    private fun lerConversas(): List<Conversa> = runCatching {
        val a = org.json.JSONArray(cofre.conversas)
        (0 until a.length()).map { i -> a.getJSONObject(i).let { Conversa(it.optBoolean("minha"), it.optString("outro"), it.optString("texto"), it.optString("quando"), it.optBoolean("verificado")) } }
    }.getOrDefault(emptyList())

    private fun guardarConversas(lista: List<Conversa>) {
        val ultimas = lista.takeLast(200)
        conversas = ultimas
        runCatching {
            val a = org.json.JSONArray()
            ultimas.forEach { a.put(org.json.JSONObject().put("minha", it.minha).put("outro", it.outro).put("texto", it.texto).put("quando", it.quando).put("verificado", it.verificado)) }
            cofre.conversas = a.toString()
        }
    }

    fun abrirMensagens() {
        tela = Tela.MENSAGENS
        conversas = lerConversas()
        lerCaixa()
    }

    /** Publica a chave de chat (uma vez por sessão), busca as mensagens, abre aqui e só então confirma ao nó. */
    fun lerCaixa() {
        val c = carteira ?: return
        tarefa("Não consegui ler as mensagens.") {
            val novas = withContext(Dispatchers.Default) {
                val n = No(cofre.no)
                publicarChave(n, c)
                val fechadas = n.caixa(capsula.core.ChatPedidos.caixa(c, agora(), nonce()))
                val abertas = ArrayList<Conversa>(); val ids = ArrayList<String>()
                for (f in fechadas) runCatching {
                    val a = c.decifrar(f.de, f.ts, f.cifrado)
                    abertas.add(Conversa(false, f.de, a.texto, f.ts, a.verificado)); ids.add(f.id)
                }
                // sem confirmar, elas só aparecem de novo na próxima leitura
                if (ids.isNotEmpty()) runCatching { n.enviar(capsula.core.ChatPedidos.confirmar(c, ids, agora(), nonce())) }
                abertas
            }
            if (novas.isNotEmpty()) guardarConversas(conversas + novas)
            aviso = null
        }
    }

    /** Publica a chave de mensagens da época de agora: ao abrir e de novo quando a época vira (7 dias). */
    private fun publicarChave(n: No, c: Carteira) {
        val epoca = capsula.core.Tranca.epoca(agora())
        if (epocaPublicada == epoca) return
        n.enviar(capsula.core.ChatPedidos.registrar(c, agora(), nonce()))
        epocaPublicada = epoca
    }

    fun mandarMensagem(para: String, texto: String, feito: () -> Unit) {
        val c = carteira ?: return
        tarefa("Não consegui mandar a mensagem.") {
            val quando = java.time.Instant.now().toString()
            withContext(Dispatchers.Default) {
                val n = No(cofre.no)
                val sorte = SecureRandom()
                n.enviar(capsula.core.ChatPedidos.enviar(c, n.cartao(para), texto, quando,
                    ByteArray(16).also { sorte.nextBytes(it) }, ByteArray(12).also { sorte.nextBytes(it) }, agora(), nonce()))
            }
            guardarConversas(conversas + Conversa(true, para, texto, quando, true))
            aviso = "Mensagem enviada."
            feito()
        }
    }

    fun salvarNo(endereco: String) { cofre.no = endereco; no = cofre.no; epocaPublicada = -1; atualizar() }

    fun sair() {
        cofre.apagarCarteira()
        limparSessao()
        tela = Tela.BOAS_VINDAS
    }

    companion object {
        const val MINUTO_FORA = 60_000L
        const val GAS = 0.02
        const val TRAZIDO = "Saldo a caminho do endereço novo."
    }
}
