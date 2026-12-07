package app.capsula.carteira

import android.content.ClipData
import android.content.ClipboardManager
import android.content.Context
import android.graphics.Bitmap
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.Canvas
import androidx.compose.foundation.Image
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.text.BasicTextField
import androidx.compose.foundation.text.KeyboardActions
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.focus.FocusRequester
import androidx.compose.ui.focus.focusRequester
import androidx.compose.ui.geometry.CornerRadius
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.geometry.Size
import androidx.compose.ui.graphics.Brush
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.Path
import androidx.compose.ui.graphics.SolidColor
import androidx.compose.ui.graphics.asImageBitmap
import androidx.compose.ui.graphics.drawscope.Stroke
import androidx.compose.ui.input.pointer.PointerEventPass
import androidx.compose.ui.input.pointer.pointerInput
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.platform.testTag
import androidx.compose.ui.text.TextStyle
import androidx.compose.ui.text.font.FontFamily
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.input.ImeAction
import androidx.compose.ui.text.input.KeyboardType
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.unit.Dp
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import capsula.core.Frase
import capsula.core.Pedido
import capsula.core.Valor
import com.google.zxing.BarcodeFormat
import com.google.zxing.qrcode.QRCodeWriter
import java.text.SimpleDateFormat
import java.util.Date
import java.util.Locale

internal val Fundo = Color(0xFF091023)
internal val Cartao = Color(0xFF111A33)
internal val CartaoElevado = Color(0xFF162447)
internal val Borda = Color(0xFF23345F)
internal val BordaMarca = Color(0x595A8BFF)
internal val Marca = Color(0xFF5A8BFF)
internal val MarcaClara = Color(0xFF76A4FF)
internal val MarcaEscura = Color(0xFF2D5BFF)
internal val Nucleo = Color(0xFF8CE8FF)
internal val Texto = Color(0xFFF0F4FF)
internal val Fraco = Color(0xFF8D9BB8)
internal val Verde = Color(0xFF34D399)
internal val Vermelho = Color(0xFFF87171)

private val Cores = darkColorScheme(
    primary = Marca,
    onPrimary = Color.White,
    secondary = Nucleo,
    onSecondary = Fundo,
    background = Fundo,
    onBackground = Texto,
    surface = Cartao,
    onSurface = Texto,
    surfaceVariant = CartaoElevado,
    onSurfaceVariant = Fraco,
    outline = Borda,
    error = Vermelho,
)

@Composable
fun App(e: Estado, animado: Boolean = true) {
    MaterialTheme(colorScheme = Cores) {
        Surface(Modifier.fillMaxSize().background(Fundo).systemBarsPadding().imePadding(), color = Fundo) {
            // O fundo de pontos só espia onde o dedo está (passagem Initial, sem consumir):
            // botões, caixas e rolagem continuam funcionando igual.
            var toque by remember { mutableStateOf<Offset?>(null) }
            Box(Modifier.fillMaxSize().pointerInput(Unit) {
                awaitPointerEventScope {
                    while (true) {
                        val dedo = awaitPointerEvent(PointerEventPass.Initial).changes.firstOrNull()
                        toque = if (dedo != null && dedo.pressed) dedo.position else null
                    }
                }
            }) {
                Pontos(toque, forte = e.tela == Tela.BOAS_VINDAS || e.tela == Tela.ABRINDO || e.tela == Tela.BLOQUEADA, animado = animado, modifier = Modifier.matchParentSize())
                when (e.tela) {
                    Tela.ABRINDO -> Abrindo()
                    Tela.BLOQUEADA -> Bloqueada(e)
                    Tela.BOAS_VINDAS -> BoasVindas(e)
                    Tela.CRIAR -> Criar(e)
                    Tela.IMPORTAR -> Importar(e)
                    Tela.INICIO -> Inicio(e)
                    Tela.ENVIAR -> Enviar(e)
                    Tela.RECEBER -> Receber(e)
                    Tela.AJUSTES -> Ajustes(e)
                    Tela.EXPLORADOR -> Explorador(e)
                    Tela.BLOCO -> BlocoAberto(e)
                    Tela.MENSAGENS -> Mensagens(e)
                }
            }
        }
    }
}

/**
 * Emblema vetorial oficial da Capsula: cápsula protetora encapsulando a matriz 3×3
 * de 9 reinos (constelação com núcleo luminoso central). Desenhado direto em Canvas
 * para nitidez perfeita em qualquer densidade de tela.
 */
