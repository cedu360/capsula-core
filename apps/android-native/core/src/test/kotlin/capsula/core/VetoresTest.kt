package capsula.core

import org.json.JSONObject
import org.junit.Assert.*
import org.junit.Test

// Confere o núcleo com os vetores gerados pelo Python do nó:
//   vetores_assinatura.json = cópia de capsula/tests/vetores_assinatura.json
//   vetores_carteira.json   = números → frase → semente → pública → endereço
class VetoresTest {
    private fun json(nome: String) = JSONObject(javaClass.getResource("/$nome.json")!!.readText())

    @Test fun mistura() {
        val m = json("vetores_assinatura").getJSONArray("mistura")
        for (i in 0 until m.length()) {
            val v = m.getJSONObject(i)
            assertEquals(v.getString("shake256"), hex(shake256(deHex(v.getString("entrada")), v.getInt("saida"))))
        }
    }

    /** Os três níveis, byte a byte iguais ao Python do nó, e as fraudes recusadas. */
    @Test fun assinaturaDoNo() {
        val chaves = json("vetores_assinatura").getJSONArray("chaves")
        for (c in 0 until chaves.length()) {
            val o = chaves.getJSONObject(c)
            val nivel = Niveis.porNome(o.getString("nivel"))
            val chave = ChaveCapsula(deHex(o.getString("semente")), nivel)
            assertEquals(o.getString("ident"), hex(chave.ident))
            assertEquals(o.getString("topo"), hex(chave.topo))
            assertEquals(o.getString("publica"), hex(chave.publica))
            assertEquals(o.getString("endereco"), enderecoDe(chave.publica))
            val ass = o.getJSONArray("assinaturas")
            for (i in 0 until ass.length()) {
                val a = ass.getJSONObject(i)
                val msg = deHex(a.getString("mensagem"))
                val s = chave.assinar(msg)
                assertEquals(nivel.tamanho, s.size)
                // o sorteio: R, os índices da floresta, a árvore (64 bits sem sinal) e a folha
                val R = s.copyOfRange(5 + 2 * nivel.n, 5 + 3 * nivel.n)
                assertEquals(a.getString("R"), hex(R))
                val lugar = Misturas(nivel, chave.ident).sortear(R, chave.topo, msg)
                val f = a.getJSONArray("floresta")
                assertEquals((0 until f.length()).map { f.getInt(it) }, lugar.indices.toList())
                assertEquals(a.get("arvore").toString(), lugar.arvore.toULong().toString())
                assertEquals(a.getInt("folha"), lugar.folha)
                assertEquals("${nivel.nome} $i", a.getString("sha256_da_assinatura"), hex(sha256(s)))
                if (a.has("assinatura")) assertEquals(a.getString("assinatura"), hex(s))
                assertTrue(conferir(chave.publica, msg, s))
                assertArrayEquals(s, chave.assinar(msg))            // sem contador: a mesma mensagem dá a mesma assinatura
                // fraudes: mensagem trocada, um byte trocado (no começo, no meio e no fim), outra chave, tamanho e nível errados
                assertFalse(conferir(chave.publica, msg + 1, s))
                for (onde in listOf(3, 40, s.size / 2, s.size - 1))
                    assertFalse("byte $onde", conferir(chave.publica, msg, s.copyOf().also { it[onde] = (it[onde].toInt() xor 1).toByte() }))
                assertFalse(conferir(chave.publica.copyOf().also { it[0] = (it[0].toInt() xor 1).toByte() }, msg, s))
                assertFalse(conferir(chave.publica, msg, s.copyOf(s.size - 1)))
                assertFalse(conferir(chave.publica, msg, s + 0))
            }
        }
        assertEquals("forte", json("vetores_assinatura").getString("nivel_da_rede"))
        assertEquals(49925, Niveis.FORTE.tamanho)
    }

    @Test fun embrulho() {
        val e = json("vetores_assinatura").getJSONObject("embrulho")
        assertEquals(e.getString("viaja"), hex(Pedido.embrulhar(deHex(e.getString("assinatura")), deHex(e.getString("corpo")), deHex(e.getString("assinatura_tx")))))
    }

