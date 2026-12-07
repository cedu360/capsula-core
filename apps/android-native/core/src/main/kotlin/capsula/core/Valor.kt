package capsula.core

import java.math.BigDecimal
import java.math.RoundingMode

/** Valores em CEDUCOIN. Na chain o valor assinado é inteiro: 1 CEDU = 100.000.000 micro. */
object Valor {
    const val MICRO = 100_000_000L

    /** "1,5" ou "1.5" → 150000000. Nulo se não for um valor positivo com até 8 casas. */
    fun paraMicro(texto: String): Long? {
        val t = texto.trim().replace(',', '.')
        if (!Regex("""\d{1,9}(\.\d{1,8})?""").matches(t)) return null
        val v = BigDecimal(t).movePointRight(8).toBigIntegerExact().toLong()
        return if (v > 0) v else null
    }

    /** 150000000 → "1.5" (o que vai no corpo do pedido). */
    fun decimal(micro: Long): String = BigDecimal(micro).movePointLeft(8).stripTrailingZeros().toPlainString()

    /** Para mostrar na tela, com vírgula. */
    fun mostrar(cedu: Double): String =
        BigDecimal(cedu).setScale(8, RoundingMode.HALF_UP).stripTrailingZeros().toPlainString().replace('.', ',')
}