@Composable
private fun LogoCapsula(altura: Dp = 84.dp, comBrilho: Boolean = true, modifier: Modifier = Modifier) {
    val largura = altura * 0.74f
    Canvas(modifier.size(width = largura, height = altura)) {
        val w = size.width
        val h = size.height
        val traco = w * 0.115f
        val inset = traco * 0.65f
        val capW = w - inset * 2f
        val capH = h - inset * 2f
        val raio = capW / 2f

        if (comBrilho) {
            drawCircle(
                brush = Brush.radialGradient(
                    colors = listOf(Marca.copy(alpha = 0.28f), Color.Transparent),
                    center = Offset(w / 2f, h / 2f),
                    radius = h * 0.68f,
                ),
                radius = h * 0.68f,
                center = Offset(w / 2f, h / 2f),
            )
        }

        // Fundo suave translúcido dentro da cápsula
        drawRoundRect(
            color = Fundo.copy(alpha = 0.72f),
            topLeft = Offset(inset, inset),
            size = Size(capW, capH),
            cornerRadius = CornerRadius(raio, raio),
        )

        // Casca protetora com degradê oficial
        drawRoundRect(
            brush = Brush.linearGradient(
                colors = listOf(MarcaClara, Marca, MarcaEscura),
                start = Offset(inset, inset),
                end = Offset(w - inset, h - inset),
            ),
            topLeft = Offset(inset, inset),
            size = Size(capW, capH),
            cornerRadius = CornerRadius(raio, raio),
            style = Stroke(width = traco),
        )

        // Matriz 3x3 dos 9 reinos
        val cx = w / 2f
        val cy = h / 2f
        val passo = capW * 0.235f
        val linhaCor = Marca.copy(alpha = 0.40f)
        val linhaLargura = (w * 0.011f).coerceAtLeast(1f)
        for (k in -1..1) {
            val d = k * passo
            drawLine(linhaCor, Offset(cx - passo, cy + d), Offset(cx + passo, cy + d), strokeWidth = linhaLargura)
            drawLine(linhaCor, Offset(cx + d, cy - passo), Offset(cx + d, cy + passo), strokeWidth = linhaLargura)
        }

        // Halo do 5º reino (núcleo central)
        drawCircle(
            brush = Brush.radialGradient(
                colors = listOf(Color(0xFFDDF6FF).copy(alpha = 0.72f), Marca.copy(alpha = 0.20f), Color.Transparent),
                center = Offset(cx, cy),
                radius = passo * 0.95f,
            ),
            radius = passo * 0.95f,
            center = Offset(cx, cy),
        )

        val tons = arrayOf(
            Color(0xFF4D7CFE), Color(0xFF3F70FF), Color(0xFF4C82FF),
            Color(0xFF3B68F5), Color(0xFFE6FBFF), Color(0xFF8CB8FF),
            Color(0xFF5E92FF), Color(0xFF73A3FF), Color(0xFF93C0FF),
        )
        val rNo = passo * 0.36f
        val curva = rNo * 0.32f
        for (lin in -1..1) for (col in -1..1) {
            val idx = (lin + 1) * 3 + (col + 1)
            val nx = cx + col * passo
            val ny = cy + lin * passo
            val r = if (idx == 4) rNo * 1.12f else rNo
            val c = if (idx == 4) curva * 1.12f else curva
            val p = Path().apply {
                moveTo(nx, ny - r)
                cubicTo(nx + c, ny - c, nx + c, ny - c, nx + r, ny)
                cubicTo(nx + c, ny + c, nx + c, ny + c, nx, ny + r)
                cubicTo(nx - c, ny + c, nx - c, ny + c, nx - r, ny)
                cubicTo(nx - c, ny - c, nx - c, ny - c, nx, ny - r)
                close()
            }
            drawPath(p, color = tons[idx])
        }
    }
}

@Composable
internal fun CartaoSuperficie(
    modifier: Modifier = Modifier,
    destaque: Boolean = false,
    padding: Dp = 16.dp,
    conteudo: @Composable ColumnScope.() -> Unit,
) {
    val forma = RoundedCornerShape(18.dp)
    val fundo = if (destaque) {
        Brush.linearGradient(listOf(CartaoElevado, Color(0xFF0E1730)))
    } else {
        Brush.linearGradient(listOf(Cartao.copy(alpha = 0.92f), Color(0xFF0D152C).copy(alpha = 0.92f)))
    }
    Column(
        modifier = modifier
            .fillMaxWidth()
            .clip(forma)
            .background(fundo)
            .border(1.dp, if (destaque) BordaMarca else Borda.copy(alpha = 0.7f), forma)
            .padding(padding),
        verticalArrangement = Arrangement.spacedBy(10.dp),
        content = conteudo,
    )
}

@Composable
internal fun Etiqueta(texto: String, cor: Color = MarcaClara) {
    Text(
        text = texto,
        color = cor,
        fontSize = 11.sp,
        fontWeight = FontWeight.SemiBold,
        letterSpacing = 0.8.sp,
        modifier = Modifier
            .clip(RoundedCornerShape(999.dp))
            .background(cor.copy(alpha = 0.12f))
            .border(1.dp, cor.copy(alpha = 0.28f), RoundedCornerShape(999.dp))
            .padding(horizontal = 10.dp, vertical = 4.dp),
    )
}

@Composable
internal fun Pagina(titulo: String, voltar: (() -> Unit)? = null, conteudo: @Composable ColumnScope.() -> Unit) {
    Column(
        Modifier.fillMaxSize().verticalScroll(rememberScrollState()).padding(horizontal = 20.dp, vertical = 14.dp),
        verticalArrangement = Arrangement.spacedBy(10.dp),
    ) {
        Column(verticalArrangement = Arrangement.spacedBy(8.dp)) {
            Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                if (voltar != null) {
                    OutlinedButton(
                        onClick = voltar,
                        shape = RoundedCornerShape(10.dp),
                        border = BorderStroke(1.dp, Borda),
                        contentPadding = PaddingValues(horizontal = 10.dp, vertical = 4.dp),
                        modifier = Modifier.heightIn(min = 34.dp),
                        colors = ButtonDefaults.outlinedButtonColors(
                            containerColor = Cartao.copy(alpha = 0.8f),
                            contentColor = Texto,
                        ),
                    ) { Text("‹ Voltar", fontSize = 13.sp, fontWeight = FontWeight.Medium) }
                }
                Text(titulo, fontSize = 20.sp, fontWeight = FontWeight.Bold, color = Texto, modifier = Modifier.weight(1f))
            }
            HorizontalDivider(color = Borda.copy(alpha = 0.45f))
        }
        conteudo()
    }
}

@Composable
internal fun Botao(texto: String, ligado: Boolean = true, fraco: Boolean = false, tag: String = texto, aoTocar: () -> Unit) {
    val forma = RoundedCornerShape(14.dp)
    val m = Modifier.fillMaxWidth().height(48.dp).testTag(tag)
    if (fraco) {
        OutlinedButton(
            onClick = aoTocar,
            enabled = ligado,
            modifier = m,
            shape = forma,
            border = BorderStroke(1.dp, if (ligado) BordaMarca else Borda.copy(alpha = 0.4f)),
            colors = ButtonDefaults.outlinedButtonColors(
                containerColor = Cartao.copy(alpha = 0.55f),
                contentColor = MarcaClara,
                disabledContentColor = Fraco.copy(alpha = 0.5f),
            ),
        ) { Text(texto, fontWeight = FontWeight.Medium) }
    } else {
        Button(
            onClick = aoTocar,
            enabled = ligado,
            modifier = m,
            shape = forma,
            contentPadding = PaddingValues(),
            colors = ButtonDefaults.buttonColors(
                containerColor = Color.Transparent,
                disabledContainerColor = CartaoElevado.copy(alpha = 0.55f),
                contentColor = Color.White,
                disabledContentColor = Fraco.copy(alpha = 0.55f),
            ),
        ) {
            Box(
                Modifier
                    .fillMaxSize()
                    .then(
                        if (ligado) Modifier.background(Brush.horizontalGradient(listOf(Marca, MarcaEscura)), forma)
                        else Modifier
                    ),
                contentAlignment = Alignment.Center,
            ) {
                Text(texto, fontWeight = FontWeight.SemiBold, letterSpacing = 0.2.sp)
            }
        }
    }
}

