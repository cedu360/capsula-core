package capsula.core

import javax.crypto.Cipher
import javax.crypto.Mac
import javax.crypto.spec.GCMParameterSpec
import javax.crypto.spec.SecretKeySpec

// Mensagens entre carteiras, no mesmo formato do site (frontend/chaves.js) e do
// nó (crypto/chat_crypto.py e crypto/chat_provas.py). Formato exato em TRANCA.md.
//
//   semente do chat = SHA-256("capsula_tranca_v1:" + seed BIP-39 de 64 bytes)
//   chave da época  = chave de trancar da Capsula (Tranca.kt) da semente da época (troca a cada 7 dias)
//   cifra           = segredo da tranca + HKDF-SHA256(info "CAPSULA_CHAT_AES_v2") + AES-256-GCM
//   provas          = assinatura Capsula do dono no cartão da chave, em cada mensagem
//                     e na confirmação de leitura
//
// Sem curva elíptica. ESTUDO: a chave de trancar não teve revisão de especialista.

/** Cartão de chat: a chave de trancar de um endereço numa época, com a prova assinada pelo dono. */
class CartaoChat(val endereco: String, val epoca: Int, val pubkey: String, val chave: String, val assinatura: String)

/** Mensagem fechada: `token` = pacote da tranca, mais a prova de quem mandou. */
class Cifrado(val epoca: Int, val token: String, val nonce: String, val ciphertext: String, val remetenteChave: String = "", val remetenteAssinatura: String = "")

class MensagemAberta(val texto: String, val verificado: Boolean)

object Chat {
    const val MAX_CARACTERES = 4096

    fun sementeDoChat(seed: ByteArray): ByteArray = sha256("capsula_tranca_v1:".toByteArray() + seed)

    fun mensagemCartao(endereco: String, epoca: Int, pubkey: String) =
        "capsula-chat-chave-v2\n$endereco\n$epoca\n${pubkey.lowercase()}".toByteArray(Charsets.UTF_8)

    fun mensagemRemetente(de: String, para: String, ts: String, c: Cifrado) =
        listOf("capsula-chat-msg-v2", de, para, ts, c.epoca.toString(), c.token.lowercase(), c.nonce.lowercase(), c.ciphertext.lowercase())
            .joinToString("\n").toByteArray(Charsets.UTF_8)

    fun mensagemConfirmacao(endereco: String, ts: String, ids: List<String>) =
        listOf("capsula-chat-ack-v1", endereco, ts, ids.toSortedSet().joinToString(",")).joinToString("\n").toByteArray(Charsets.UTF_8)

    private fun hmac(chave: ByteArray, dados: ByteArray) =
        Mac.getInstance("HmacSHA256").apply { init(SecretKeySpec(chave, "HmacSHA256")) }.doFinal(dados)

    /** HKDF-SHA256 sem sal (32 zeros, RFC 5869), 32 bytes de saída. */
    fun chaveAes(segredo: ByteArray): ByteArray =
        hmac(hmac(ByteArray(32), segredo), "CAPSULA_CHAT_AES_v2".toByteArray() + byteArrayOf(1))

    private fun gcm(modo: Int, chave: ByteArray, nonce: ByteArray, dados: ByteArray): ByteArray =
        Cipher.getInstance("AES/GCM/NoPadding").apply { init(modo, SecretKeySpec(chave, "AES"), GCMParameterSpec(128, nonce)) }.doFinal(dados)

    private fun confere(chaveHex: String, dados: ByteArray, assinaturaHex: String): Boolean = try {
        conferirDono(deHex(chaveHex), dados, deHex(assinaturaHex))
    } catch (e: Exception) { false }

    /**
     * O cartão é mesmo do endereço que diz ser, com chave bem formada e época que não está no futuro?
     * (um nó não consegue trocar a chave de alguém). `epocaDeAgora` = Tranca.epoca(horário de agora).
     */
    fun cartaoValido(c: CartaoChat, epocaDeAgora: Int): Boolean = try {
        c.epoca >= 0 && c.epoca <= epocaDeAgora + 1 && c.pubkey.length == 2 * Tranca.BYTES_DA_PUBLICA && Tranca.publicaValida(deHex(c.pubkey)) &&
            deHex(c.chave).size == 32 && enderecoDe(deHex(c.chave)) == c.endereco &&
            confere(c.chave, mensagemCartao(c.endereco, c.epoca, c.pubkey), c.assinatura)
    } catch (e: Exception) { false }

