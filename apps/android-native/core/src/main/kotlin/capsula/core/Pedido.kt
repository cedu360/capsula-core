package capsula.core

/**
 * Um pedido HTTP já assinado, pronto para mandar ao nó. `corpo` é o que viaja:
 * as assinaturas na frente e o corpo de verdade depois (ver Pedido.embrulhar).
 */
class PedidoAssinado(val metodo: String, val caminho: String, val corpo: ByteArray, val cabecalhos: Map<String, String>)

object Pedido {
    private val ENDERECO = Regex("^CAPS[0-9a-f]{40}$")

    fun enderecoValido(e: String) = ENDERECO.matches(e)

    private fun be32(v: Int) = byteArrayOf((v ushr 24).toByte(), (v ushr 16).toByte(), (v ushr 8).toByte(), v.toByte())

    /**
     * A assinatura tem dezenas de KB e não cabe em cabeçalho, então vai NA FRENTE do corpo:
     * 4 bytes tamanho + assinatura do pedido, 4 bytes tamanho + assinatura da transação
     * (0 se não houver), depois o corpo de verdade.
     */
    fun embrulhar(assinatura: ByteArray, corpo: ByteArray = ByteArray(0), assinaturaTx: ByteArray = ByteArray(0)): ByteArray =
        be32(assinatura.size) + assinatura + be32(assinaturaTx.size) + assinaturaTx + corpo

    /** Pedido assinado comum (sem débito): uma assinatura só, na frente do corpo. */
    fun assinado(carteira: Carteira, metodo: String, caminho: String, corpo: ByteArray, ts: Long, nonce: String): PedidoAssinado {
        require(Regex("^[0-9a-f]{32}$").matches(nonce)) { "nonce inválido" }
        val a = carteira.assinar(Mensagem.requisicao(metodo, caminho, ts.toString(), nonce, hex(sha256(corpo))))
        return PedidoAssinado(metodo, caminho, embrulhar(a, corpo), mapOf(
            "Content-Type" to "application/json",
            "X-Capsula-Chave" to carteira.chavePublica,
            "X-Capsula-Ts" to ts.toString(),
            "X-Capsula-Nonce" to nonce,
            "X-Capsula-Assinatura" to "corpo",
        ))
    }

    /**
     * Transferência de CEDUCOIN (POST /token/transfer). Leva DUAS assinaturas: a do
     * pedido e a do débito exato, presas ao mesmo nonce.
     * `nonce` = 16 bytes aleatórios em hex; `ts` = horário unix em segundos.
     */
    fun transferencia(carteira: Carteira, para: String, micro: Long, ts: Long, nonce: String): PedidoAssinado {
        require(enderecoValido(para)) { "endereço de destino inválido" }
        require(micro > 0) { "valor inválido" }
        require(Regex("^[0-9a-f]{32}$").matches(nonce)) { "nonce inválido" }
        val caminho = "/token/transfer"
        val corpo = """{"to":"$para","amount":${Valor.decimal(micro)},"token":"CEDUCOIN"}""".toByteArray(Charsets.UTF_8)
        val aReq = carteira.assinar(Mensagem.requisicao("POST", caminho, ts.toString(), nonce, hex(sha256(corpo))))
        val aTx = carteira.assinar(Mensagem.tx(carteira.endereco, nonce, para, micro))
        return PedidoAssinado("POST", caminho, embrulhar(aReq, corpo, aTx), mapOf(
            "Content-Type" to "application/json",
            "X-Capsula-Chave" to carteira.chavePublica,
            "X-Capsula-Ts" to ts.toString(),
            "X-Capsula-Nonce" to nonce,
            "X-Capsula-Assinatura" to "corpo",
            "X-Capsula-Tx" to """{"para":"$para","valor":$micro,"token":"CEDUCOIN"}""",
        ))
    }
}