@Composable
internal fun Aviso(texto: String?, bom: Boolean = false) {
    if (!texto.isNullOrBlank()) {
        val cor = if (bom) Verde else Vermelho
        Row(
            Modifier
                .fillMaxWidth()
                .clip(RoundedCornerShape(12.dp))
                .background(cor.copy(alpha = 0.10f))
                .border(1.dp, cor.copy(alpha = 0.30f), RoundedCornerShape(12.dp))
                .padding(horizontal = 12.dp, vertical = 8.dp),
            verticalAlignment = Alignment.CenterVertically,
        ) {
            Text(texto, color = cor, fontSize = 13.sp, lineHeight = 17.sp, modifier = Modifier.testTag("aviso"))
        }
    }
}

@Composable
internal fun Nota(texto: String) = Text(texto, color = Fraco, fontSize = 13.sp, lineHeight = 18.sp)

/** Sessão fechada: a carteira está guardada cifrada e só abre com a biometria ou a senha do aparelho. */
@Composable
internal fun Bloqueada(e: Estado) {
    LaunchedEffect(Unit) { e.pedirDesbloqueio?.invoke() }
    Column(
        Modifier.fillMaxSize().padding(28.dp),
        verticalArrangement = Arrangement.Center,
        horizontalAlignment = Alignment.CenterHorizontally,
    ) {
        LogoCapsula(altura = 88.dp, comBrilho = true)
        Spacer(Modifier.height(22.dp))
        Text("Carteira bloqueada", fontSize = 20.sp, fontWeight = FontWeight.SemiBold, color = Texto)
        Spacer(Modifier.height(6.dp))
        Nota("Sua carteira está guardada cifrada neste aparelho. Abra com a digital, o rosto ou a senha do aparelho.")
        Spacer(Modifier.height(18.dp))
        Aviso(e.aviso)
        Botao("Desbloquear", tag = "desbloquear") { e.pedirDesbloqueio?.invoke() }
    }
}

@Composable
private fun Abrindo() {
    Column(
        Modifier.fillMaxSize().padding(28.dp),
        verticalArrangement = Arrangement.Center,
        horizontalAlignment = Alignment.CenterHorizontally,
    ) {
        LogoCapsula(altura = 88.dp, comBrilho = true)
        Spacer(Modifier.height(22.dp))
        CircularProgressIndicator(color = MarcaClara, trackColor = Borda, strokeWidth = 3.dp, modifier = Modifier.size(30.dp))
        Spacer(Modifier.height(16.dp))
        Text("Abrindo a carteira…", fontSize = 17.sp, fontWeight = FontWeight.SemiBold, color = Texto)
        Spacer(Modifier.height(6.dp))
        Nota("Calculando as árvores da chave neste aparelho.")
    }
}

@Composable
private fun BoasVindas(e: Estado) {
    Column(
        Modifier.fillMaxSize().verticalScroll(rememberScrollState()).padding(horizontal = 24.dp, vertical = 28.dp),
        verticalArrangement = Arrangement.Center,
        horizontalAlignment = Alignment.CenterHorizontally,
    ) {
        LogoCapsula(altura = 96.dp, comBrilho = true)
        Spacer(Modifier.height(16.dp))
        Text("Capsula", fontSize = 38.sp, fontWeight = FontWeight.Bold, letterSpacing = (-0.8).sp, color = Texto)
        Spacer(Modifier.height(4.dp))
        Text("Carteira de CEDUCOIN", color = Fraco, fontSize = 14.sp)
        Spacer(Modifier.height(10.dp))
        Etiqueta("PÓS-QUÂNTICA · SLH-DSA", cor = Nucleo)
        Spacer(Modifier.height(28.dp))
        Botao("Criar carteira nova") { e.aviso = null; e.tela = Tela.CRIAR }
        Spacer(Modifier.height(10.dp))
        Botao("Já tenho minhas 24 palavras", fraco = true) { e.aviso = null; e.tela = Tela.IMPORTAR }
        Spacer(Modifier.height(18.dp))
        Aviso(e.aviso)
        if (!e.aviso.isNullOrBlank()) Spacer(Modifier.height(12.dp))
        CartaoSuperficie(padding = 14.dp) {
            Nota("Capsula é um modelo de criptografia pós-quântica. Foi desenhado para resistir aos ataques de Shor e de Grover, que ameaçam o RSA e a curva elíptica. A CEDUCOIN é a moeda que roda sobre ele.")
            HorizontalDivider(color = Borda.copy(alpha = 0.45f))
            Nota("Neste app, a sua carteira é uma tríade: das 24 palavras saem três pontas, de cada lado nasce uma árvore de assinatura e as três se encontram no centro, que é o seu endereço. Cada envio é assinado só com a função de hash SHAKE-256, sem curva elíptica, e as mensagens são fechadas com a chave do Mapa dos 9 Reinos.")
            HorizontalDivider(color = Borda.copy(alpha = 0.45f))
            Nota("Sua chave nasce de 24 palavras e fica só neste aparelho. Versão beta, na rede de teste da CEDUCOIN.")
        }
    }
}