    @Test fun carteira() {
        val v = json("vetores_carteira")
        val numeros = v.getJSONArray("numeros").let { a -> (0 until a.length()).map { a.getInt(it) } }
        val frase = Frase.deNumeros(numeros)
        assertEquals(v.getString("frase"), frase)
        assertEquals(numeros, Frase.numeros(frase))
        val seed = Frase.seed(frase)
        assertEquals(v.getString("seed"), hex(seed))
        assertEquals(v.getString("semente_assinatura"), hex(Frase.sementeDaAssinatura(seed)))
        val carteira = Carteira.deFrase(frase).antiga!!   // este vetor é o da carteira comum (endereço antigo)
        assertEquals(v.getString("publica"), carteira.chavePublica)
        assertEquals(v.getString("endereco"), carteira.endereco)
        val ass = v.getJSONArray("assinaturas")
        for (i in 0 until ass.length()) {
            val a = ass.getJSONObject(i)
            val sig = carteira.assinar(deHex(a.getString("mensagem_hex")))
            assertEquals(a.getInt("tamanho"), sig.size)
            assertEquals(a.getString("sha256"), hex(sha256(sig)))
        }
        assertEquals(frase, Frase.deEntropia(ByteArray(32) { it.toByte() }))
        // 12 palavras (carteira criada no site) também valem, por palavras ou por números
        val doze = "abandon abandon abandon abandon abandon abandon abandon abandon abandon abandon abandon about"
        Frase.validar(doze)
        assertEquals(doze, Frase.deNumeros(Frase.numeros(doze)))
        assertEquals("5eb00bbddcf069084889a8ab9155568165f5c453ccb85e70811aaed6f6da5fc19a5ac40b389cd370d086206dec8aa6c43daea6690f20ad3d8d48b2d2ce9e38e4", hex(Frase.seed(doze)))
    }

    @Test fun fraseErrada() {
        assertThrows(ErroFrase::class.java) { Frase.deNumeros(listOf(1, 2, 3)) }
        assertThrows(ErroFrase::class.java) { Frase.deNumeros(List(24) { 2049 }) }
        assertThrows(ErroFrase::class.java) { Frase.deNumeros((1..24).toList()) }   // conferência não bate
        assertThrows(ErroFrase::class.java) { Frase.validar("abandon banana") }
    }

    @Test fun mensagens() {
        assertEquals("capsula-tx-v1\nCAPSa\nff\nCAPSb\n150000000\nCEDUCOIN", String(Mensagem.tx("CAPSa", "ff", "CAPSb", 150000000)))
        assertEquals("capsula-req-v1\nPOST\n/token/transfer\n1\nab\n00", String(Mensagem.requisicao("post", "/token/transfer", "1", "ab", "00")))
    }
}

class QrTest {
    @Test fun idaEVolta() {
        val frase = Frase.deEntropia(ByteArray(32) { it.toByte() })
        val qr = Frase.paraQr(frase)
        assertTrue(qr.startsWith("CAPSULA-24:0001 0065 1031 0065 "))
        assertEquals(10 + 1 + 24 * 5 - 1, qr.length)
        assertEquals(frase, Frase.deQr(qr))
        assertEquals(frase, Frase.deQr("  $qr\n"))
        assertEquals("0007", Frase.quatro(7)); assertEquals("2048", Frase.quatro(2048))
        // QR de outra coisa, cortado ou com número trocado: recusa
        assertThrows(ErroFrase::class.java) { Frase.deQr("https://exemplo.com") }
        assertThrows(ErroFrase::class.java) { Frase.deQr(qr.dropLast(5)) }
        assertThrows(ErroFrase::class.java) { Frase.deQr(qr.replace("0065 1031", "0066 1031")) }
        val doze = "abandon abandon abandon abandon abandon abandon abandon abandon abandon abandon abandon about"
        assertEquals(doze, Frase.deQr(Frase.paraQr(doze)))
    }
}

class SorteioTest {
    @Test fun mistura() {
        val sistema = ByteArray(32) { it.toByte() }
        val foto = sha256("foto de teste".toByteArray())
        // mesmo valor do Python: shake_256(b"\x07sorteio" + sistema + foto)
        assertEquals("44772345d39d68d0174f7ae8a2028bf974e3109d883c52c39fd237d1fcf287ec", hex(Sorteio.misturar(sistema, foto)))
        // outra foto ou outro sorteio do sistema mudam tudo
        assertNotEquals(hex(Sorteio.misturar(sistema, sha256(byteArrayOf(1)))), hex(Sorteio.misturar(sistema, foto)))
        assertNotEquals(hex(Sorteio.misturar(ByteArray(32), foto)), hex(Sorteio.misturar(sistema, foto)))
        Frase.validar(Frase.deEntropia(Sorteio.misturar(sistema, foto)))
    }
}

