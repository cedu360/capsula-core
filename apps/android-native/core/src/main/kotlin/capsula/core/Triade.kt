package capsula.core

// Tríade Capsula: três pontas, um centro. Porta de capsula/estudos/triade_capsula.py,
// byte a byte (vetores em vetores_triade.json).
//
// As três pontas ficam com a pessoa. Cada árvore de assinatura nasce de um lado
// (duas pontas juntas) ou de uma ponta só, e as três se encontram no centro, que
// é o número público e vira o endereço CAPS.
//
// ESTUDO: desenho e código sem revisão de especialista. A tríade não deixa a
// assinatura mais forte; o que ela dá é depender de mais de um papel.

object Triade {
    const val VERSAO = 1
    const val PONTAS = 1
    const val LADOS = 2
    const val VOLTAS_DA_FRASE = 1 shl 20
    const val MENOR_PONTA = 11
    private const val N = 32
    private const val CAB = 4
    private const val SEM_RAMO = 0xFF
    private val PARES = arrayOf(0 to 1, 1 to 2, 2 to 0)

    private fun m(rotulo: String, vararg partes: ByteArray, n: Int = N): ByteArray {
        var b = byteArrayOf(rotulo.length.toByte()) + rotulo.toByteArray(Charsets.US_ASCII)
        for (p in partes) b += p
        return shake256(b, n)
    }

    private fun um(v: Int) = byteArrayOf(v.toByte())
    private fun medido(d: ByteArray) =
        byteArrayOf((d.size ushr 24).toByte(), (d.size ushr 16).toByte(), (d.size ushr 8).toByte(), d.size.toByte()) + d

    private fun limpa(frase: String) = frase.trim().split(Regex("\\s+")).filter { it.isNotEmpty() }.joinToString(" ")

    fun selo(ident: ByteArray, frase: String, voltas: Int = VOLTAS_DA_FRASE): ByteArray {
        val f = limpa(frase)
        if (f.isEmpty()) return ByteArray(N)
        var x = m("triade-frase", ident, medido(f.toByteArray(Charsets.UTF_8)))
        val pre = byteArrayOf("triade-volta".length.toByte()) + "triade-volta".toByteArray(Charsets.US_ASCII) + ident
        val buf = pre + ByteArray(N)
        val estado = LongArray(25)
        repeat(voltas) {
            System.arraycopy(x, 0, buf, pre.size, N)
            shake256Em(buf, buf.size, x, 0, N, estado)
        }
        return x
    }

    private fun segredoDaPonta(ident: ByteArray, v: Int, ponta: ByteArray, selo: ByteArray) =
        m("triade-ponta", ident, um(v), medido(ponta), selo)

    private fun sementeDoRamo(modo: Int, ident: ByteArray, ramo: Int, k: Array<ByteArray?>): ByteArray =
        if (modo == LADOS) {
            val (i, j) = PARES[ramo]
            m("triade-lado", ident, um(ramo), k[i]!!, k[j]!!)
        } else m("triade-so", ident, um(ramo), k[ramo]!!)

    private fun compromisso(ident: ByteArray, ramo: Int, pub: ByteArray) = m("triade-ramo", ident, um(ramo), pub)

    private fun centro(modo: Int, nivel: Nivel, temFrase: Int, ident: ByteArray, c: List<ByteArray>) =
        m("triade-centro", um(modo), nivel.cabecalho, um(temFrase), ident, c[0], c[1], c[2])

    private fun mensagem(modo: Int, ramo: Int, ident: ByteArray, centro: ByteArray, dados: ByteArray) =
        byteArrayOf("triade-msg".length.toByte()) + "triade-msg".toByteArray(Charsets.US_ASCII) +
            byteArrayOf(VERSAO.toByte(), modo.toByte(), ramo.toByte()) + ident + centro + dados

    /** A parte pública da tríade. Não abre nada. */
    class Ficha(val modo: Int, val nivel: Nivel, val temFrase: Int, ident: ByteArray, compromissos: List<ByteArray>) {
        val ident = ident.copyOf()
        val compromissos = compromissos.map { it.copyOf() }
        val centro: ByteArray get() = centro(modo, nivel, temFrase, ident, compromissos)
        val endereco: String get() = enderecoDe(centro)

        fun texto(): String {
            val corpo = byteArrayOf(VERSAO.toByte(), modo.toByte(), temFrase.toByte()) + nivel.cabecalho + ident +
                compromissos[0] + compromissos[1] + compromissos[2]
            return "CAPSULA-TRIADE-1:" + hex(corpo) + ":" + hex(m("triade-ficha", corpo, n = 6))
        }

