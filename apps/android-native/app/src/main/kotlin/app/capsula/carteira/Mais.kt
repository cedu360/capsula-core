package app.capsula.carteira

import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.platform.testTag
import androidx.compose.ui.text.font.FontFamily
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.input.KeyboardType
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import capsula.core.Chat
import capsula.core.Pedido
import capsula.core.Valor
import java.text.SimpleDateFormat
import java.util.Date
import java.util.Locale

// Telas que vieram depois do redesenho: explorador da blockchain e mensagens
// entre carteiras. Usam as mesmas peças (Pagina, CartaoSuperficie, Botao) de Telas.kt.

private fun curtoHash(h: String) = if (h.length > 20) h.take(10) + "…" + h.takeLast(8) else h

private fun hora(segundos: Double): String =
    if (segundos <= 0) "" else SimpleDateFormat("dd/MM/yyyy HH:mm:ss", Locale("pt", "BR")).format(Date((segundos * 1000).toLong()))

private fun horaIso(iso: String): String = runCatching {
    SimpleDateFormat("dd/MM/yyyy HH:mm", Locale("pt", "BR")).format(Date(java.time.OffsetDateTime.parse(iso).toInstant().toEpochMilli()))
}.getOrDefault(iso)

/** Nome do evento em português simples. O que não estiver aqui aparece como veio do nó. */
internal fun nomeDoEvento(tipo: String) = when (tipo) {
    "TOKEN_TRANSFER" -> "Transferência"
    "TOKEN_MINT" -> "Emissão de moedas"
    "TOKEN_BURN" -> "Taxa queimada"
    "AIRDROP_GRANTED" -> "Moedas de teste entregues"
    "CONSENSO_CONFIG" -> "Configuração da rede"
    else -> tipo
}

@Composable
private fun Numero(titulo: String, valor: String, modifier: Modifier = Modifier) {
    Column(modifier, horizontalAlignment = Alignment.CenterHorizontally) {
        Text(valor, color = Texto, fontSize = 22.sp, fontWeight = FontWeight.Bold)
        Text(titulo, color = Fraco, fontSize = 12.sp)
    }
}

@Composable
internal fun Explorador(e: Estado) {
    Pagina("Blockchain", voltar = { e.aviso = null; e.tela = Tela.INICIO }) {
        CartaoSuperficie(destaque = true) {
            Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.SpaceBetween, verticalAlignment = Alignment.CenterVertically) {
                Etiqueta("REDE DE TESTE DA CEDUCOIN", cor = Nucleo)
                TextButton(onClick = { e.carregarBlocos(doComeco = true) }, contentPadding = PaddingValues(horizontal = 8.dp, vertical = 0.dp), modifier = Modifier.testTag("atualizar-blocos")) {
                    Text("Atualizar", color = MarcaClara, fontSize = 13.sp)
                }
            }
            val r = e.resumo
            Row(Modifier.fillMaxWidth()) {
                Numero("Blocos", r?.blocos?.toString() ?: "—", Modifier.weight(1f).testTag("total-blocos"))
                Numero("Registros", r?.eventos?.toString() ?: "—", Modifier.weight(1f))
                Numero("Carteiras", r?.enderecos?.toString() ?: "—", Modifier.weight(1f))
            }
            if (r != null && r.pendentes > 0) Nota("${r.pendentes} registro(s) esperando o próximo bloco.")
            if (e.ocupado) LinearProgressIndicator(Modifier.fillMaxWidth().clip(RoundedCornerShape(4.dp)), color = Nucleo, trackColor = Borda)
        }
        Aviso(e.aviso)
        if (e.blocos.isEmpty() && !e.ocupado && e.aviso == null) CartaoSuperficie { Nota("Nenhum bloco ainda.") }
        e.blocos.forEach { b ->
            val forma = RoundedCornerShape(14.dp)
            Row(
                Modifier.fillMaxWidth().clip(forma).background(Cartao.copy(alpha = 0.88f)).border(1.dp, Borda.copy(alpha = 0.65f), forma)
                    .clickable(enabled = !e.ocupado) { e.abrirBloco(b) }.padding(14.dp).testTag("bloco-${b.indice}"),
                verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(12.dp),
            ) {
                Text("#${b.indice}", color = Nucleo, fontWeight = FontWeight.Bold, fontSize = 16.sp, fontFamily = FontFamily.Monospace)
                Column(Modifier.weight(1f)) {
                    Text(curtoHash(b.hash), color = Texto, fontFamily = FontFamily.Monospace, fontSize = 13.sp)
                    Text(hora(b.quando), color = Fraco, fontSize = 11.sp)
                }
                Text("${b.eventos} reg.", color = Fraco, fontSize = 12.sp)
                Text("›", color = MarcaClara, fontSize = 18.sp)
            }
        }
        if (e.blocos.isNotEmpty() && e.blocos.size < e.totalDeBlocos)
            Botao("Carregar mais (${e.totalDeBlocos - e.blocos.size} restantes)", ligado = !e.ocupado, fraco = true, tag = "mais-blocos") { e.carregarBlocos(doComeco = false) }
        Nota("Leitura direta do nó. Toque num bloco para ver o que ele registra.")
    }
}

