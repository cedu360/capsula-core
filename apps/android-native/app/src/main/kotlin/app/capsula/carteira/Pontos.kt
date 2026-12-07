package app.capsula.carteira

import androidx.compose.animation.core.animateFloatAsState
import androidx.compose.animation.core.tween
import androidx.compose.foundation.Canvas
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.produceState
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.runtime.withFrameNanos
import androidx.compose.ui.Modifier
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.graphics.Brush
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.lerp
import androidx.compose.ui.unit.dp
import kotlin.math.cos
import kotlin.math.exp
import kotlin.math.sin
import kotlin.math.sqrt

private val Azul = Color(0xFF5A8BFF)
private val Claro = Color(0xFF8CE8FF)
private val NucleoDoPonto = Color(0xFFE6FBFF)

/** Número entre 0 e 1 que depende só de `n` (cada ponto tem sempre o mesmo jeito). */
private fun acaso(n: Int): Float {
    var x = n * 374761393 + 668265263
    x = (x xor (x ushr 13)) * 1274126177
    return ((x xor (x ushr 16)) and 0xFFFF) / 65535f
}

/**
 * Fundo de constelação inspirado na matriz de 9 reinos da Capsula.
 * Cada ponto boia suavemente em volta do seu lugar; perto do dedo os pontos
 * se afastam, crescem, acendem e revelam linhas sutis de conexão.
 * `forte` = tela de abertura (halo suave + constelação mais presente); nas outras
 * telas fica discreto para manter o foco na leitura. `animado = false` desenha
 * parado (testes de tela).
 */
@Composable
fun Pontos(toque: Offset?, forte: Boolean, animado: Boolean, modifier: Modifier = Modifier) {
    val tempo by produceState(0f, animado) {
        if (!animado) return@produceState
        var inicio = -1L
        while (true) withFrameNanos { agora ->
            if (inicio < 0) inicio = agora
            value = (agora - inicio) / 1_000_000_000f
        }
    }
    // guarda o último lugar do dedo para o efeito apagar aos poucos depois de soltar
    var ultimo by remember { mutableStateOf(Offset.Zero) }
    if (toque != null) ultimo = toque
    val forca by animateFloatAsState(if (toque != null) 1f else 0f, tween(if (toque != null) 180 else 900), label = "pontos")

    Canvas(modifier) {
        // Halo atmosférico suave atrás do topo, ancorado na paleta da logo
        val haloAlfa = if (forte) 0.16f else 0.08f
        drawRect(
            brush = Brush.radialGradient(
                colors = listOf(Azul.copy(alpha = haloAlfa), Color.Transparent),
                center = Offset(size.width * 0.5f, size.height * 0.18f),
                radius = size.width * 0.95f,
            ),
        )
        if (forte) {
            drawRect(
                brush = Brush.radialGradient(
                    colors = listOf(Claro.copy(alpha = 0.07f), Color.Transparent),
                    center = Offset(size.width * 0.85f, size.height * 0.82f),
                    radius = size.width * 0.75f,
                ),
            )
        }

        val passo = 34.dp.toPx()
        val boia = 6.5.dp.toPx()
        val alcance = 115.dp.toPx()
        val empurra = 24.dp.toPx()
        val colunas = (size.width / passo).toInt() + 2
        val linhas = (size.height / passo).toInt() + 2
        val brilho = if (forte) 1f else 0.42f

        val posX = FloatArray(linhas * colunas)
        val posY = FloatArray(linhas * colunas)
        val pertoArr = FloatArray(linhas * colunas)

        for (l in 0 until linhas) for (c in 0 until colunas) {
            val idx = l * colunas + c
            val n = l * 131 + c
            val a = acaso(n); val b = acaso(n + 7919); val fase = a * 6.2832f
            var x = (c - 0.5f + (a - 0.5f) * 0.85f) * passo + cos(tempo * (0.35f + b * 0.4f) + fase) * boia
            var y = (l - 0.5f + (b - 0.5f) * 0.85f) * passo + sin(tempo * (0.30f + a * 0.4f) + fase * 1.7f) * boia
            var perto = 0f
            if (forca > 0.01f) {
                val dx = x - ultimo.x; val dy = y - ultimo.y
                val d = sqrt(dx * dx + dy * dy).coerceAtLeast(1f)
                perto = forca * exp(-(d * d) / (alcance * alcance))
                x += dx / d * empurra * perto
                y += dy / d * empurra * perto
            }
            posX[idx] = x; posY[idx] = y; pertoArr[idx] = perto
        }

        // Linhas finas de constelação entre vizinhos próximos (acendem perto do toque)
        val larguraLinha = 0.8.dp.toPx()
        for (l in 0 until linhas) for (c in 0 until colunas) {
            val idx = l * colunas + c
            val p1 = pertoArr[idx]
            val visivelBase = if (forte) 0.055f else 0.018f
            if (c + 1 < colunas) {
                val viz = idx + 1
                val link = maxOf(p1, pertoArr[viz])
                if (forte || link > 0.08f) {
                    drawLine(
                        color = lerp(Azul, Claro, link).copy(alpha = (visivelBase + link * 0.34f).coerceAtMost(0.45f)),
                        start = Offset(posX[idx], posY[idx]),
                        end = Offset(posX[viz], posY[viz]),
                        strokeWidth = larguraLinha,
                    )
                }
            }
            if (l + 1 < linhas) {
                val viz = idx + colunas
                val link = maxOf(p1, pertoArr[viz])
                if (forte || link > 0.08f) {
                    drawLine(
                        color = lerp(Azul, Claro, link).copy(alpha = (visivelBase + link * 0.34f).coerceAtMost(0.45f)),
                        start = Offset(posX[idx], posY[idx]),
                        end = Offset(posX[viz], posY[viz]),
                        strokeWidth = larguraLinha,
                    )
                }
            }
        }

        for (l in 0 until linhas) for (c in 0 until colunas) {
            val idx = l * colunas + c
            val n = l * 131 + c
            val a = acaso(n); val b = acaso(n + 7919); val fase = a * 6.2832f
            val perto = pertoArr[idx]
            val pisca = 0.11f + 0.10f * (0.5f + 0.5f * sin(tempo * 0.8f + fase)) + b * 0.07f
            val corBase = if (perto > 0.55f) lerp(Claro, NucleoDoPonto, (perto - 0.55f) / 0.45f) else lerp(Azul, Claro, perto)
            drawCircle(
                color = corBase.copy(alpha = ((pisca * brilho) + perto * 0.78f).coerceAtMost(1f)),
                radius = (1.1f + b * 0.8f + perto * 1.9f).dp.toPx(),
                center = Offset(posX[idx], posY[idx]),
            )
        }
    }
}
