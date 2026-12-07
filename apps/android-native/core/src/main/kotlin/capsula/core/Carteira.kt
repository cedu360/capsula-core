package capsula.core

import java.security.MessageDigest
import javax.crypto.Mac
import javax.crypto.spec.SecretKeySpec

// Carteira: 24 números (ou 24 palavras em inglês) → semente → chave Capsula →
// endereço CAPS. Mesma derivação do navegador (frontend/chaves.js) e do Python
// (wallet/capsula_wallet.py, wallet/endereco.py): a mesma carteira abre nos três.
//
//   números 1..2048  = posição da palavra BIP-39 em inglês + 1
//   seed             = PBKDF2-HMAC-SHA512(frase, "mnemonic", 2048), 64 bytes
//   semente          = SHA-256("capsula_auth_v1:" + seed)
//   endereço         = "CAPS" + 40 primeiros hex de SHA-256("capsula_endereco_v3:" + pública)

fun sha256(m: ByteArray): ByteArray = MessageDigest.getInstance("SHA-256").digest(m)

fun hex(b: ByteArray): String = buildString(b.size * 2) {
    for (x in b) { append("0123456789abcdef"[(x.toInt() shr 4) and 15]); append("0123456789abcdef"[x.toInt() and 15]) }
}

fun deHex(s: String): ByteArray {
    require(s.length % 2 == 0 && s.all { it in "0123456789abcdefABCDEF" }) { "hex inválido" }
    return ByteArray(s.length / 2) { s.substring(it * 2, it * 2 + 2).toInt(16).toByte() }
}

class ErroFrase(msg: String) : IllegalArgumentException(msg)

object Frase {
    private val indice: Map<String, Int> = listaDePalavras.withIndex().associate { it.value to it.index }
    private val tamanhos = setOf(12, 15, 18, 21, 24)
    val palavras: List<String> get() = listaDePalavras

    /** Minúsculas, um espaço entre palavras (como o servidor faz). */
    fun normalizar(frase: String): String = frase.trim().lowercase().split(Regex("\\s+")).filter { it.isNotEmpty() }.joinToString(" ")

    fun deNumeros(numeros: List<Int>): String {
        if (numeros.size !in tamanhos) throw ErroFrase("São 24 palavras (ou 24 números).")
        val frase = numeros.joinToString(" ") {
            if (it !in 1..2048) throw ErroFrase("O número $it não existe: vai de 1 a 2048.")
            listaDePalavras[it - 1]
        }
        validar(frase)
        return frase
    }

    fun numeros(frase: String): List<Int> = normalizar(frase).split(" ").map {
        (indice[it] ?: throw ErroFrase("A palavra \"$it\" não está na lista.")) + 1
    }

    /** Número com 4 algarismos: 7 → "0007". É assim que o app mostra e pede para digitar. */
    fun quatro(numero: Int): String = numero.toString().padStart(4, '0')

    /** Texto do QR para imprimir: "CAPSULA-24:0001 0065 ..." (os mesmos números, nada além). */
    fun paraQr(frase: String): String {
        val ns = numeros(frase)
        return "CAPSULA-${ns.size}:" + ns.joinToString(" ") { quatro(it) }
    }

    /** Lê o texto de um QR impresso pelo app e devolve a frase, já conferida. */
    fun deQr(texto: String): String {
        val t = texto.trim()
        val m = Regex("""^CAPSULA-(\d{2}):([0-9 ]+)$""").matchEntire(t) ?: throw ErroFrase("Esse QR não é de uma carteira Capsula.")
        val ns = m.groupValues[2].trim().split(Regex(" +")).map { it.toIntOrNull() ?: 0 }
        if (ns.size != m.groupValues[1].toInt()) throw ErroFrase("O QR está incompleto.")
        return deNumeros(ns)
    }