@Composable
private fun Linha(rotulo: String, valor: String) {
    Column {
        Text(rotulo, color = Fraco, fontSize = 11.sp)
        Text(valor, color = Texto, fontFamily = FontFamily.Monospace, fontSize = 12.sp, lineHeight = 16.sp)
    }
}

@Composable
internal fun BlocoAberto(e: Estado) {
    val d = e.blocoAberto ?: return
    val meu = e.carteira?.endereco
    Pagina("Bloco #${d.bloco.indice}", voltar = { e.tela = Tela.EXPLORADOR }) {
        CartaoSuperficie(destaque = true) {
            Etiqueta(if (d.votos > 0) "CONFIRMADO POR ${d.votos} VALIDADOR(ES)" else "SEM CERTIFICADO", cor = if (d.votos > 0) Verde else Fraco)
            Linha("Fechado em", hora(d.bloco.quando))
            Linha("Identificador (hash)", d.bloco.hash)
            Linha("Bloco anterior", d.bloco.anterior)
            if (d.raiz.isNotBlank()) Linha("Raiz dos registros", d.raiz)
        }
        Text("${d.eventos.size} registro(s)", fontWeight = FontWeight.SemiBold, fontSize = 16.sp, color = Texto)
        d.eventos.forEach { ev ->
            CartaoSuperficie(padding = 14.dp) {
                Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.SpaceBetween, verticalAlignment = Alignment.CenterVertically) {
                    Text(nomeDoEvento(ev.tipo), color = Texto, fontWeight = FontWeight.SemiBold, fontSize = 14.sp)
                    if (ev.valor != null) Text(Valor.mostrar(ev.valor) + " CEDU", color = Nucleo, fontFamily = FontFamily.Monospace, fontSize = 13.sp, fontWeight = FontWeight.SemiBold)
                }
                if (ev.de.isNotBlank()) Text("De: " + curto(ev.de) + if (ev.de == meu) "  (você)" else "", color = Fraco, fontFamily = FontFamily.Monospace, fontSize = 12.sp)
                if (ev.para.isNotBlank()) Text("Para: " + curto(ev.para) + if (ev.para == meu) "  (você)" else "", color = Fraco, fontFamily = FontFamily.Monospace, fontSize = 12.sp)
            }
        }
    }
}