/** As 24 palavras na ordem, em 3 colunas (cabe na tela sem rolar). Com `numeros`, mostra o número de cada uma embaixo. */
@Composable
private fun GradeDePalavras(palavras: List<String>, numeros: List<Int>?) {
    Column(verticalArrangement = Arrangement.spacedBy(5.dp)) {
        palavras.indices.chunked(3).forEach { linha ->
            Row(horizontalArrangement = Arrangement.spacedBy(6.dp)) {
                linha.forEach { i ->
                    val forma = RoundedCornerShape(9.dp)
                    Row(
                        Modifier
                            .weight(1f)
                            .clip(forma)
                            .background(Cartao.copy(alpha = 0.92f))
                            .border(1.dp, Borda.copy(alpha = 0.75f), forma)
                            .padding(vertical = 6.dp, horizontal = 7.dp),
                        verticalAlignment = Alignment.CenterVertically,
                    ) {
                        Text("${i + 1}", color = MarcaClara.copy(alpha = 0.75f), fontSize = 10.sp, fontWeight = FontWeight.Medium, modifier = Modifier.width(17.dp))
                        Column {
                            Text(palavras[i], fontFamily = FontFamily.Monospace, fontSize = 14.sp, fontWeight = FontWeight.SemiBold, color = Texto, maxLines = 1, softWrap = false)
                            if (numeros != null) Text(numeros[i].toString(), color = Fraco, fontFamily = FontFamily.Monospace, fontSize = 11.sp)
                        }
                    }
                }
            }
        }
    }
}

@Composable
private fun Criar(e: Estado) {
    val ctx = LocalContext.current
    // Dois passos (decisão do Carlos): primeiro a pessoa escolhe com ou sem foto,
    // e só depois as 24 palavras aparecem. Assim nunca existem duas listas na tela.
    var frase by remember { mutableStateOf<String?>(null) }
    var comNumeros by remember { mutableStateOf(false) }
    var anotei by remember { mutableStateOf(false) }
    var comFoto by remember { mutableStateOf(false) }
    var semCamera by remember { mutableStateOf(false) }
    // A foto vem da câmera do aparelho, na hora, e só existe na memória: os pixels
    // entram na mistura do sorteio e a imagem é descartada. Não é salva nem enviada.
    val camera = rememberLauncherForActivityResult(ActivityResultContracts.TakePicturePreview()) { foto ->
        if (foto != null) {
            val pixels = java.nio.ByteBuffer.allocate(foto.byteCount).also { foto.copyPixelsToBuffer(it) }.array()
            foto.recycle()
            frase = e.novaFrase(capsula.core.sha256(pixels))
            comFoto = true
        }
    }
    val atual = frase
    if (atual == null) {
        Pagina("Criar carteira", voltar = { e.tela = Tela.BOAS_VINDAS }) {
            CartaoSuperficie(destaque = true) {
                Etiqueta("ENTROPIA LOCAL")
                Nota("O app vai sortear as 24 palavras da sua carteira. Antes, se quiser, tire uma foto de qualquer coisa: o ruído da câmera é misturado ao sorteio do aparelho.")
                Nota("A foto é opcional, não é guardada e não serve para recuperar a carteira. O que recupera são só as 24 palavras.")
            }
            Botao("Tirar uma foto e gerar as palavras", tag = "foto") {
                try { camera.launch(null) } catch (x: Exception) { semCamera = true }
            }
            Botao("Gerar sem foto", fraco = true, tag = "semfoto") { frase = e.novaFrase(); comFoto = false }
            if (semCamera) Nota("Não achei um app de câmera neste aparelho. Use \"Gerar sem foto\": o sorteio do aparelho vale sozinho.")
        }
        return
    }
    val numeros = remember(atual) { Frase.numeros(atual) }
    Pagina("Suas 24 palavras", voltar = { frase = null; anotei = false }) {
        Nota("Anote as 24 palavras no papel, na ordem. Quem tiver as palavras tem as moedas, e sem elas não dá para recuperar.")
        GradeDePalavras(atual.split(" "), if (comNumeros) numeros else null)
        Botao("Imprimir o QR", fraco = true, tag = "imprimir") { imprimirQr(ctx, atual) }
        Nota((if (comFoto) "Foto misturada no sorteio e descartada. " else "") + "O QR sai só em papel: o app bloqueia print. Voltar descarta estas palavras.")
        TextButton(onClick = { comNumeros = !comNumeros }, modifier = Modifier.testTag("numeros"), contentPadding = PaddingValues(horizontal = 4.dp, vertical = 2.dp)) {
            Text(if (comNumeros) "Esconder os números" else "Mostrar também em números (opcional)", color = MarcaClara, fontSize = 13.sp)
        }
        Row(
            Modifier
                .fillMaxWidth()
                .clip(RoundedCornerShape(12.dp))
                .background(Cartao.copy(alpha = 0.7f))
                .border(1.dp, if (anotei) Verde.copy(alpha = 0.45f) else Borda.copy(alpha = 0.6f), RoundedCornerShape(12.dp))
                .padding(horizontal = 6.dp, vertical = 2.dp),
            verticalAlignment = Alignment.CenterVertically,
        ) {
            Checkbox(
                checked = anotei,
                onCheckedChange = { anotei = it },
                modifier = Modifier.testTag("anotei"),
                colors = CheckboxDefaults.colors(checkedColor = Marca, checkmarkColor = Color.White, uncheckedColor = Fraco),
            )
            Text("Anotei as 24 palavras na ordem", fontSize = 14.sp, color = Texto)
        }
        Botao("Criar carteira", ligado = anotei) { e.abrir(atual, nova = true, importada = false) }
    }
}

private val SEPARADOR = Regex("[\\s,;]+")

/**
 * Entrada em blocos: 24 caixinhas numeradas. Não pula sozinho nem marca erro por
 * caixa (decisão do Carlos): a conferência é uma só, no fim. Colar a lista inteira
 * numa caixa espalha pelas seguintes.
 */