class ValorTest {
    @Test fun valores() {
        assertEquals(150000000L, Valor.paraMicro("1,5"))
        assertEquals(1L, Valor.paraMicro("0.00000001"))
        assertEquals(1000000000000L, Valor.paraMicro("10000"))
        for (ruim in listOf("", "0", "-1", "1.123456789", "abc", "1e5", "1..2", " ")) assertNull(ruim, Valor.paraMicro(ruim))
        assertEquals("1.5", Valor.decimal(150000000))
        assertEquals("0.00000001", Valor.decimal(1))
        assertEquals("10000", Valor.decimal(1000000000000L))
        assertEquals("1,5", Valor.mostrar(1.5))
        assertEquals("0", Valor.mostrar(0.0))
    }
}

class PedidoTest {
    @Test fun transferencia() {
        val c = Carteira(ByteArray(32) { 9 })
        val para = "CAPS" + "ab".repeat(20)
        val nonce = "00112233445566778899aabbccddeeff"
        val p = Pedido.transferencia(c, para, 150000000, 1700000000, nonce)
        // o que viaja: tamanho + assinatura do pedido, tamanho + assinatura da transação, corpo de verdade
        val t = Niveis.FORTE.tamanho
        fun be32(em: Int) = java.nio.ByteBuffer.wrap(p.corpo, em, 4).int
        assertEquals(t, be32(0)); assertEquals(t, be32(4 + t))
        val aReq = p.corpo.copyOfRange(4, 4 + t)
        val aTx = p.corpo.copyOfRange(8 + t, 8 + 2 * t)
        val corpo = p.corpo.copyOfRange(8 + 2 * t, p.corpo.size)
        assertEquals("""{"to":"$para","amount":1.5,"token":"CEDUCOIN"}""", String(corpo))
        assertEquals("corpo", p.cabecalhos["X-Capsula-Assinatura"])
        val pub = deHex(c.chavePublica)
        assertTrue(conferir(pub, Mensagem.requisicao("POST", "/token/transfer", "1700000000", nonce, hex(sha256(corpo))), aReq))
        val tx = org.json.JSONObject(p.cabecalhos["X-Capsula-Tx"]!!)
        assertEquals(150000000L, tx.getLong("valor")); assertEquals(para, tx.getString("para")); assertFalse(tx.has("assinatura"))
        assertTrue(conferir(pub, Mensagem.tx(c.endereco, nonce, para, 150000000), aTx))
        assertFalse(conferir(pub, Mensagem.tx(c.endereco, nonce, para, 150000001), aTx))
        assertTrue("cabeçalhos pequenos", p.cabecalhos.values.sumOf { it.length } < 400)
        assertThrows(IllegalArgumentException::class.java) { Pedido.transferencia(c, "CAPS\",\"x", 1, 1, nonce) }
    }
}

/** Grava um pedido de transferência para o Python do nó conferir (tests/confere_com_o_no.py). */
class PedidoParaONoTest {
    @Test fun grava() {
        val c = Carteira.deFrase(Frase.deEntropia(ByteArray(32) { it.toByte() }))
        val ts = System.currentTimeMillis() / 1000
        val p = Pedido.transferencia(c, "CAPS" + "ab".repeat(20), 150000000, ts, "00112233445566778899aabbccddeeff")
        val o = org.json.JSONObject().put("metodo", p.metodo).put("caminho", p.caminho).put("viaja", hex(p.corpo))
            .put("cabecalhos", org.json.JSONObject(p.cabecalhos)).put("endereco", c.endereco)
        java.io.File("build").mkdirs()
        java.io.File("build/pedido_para_o_no.json").writeText(o.toString())
    }
}

/**
 * Envio de verdade na rede de teste, pelo mesmo caminho do app: airdrop, consulta
 * pedido assinado, saldo e histórico. Só roda com CAPSULA_AO_VIVO=<endereço
 * do nó> (gasta um airdrop por rodada; o nó limita a 3 por IP por dia).
 */