    /** Confere tamanho, palavras e o código de conferência do fim. */
    fun validar(frase: String) {
        val ps = normalizar(frase).split(" ")
        if (ps.size !in tamanhos) throw ErroFrase("São 24 palavras.")
        val bits = BooleanArray(ps.size * 11)
        ps.forEachIndexed { n, p ->
            val i = indice[p] ?: throw ErroFrase("A palavra \"$p\" não está na lista.")
            for (k in 0 until 11) bits[n * 11 + k] = (i shr (10 - k)) and 1 == 1
        }
        val nCs = ps.size * 11 / 33
        val nEnt = bits.size - nCs
        val ent = ByteArray(nEnt / 8)
        for (i in 0 until nEnt) if (bits[i]) ent[i / 8] = (ent[i / 8].toInt() or (0x80 shr (i % 8))).toByte()
        val hs = sha256(ent)[0].toInt() and 0xff
        for (i in 0 until nCs) if (((hs shr (7 - i)) and 1 == 1) != bits[nEnt + i]) throw ErroFrase("A conferência não bate: confira as palavras, uma delas está trocada ou fora de ordem.")
    }

    /** 24 palavras a partir de 32 bytes do gerador seguro do aparelho. */
    fun deEntropia(ent: ByteArray): String {
        require(ent.size == 32)
        val todos = ent + sha256(ent).copyOfRange(0, 1)
        return (0 until 24).joinToString(" ") { i ->
            var v = 0
            for (k in 0 until 11) {
                val b = i * 11 + k
                v = (v shl 1) or ((todos[b / 8].toInt() shr (7 - b % 8)) and 1)
            }
            listaDePalavras[v]
        }
    }

    fun seed(frase: String, senhaExtra: String = ""): ByteArray {
        // PBKDF2-HMAC-SHA512, 2048 voltas, 64 bytes (escrito à mão: a versão do
        // Android trata a senha como char[] e isso muda com acentos)
        val mac = Mac.getInstance("HmacSHA512")
        mac.init(SecretKeySpec(normalizar(frase).toByteArray(Charsets.UTF_8), "HmacSHA512"))
        var u = mac.doFinal(("mnemonic" + java.text.Normalizer.normalize(senhaExtra, java.text.Normalizer.Form.NFKD)).toByteArray(Charsets.UTF_8) + byteArrayOf(0, 0, 0, 1))
        val t = u.copyOf()
        repeat(2047) {
            u = mac.doFinal(u)
            for (i in t.indices) t[i] = (t[i].toInt() xor u[i].toInt()).toByte()
        }
        return t
    }

    fun sementeDaAssinatura(seed: ByteArray): ByteArray = sha256("capsula_auth_v1:".toByteArray() + seed)
}

/**
 * Sorteio da carteira. A base são 32 bytes do gerador seguro do aparelho. Uma
 * foto tirada na hora pode entrar na MISTURA (nunca no lugar): o resultado é no
 * mínimo tão imprevisível quanto o melhor dos dois. A foto não recupera a
 * carteira; só os 24 números recuperam.
 */
object Sorteio {
    /** `resumoDaFoto` = SHA-256 dos pixels da foto. */
    fun misturar(doSistema: ByteArray, resumoDaFoto: ByteArray): ByteArray {
        require(doSistema.size == 32 && resumoDaFoto.size == 32)
        return shake256(byteArrayOf(7) + "sorteio".toByteArray(Charsets.US_ASCII) + doSistema + resumoDaFoto, 32)
    }
}

fun enderecoDe(publica: ByteArray): String = "CAPS" + hex(sha256("capsula_endereco_v3:".toByteArray() + publica)).take(40)

/** Mensagens assinadas, no mesmo formato do nó (auth/requisicao_assinada.py e consenso/autorizacao.py). */
object Mensagem {
    fun requisicao(metodo: String, caminho: String, ts: String, nonce: String, hashCorpo: String): ByteArray =
        listOf("capsula-req-v1", metodo.uppercase(), caminho, ts, nonce, hashCorpo).joinToString("\n").toByteArray(Charsets.UTF_8)

    /** `valor` em micro-unidades (1 CEDU = 100.000.000). */
    fun tx(de: String, nonce: String, para: String, valor: Long, token: String = "CEDUCOIN"): ByteArray =
        listOf("capsula-tx-v1", de, nonce, para, valor.toString(), token).joinToString("\n").toByteArray(Charsets.UTF_8)
}