        companion object {
            fun deTexto(texto: String): Ficha {
                val p = texto.trim().split(":")
                require(p.size == 3 && p[0] == "CAPSULA-TRIADE-1") { "isto não é uma ficha da tríade" }
                val corpo: ByteArray; val conf: ByteArray
                try { corpo = deHex(p[1]); conf = deHex(p[2]) } catch (e: Exception) { throw IllegalArgumentException("ficha da tríade ilegível") }
                require(corpo.size == 8 + 4 * N && conf.contentEquals(m("triade-ficha", corpo, n = 6))) { "ficha da tríade com erro de leitura" }
                val nivel = Niveis.doCabecalho(corpo.copyOfRange(3, 8))
                require(corpo[0].toInt() == VERSAO && corpo[1].toInt() in listOf(PONTAS, LADOS) && corpo[2].toInt() in 0..1 && nivel != null) { "ficha da tríade de um tipo desconhecido" }
                val r = corpo.copyOfRange(8, corpo.size)
                return Ficha(corpo[1].toInt(), nivel!!, corpo[2].toInt(), r.copyOfRange(0, N),
                    listOf(r.copyOfRange(N, 2 * N), r.copyOfRange(2 * N, 3 * N), r.copyOfRange(3 * N, 4 * N)))
            }
        }
    }

    /** Monta a tríade a partir das três pontas e devolve a ficha pública. */
    fun criar(pontas: List<ByteArray>, ident: ByteArray, modo: Int = LADOS, frase: String = "",
              nivel: Nivel = Niveis.FORTE, voltas: Int = VOLTAS_DA_FRASE): Ficha {
        require(modo == PONTAS || modo == LADOS) { "modo desconhecido" }
        require(pontas.size == 3 && pontas.all { it.size >= MENOR_PONTA }) { "são três pontas, cada uma com pelo menos 11 bytes" }
        require(pontas.map { hex(it) }.toSet().size == 3) { "as três pontas precisam ser diferentes" }
        require(ident.size == N) { "o ident da tríade tem 32 bytes" }
        val s = selo(ident, frase, voltas)
        val k = Array<ByteArray?>(3) { segredoDaPonta(ident, it, pontas[it], s) }
        val c = (0..2).map { compromisso(ident, it, ChaveCapsula(sementeDoRamo(modo, ident, it, k), nivel).publica) }
        return Ficha(modo, nivel, if (limpa(frase).isEmpty()) 0 else 1, ident, c)
    }

    /** Quem assina: a ficha e os ramos já abertos. Nasce de `abrir` (pontas em mãos) ou de `daSeed` (24 palavras). */
    class Assinante internal constructor(val ficha: Ficha, val lado: Int, private val chaves: Map<Int, ChaveCapsula>) {
        private val centro = ficha.centro

        fun assinar(dados: ByteArray): ByteArray {
            val f = ficha
            val cab = byteArrayOf(VERSAO.toByte(), f.modo.toByte())
            if (f.modo == LADOS) {
                val ch = chaves[lado]!!
                val outros = (0..2).filter { it != lado }.map { f.compromissos[it] }
                return cab + byteArrayOf(lado.toByte(), f.temFrase.toByte()) + f.ident + ch.publica + outros[0] + outros[1] +
                    ch.assinar(mensagem(LADOS, lado, f.ident, centro, dados))
            }
            var s = cab + byteArrayOf(SEM_RAMO.toByte(), f.temFrase.toByte()) + f.ident
            for (r in 0..2) s += chaves[r]!!.publica
            for (r in 0..2) s += chaves[r]!!.assinar(mensagem(PONTAS, r, f.ident, centro, dados))
            return s
        }
    }

    /** Abre os ramos com as pontas que a pessoa tem em mãos e confere que fecham com o centro da ficha. */
    fun abrir(ficha: Ficha, pontas: Map<Int, ByteArray>, frase: String = "", voltas: Int = VOLTAS_DA_FRASE): Assinante {
        require(pontas.keys.all { it in 0..2 }) { "as pontas são a 0, a 1 e a 2" }
        require(ficha.temFrase == 0 || limpa(frase).isNotEmpty()) { "esta tríade pede a frase secreta" }
        val s = selo(ficha.ident, if (ficha.temFrase == 1) frase else "", voltas)
        val k = arrayOfNulls<ByteArray>(3)
        for ((v, p) in pontas) k[v] = segredoDaPonta(ficha.ident, v, p, s)
        fun ramo(r: Int): ChaveCapsula {
            val ch = ChaveCapsula(sementeDoRamo(ficha.modo, ficha.ident, r, k), ficha.nivel)
            require(compromisso(ficha.ident, r, ch.publica).contentEquals(ficha.compromissos[r])) { "ponta ou frase errada: não fecha com o centro desta tríade" }
            return ch
        }
        if (ficha.modo == LADOS) {
            val lado = PARES.indexOfFirst { (i, j) -> k[i] != null && k[j] != null }
            require(lado >= 0) { "são precisas duas pontas para assinar" }
            return Assinante(ficha, lado, mapOf(lado to ramo(lado)))
        }
        require(k.all { it != null }) { "este modo pede as três pontas" }
        return Assinante(ficha, SEM_RAMO, (0..2).associateWith { ramo(it) })
    }