@Composable
private fun Importar(e: Estado) {
    val ctx = LocalContext.current
    val caixas = remember { mutableStateListOf(*Array(24) { "" }) }
    val focos = remember { List(24) { FocusRequester() } }
    var comPalavras by remember { mutableStateOf(true) }
    var erro by remember { mutableStateOf<String?>(null) }

    fun limpa(v: String) = if (comPalavras) v.lowercase().filter { it in 'a'..'z' }.take(8) else v.filter { it.isDigit() }.take(4)
    fun ir(i: Int) { if (i in 0..23) runCatching { focos[i].requestFocus() } }

    fun mudou(i: Int, bruto: String) {
        erro = null
        val pedacos = bruto.split(SEPARADOR).filter { it.isNotEmpty() }
        if (pedacos.size > 1 || (bruto.isNotEmpty() && bruto.last().toString().matches(SEPARADOR))) {
            // colou vários, ou apertou espaço: espalha e segue para a próxima caixa
            pedacos.forEachIndexed { k, t -> if (i + k < 24) caixas[i + k] = limpa(t) }
            ir(minOf(i + maxOf(pedacos.size, 1), 23))
            return
        }
        // sem pulo automático: a pessoa toca na próxima caixa (ou usa o "próximo" do teclado)
        caixas[i] = limpa(bruto)
    }

    val cheias = caixas.count { it.isNotEmpty() }
    val doze = cheias == 12 && caixas.take(12).all { it.isNotEmpty() }
    // nenhuma caixa avisa erro sozinha: a conferência é uma só, no fim, ao tocar em Entrar
    val pronta = cheias == 24 || doze

    Pagina(if (comPalavras) "Entrar com as 24 palavras" else "Entrar com os 24 números", voltar = { e.tela = Tela.BOAS_VINDAS }) {
        Nota(if (comPalavras) "Digite cada palavra em inglês na sua caixa, na ordem. Carteira antiga de 12 palavras: preencha só as 12 primeiras."
             else "Digite cada número na sua caixa, na ordem. A conferência é feita no fim, quando você tocar em Entrar.")
        Column(verticalArrangement = Arrangement.spacedBy(5.dp)) {
            (0 until 24).chunked(if (comPalavras) 3 else 4).forEach { linha ->
                Row(horizontalArrangement = Arrangement.spacedBy(6.dp)) {
                    linha.forEach { i ->
                        val v = caixas[i]
                        val forma = RoundedCornerShape(9.dp)
                        Row(
                            Modifier
                                .weight(1f)
                                .clip(forma)
                                .background(Cartao.copy(alpha = 0.92f))
                                .border(1.dp, if (v.isNotEmpty()) BordaMarca else Borda.copy(alpha = 0.7f), forma)
                                .padding(vertical = 8.dp, horizontal = 7.dp),
                            verticalAlignment = Alignment.CenterVertically,
                        ) {
                            Text("${i + 1}", color = if (v.isNotEmpty()) MarcaClara else Fraco, fontSize = 10.sp, modifier = Modifier.width(17.dp))
                            BasicTextField(
                                value = v, onValueChange = { mudou(i, it) }, singleLine = true,
                                textStyle = TextStyle(color = Texto, fontFamily = FontFamily.Monospace, fontSize = 14.sp, fontWeight = FontWeight.SemiBold),
                                cursorBrush = SolidColor(Nucleo),
                                keyboardOptions = KeyboardOptions(keyboardType = if (comPalavras) KeyboardType.Ascii else KeyboardType.Number,
                                    autoCorrectEnabled = false, imeAction = if (i < 23) ImeAction.Next else ImeAction.Done),
                                keyboardActions = KeyboardActions(onNext = { ir(i + 1) }),
                                modifier = Modifier.fillMaxWidth().focusRequester(focos[i]).testTag("n${i + 1}"),
                            )
                        }
                    }
                }
            }
        }
        Botao("Ler o QR impresso", fraco = true, tag = "lerqr") {
            lerQr(ctx) { texto ->
                if (texto == null) { erro = "Não consegui abrir o leitor de QR neste aparelho. Digite as palavras."; return@lerQr }
                try {
                    val ps = Frase.deQr(texto).split(" ")
                    comPalavras = true
                    for (k in 0 until 24) caixas[k] = ps.getOrNull(k) ?: ""
                    erro = null
                } catch (x: Exception) { erro = x.message }
            }
        }
        Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.SpaceBetween, verticalAlignment = Alignment.CenterVertically) {
            Text("$cheias de 24", color = if (pronta) Verde else Fraco, fontSize = 13.sp, fontWeight = FontWeight.SemiBold)
            if (pronta) Etiqueta("Pronto para entrar", cor = Verde)
        }
        Aviso(erro)
        Botao("Entrar", ligado = pronta) {
            val partes = caixas.filter { it.isNotEmpty() }
            try {
                val frase = if (comPalavras) Frase.normalizar(partes.joinToString(" ")).also { Frase.validar(it) }
                            else Frase.deNumeros(partes.map { it.toIntOrNull() ?: 0 })
                e.abrir(frase, nova = false, importada = true)
            } catch (x: Exception) { erro = x.message }
        }
        TextButton(onClick = { comPalavras = !comPalavras; for (k in 0 until 24) caixas[k] = ""; erro = null }, modifier = Modifier.testTag("trocar")) {
            Text(if (comPalavras) "Prefiro digitar os números (opcional)" else "Digitar as palavras", color = MarcaClara)
        }
    }
}

internal fun curto(endereco: String) = if (endereco.length > 24) endereco.take(10) + "…" + endereco.takeLast(6) else endereco