class AoVivoTest {
    private fun chamar(base: String, metodo: String, caminho: String, corpo: ByteArray? = null, cab: Map<String, String> = emptyMap()): Pair<Int, org.json.JSONObject> {
        val con = java.net.URL(base + caminho).openConnection() as java.net.HttpURLConnection
        con.requestMethod = metodo
        con.connectTimeout = 20000; con.readTimeout = 60000
        cab.forEach { (k, v) -> con.setRequestProperty(k, v) }
        if (corpo != null) { con.doOutput = true; con.outputStream.use { it.write(corpo) } }
        val codigo = con.responseCode
        val texto = (if (codigo in 200..299) con.inputStream else con.errorStream)?.use { String(it.readBytes()) } ?: ""
        return codigo to (runCatching { org.json.JSONObject(texto) }.getOrElse { org.json.JSONObject().put("texto", texto) })
    }

    /** Trazer o saldo: o endereço antigo (carteira comum) manda tudo o que pode para o endereço novo (tríade) das mesmas palavras. */
    @Test fun trazSaldoDoEnderecoAntigo() {
        val base = System.getenv("CAPSULA_AO_VIVO") ?: return
        val c = Carteira.deFrase(Frase.deEntropia(ByteArray(32).also { java.security.SecureRandom().nextBytes(it) }))
        val antiga = c.antiga!!
        val (ca, ja) = chamar(base, "POST", "/token/airdrop", """{"address":"${antiga.endereco}"}""".toByteArray(), mapOf("Content-Type" to "application/json"))
        assertEquals("airdrop: $ja", 200, ca)
        println("airdrop: $ja")
        var antes = org.json.JSONObject()
        for (tentativa in 0 until 20) {     // o bloco do airdrop fecha alguns segundos depois
            Thread.sleep(2000)
            antes = chamar(base, "GET", "/token/balance?address=${antiga.endereco}").second
            if (antes.optDouble("balance", 0.0) > 0) break
        }
        val livre = antes.getDouble("free")
        val trazer = minOf(livre, antes.getDouble("balance") - 0.02)
        assertTrue("nada para trazer: $antes", trazer > 0)
        val micro = java.math.BigDecimal.valueOf(trazer).setScale(8, java.math.RoundingMode.DOWN).movePointRight(8).toLong()
        val p = Pedido.transferencia(antiga, c.endereco, micro, System.currentTimeMillis() / 1000, hex(ByteArray(16).also { java.security.SecureRandom().nextBytes(it) }))
        val (ce, je) = chamar(base, p.metodo, p.caminho, p.corpo, p.cabecalhos)
        assertEquals("trazer: $je", 200, ce)
        var novo = org.json.JSONObject()
        for (tentativa in 0 until 15) {
            Thread.sleep(2000)
            novo = chamar(base, "GET", "/token/balance?address=${c.endereco}").second
            if (novo.optDouble("balance", 0.0) > 0) break
        }
        val sobrou = chamar(base, "GET", "/token/balance?address=${antiga.endereco}").second
        println("trazer: antes $antes\nnovo: $novo\nantigo depois: $sobrou")
        assertEquals(trazer, novo.getDouble("balance"), 1e-6)
        assertEquals(0.0, sobrou.getDouble("balance"), 1e-6)
    }