    // ---- A carteira da rede: das 24 palavras às três pontas (TRIADE.md) ----

    fun baseDaSeed(seed: ByteArray): ByteArray = sha256("capsula_triade_v1:".toByteArray(Charsets.US_ASCII) + seed)

    fun pontasDaSeed(seed: ByteArray): List<ByteArray> {
        val base = baseDaSeed(seed)
        return (0..2).map { m("triade-origem", base, um(it)) }
    }

    fun identDasPontas(p: List<ByteArray>): ByteArray = m("triade-ident", medido(p[0]), medido(p[1]), medido(p[2]))

    /**
     * A carteira em tríade de uma seed do BIP-39 (64 bytes): modo lados, nível forte, sem frase.
     * Calcula os três lados para chegar ao centro e assina sempre com o lado 0.
     */
    fun daSeed(seed: ByteArray): Assinante {
        require(seed.size == 64) { "a seed do BIP-39 tem 64 bytes" }
        val pontas = pontasDaSeed(seed)
        val ident = identDasPontas(pontas)
        val k = Array<ByteArray?>(3) { segredoDaPonta(ident, it, pontas[it], ByteArray(N)) }
        val chaves = (0..2).map { ChaveCapsula(sementeDoRamo(LADOS, ident, it, k), Niveis.FORTE) }
        val ficha = Ficha(LADOS, Niveis.FORTE, 0, ident, (0..2).map { compromisso(ident, it, chaves[it].publica) })
        return Assinante(ficha, 0, mapOf(0 to chaves[0]))
    }

    /** Verdadeiro só se a assinatura fecha no centro. Só usa o que é público. */
    fun conferir(centro: ByteArray, dados: ByteArray, s: ByteArray): Boolean {
        try {
            if (centro.size != N || s.size < CAB + 4 * N + 5) return false
            val versao = s[0].toInt(); val modo = s[1].toInt(); val ramo = s[2].toInt() and 0xFF; val temFrase = s[3].toInt()
            if (versao != VERSAO || temFrase !in 0..1) return false
            val ident = s.copyOfRange(CAB, CAB + N)
            val resto = s.copyOfRange(CAB + N, s.size)
            if (modo == LADOS) {
                if (ramo !in 0..2) return false
                val pub = resto.copyOfRange(0, N)
                val sig = resto.copyOfRange(3 * N, resto.size)
                val nivel = Niveis.doCabecalho(sig) ?: return false
                if (sig.size != nivel.tamanho) return false
                val c = mutableListOf(resto.copyOfRange(N, 2 * N), resto.copyOfRange(2 * N, 3 * N))
                c.add(ramo, compromisso(ident, ramo, pub))
                if (!centro(modo, nivel, temFrase, ident, c).contentEquals(centro)) return false
                return capsula.core.conferir(pub, mensagem(LADOS, ramo, ident, centro, dados), sig)
            }
            if (modo == PONTAS) {
                if (ramo != SEM_RAMO) return false
                val pubs = (0..2).map { resto.copyOfRange(it * N, (it + 1) * N) }
                val sigs = resto.copyOfRange(3 * N, resto.size)
                val nivel = Niveis.doCabecalho(sigs) ?: return false
                val t = nivel.tamanho
                if (sigs.size != 3 * t) return false
                val c = (0..2).map { compromisso(ident, it, pubs[it]) }
                if (!centro(modo, nivel, temFrase, ident, c).contentEquals(centro)) return false
                return (0..2).all { capsula.core.conferir(pubs[it], mensagem(PONTAS, it, ident, centro, dados), sigs.copyOfRange(it * t, (it + 1) * t)) }
            }
            return false
        } catch (e: Exception) { return false }
    }

    fun tamanho(modo: Int, nivel: Nivel = Niveis.FORTE) = CAB + 4 * N + if (modo == LADOS) nivel.tamanho else 3 * nivel.tamanho

    /** 24 palavras viram três pontas de 8 palavras, na ordem em que foram escritas. */
    fun pontasDe24Palavras(palavras: String): List<ByteArray> {
        val p = palavras.lowercase().trim().split(Regex("\\s+")).filter { it.isNotEmpty() }
        require(p.size == 24) { "são 24 palavras" }
        return listOf(0, 8, 16).map { p.subList(it, it + 8).joinToString(" ").toByteArray(Charsets.UTF_8) }
    }
}

/**
 * Confere a assinatura do dono de um endereço, como o nó faz: o primeiro byte diz
 * qual é. 01 = tríade (a chave é o centro); 10, 18 e 20 = assinatura comum.
 */
fun conferirDono(chave: ByteArray, dados: ByteArray, assinatura: ByteArray): Boolean =
    if (assinatura.isNotEmpty() && assinatura[0].toInt() == Triade.VERSAO) Triade.conferir(chave, dados, assinatura)
    else conferir(chave, dados, assinatura)