/**
 * Carteira aberta. A da rede é uma TRÍADE: das 24 palavras saem três pontas, de cada
 * lado nasce uma árvore de assinatura e as três se encontram no centro, que é a chave
 * pública e dá o endereço (ver Triade.daSeed). A carteira comum, de uma árvore só,
 * continua existindo: é o endereço antigo das mesmas palavras (`antiga`).
 * A assinatura não tem contador: nada para guardar entre um envio e outro.
 */
class Carteira private constructor(
    private val comum: ChaveCapsula?,
    private val triade: Triade.Assinante?,
    private val sementeChat: ByteArray?,
    private val sementeAntiga: ByteArray?,
) {
    /** Carteira comum (uma árvore), a partir da semente de 32 bytes. */
    constructor(semente: ByteArray, sementeChat: ByteArray? = null) : this(ChaveCapsula(semente), null, sementeChat, null)

    /** Chave pública: o centro da tríade, ou a pública da árvore na carteira comum. */
    val publica: ByteArray = triade?.ficha?.centro ?: comum!!.publica
    val endereco = enderecoDe(publica)
    val chavePublica = hex(publica)
    val emTriade get() = triade != null
    /** O endereço antigo das mesmas 24 palavras (carteira comum). Abrir custa uma árvore: só quando for preciso. */
    val antiga: Carteira? by lazy { sementeAntiga?.let { Carteira(it, sementeChat) } }
    private val chavesDoChat = HashMap<Int, Tranca.Chave>()

    /** Chave de trancar desta carteira numa época (guardada: refazer custa uns décimos de segundo). */
    @Synchronized fun chaveDoChat(epoca: Int): Tranca.Chave {
        val s = sementeChat ?: throw IllegalStateException("carteira sem chave de chat")
        return chavesDoChat.getOrPut(epoca) { Tranca.Chave(Tranca.sementeDaEpoca(s, epoca)) }
    }

    companion object {
        fun deFrase(frase: String, senhaExtra: String = ""): Carteira {
            Frase.validar(frase)
            val seed = Frase.seed(frase, senhaExtra)
            return Carteira(null, Triade.daSeed(seed), Chat.sementeDoChat(seed), Frase.sementeDaAssinatura(seed))
        }
    }

    fun assinar(dados: ByteArray): ByteArray = triade?.assinar(dados) ?: comum!!.assinar(dados)

    /** Cartão de chat: a chave de trancar da época com a prova de que é deste endereço. */
    fun cartaoChat(epoca: Int): CartaoChat {
        val pub = hex(chaveDoChat(epoca).publica)
        return CartaoChat(endereco, epoca, pub, chavePublica, hex(assinar(Chat.mensagemCartao(endereco, epoca, pub))))
    }

    /** Cifra para o dono do cartão, só depois de conferir que o cartão é dele, e assina como remetente. */
    fun cifrarPara(cartao: CartaoChat, texto: String, ts: String, mu: ByteArray, nonce: ByteArray, epocaDeAgora: Int): Cifrado {
        require(Chat.cartaoValido(cartao, epocaDeAgora)) { "A chave de mensagens de ${cartao.endereco} não tem prova válida do dono. Mensagem não enviada." }
        require(texto.isNotBlank() && texto.length <= Chat.MAX_CARACTERES) { "Mensagem vazia ou longa demais." }
        val c = Chat.cifrar(texto, cartao.epoca, cartao.pubkey, mu, nonce)
        return Cifrado(c.epoca, c.token, c.nonce, c.ciphertext, chavePublica, hex(assinar(Chat.mensagemRemetente(endereco, cartao.endereco, ts, c))))
    }

    /** Abre uma mensagem recebida e confere o remetente AQUI (o "verificado" do nó não conta). */
    fun decifrar(de: String, ts: String, c: Cifrado): MensagemAberta {
        require(c.epoca in 0..100000) { "época inválida" }
        return MensagemAberta(Chat.abrir(c, chaveDoChat(c.epoca)), Chat.remetenteValido(de, endereco, ts, c))
    }
}