    @Test fun enviaDeVerdade() {
        val base = System.getenv("CAPSULA_AO_VIVO") ?: return
        val sorte = java.security.SecureRandom()
        val de = Carteira.deFrase(Frase.deEntropia(ByteArray(32).also { sorte.nextBytes(it) }))
        val para = Carteira.deFrase(Frase.deEntropia(ByteArray(32).also { sorte.nextBytes(it) })).endereco

        val (ca, ja) = chamar(base, "POST", "/token/airdrop", """{"address":"${de.endereco}"}""".toByteArray(), mapOf("Content-Type" to "application/json"))
        assertEquals("airdrop: $ja", 200, ca)
        Thread.sleep(4000)
        val antes = chamar(base, "GET", "/token/balance?address=${de.endereco}").second
        println("saldo antes: $antes")
        assertTrue("sem saldo livre: $antes", antes.getDouble("free") >= 1.5)

        val nonce = hex(ByteArray(16).also { sorte.nextBytes(it) })
        val p = Pedido.transferencia(de, para, 150000000, System.currentTimeMillis() / 1000, nonce)
        val (ce, je) = chamar(base, p.metodo, p.caminho, p.corpo, p.cabecalhos)
        println("envio: $ce $je")
        assertEquals("envio: $je", 200, ce)
        // o bloco fecha alguns segundos depois do 200: espera o saldo aparecer
        var recebeu = org.json.JSONObject()
        for (tentativa in 0 until 15) {
            Thread.sleep(2000)
            recebeu = chamar(base, "GET", "/token/balance?address=$para").second
            if (recebeu.optDouble("balance", 0.0) > 0) break
        }
        val depois = chamar(base, "GET", "/token/balance?address=${de.endereco}").second
        println("destino: $recebeu\norigem: $depois")
        assertEquals(1.5, recebeu.getDouble("balance"), 1e-9)
        assertTrue(depois.getDouble("balance") < antes.getDouble("balance") - 1.5 + 1e-9)
        // o histórico que o app lê mostra o envio
        val evs = chamar(base, "GET", "/events/feed?limit=100&q=${de.endereco}").second.optJSONArray("events")
        val achou = (0 until (evs?.length() ?: 0)).any { i ->
            val e = evs!!.getJSONObject(i)
            (e.optString("type").ifBlank { e.optString("event") }) == "TOKEN_TRANSFER" && e.optJSONObject("meta")?.optString("to") == para
        }
        println("eventos: ${evs?.length()} achou=$achou")
        assertTrue("envio não apareceu no histórico", achou)
    }
}

class TrancaTest {
    private val v = org.json.JSONObject(javaClass.getResource("/vetores_tranca.json")!!.readText())
    private fun sha(b: ByteArray) = hex(sha256(b))

    @Test fun misturaTabelaERuido() {
        val ms = v.getJSONArray("mistura")
        for (i in 0 until ms.length()) {
            val m = ms.getJSONObject(i); val ps = m.getJSONArray("partes")
            val partes = Array(ps.length()) { deHex(ps.getString(it)) }
            assertEquals(m.getString("shake256"), hex(Tranca.h(m.getInt("saida"), *partes)))
        }
        val t = v.getJSONObject("tabela")
        assertEquals(t.getString("mapa"), hex(Tranca.MAPA))
        val p8 = t.getJSONArray("primeiros_8")
        for (i in 0 until 8) assertEquals(p8.getInt(i), Tranca.A[i])
        val bytes = ByteArray(Tranca.A.size * 2) { val x = Tranca.A[it / 2]; (if (it % 2 == 0) x ushr 8 else x).toByte() }
        assertEquals(t.getString("sha256"), sha(bytes))
        val r = v.getJSONArray("ruido").getJSONObject(0); val esperado = r.getJSONArray("primeiros_24")
        val meu = Tranca.ruido(r.getString("etiqueta"), deHex(r.getString("semente")), 5120)
        for (i in 0 until 24) assertEquals(esperado.getInt(i), meu[i])
    }

    @Test fun chavesTrancarEAbrir() {
        val cs = v.getJSONArray("chaves")
        for (i in 0 until cs.length()) {
            val c = cs.getJSONObject(i)
            val chave = Tranca.Chave(deHex(c.getString("semente")))
            assertEquals(c.getString("sha256_da_publica"), sha(chave.publica))
            assertEquals(c.getString("digital"), hex(Tranca.digital(chave.publica)))
            if (c.has("publica")) assertEquals(c.getString("publica"), hex(chave.publica))
            val (segredo, pacote) = Tranca.trancar(chave.publica, deHex(c.getString("mu")))
            assertEquals(c.getString("sha256_do_pacote"), sha(pacote))
            if (c.has("pacote")) assertEquals(c.getString("pacote"), hex(pacote))
            assertEquals(c.getString("segredo"), hex(segredo))
            assertEquals(c.getString("segredo"), hex(Tranca.abrir(chave, pacote)))
            pacote[77] = (pacote[77].toInt() xor 4).toByte()
            assertEquals(c.getString("segredo_do_pacote_mexido_no_byte_77"), hex(Tranca.abrir(chave, pacote)))
        }
        assertFalse(Tranca.publicaValida(ByteArray(10240) { 0x80.toByte() }))
        assertFalse(Tranca.publicaValida(ByteArray(10239)))
    }

