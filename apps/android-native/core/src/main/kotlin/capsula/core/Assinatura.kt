package capsula.core

// Assinatura da Capsula, sem contador. Mesma conta, byte a byte, de
// capsula/crypto/capsula_assinatura.py do nó (formato em capsula/ASSINATURA.md).
//
// Só usa a mistura SHAKE-256. Não guarda nada entre uma assinatura e outra: a
// folha usada sai da própria mensagem. Peças: correntes de uso único (W = 16),
// árvores de pais e filhos em `d` andares, e na base uma floresta de `k` árvores
// de 2^a segredos (a mensagem escolhe um de cada).
//
// ESTUDO: desenho e código sem revisão de especialista.

/** Nível da assinatura: n bytes por mistura, 2^h folhas, d andares, floresta de k árvores de 2^a. */
class Nivel(val nome: String, val n: Int, val h: Int, val d: Int, val a: Int, val k: Int) {
    val hl = h / d                          // altura de cada árvore de um andar
    val correntes = 2 * n + 3
    val cabecalho = byteArrayOf(n.toByte(), h.toByte(), d.toByte(), a.toByte(), k.toByte())
    val tamanho = 5 + n * (3 + k * (a + 1) + d * (correntes + hl))
}

object Niveis {
    val RAPIDA = Nivel("rapida", 16, 66, 22, 6, 33)     // 17.125 bytes
    val MEDIA = Nivel("media", 24, 66, 22, 8, 33)       // 35.717 bytes
    val FORTE = Nivel("forte", 32, 68, 17, 9, 35)       // 49.925 bytes: o da rede
    val TODOS = listOf(RAPIDA, MEDIA, FORTE)
    fun porNome(nome: String) = TODOS.first { it.nome == nome }
    /** Só estes três conferem. */
    fun doCabecalho(b: ByteArray): Nivel? = if (b.size < 5) null else TODOS.firstOrNull { it.cabecalho.contentEquals(b.copyOf(5)) }
}

private const val W = 16
private const val T_CORRENTE = 0
private const val T_PONTA = 1
private const val T_PAI = 2
private const val T_FSEGREDO = 3
private const val T_FFOLHA = 4
private const val T_FPAI = 5
private const val T_FRAIZ = 6

private fun rot(r: String): ByteArray = byteArrayOf(r.length.toByte()) + r.toByteArray(Charsets.US_ASCII)

/** 2n algarismos de 0 a 15 mais a soma de conferência (impede aumentar os passos). */
private fun passos(dados: ByteArray): IntArray {
    val p = IntArray(dados.size * 2 + 3)
    var falta = 0
    for (i in dados.indices) {
        val b = dados[i].toInt() and 0xff
        p[2 * i] = b shr 4; p[2 * i + 1] = b and 15
        falta += (W - 1 - p[2 * i]) + (W - 1 - p[2 * i + 1])
    }
    p[dados.size * 2] = (falta shr 8) and 15
    p[dados.size * 2 + 1] = (falta shr 4) and 15
    p[dados.size * 2 + 2] = falta and 15
    return p
}

private fun publicaDe(nivel: Nivel, ident: ByteArray, topo: ByteArray): ByteArray =
    shake256(rot("endereco") + nivel.cabecalho + ident + topo, 32)

/** O que a mensagem sorteia: um segredo de cada árvore da floresta, a árvore e a folha. */
internal class Lugar(val indices: IntArray, val arvore: Long, val folha: Int)

/**
 * As misturas de uma chave: todas levam o identificador dela. Reaproveita um
 * rascunho e o estado do Keccak, então cada objeto serve a uma conta por vez.
 */
internal class Misturas(val nivel: Nivel, val ident: ByteArray) {
    private val n = nivel.n
    private val rascunho = ByteArray(64 + 22 + nivel.correntes.coerceAtLeast(nivel.k) * n)
    private val estado = LongArray(25)

    val corrente = rot("corrente") + ident
    val ponta = rot("ponta") + ident
    val pai = rot("pai") + ident
    val ffolha = rot("ffolha") + ident
    val fpai = rot("fpai") + ident
    val fraiz = rot("fraiz") + ident

    /** M(pre | ender(camada, arvore, tipo, x, y, z) | partes, n). `arvore` são 64 bits sem sinal. */
    fun h(pre: ByteArray, camada: Int, arvore: Long, tipo: Int, x: Int, y: Int, z: Int, vararg partes: ByteArray): ByteArray {
        val b = rascunho
        System.arraycopy(pre, 0, b, 0, pre.size)
        var o = pre.size
        b[o++] = camada.toByte()
        for (s in 56 downTo 0 step 8) b[o++] = (arvore ushr s).toByte()
        b[o++] = tipo.toByte()
        for (v in intArrayOf(x, y, z)) for (s in 24 downTo 0 step 8) b[o++] = (v ushr s).toByte()
        for (p in partes) { System.arraycopy(p, 0, b, o, p.size); o += p.size }
        val out = ByteArray(n)
        shake256Em(b, o, out, 0, n, estado)
        return out
    }