@Composable
private fun Inicio(e: Estado) {
    val c = e.carteira ?: return
    Column(
        Modifier.fillMaxSize().verticalScroll(rememberScrollState()).padding(20.dp),
        verticalArrangement = Arrangement.spacedBy(16.dp),
    ) {
        // Barra superior com a marca Capsula
        Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(10.dp)) {
            LogoCapsula(altura = 30.dp, comBrilho = false)
            Text("Capsula", fontSize = 21.sp, fontWeight = FontWeight.Bold, color = Texto, modifier = Modifier.weight(1f))
            TextButton(onClick = { e.atualizar() }, contentPadding = PaddingValues(horizontal = 10.dp, vertical = 4.dp)) {
                Text("Atualizar", color = MarcaClara, fontSize = 13.sp)
            }
            OutlinedButton(
                onClick = { e.aviso = null; e.tela = Tela.AJUSTES },
                shape = RoundedCornerShape(10.dp),
                border = BorderStroke(1.dp, Borda),
                contentPadding = PaddingValues(horizontal = 12.dp, vertical = 4.dp),
                colors = ButtonDefaults.outlinedButtonColors(containerColor = Cartao.copy(alpha = 0.7f), contentColor = Texto),
            ) { Text("Ajustes", fontSize = 13.sp) }
        }

        // Cartão principal do saldo (Cofre Capsula)
        CartaoSuperficie(destaque = true, padding = 20.dp) {
            Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.SpaceBetween, verticalAlignment = Alignment.CenterVertically) {
                Text("Saldo disponível", color = Fraco, fontSize = 13.sp, fontWeight = FontWeight.Medium)
                Etiqueta("CEDUCOIN", cor = Nucleo)
            }
            Row(verticalAlignment = Alignment.Bottom) {
                Text(
                    e.saldo?.let { Valor.mostrar(it) } ?: "—",
                    fontSize = 36.sp,
                    fontWeight = FontWeight.Bold,
                    color = Texto,
                    letterSpacing = (-0.8).sp,
                    modifier = Modifier.testTag("saldo"),
                )
                Text("  CEDU", color = MarcaClara, fontSize = 15.sp, fontWeight = FontWeight.SemiBold, modifier = Modifier.padding(bottom = 6.dp))
            }
            if (e.preso > 0) {
                Text(
                    "${Valor.mostrar(e.preso)} CEDU bloqueados" + (if (e.diasPreso > 0) " por mais ${e.diasPreso} dia(s)" else "") + ". Ainda não dá para enviar essa parte.",
                    color = Fraco,
                    fontSize = 12.sp,
                    modifier = Modifier.testTag("preso"),
                )
            }
            Box(
                Modifier
                    .fillMaxWidth()
                    .clip(RoundedCornerShape(10.dp))
                    .background(Fundo.copy(alpha = 0.55f))
                    .border(1.dp, Borda.copy(alpha = 0.65f), RoundedCornerShape(10.dp))
                    .padding(horizontal = 12.dp, vertical = 8.dp),
            ) {
                Text(curto(c.endereco), color = Fraco, fontFamily = FontFamily.Monospace, fontSize = 13.sp)
            }
            if (e.ocupado) LinearProgressIndicator(Modifier.fillMaxWidth().padding(top = 6.dp).clip(RoundedCornerShape(4.dp)), color = Nucleo, trackColor = Borda)
        }

        // Moedas que ficaram no endereço de antes da tríade
        if (e.antigoLivre > 0 || e.antigoPreso > 0) CartaoSuperficie {
            Etiqueta("ENDEREÇO ANTIGO", cor = Nucleo)
            Nota("Esta versão passou a sua carteira para a tríade e o endereço mudou. As mesmas 24 palavras continuam abrindo o endereço antigo.")
            if (e.antigoLivre > 0) {
                Text("${Valor.mostrar(e.antigoLivre)} CEDU para trazer", color = Texto, fontSize = 15.sp, fontWeight = FontWeight.SemiBold, modifier = Modifier.testTag("antigo"))
                Botao("Trazer para o endereço novo", ligado = !e.ocupado, tag = "trazer") { e.trazerSaldoAntigo() }
                Nota("A rede cobra 0,02 CEDU de taxa por esse envio.")
            } else Nota("${Valor.mostrar(e.antigoPreso)} CEDU ainda estão bloqueados lá. Quando a rede liberar, o botão de trazer aparece aqui.")
        }

        Row(horizontalArrangement = Arrangement.spacedBy(12.dp)) {
            Box(Modifier.weight(1f)) { Botao("Enviar") { e.aviso = null; e.tela = Tela.ENVIAR } }
            Box(Modifier.weight(1f)) { Botao("Receber", fraco = true) { e.aviso = null; e.tela = Tela.RECEBER } }
        }

        Row(horizontalArrangement = Arrangement.spacedBy(12.dp)) {
            Box(Modifier.weight(1f)) { Botao("Mensagens", fraco = true) { e.aviso = null; e.abrirMensagens() } }
            Box(Modifier.weight(1f)) { Botao("Blockchain", fraco = true) { e.aviso = null; e.abrirExplorador() } }
        }

        Aviso(e.aviso, bom = e.aviso == "Enviado." || e.aviso == Estado.TRAZIDO)

        Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.SpaceBetween, verticalAlignment = Alignment.CenterVertically) {
            Text("Histórico", fontWeight = FontWeight.SemiBold, fontSize = 16.sp, color = Texto)
            if (e.historico.isNotEmpty()) Text("${e.historico.size} registro(s)", color = Fraco, fontSize = 12.sp)
        }

        if (e.historico.isEmpty()) {
            CartaoSuperficie(padding = 18.dp) {
                Nota("Nenhuma movimentação ainda.")
            }
        }
        val data = remember { SimpleDateFormat("dd/MM/yyyy HH:mm", Locale("pt", "BR")) }
        e.historico.forEach { m ->
            val forma = RoundedCornerShape(14.dp)
            val corSelo = if (m.recebido) Verde else MarcaClara
            Row(
                Modifier
                    .fillMaxWidth()
                    .clip(forma)
                    .background(Cartao.copy(alpha = 0.88f))
                    .border(1.dp, Borda.copy(alpha = 0.65f), forma)
                    .padding(14.dp),
                verticalAlignment = Alignment.CenterVertically,
                horizontalArrangement = Arrangement.spacedBy(12.dp),
            ) {
                Box(
                    Modifier
                        .size(36.dp)
                        .clip(CircleShape)
                        .background(corSelo.copy(alpha = 0.14f))
                        .border(1.dp, corSelo.copy(alpha = 0.32f), CircleShape),
                    contentAlignment = Alignment.Center,
                ) {
                    Text(if (m.recebido) "↓" else "↑", color = corSelo, fontSize = 16.sp, fontWeight = FontWeight.Bold)
                }
                Column(Modifier.weight(1f)) {
                    Text(if (m.recebido) "Recebido" else "Enviado", fontWeight = FontWeight.SemiBold, color = Texto, fontSize = 14.sp)
                    Text(curto(m.outro), color = Fraco, fontFamily = FontFamily.Monospace, fontSize = 12.sp)
                    if (m.quando > 0) Text(data.format(Date((m.quando * 1000).toLong())), color = Fraco.copy(alpha = 0.8f), fontSize = 11.sp)
                }
                Text(
                    (if (m.recebido) "+" else "−") + Valor.mostrar(m.valor),
                    color = if (m.recebido) Verde else Texto,
                    fontWeight = FontWeight.SemiBold,
                    fontFamily = FontFamily.Monospace,
                    fontSize = 14.sp,
                )
            }
        }
    }
}