@Composable
internal fun Mensagens(e: Estado) {
    var para by remember { mutableStateOf("") }
    var texto by remember { mutableStateOf("") }
    val coresCampo = OutlinedTextFieldDefaults.colors(
        focusedBorderColor = Marca, unfocusedBorderColor = Borda,
        focusedContainerColor = Fundo.copy(alpha = 0.6f), unfocusedContainerColor = Fundo.copy(alpha = 0.45f),
        focusedLabelColor = MarcaClara, unfocusedLabelColor = Fraco, cursorColor = Nucleo,
        focusedTextColor = Texto, unfocusedTextColor = Texto,
    )
    val destino = para.trim()
    val pronto = Pedido.enderecoValido(destino) && destino != e.carteira?.endereco && texto.isNotBlank() && texto.length <= Chat.MAX_CARACTERES
    Pagina("Mensagens", voltar = { e.aviso = null; e.tela = Tela.INICIO }) {
        CartaoSuperficie {
            Etiqueta("NOVA MENSAGEM")
            OutlinedTextField(
                value = para, onValueChange = { para = it }, label = { Text("Endereço da carteira (CAPS…)") },
                modifier = Modifier.fillMaxWidth().testTag("msg-para"), shape = RoundedCornerShape(12.dp), colors = coresCampo, singleLine = true,
                keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Ascii, autoCorrectEnabled = false),
            )
            OutlinedTextField(
                value = texto, onValueChange = { if (it.length <= Chat.MAX_CARACTERES) texto = it }, label = { Text("Mensagem") },
                modifier = Modifier.fillMaxWidth().heightIn(min = 96.dp).testTag("msg-texto"), shape = RoundedCornerShape(12.dp), colors = coresCampo,
            )
            Botao(if (e.ocupado) "Aguarde…" else "Enviar mensagem", ligado = pronto && !e.ocupado, tag = "msg-enviar") {
                e.aviso = null
                e.mandarMensagem(destino, texto.trim()) { texto = "" }
            }
            if (e.ocupado) LinearProgressIndicator(Modifier.fillMaxWidth().clip(RoundedCornerShape(4.dp)), color = Nucleo, trackColor = Borda)
            Nota("A mensagem é fechada neste aparelho para a carteira de destino e assinada por você. O nó só guarda a caixa fechada. A outra carteira precisa ter aberto as mensagens pelo menos uma vez.")
        }
        Aviso(e.aviso, bom = e.aviso == "Mensagem enviada.")
        Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.SpaceBetween, verticalAlignment = Alignment.CenterVertically) {
            Text("Conversas", fontWeight = FontWeight.SemiBold, fontSize = 16.sp, color = Texto)
            TextButton(onClick = { e.aviso = null; e.lerCaixa() }, enabled = !e.ocupado, modifier = Modifier.testTag("msg-buscar")) { Text("Buscar novas", color = MarcaClara, fontSize = 13.sp) }
        }
        if (e.conversas.isEmpty()) CartaoSuperficie { Nota("Nenhuma mensagem ainda.") }
        e.conversas.asReversed().forEach { m ->
            CartaoSuperficie(padding = 14.dp, destaque = !m.minha) {
                Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.SpaceBetween, verticalAlignment = Alignment.CenterVertically) {
                    Text((if (m.minha) "Para " else "De ") + curto(m.outro), color = if (m.minha) Fraco else MarcaClara, fontFamily = FontFamily.Monospace, fontSize = 12.sp,
                        modifier = Modifier.clickable { para = m.outro })
                    Text(horaIso(m.quando), color = Fraco, fontSize = 11.sp)
                }
                Text(m.texto, color = Texto, fontSize = 14.sp, lineHeight = 20.sp)
                if (!m.minha) Text(
                    if (m.verificado) "Remetente confirmado pela assinatura" else "Remetente NÃO confirmado: não confie em quem diz ter enviado",
                    color = if (m.verificado) Fraco else Vermelho, fontSize = 11.sp,
                )
            }
        }
        Nota("As mensagens abertas ficam guardadas só neste aparelho. Elas são fechadas com a chave de trancar da Capsula, que troca a cada 7 dias, e assinadas com a assinatura da Capsula.")
    }
}