    /** Anda `quantos` passos de uma corrente, a partir do passo `de`. */
    fun andar(valor: ByteArray, de: Int, quantos: Int, camada: Int, arvore: Long, folha: Int, i: Int): ByteArray {
        var v = valor
        for (j in de until de + quantos) v = h(corrente, camada, arvore, T_CORRENTE, folha, i, j, v)
        return v
    }

    fun sortear(R: ByteArray, topo: ByteArray, dados: ByteArray): Lugar {
        val p = nivel
        val bytesF = (p.k * p.a + 7) / 8
        val bytesH = (p.h + 7) / 8
        val md = shake256(rot("msg") + p.cabecalho + R + ident + topo + dados, bytesF + bytesH)
        // k índices de `a` bits, do bit mais alto para o mais baixo
        val indices = IntArray(p.k)
        var bit = 0
        for (t in 0 until p.k) {
            var v = 0
            repeat(p.a) { v = (v shl 1) or ((md[bit shr 3].toInt() ushr (7 - (bit and 7))) and 1); bit++ }
            indices[t] = v
        }
        // os últimos bytes como um inteiro de até 128 bits (alto, baixo); ficam só os h bits de baixo
        var alto = 0L; var baixo = 0L
        for (i in bytesF until md.size) {
            alto = (alto shl 8) or (baixo ushr 56)
            baixo = (baixo shl 8) or (md[i].toLong() and 0xff)
        }
        alto = if (p.h >= 128) alto else if (p.h > 64) alto and ((1L shl (p.h - 64)) - 1) else 0L
        if (p.h < 64) baixo = baixo and ((1L shl p.h) - 1)
        val folha = (baixo and ((1L shl p.hl) - 1)).toInt()
        val arvore = (baixo ushr p.hl) or (alto shl (64 - p.hl))
        return Lugar(indices, arvore, folha)
    }
}

/** Chave de assinatura: a semente de 32 bytes e o nível. Não guarda mais nada. */
class ChaveCapsula(semente: ByteArray, val nivel: Nivel = Niveis.FORTE) {
    private val semente = semente.copyOf()
    private val n = nivel.n
    val ident: ByteArray
    val topo: ByteArray
    val publica: ByteArray
    private val m: Misturas
    private val segredo: ByteArray
    private val fsegredo: ByteArray
    /** (andar, árvore) -> folhas. Só os três andares de cima voltam a ser usados. */
    private val folhas = HashMap<Pair<Int, Long>, Array<ByteArray>>()

    init {
        require(semente.size == 32) { "a semente da assinatura precisa ter 32 bytes" }
        ident = shake256(rot("id") + this.semente, n)
        m = Misturas(nivel, ident)
        segredo = rot("segredo") + ident
        fsegredo = rot("fsegredo") + ident
        topo = arvore(nivel.d - 1, 0L, null).first
        publica = publicaDe(nivel, ident, topo)
    }

    private fun seg(camada: Int, arvore: Long, folha: Int, i: Int) = m.h(segredo, camada, arvore, T_CORRENTE, folha, i, 0, semente)

    private fun folha(camada: Int, arvore: Long, folha: Int): ByteArray {
        val pontas = Array(nivel.correntes) { i -> m.andar(seg(camada, arvore, folha, i), 0, W - 1, camada, arvore, folha, i) }
        return m.h(m.ponta, camada, arvore, T_PONTA, folha, 0, 0, *pontas)
    }

    /** Topo de uma árvore de pais e filhos e, se pedido, o caminho de uma folha. */
    private fun arvore(camada: Int, arvore: Long, folha: Int?): Pair<ByteArray, List<ByteArray>> {
        val chave = camada to arvore
        var nivelAtual = folhas[chave] ?: Array(1 shl nivel.hl) { f -> folha(camada, arvore, f) }.also {
            if (camada >= nivel.d - 3) {
                if (folhas.size >= 512) folhas.clear()
                folhas[chave] = it
            }
        }
        val caminho = ArrayList<ByteArray>()
        var idx = folha
        for (altura in 0 until nivel.hl) {
            if (idx != null) { caminho.add(nivelAtual[idx xor 1]); idx = idx shr 1 }
            val de = nivelAtual
            nivelAtual = Array(de.size / 2) { i -> m.h(m.pai, camada, arvore, T_PAI, altura, i, 0, de[2 * i], de[2 * i + 1]) }
        }
        return nivelAtual[0] to caminho
    }

