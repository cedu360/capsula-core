package capsula.core

// Chave de trancar da Capsula (nível 640, sem blocos), com troca de matriz por época.
// Mesma conta de capsula/crypto/capsula_tranca.py (nó) e frontend/chaves.js (site);
// formato em TRANCA.md e respostas certas em vetores_tranca.json.
//
// ESTUDO: desenho e parâmetros sem revisão de especialista; a conta não é de tempo constante.

object Tranca {
    const val N = 640
    const val NB = 8
    const val Q = 32768
    const val LEN = 16
    const val BYTES_DA_PUBLICA = 2 * N * NB           // 10.240
    const val BYTES_DO_PACOTE = 2 * NB * N + 2 * NB * NB   // 10.368
    const val SEGUNDOS_DA_EPOCA = 604800L
    private val T_RUIDO = intArrayOf(4643, 13363, 20579, 25843, 29227, 31145, 32103, 32525, 32688, 32744, 32761, 32766)

    /** M(p1 | "|" | p2 | ..., t): SHAKE-256 das partes coladas com o byte 7c entre elas. */
    fun h(saida: Int, vararg partes: ByteArray): ByteArray {
        var tudo = ByteArray(0)
        partes.forEachIndexed { i, p -> tudo = if (i == 0) p else tudo + byteArrayOf(0x7c) + p }
        return shake256(tudo, saida)
    }

    private fun asc(s: String) = s.toByteArray(Charsets.US_ASCII)

    private fun u16(b: ByteArray, i: Int) = ((b[2 * i].toInt() and 0xff) shl 8) or (b[2 * i + 1].toInt() and 0xff)

    private fun deU16(v: IntArray): ByteArray {
        val out = ByteArray(v.size * 2)
        for (i in v.indices) { out[2 * i] = (v[i] ushr 8).toByte(); out[2 * i + 1] = v[i].toByte() }
        return out
    }

    /** Tabela dos 9 reinos: raiz digital de i*j (9 quando é múltiplo de 9, inclusive zero). */
    val MAPA: ByteArray = ByteArray(100) { val p = (it / 10) * (it % 10); (if (p % 9 == 0) 9 else p % 9).toByte() }

    /** Tabela pública A (640 x 640), igual para todos. A[i][j] em a[i*640 + j]. */
    val A: IntArray by lazy {
        val fluxo = shake256(asc("capsula-ref-640") + MAPA, 2 * N * N)
        IntArray(N * N) { u16(fluxo, it) and 32767 }
    }

    /** `n` números de -12 a 12. */
    fun ruido(etiqueta: String, semente: ByteArray, n: Int): IntArray {
        val f = h(2 * n, asc(etiqueta), semente)
        return IntArray(n) {
            val r = u16(f, it)
            val t = r ushr 1
            var tam = 0
            for (lim in T_RUIDO) if (t > lim) tam++
            if (r and 1 == 1) -tam else tam
        }
    }

    fun digital(publica: ByteArray) = h(32, asc("digital"), publica)

    /** Uma pública só vale com 10.240 bytes e todo número abaixo de 32.768. */
    fun publicaValida(p: ByteArray): Boolean {
        if (p.size != BYTES_DA_PUBLICA) return false
        for (i in 0 until p.size step 2) if (p[i].toInt() and 0x80 != 0) return false
        return true
    }

    /** Chave de uma semente de 32 bytes: privada (S, recusa) e pública. */
    class Chave(semente: ByteArray) {
        /** S[k][j] em s[k*8 + j], zeros e uns. */
        internal val s: ByteArray
        val publica: ByteArray
        internal val recusa: ByteArray