    fun remetenteValido(de: String, para: String, ts: String, c: Cifrado): Boolean = try {
        deHex(c.remetenteChave).size == 32 && enderecoDe(deHex(c.remetenteChave)) == de &&
            confere(c.remetenteChave, mensagemRemetente(de, para, ts, c), c.remetenteAssinatura)
    } catch (e: Exception) { false }

    /** Cifra sem assinar. `mu` (16 bytes) e `nonce` (12 bytes) vêm do gerador seguro. */
    fun cifrar(texto: String, epoca: Int, pubkeyDestino: String, mu: ByteArray, nonce: ByteArray): Cifrado {
        require(nonce.size == 12)
        val (segredo, pacote) = Tranca.trancar(deHex(pubkeyDestino), mu)
        return Cifrado(epoca, hex(pacote), hex(nonce), hex(gcm(Cipher.ENCRYPT_MODE, chaveAes(segredo), nonce, texto.toByteArray(Charsets.UTF_8))))
    }

    fun abrir(c: Cifrado, chaveDaEpoca: Tranca.Chave): String {
        val aes = chaveAes(Tranca.abrir(chaveDaEpoca, deHex(c.token)))
        return gcm(Cipher.DECRYPT_MODE, aes, deHex(c.nonce), deHex(c.ciphertext)).toString(Charsets.UTF_8)
    }
}

/** Pedidos do chat, já assinados, prontos para o nó (mesmas rotas e corpos do site). */
object ChatPedidos {
    private val HEX = Regex("^[0-9a-f]+$")
    private val ID = Regex("^[0-9a-f]{16,64}$")

    /** Publica a chave de chat com a prova de que é deste endereço. */
    fun registrar(c: Carteira, ts: Long, nonce: String): PedidoAssinado {
        val cartao = c.cartaoChat(Tranca.epoca(ts))
        return Pedido.assinado(c, "POST", "/chat/pubkey/register",
            """{"epoca":${cartao.epoca},"pubkey":"${cartao.pubkey}","assinatura":"${cartao.assinatura}"}""".toByteArray(), ts, nonce)
    }

    /** `tsMensagem` = horário ISO 8601 com fuso (ex.: 2026-12-07T03:00:00Z); entra na prova do remetente. */
    fun enviar(c: Carteira, cartao: CartaoChat, texto: String, tsMensagem: String, mu: ByteArray, nonceAes: ByteArray, ts: Long, nonce: String): PedidoAssinado {
        require(Pedido.enderecoValido(cartao.endereco)) { "endereço de destino inválido" }
        require(Regex("^[0-9T:.Z+-]{20,35}$").matches(tsMensagem)) { "horário inválido" }
        val f = c.cifrarPara(cartao, texto, tsMensagem, mu, nonceAes, Tranca.epoca(ts))
        check(listOf(f.token, f.nonce, f.ciphertext, f.remetenteChave, f.remetenteAssinatura).all { HEX.matches(it) })
        val corpo = """{"to_address":"${cartao.endereco}","timestamp":"$tsMensagem","encrypted":{"epoca":${f.epoca},"token":"${f.token}","nonce":"${f.nonce}","ciphertext":"${f.ciphertext}","remetente":{"chave":"${f.remetenteChave}","assinatura":"${f.remetenteAssinatura}"}}}"""
        return Pedido.assinado(c, "POST", "/chat/send", corpo.toByteArray(), ts, nonce)
    }

    /** Lê a caixa de entrada: as mensagens vêm fechadas e o nó não apaga nada. */
    fun caixa(c: Carteira, ts: Long, nonce: String) = Pedido.assinado(c, "POST", "/chat/inbox", "{}".toByteArray(), ts, nonce)

    /** Confirma as mensagens que este aparelho conseguiu abrir, para os nós poderem apagar. */
    fun confirmar(c: Carteira, ids: List<String>, ts: Long, nonce: String): PedidoAssinado {
        val lista = ids.toSortedSet().toList()
        require(lista.isNotEmpty() && lista.size <= 500 && lista.all { ID.matches(it) }) { "ids de mensagem inválidos" }
        val a = hex(c.assinar(Chat.mensagemConfirmacao(c.endereco, ts.toString(), lista)))
        val corpo = """{"ids":[${lista.joinToString(",") { "\"$it\"" }}],"prova":{"chave":"${c.chavePublica}","ts":"$ts","assinatura":"$a"}}"""
        return Pedido.assinado(c, "POST", "/chat/confirmar", corpo.toByteArray(), ts, nonce)
    }
}
