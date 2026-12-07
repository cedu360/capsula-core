package capsula.core

// SHAKE-256 (Keccak-f[1600]), escrito aqui porque o Android não oferece.
// Conferido com o hashlib do Python nos testes.

private val RC = longArrayOf(
    0x0000000000000001UL.toLong(), 0x0000000000008082UL.toLong(), 0x800000000000808aUL.toLong(),
    0x8000000080008000UL.toLong(), 0x000000000000808bUL.toLong(), 0x0000000080000001UL.toLong(),
    0x8000000080008081UL.toLong(), 0x8000000000008009UL.toLong(), 0x000000000000008aUL.toLong(),
    0x0000000000000088UL.toLong(), 0x0000000080008009UL.toLong(), 0x000000008000000aUL.toLong(),
    0x000000008000808bUL.toLong(), 0x800000000000008bUL.toLong(), 0x8000000000008089UL.toLong(),
    0x8000000000008003UL.toLong(), 0x8000000000008002UL.toLong(), 0x8000000000000080UL.toLong(),
    0x000000000000800aUL.toLong(), 0x800000008000000aUL.toLong(), 0x8000000080008081UL.toLong(),
    0x8000000000008080UL.toLong(), 0x0000000080000001UL.toLong(), 0x8000000080008008UL.toLong(),
)
private val ROT = intArrayOf(1, 3, 6, 10, 15, 21, 28, 36, 45, 55, 2, 14, 27, 41, 56, 8, 25, 43, 62, 18, 39, 61, 20, 44)
private val PI = intArrayOf(10, 7, 11, 17, 18, 3, 5, 16, 8, 21, 24, 4, 15, 23, 19, 13, 12, 2, 20, 14, 22, 9, 6, 1)
private const val TAXA = 136

internal fun keccakF(s: LongArray) {
    var c0: Long; var c1: Long; var c2: Long; var c3: Long; var c4: Long
    for (r in 0 until 24) {
        c0 = s[0] xor s[5] xor s[10] xor s[15] xor s[20]
        c1 = s[1] xor s[6] xor s[11] xor s[16] xor s[21]
        c2 = s[2] xor s[7] xor s[12] xor s[17] xor s[22]
        c3 = s[3] xor s[8] xor s[13] xor s[18] xor s[23]
        c4 = s[4] xor s[9] xor s[14] xor s[19] xor s[24]
        val d0 = c4 xor java.lang.Long.rotateLeft(c1, 1)
        val d1 = c0 xor java.lang.Long.rotateLeft(c2, 1)
        val d2 = c1 xor java.lang.Long.rotateLeft(c3, 1)
        val d3 = c2 xor java.lang.Long.rotateLeft(c4, 1)
        val d4 = c3 xor java.lang.Long.rotateLeft(c0, 1)
        var y = 0
        while (y < 25) {
            s[y] = s[y] xor d0; s[y + 1] = s[y + 1] xor d1; s[y + 2] = s[y + 2] xor d2
            s[y + 3] = s[y + 3] xor d3; s[y + 4] = s[y + 4] xor d4
            y += 5
        }
        var t = s[1]
        for (i in 0 until 24) {
            val j = PI[i]
            val tmp = s[j]
            s[j] = java.lang.Long.rotateLeft(t, ROT[i])
            t = tmp
        }
        y = 0
        while (y < 25) {
            val a0 = s[y]; val a1 = s[y + 1]; val a2 = s[y + 2]; val a3 = s[y + 3]; val a4 = s[y + 4]
            s[y] = a0 xor (a1.inv() and a2)
            s[y + 1] = a1 xor (a2.inv() and a3)
            s[y + 2] = a2 xor (a3.inv() and a4)
            s[y + 3] = a3 xor (a4.inv() and a0)
            s[y + 4] = a4 xor (a0.inv() and a1)
            y += 5
        }
        s[0] = s[0] xor RC[r]
    }
}

private fun absorve(s: LongArray, b: ByteArray, de: Int) {
    for (i in 0 until TAXA / 8) {
        var v = 0L
        for (k in 7 downTo 0) v = (v shl 8) or (b[de + i * 8 + k].toLong() and 0xff)
        s[i] = s[i] xor v
    }
    keccakF(s)
}

/** SHAKE-256 dos primeiros `n` bytes de `m`; a saída de `saida` bytes vai para `destino[em...]`. */
fun shake256Em(m: ByteArray, n: Int, destino: ByteArray, em: Int, saida: Int = 32, s: LongArray = LongArray(25)) {
    s.fill(0)
    var pos = 0
    while (n - pos >= TAXA) { absorve(s, m, pos); pos += TAXA }
    val bloco = ByteArray(TAXA)
    System.arraycopy(m, pos, bloco, 0, n - pos)
    bloco[n - pos] = (bloco[n - pos].toInt() xor 0x1f).toByte()
    bloco[TAXA - 1] = (bloco[TAXA - 1].toInt() xor 0x80).toByte()
    absorve(s, bloco, 0)
    var feito = 0
    while (true) {
        var i = 0
        while (i < TAXA && feito < saida) {
            destino[em + feito] = (s[i shr 3] ushr (8 * (i and 7))).toByte()
            i++; feito++
        }
        if (feito >= saida) break
        keccakF(s)
    }
}

fun shake256(m: ByteArray, saida: Int = 32): ByteArray {
    val out = ByteArray(saida)
    shake256Em(m, m.size, out, 0, saida)
    return out
}