        init {
            require(semente.size == 32) { "semente da tranca tem 32 bytes" }
            val bits = h(N, asc("matriz"), semente)
            s = ByteArray(N * NB) { ((bits[it / 8].toInt() ushr (7 - it % 8)) and 1).toByte() }
            val e = ruido("e", semente, N * NB)
            val a = A
            val b = IntArray(N * NB)
            for (i in 0 until N) {
                val linha = i * N
                for (j in 0 until NB) {
                    var soma = e[i * NB + j]
                    for (k in 0 until N) if (s[k * NB + j].toInt() == 1) soma += a[linha + k]
                    b[i * NB + j] = soma and (Q - 1)
                }
            }
            publica = deU16(b)
            recusa = h(LEN, asc("recusa"), semente)
        }
    }

    /** Devolve (pacote, k): o pacote e a metade que entra no segredo. */
    private fun fechar(publica: ByteArray, mu: ByteArray): Pair<ByteArray, ByteArray> {
        val g = h(48, asc("g"), digital(publica), mu)
        val sem = g.copyOfRange(0, 32); val k = g.copyOfRange(32, 48)
        val s1 = ruido("s1", sem, NB * N)
        val e1 = ruido("e1", sem, NB * N)
        val e2 = ruido("e2", sem, NB * NB)
        val a = A
        val c1 = IntArray(NB * N)
        for (i in 0 until NB) {
            val acum = IntArray(N)
            for (x in 0 until N) {
                val v = s1[i * N + x]
                if (v == 0) continue
                val linha = x * N
                for (j in 0 until N) acum[j] += v * a[linha + j]
            }
            for (j in 0 until N) c1[i * N + j] = (acum[j] + e1[i * N + j]) and (Q - 1)
        }
        val c2 = IntArray(NB * NB)
        for (i in 0 until NB) for (j in 0 until NB) {
            var soma = e2[i * NB + j]
            for (x in 0 until N) soma += s1[i * N + x] * u16(publica, x * NB + j)
            // mu é um número de 128 bits (byte mais alto primeiro); m = os 2 bits na posição 2*(i*8+j)
            val pos = 2 * (i * NB + j)
            val m = (mu[15 - pos / 8].toInt() ushr (pos % 8)) and 3
            c2[i * NB + j] = (soma + m * 8192) and (Q - 1)
        }
        return (deU16(c1) + deU16(c2)) to k
    }

    /** Devolve (segredo de 16 bytes, pacote de 10.368 bytes). `mu` = 16 bytes do gerador seguro. */
    fun trancar(publica: ByteArray, mu: ByteArray): Pair<ByteArray, ByteArray> {
        require(publicaValida(publica)) { "chave de trancar inválida" }
        require(mu.size == LEN)
        val (pacote, k) = fechar(publica, mu)
        return h(LEN, asc("ss"), pacote, k) to pacote
    }

    /** Segredo do pacote. Pacote mexido devolve um segredo que não serve (sem avisar). */
    fun abrir(chave: Chave, pacote: ByteArray): ByteArray {
        require(pacote.size == BYTES_DO_PACOTE) { "pacote de tamanho errado" }
        val mu = ByteArray(LEN)
        val base = NB * N
        for (i in 0 until NB) for (j in 0 until NB) {
            var soma = 0
            for (x in 0 until N) if (chave.s[x * NB + j].toInt() == 1) soma += u16(pacote, i * N + x)
            val d = (u16(pacote, base + i * NB + j) - soma) and (Q - 1)
            val m = ((d + 4096) ushr 13) and 3
            val pos = 2 * (i * NB + j)
            mu[15 - pos / 8] = (mu[15 - pos / 8].toInt() or (m shl (pos % 8))).toByte()
        }
        val (pacote2, k) = fechar(chave.publica, mu)
        return h(LEN, asc("ss"), pacote, if (pacote2.contentEquals(pacote)) k else chave.recusa)
    }

    fun epoca(unix: Long): Int = (unix / SEGUNDOS_DA_EPOCA).toInt()

    fun sementeDaEpoca(sementeDoChat: ByteArray, epoca: Int) = h(32, asc("epoca"), sementeDoChat, asc(epoca.toString()))
}