@Composable
private fun Enviar(e: Estado) {
    var para by remember { mutableStateOf("") }
    var valor by remember { mutableStateOf("") }
    var confirmar by remember { mutableStateOf(false) }
    val destino = para.trim()
    val micro = Valor.paraMicro(valor)
    val meu = e.carteira?.endereco
    val coresCampo = OutlinedTextFieldDefaults.colors(
        focusedBorderColor = Marca,
        unfocusedBorderColor = Borda,
        focusedContainerColor = Fundo.copy(alpha = 0.6f),
        unfocusedContainerColor = Fundo.copy(alpha = 0.45f),
        focusedLabelColor = MarcaClara,
        unfocusedLabelColor = Fraco,
        cursorColor = Nucleo,
        focusedTextColor = Texto,
        unfocusedTextColor = Texto,
    )
    Pagina("Enviar", voltar = { e.tela = Tela.INICIO }) {
        CartaoSuperficie(destaque = true) {
            OutlinedTextField(
                value = para,
                onValueChange = { para = it },
                label = { Text("Endereço de destino (CAPS…)") },
                modifier = Modifier.fillMaxWidth().testTag("destino"),
                shape = RoundedCornerShape(12.dp),
                colors = coresCampo,
                keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Ascii, autoCorrectEnabled = false),
                isError = destino.isNotEmpty() && !Pedido.enderecoValido(destino),
            )
            OutlinedTextField(
                value = valor,
                onValueChange = { valor = it },
                label = { Text("Quanto (CEDU)") },
                modifier = Modifier.fillMaxWidth().testTag("valor"),
                shape = RoundedCornerShape(12.dp),
                colors = coresCampo,
                keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Decimal),
                singleLine = true,
            )
            e.saldo?.let { Nota("Disponível: ${Valor.mostrar(it)} CEDU. O nó cobra uma pequena taxa por envio.") }
        }
        if (destino == meu) Aviso("Esse é o seu próprio endereço.")
        Aviso(e.aviso)
        Botao(if (e.ocupado) "Assinando e enviando…" else "Continuar", ligado = !e.ocupado && Pedido.enderecoValido(destino) && micro != null && destino != meu) { confirmar = true }
        CartaoSuperficie(padding = 14.dp) {
            Nota("Cada envio leva duas assinaturas Capsula, feitas neste aparelho. A carteira não tem limite de envios.")
        }
    }
    if (confirmar && micro != null) AlertDialog(
        onDismissRequest = { confirmar = false },
        containerColor = Cartao,
        titleContentColor = Texto,
        textContentColor = Fraco,
        title = { Text("Confirmar envio", fontWeight = FontWeight.Bold) },
        text = { Text("Enviar ${Valor.decimal(micro).replace('.', ',')} CEDU para\n$destino ?\n\nNão dá para desfazer.") },
        confirmButton = { TextButton(onClick = { confirmar = false; e.enviar(destino, micro) { e.tela = Tela.INICIO } }, modifier = Modifier.testTag("confirmar")) { Text("Enviar", color = MarcaClara, fontWeight = FontWeight.SemiBold) } },
        dismissButton = { TextButton(onClick = { confirmar = false }) { Text("Cancelar", color = Fraco) } },
    )
}

/**
 * Manda para a impressora uma folha com o QR da carteira. É a única saída
 * das palavras além da tela: o app bloqueia print e não salva imagem.
 */
private fun imprimirQr(ctx: Context, frase: String) {
    val l = 1240; val a = 1754                                    // proporção de A4
    val folha = Bitmap.createBitmap(l, a, Bitmap.Config.ARGB_8888)
    val c = android.graphics.Canvas(folha)
    c.drawColor(android.graphics.Color.WHITE)
    val tinta = android.graphics.Paint(android.graphics.Paint.ANTI_ALIAS_FLAG).apply { color = android.graphics.Color.BLACK; textAlign = android.graphics.Paint.Align.CENTER }
    tinta.textSize = 64f; tinta.isFakeBoldText = true
    c.drawText("Carteira Capsula", l / 2f, 170f, tinta)
    c.drawBitmap(qr(Frase.paraQr(frase), 900), (l - 900) / 2f, 240f, null)
    tinta.textSize = 34f; tinta.isFakeBoldText = false
    listOf("Este código é a carteira inteira: quem ler leva as moedas.",
           "Guarde o papel como dinheiro. Não fotografe e não envie.",
           "Para entrar: app Capsula > Já tenho minhas 24 palavras > Ler o QR impresso.")
        .forEachIndexed { i, t -> c.drawText(t, l / 2f, 1260f + i * 56f, tinta) }
    androidx.print.PrintHelper(ctx).apply { scaleMode = androidx.print.PrintHelper.SCALE_MODE_FIT }.printBitmap("Carteira Capsula", folha)
}