    @Test fun epocasECarteiras() {
        val es = v.getJSONArray("epocas")
        for (i in 0 until es.length()) {
            val e = es.getJSONObject(i)
            if (e.has("horario_unix")) assertEquals(e.getInt("epoca"), Tranca.epoca(e.getLong("horario_unix")))
            else assertEquals(e.getString("semente_da_epoca"), hex(Tranca.sementeDaEpoca(deHex(e.getString("semente")), e.getInt("epoca"))))
        }
        val cs = v.getJSONArray("carteiras")
        for (i in 0 until cs.length()) {
            val c = cs.getJSONObject(i)
            val seed = Frase.seed(c.getString("frase"), c.getString("senha_extra"))
            val sem = Chat.sementeDoChat(seed)
            assertEquals(c.getString("semente_do_chat"), hex(sem))
            assertEquals(c.getString("sha256_da_publica_da_epoca"), sha(Tranca.Chave(Tranca.sementeDaEpoca(sem, c.getInt("epoca"))).publica))
        }
    }
}

class ChatTest {
    private val v = org.json.JSONObject(javaClass.getResource("/vetores_tranca.json")!!.readText())

    /** Vetores do nó: o texto do cartão e uma mensagem inteira, aberta com a frase de quem recebe. */
    @Test fun cartaoEMensagemDoNo() {
        val k = v.getJSONObject("cartao")
        assertEquals(k.getString("sha256_do_texto_assinado"), hex(sha256(Chat.mensagemCartao(k.getString("endereco"), k.getInt("epoca"), k.getString("pubkey")))))
        val m = v.getJSONObject("mensagem"); val e = m.getJSONObject("encrypted")
        val bob = Carteira.deFrase(m.getString("frase_de_quem_recebe")).antiga!!   // vetor do nó feito com a carteira comum
        assertEquals(m.getString("para"), bob.endereco)
        val cif = Cifrado(e.getInt("epoca"), e.getString("token"), e.getString("nonce"), e.getString("ciphertext"))
        assertEquals(m.getString("sha256_do_texto_assinado_pelo_remetente"), hex(sha256(Chat.mensagemRemetente(m.getString("de"), m.getString("para"), m.getString("timestamp"), cif))))
        assertEquals(m.getString("chave_aes"), hex(Chat.chaveAes(deHex(m.getString("segredo")))))
        val aberta = bob.decifrar(m.getString("de"), m.getString("timestamp"), cif)
        assertEquals(m.getString("texto"), aberta.texto)
        assertFalse(aberta.verificado)   // o vetor não traz a prova do remetente
        // refazendo o envio com o mesmo mu e nonce, sai o mesmo cifrado byte a byte
        val meu = Chat.cifrar(m.getString("texto"), e.getInt("epoca"), hex(bob.chaveDoChat(e.getInt("epoca")).publica), deHex(m.getString("mu")), deHex(e.getString("nonce")))
        assertEquals(e.getString("token"), meu.token)
        assertEquals(e.getString("ciphertext"), meu.ciphertext)
    }

    @Test fun idaEVoltaComProvas() {
        val ana = Carteira.deFrase("abandon ".repeat(23) + "art")
        val bia = Carteira.deFrase(Frase.deEntropia(ByteArray(32) { 5 }))
        val epoca = 2976
        val cartao = bia.cartaoChat(epoca)
        assertTrue(Chat.cartaoValido(cartao, epoca))
        assertFalse(Chat.cartaoValido(cartao, epoca - 2))   // época no futuro
        // cartão com a chave trocada por outra não passa
        assertFalse(Chat.cartaoValido(CartaoChat(cartao.endereco, epoca, hex(ana.chaveDoChat(epoca).publica), cartao.chave, cartao.assinatura), epoca))
        val ts = "2026-12-07T03:00:00.000Z"
        val cif = ana.cifrarPara(cartao, "oi, Bia", ts, ByteArray(16) { 9 }, ByteArray(12) { 3 }, epoca)
        val aberta = bia.decifrar(ana.endereco, ts, cif)
        assertEquals("oi, Bia", aberta.texto)
        assertTrue(aberta.verificado)
        // remetente trocado: abre, mas não confirma quem mandou
        assertFalse(bia.decifrar(bia.endereco, ts, cif).verificado)
    }
}

