package app.capsula.carteira

import capsula.core.CartaoChat
import capsula.core.Cifrado
import capsula.core.Pedido
import capsula.core.PedidoAssinado
import org.json.JSONObject
import java.net.HttpURLConnection
import java.net.URL
import java.net.URLEncoder

class ErroDoNo(msg: String) : Exception(msg)

/** `livre` = o que dá para enviar agora; `preso` = moedas travadas (ex.: airdrop) por mais `dias`. */
data class Saldo(val livre: Double, val preso: Double, val dias: Int)

/** Um bloco da corrente, como o nó lista em /chain/blocks. */
data class Bloco(val indice: Int, val hash: String, val anterior: String, val quando: Double, val eventos: Int, val caminho: String)

data class Resumo(val blocos: Int, val eventos: Int, val enderecos: Int, val pendentes: Int)

data class EventoDoBloco(val tipo: String, val de: String, val para: String, val valor: Double?)

data class DetalheDoBloco(val bloco: Bloco, val raiz: String, val votos: Int, val eventos: List<EventoDoBloco>)

/** Mensagem que chegou, ainda fechada. */
data class Fechada(val id: String, val de: String, val ts: String, val cifrado: Cifrado)

data class Movimento(val recebido: Boolean, val outro: String, val valor: Double, val quando: Double)

/** Conversa com o nó da Capsula. Saldo e histórico são leituras públicas (sem assinatura). */
class No(private val base: String) {
    private fun chamar(metodo: String, caminho: String, corpo: ByteArray? = null, cabecalhos: Map<String, String> = emptyMap()): JSONObject {
        if (base.isBlank()) throw ErroDoNo("Falta o endereço do nó. Preencha em Ajustes.")
        val con = try { URL(base + caminho).openConnection() as HttpURLConnection } catch (e: Exception) { throw ErroDoNo("Endereço do nó inválido.") }
        try {
            con.requestMethod = metodo
            con.connectTimeout = 15000
            con.readTimeout = 30000
            con.setRequestProperty("Accept", "application/json")
            cabecalhos.forEach { (k, v) -> con.setRequestProperty(k, v) }
            if (corpo != null) { con.doOutput = true; con.setFixedLengthStreamingMode(corpo.size); con.outputStream.use { it.write(corpo) } }
            val codigo = con.responseCode
            val texto = (if (codigo in 200..299) con.inputStream else con.errorStream)?.use { it.readBytes().toString(Charsets.UTF_8) } ?: ""
            val json = try { JSONObject(texto) } catch (e: Exception) { JSONObject() }
            if (codigo !in 200..299) throw ErroDoNo(json.optString("detail").ifBlank { "O nó respondeu com erro $codigo." })
            return json
        } catch (e: ErroDoNo) {
            throw e
        } catch (e: Exception) {
            throw ErroDoNo("Não consegui falar com o nó. Confira a internet e o endereço em Ajustes.")
        } finally {
            con.disconnect()
        }
    }

    fun saldo(endereco: String): Saldo {
        val j = chamar("GET", "/token/balance?address=$endereco")
        val livre = j.optDouble("free", 0.0)
        val preso = (j.optDouble("balance", livre) - livre).coerceAtLeast(0.0)
        return Saldo(livre, preso, j.optJSONObject("lock")?.optInt("days_left", 0) ?: 0)
    }

    fun enviar(p: PedidoAssinado): JSONObject = chamar(p.metodo, p.caminho, p.corpo, p.cabecalhos)

    fun historico(endereco: String): List<Movimento> {
        val evs = chamar("GET", "/events/feed?limit=100&q=" + URLEncoder.encode(endereco, "UTF-8")).optJSONArray("events") ?: return emptyList()
        val out = ArrayList<Movimento>()
        for (i in 0 until evs.length()) {
            val e = evs.optJSONObject(i) ?: continue
            if ((e.optString("type").ifBlank { e.optString("event") }) != "TOKEN_TRANSFER") continue
            val m = e.optJSONObject("meta") ?: continue
            val de = m.optString("from"); val para = m.optString("to")
            if (de != endereco && para != endereco) continue
            out.add(Movimento(para == endereco, if (para == endereco) de else para, m.optDouble("amount", 0.0), e.optDouble("timestamp", 0.0)))
        }
        return out.sortedByDescending { it.quando }
    }

    // ---- explorador: leituras públicas ----

    fun resumo(): Resumo {
        val j = chamar("GET", "/ledger/stats")
        return Resumo(j.optInt("total_blocks"), j.optInt("total_events"), j.optInt("unique_addresses"), j.optInt("pending_events"))
    }

    /** Blocos do mais novo para o mais antigo, e o total que existe. */
    fun blocos(pular: Int, limite: Int = 12): Pair<List<Bloco>, Int> {
        val j = chamar("GET", "/chain/blocks?limit=$limite&offset=$pular")
        val a = j.optJSONArray("blocks")
        val out = ArrayList<Bloco>()
        for (i in 0 until (a?.length() ?: 0)) {
            val b = a!!.optJSONObject(i) ?: continue
            out.add(Bloco(b.optInt("index"), b.optString("hash"), b.optString("prev_hash"), b.optDouble("timestamp", 0.0), b.optInt("events_count"), b.optString("path")))
        }
        return out to j.optInt("total", out.size)
    }

    fun bloco(b: Bloco): DetalheDoBloco {
        val j = chamar("GET", "/chain/block?path=" + URLEncoder.encode(b.caminho, "UTF-8"))
        val evs = j.optJSONArray("events")
        val out = ArrayList<EventoDoBloco>()
        for (i in 0 until (evs?.length() ?: 0)) {
            val e = evs!!.optJSONObject(i) ?: continue
            val m = e.optJSONObject("meta")
            val de = m?.optString("from").orEmpty().ifBlank { e.optString("address") }
            val valor = if (m != null && m.has("amount")) m.optDouble("amount") else null
            out.add(EventoDoBloco(e.optString("type").ifBlank { e.optString("event") }, de, m?.optString("to").orEmpty(), valor))
        }
        return DetalheDoBloco(b, j.optString("merkle_root"), j.optJSONObject("certificado")?.optJSONArray("votos")?.length() ?: 0, out)
    }

    // ---- mensagens ----

    /** Cartão de chat de um endereço. Quem vai cifrar ainda confere a prova (Carteira.cifrarPara). */
    fun cartao(endereco: String): CartaoChat {
        val j = chamar("GET", "/chat/pubkey/$endereco")
        return CartaoChat(j.optString("address"), j.optInt("epoca", -1), j.optString("pubkey"), j.optString("chave"), j.optString("assinatura"))
    }

    fun caixa(p: PedidoAssinado): List<Fechada> {
        val ms = enviar(p).optJSONArray("messages") ?: return emptyList()
        val out = ArrayList<Fechada>()
        for (i in 0 until ms.length()) {
            val m = ms.optJSONObject(i) ?: continue
            val e = m.optJSONObject("encrypted") ?: continue
            val r = e.optJSONObject("remetente")
            out.add(Fechada(m.optString("id"), m.optString("from_address"), m.optString("timestamp"),
                Cifrado(e.optInt("epoca", -1), e.optString("token"), e.optString("nonce"), e.optString("ciphertext"), r?.optString("chave").orEmpty(), r?.optString("assinatura").orEmpty())))
        }
        return out
    }
}