/** Abre o leitor de QR do aparelho e devolve o texto lido (ou nulo se cancelou/falhou). */
private fun lerQr(ctx: Context, lido: (String?) -> Unit) {
    try {
        val opcoes = com.google.mlkit.vision.codescanner.GmsBarcodeScannerOptions.Builder()
            .setBarcodeFormats(com.google.mlkit.vision.barcode.common.Barcode.FORMAT_QR_CODE).build()
        com.google.mlkit.vision.codescanner.GmsBarcodeScanning.getClient(ctx, opcoes).startScan()
            .addOnSuccessListener { lido(it.rawValue ?: "") }
            .addOnCanceledListener { }
            .addOnFailureListener { lido(null) }
    } catch (x: Exception) { lido(null) }
}

private fun qr(texto: String, lado: Int = 600): Bitmap {
    val m = QRCodeWriter().encode(texto, BarcodeFormat.QR_CODE, lado, lado)
    val px = IntArray(lado * lado) { if (m.get(it % lado, it / lado)) 0xFF000000.toInt() else 0xFFFFFFFF.toInt() }
    return Bitmap.createBitmap(px, lado, lado, Bitmap.Config.ARGB_8888)
}

@Composable
private fun Receber(e: Estado) {
    val c = e.carteira ?: return
    val ctx = LocalContext.current
    var copiado by remember { mutableStateOf(false) }
    val imagem = remember(c.endereco) { qr(c.endereco).asImageBitmap() }
    Pagina("Receber", voltar = { e.tela = Tela.INICIO }) {
        Nota("Mostre este código ou passe o endereço para quem vai enviar.")
        CartaoSuperficie(destaque = true, padding = 18.dp) {
            Image(
                imagem,
                contentDescription = "QR do endereço",
                modifier = Modifier
                    .fillMaxWidth()
                    .aspectRatio(1f)
                    .clip(RoundedCornerShape(16.dp))
                    .background(Color.White)
                    .padding(14.dp),
            )
            Box(
                Modifier
                    .fillMaxWidth()
                    .clip(RoundedCornerShape(10.dp))
                    .background(Fundo.copy(alpha = 0.6f))
                    .border(1.dp, Borda.copy(alpha = 0.7f), RoundedCornerShape(10.dp))
                    .padding(horizontal = 12.dp, vertical = 10.dp),
            ) {
                Text(c.endereco, fontFamily = FontFamily.Monospace, fontSize = 13.sp, color = Texto, textAlign = TextAlign.Center, modifier = Modifier.fillMaxWidth().testTag("endereco"))
            }
        }
        Botao(if (copiado) "Copiado" else "Copiar endereço") {
            (ctx.getSystemService(Context.CLIPBOARD_SERVICE) as ClipboardManager).setPrimaryClip(ClipData.newPlainText("Endereço Capsula", c.endereco))
            copiado = true
        }
    }
}

@Composable
private fun Ajustes(e: Estado) {
    val ctx = LocalContext.current
    var no by remember { mutableStateOf(e.no) }
    var verNumeros by remember { mutableStateOf(false) }
    var sair by remember { mutableStateOf(false) }
    val coresCampo = OutlinedTextFieldDefaults.colors(
        focusedBorderColor = Marca,
        unfocusedBorderColor = Borda,
        focusedContainerColor = Fundo.copy(alpha = 0.6f),
        unfocusedContainerColor = Fundo.copy(alpha = 0.45f),
        focusedLabelColor = MarcaClara,
        unfocusedLabelColor = Fraco,
        cursorColor = Nucleo,
        focusedTextColor = Texto,
        unfocusedTextColor = Texto,
    )
    Pagina("Ajustes", voltar = { e.tela = Tela.INICIO }) {
        CartaoSuperficie {
            Etiqueta("CONEXÃO COM A REDE")
            OutlinedTextField(
                value = no,
                onValueChange = { no = it },
                label = { Text("Endereço do nó (https://…)") },
                modifier = Modifier.fillMaxWidth().testTag("no"),
                shape = RoundedCornerShape(12.dp),
                colors = coresCampo,
                singleLine = true,
                keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Uri, autoCorrectEnabled = false),
            )
            Botao("Salvar endereço do nó", ligado = no.trim() != e.no) { e.salvarNo(no) }
            Nota("Carteira em tríade: das 24 palavras saem três pontas, de cada lado nasce uma árvore de assinatura e as três se encontram no centro, que dá o seu endereço. Sem limite de envios, e pode ser aberta em mais de um aparelho.")
        }
        CartaoSuperficie {
            Etiqueta("CHAVE E BACKUP", cor = Nucleo)
            Botao(if (verNumeros) "Esconder as 24 palavras" else "Ver minhas 24 palavras", fraco = true) { verNumeros = !verNumeros }
            if (verNumeros) {
                val frase = remember { runCatching { e.cofre.lerFrase() }.getOrNull() }
                if (frase != null) {
                    GradeDePalavras(frase.split(" "), Frase.numeros(frase))
                    Botao("Imprimir o QR destas palavras", fraco = true, tag = "imprimir") { imprimirQr(ctx, frase) }
                } else Aviso("Não consegui ler a carteira guardada.")
            }
            Botao("Bloquear agora", fraco = true, tag = "bloquear") { e.bloquear() }
            Nota("As 24 palavras entram uma vez só. Depois a carteira fica cifrada neste aparelho e abre com a digital, o rosto ou a senha do aparelho. Ao bloquear, a chave sai da memória.")
            Botao("Sair desta carteira", fraco = true) { sair = true }
        }
        Nota("Estudo: desenho sem revisão de especialista. Rede de teste, moedas sem valor.")
    }
    if (sair) AlertDialog(
        onDismissRequest = { sair = false },
        containerColor = Cartao,
        titleContentColor = Texto,
        textContentColor = Fraco,
        title = { Text("Sair desta carteira?", fontWeight = FontWeight.Bold) },
        text = { Text("O app apaga as 24 palavras deste aparelho. Só dá para voltar com as palavras anotadas.") },
        confirmButton = { TextButton(onClick = { sair = false; e.sair() }) { Text("Apagar e sair", color = Vermelho, fontWeight = FontWeight.SemiBold) } },
        dismissButton = { TextButton(onClick = { sair = false }) { Text("Cancelar", color = Fraco) } },
    )
}