/** Chat de verdade contra um nó no ar: publica as chaves, manda, lê e confirma. Só com CAPSULA_CHAT_AO_VIVO=<nó>. */
class ChatAoVivoTest {
    private fun chamar(base: String, p: PedidoAssinado): Pair<Int, org.json.JSONObject> {
        val con = java.net.URL(base + p.caminho).openConnection() as java.net.HttpURLConnection
        con.requestMethod = p.metodo; con.connectTimeout = 20000; con.readTimeout = 60000
        p.cabecalhos.forEach { (k, v) -> con.setRequestProperty(k, v) }
        con.doOutput = true; con.outputStream.use { it.write(p.corpo) }
        val codigo = con.responseCode
        val texto = (if (codigo in 200..299) con.inputStream else con.errorStream)?.use { String(it.readBytes()) } ?: ""
        return codigo to (runCatching { org.json.JSONObject(texto) }.getOrElse { org.json.JSONObject().put("texto", texto) })
    }

    @Test fun mandaELe() {
        val base = System.getenv("CAPSULA_CHAT_AO_VIVO") ?: return
        val sorte = java.security.SecureRandom()
        fun nonce() = hex(ByteArray(16).also { sorte.nextBytes(it) })
        fun agora() = System.currentTimeMillis() / 1000
        val ana = Carteira.deFrase(Frase.deEntropia(ByteArray(32).also { sorte.nextBytes(it) }))
        val bia = Carteira.deFrase(Frase.deEntropia(ByteArray(32).also { sorte.nextBytes(it) }))
        for (c in listOf(ana, bia)) {
            val (cod, j) = chamar(base, ChatPedidos.registrar(c, agora(), nonce()))
            assertEquals("registrar: $j", 200, cod)
        }
        val con = java.net.URL("$base/chat/pubkey/${bia.endereco}").openConnection() as java.net.HttpURLConnection
        val jc0 = org.json.JSONObject(String(con.inputStream.use { it.readBytes() }))
        val cartao = CartaoChat(jc0.getString("address"), jc0.getInt("epoca"), jc0.getString("pubkey"), jc0.getString("chave"), jc0.getString("assinatura"))
        assertEquals(hex(bia.chaveDoChat(cartao.epoca).publica), cartao.pubkey)
        val (ce, je) = chamar(base, ChatPedidos.enviar(ana, cartao, "olá do teste do app", java.time.Instant.now().toString(), ByteArray(16).also { sorte.nextBytes(it) }, ByteArray(12).also { sorte.nextBytes(it) }, agora(), nonce()))
        assertEquals("enviar: $je", 200, ce)
        val (ci, ji) = chamar(base, ChatPedidos.caixa(bia, agora(), nonce()))
        assertEquals("caixa: $ji", 200, ci)
        val ms = ji.getJSONArray("messages")
        assertEquals(1, ms.length())
        val m = ms.getJSONObject(0); val e = m.getJSONObject("encrypted"); val r = e.getJSONObject("remetente")
        val aberta = bia.decifrar(m.getString("from_address"), m.getString("timestamp"),
            Cifrado(e.getInt("epoca"), e.getString("token"), e.getString("nonce"), e.getString("ciphertext"), r.getString("chave"), r.getString("assinatura")))
        assertEquals("olá do teste do app", aberta.texto)
        assertTrue(aberta.verificado)
        val (cc, jc) = chamar(base, ChatPedidos.confirmar(bia, listOf(m.getString("id")), agora(), nonce()))
        assertEquals("confirmar: $jc", 200, cc)
        val (_, j2) = chamar(base, ChatPedidos.caixa(bia, agora(), nonce()))
        assertEquals(0, j2.getJSONArray("messages").length())
    }
}

/** Tríade igual ao protótipo do nó (capsula/estudos/triade_capsula.py), byte a byte. */
class TriadeTest {
    private val v = JSONObject(javaClass.getResource("/vetores_triade.json")!!.readText())