    private fun floresta(indices: IntArray, arvore: Long, folha: Int, pedacos: MutableList<ByteArray>): ByteArray {
        val raizes = Array(nivel.k) { t ->
            val segredos = Array(1 shl nivel.a) { i -> m.h(fsegredo, 0, arvore, T_FSEGREDO, folha, t, i, semente) }
            var nv = Array(segredos.size) { i -> m.h(m.ffolha, 0, arvore, T_FFOLHA, folha, t, i, segredos[i]) }
            pedacos.add(segredos[indices[t]])
            var i = indices[t]
            for (altura in 0 until nivel.a) {
                pedacos.add(nv[i xor 1])
                i = i shr 1
                val de = nv
                nv = Array(de.size / 2) { j -> m.h(m.fpai, 0, arvore, T_FPAI, folha, t * 64 + altura, j, de[2 * j], de[2 * j + 1]) }
            }
            nv[0]
        }
        return m.h(m.fraiz, 0, arvore, T_FRAIZ, folha, 0, 0, *raizes)
    }

    /** A mesma mensagem dá sempre a mesma assinatura. Cerca de 350 mil misturas no nível forte. */
    @Synchronized fun assinar(dados: ByteArray): ByteArray {
        val p = nivel
        val R = shake256(rot("sorteio") + semente + ident + dados, n)
        val lugar = m.sortear(R, topo, dados)
        var arvore = lugar.arvore
        var folha = lugar.folha
        val partes = ArrayList<ByteArray>()
        partes.add(p.cabecalho); partes.add(ident); partes.add(topo); partes.add(R)
        var raiz = floresta(lugar.indices, arvore, folha, partes)
        for (camada in 0 until p.d) {
            val ps = passos(raiz)
            for (i in 0 until p.correntes) partes.add(m.andar(seg(camada, arvore, folha, i), 0, ps[i], camada, arvore, folha, i))
            val (topoDaqui, caminho) = arvore(camada, arvore, folha)
            partes.addAll(caminho)
            raiz = topoDaqui
            folha = (arvore and ((1L shl p.hl) - 1)).toInt()
            arvore = arvore ushr p.hl
        }
        val out = ByteArray(p.tamanho)
        var o = 0
        for (x in partes) { System.arraycopy(x, 0, out, o, x.size); o += x.size }
        check(o == out.size)
        return out
    }
}

/** Verdadeiro só se `assinatura` foi feita por quem tem a semente de `publica`. */
fun conferir(publica: ByteArray, dados: ByteArray, assinatura: ByteArray): Boolean {
    val p = Niveis.doCabecalho(assinatura) ?: return false
    if (publica.size != 32 || assinatura.size != p.tamanho) return false
    val n = p.n
    var pos = 5
    fun ler(): ByteArray { pos += n; return assinatura.copyOfRange(pos - n, pos) }
    val ident = ler(); val topo = ler()
    if (!publicaDe(p, ident, topo).contentEquals(publica)) return false
    val m = Misturas(p, ident)
    val R = ler()
    val lugar = m.sortear(R, topo, dados)
    var arvore = lugar.arvore
    var folha = lugar.folha
    val raizes = Array(p.k) { t ->
        var idx = lugar.indices[t]
        var no = m.h(m.ffolha, 0, arvore, T_FFOLHA, folha, t, idx, ler())
        for (altura in 0 until p.a) {
            val irmao = ler()
            val par = idx % 2 == 0
            idx = idx shr 1
            no = if (par) m.h(m.fpai, 0, arvore, T_FPAI, folha, t * 64 + altura, idx, no, irmao)
                 else m.h(m.fpai, 0, arvore, T_FPAI, folha, t * 64 + altura, idx, irmao, no)
        }
        no
    }
    var raiz = m.h(m.fraiz, 0, arvore, T_FRAIZ, folha, 0, 0, *raizes)
    for (camada in 0 until p.d) {
        val ps = passos(raiz)
        val pontas = Array(p.correntes) { i -> m.andar(ler(), ps[i], W - 1 - ps[i], camada, arvore, folha, i) }
        var no = m.h(m.ponta, camada, arvore, T_PONTA, folha, 0, 0, *pontas)
        var idx = folha
        for (altura in 0 until p.hl) {
            val irmao = ler()
            val par = idx % 2 == 0
            idx = idx shr 1
            no = if (par) m.h(m.pai, camada, arvore, T_PAI, altura, idx, 0, no, irmao)
                 else m.h(m.pai, camada, arvore, T_PAI, altura, idx, 0, irmao, no)
        }
        raiz = no
        folha = (arvore and ((1L shl p.hl) - 1)).toInt()
        arvore = arvore ushr p.hl
    }
    return pos == assinatura.size && raiz.contentEquals(topo)
}