    @Test fun igualAoPython() {
        val pontas = Triade.pontasDe24Palavras(v.getString("palavras"))
        val ident = deHex(v.getString("ident")); val msg = deHex(v.getString("mensagem"))
        val casos = v.getJSONArray("casos")
        for (i in 0 until casos.length()) {
            val c = casos.getJSONObject(i)
            val nivel = Niveis.porNome(c.getString("nivel")); val frase = c.getString("frase"); val voltas = c.getInt("voltas")
            val ficha = Triade.criar(pontas, ident, c.getInt("modo"), frase, nivel, voltas)
            assertEquals(c.getString("ficha"), ficha.texto())
            assertEquals(c.getString("centro"), hex(ficha.centro))
            assertEquals(c.getString("endereco"), ficha.endereco)
            assertEquals(ficha.texto(), Triade.Ficha.deTexto(c.getString("ficha")).texto())
            val ass = c.getJSONArray("assinaturas")
            for (j in 0 until ass.length()) {
                val a = ass.getJSONObject(j)
                val quais = a.getJSONArray("pontas")
                val mapa = (0 until quais.length()).associate { quais.getInt(it) to pontas[quais.getInt(it)] }
                val s = Triade.abrir(ficha, mapa, frase, voltas).assinar(msg)
                assertEquals(a.getInt("tamanho"), s.size)
                assertEquals(a.getString("sha256"), hex(sha256(s)))
                assertTrue(Triade.conferir(ficha.centro, msg, s))
                assertFalse(Triade.conferir(ficha.centro, msg + 1, s))
                s[200] = (s[200].toInt() xor 1).toByte()
                assertFalse(Triade.conferir(ficha.centro, msg, s))
            }
        }
    }

    @Test fun umaPontaNaoAssinaEPontaErradaNaoFecha() {
        val pontas = Triade.pontasDe24Palavras(v.getString("palavras"))
        val ficha = Triade.Ficha.deTexto(v.getJSONArray("casos").getJSONObject(1).getString("ficha").let { it })
        val f0 = Triade.criar(pontas, deHex(v.getString("ident")), Triade.LADOS, "", Niveis.RAPIDA, 64)
        assertEquals(1, ficha.temFrase)
        assertTrue(runCatching { Triade.abrir(f0, mapOf(0 to pontas[0])) }.isFailure)
        assertTrue(runCatching { Triade.abrir(f0, mapOf(0 to pontas[0], 1 to "outra ponta qualquer".toByteArray())) }.isFailure)
    }

    /** A carteira da rede: das 24 palavras ao centro, ao endereço e à assinatura (vetores do nó). */
    @Test fun carteiraDaRede() {
        val v = JSONObject(javaClass.getResource("/vetores_triade_rede.json")!!.readText())
        val casos = v.getJSONArray("casos")
        for (i in 0 until casos.length()) {
            val c = casos.getJSONObject(i)
            val seed = Frase.seed(c.getString("palavras"), c.getString("senha_extra"))
            assertEquals(c.getString("seed"), hex(seed))
            assertEquals(c.getString("base"), hex(Triade.baseDaSeed(seed)))
            val pontas = Triade.pontasDaSeed(seed)
            for (j in 0..2) assertEquals(c.getJSONArray("pontas").getString(j), hex(pontas[j]))
            assertEquals(c.getString("ident"), hex(Triade.identDasPontas(pontas)))
            val w = Carteira.deFrase(c.getString("palavras"), c.getString("senha_extra"))
            assertTrue(w.emTriade)
            assertEquals(c.getString("centro"), w.chavePublica)
            assertEquals(c.getString("endereco"), w.endereco)
            assertEquals(c.getString("chave_antiga"), w.antiga!!.chavePublica)
            assertEquals(c.getString("endereco_antigo"), w.antiga!!.endereco)
            val msg = deHex(c.getString("mensagem_hex"))
            val s = w.assinar(msg)
            assertEquals(c.getInt("assinatura_tamanho"), s.size)
            assertEquals(c.getString("assinatura_cabecalho"), hex(s.copyOf(4)))
            assertEquals(c.getString("assinatura_sha256"), hex(sha256(s)))
            assertTrue(conferirDono(w.publica, msg, s))
            assertFalse(conferirDono(w.antiga!!.publica, msg, s))
            assertTrue(conferirDono(w.antiga!!.publica, msg, w.antiga!!.assinar(msg)))
        }
    }
}
