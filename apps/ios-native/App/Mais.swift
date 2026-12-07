import CapsulaCore
import SwiftUI
import UIKit

// Telas que vieram depois do redesenho: proteção contra print, explorador da
// blockchain e mensagens entre carteiras. Usam as mesmas peças de Telas.swift.

// MARK: sem print

/// Mostra o conteúdo dentro da camada "segura" do iOS (a mesma dos campos de senha):
/// ele aparece na tela, mas sai em branco em print, gravação de tela e espelhamento.
/// O iOS não tem um bloqueio oficial de print; se uma versão futura mudar essa camada,
/// o conteúdo continua aparecendo normalmente (só perde a proteção).
struct SemPrint<Conteudo: View>: View {
    let ligado: Bool
    let conteudo: () -> Conteudo
    @State private var semCamada = false
    @State private var gravando = UIScreen.main.isCaptured

    init(ligado: Bool = true, @ViewBuilder conteudo: @escaping () -> Conteudo) {
        self.ligado = ligado
        self.conteudo = conteudo
    }

    var body: some View {
        if !ligado {
            conteudo()
        } else if gravando {
            // caminho oficial do iOS: com gravação ou espelhamento de tela, as palavras nem são desenhadas
            Aviso(texto: "A tela está sendo gravada ou espelhada. Pare a gravação para ver as palavras.")
                .onReceive(NotificationCenter.default.publisher(for: UIScreen.capturedDidChangeNotification)) { _ in gravando = UIScreen.main.isCaptured }
        } else {
            VStack(alignment: .leading, spacing: 6) {
                if semCamada {
                    conteudo()
                } else {
                    // a cópia escondida só reserva o espaço; a de verdade vai por cima, na camada segura
                    conteudo().hidden().overlay(CamadaSegura(conteudo: conteudo().foregroundColor(Cor.texto)))
                    // saída de emergência: se um iOS novo deixar a camada segura em branco, a pessoa ainda consegue ver as palavras
                    Button("Não está vendo as palavras? Toque aqui.") { semCamada = true }
                        .font(.caption)
                        .foregroundColor(Cor.fraco)
                        .accessibilityIdentifier("ver-sem-camada")
                }
            }
            .onReceive(NotificationCenter.default.publisher(for: UIScreen.capturedDidChangeNotification)) { _ in gravando = UIScreen.main.isCaptured }
        }
    }
}

private struct CamadaSegura<Conteudo: View>: UIViewRepresentable {
    let conteudo: Conteudo

    func makeCoordinator() -> UIHostingController<Conteudo> { UIHostingController(rootView: conteudo) }

    func makeUIView(context: Context) -> UIView {
        let campo = UITextField()
        campo.isSecureTextEntry = true
        campo.isUserInteractionEnabled = false
        let hospede = context.coordinator.view!
        hospede.backgroundColor = .clear
        context.coordinator.overrideUserInterfaceStyle = .dark
        if #available(iOS 16.4, *) { context.coordinator.safeAreaRegions = [] }
        hospede.translatesAutoresizingMaskIntoConstraints = false
        // a camada segura é a primeira subview do campo de senha
        let segura = campo.subviews.first { String(describing: type(of: $0)).contains("Canvas") } ?? campo.subviews.first
        let caixa = UIView()
        caixa.backgroundColor = .clear
        let destino: UIView
        if let segura {
            segura.isUserInteractionEnabled = false
            segura.translatesAutoresizingMaskIntoConstraints = false
            caixa.addSubview(segura)
            NSLayoutConstraint.activate([
                segura.leadingAnchor.constraint(equalTo: caixa.leadingAnchor), segura.trailingAnchor.constraint(equalTo: caixa.trailingAnchor),
                segura.topAnchor.constraint(equalTo: caixa.topAnchor), segura.bottomAnchor.constraint(equalTo: caixa.bottomAnchor),
            ])
            destino = segura
            objc_setAssociatedObject(caixa, &chaveDoCampo, campo, .OBJC_ASSOCIATION_RETAIN)   // o campo precisa continuar vivo
        } else {
            destino = caixa
        }
        destino.addSubview(hospede)
        NSLayoutConstraint.activate([
            hospede.leadingAnchor.constraint(equalTo: destino.leadingAnchor), hospede.trailingAnchor.constraint(equalTo: destino.trailingAnchor),
            hospede.topAnchor.constraint(equalTo: destino.topAnchor), hospede.bottomAnchor.constraint(equalTo: destino.bottomAnchor),
        ])
        return caixa
    }

    func updateUIView(_ uiView: UIView, context: Context) { context.coordinator.rootView = conteudo }
}

private var chaveDoCampo: UInt8 = 0

/// Aparece quando a pessoa tira print com as palavras na tela.
struct AvisoDePrint: View {
    @State private var tirou = false
    var body: some View {
        Group {
            if tirou { Aviso(texto: "Você tirou um print. Se as palavras saíram na imagem, apague a foto. Guarde as 24 palavras só no papel.") }
        }
        .onReceive(NotificationCenter.default.publisher(for: UIApplication.userDidTakeScreenshotNotification)) { _ in tirou = true }
    }
}

// MARK: explorador

private func curtoHash(_ h: String) -> String { h.count > 20 ? "\(h.prefix(10))…\(h.suffix(8))" : h }

private let formatoDeHora: DateFormatter = {
    let f = DateFormatter()
    f.locale = Locale(identifier: "pt_BR")
    f.dateFormat = "dd/MM/yyyy HH:mm:ss"
    return f
}()

private func hora(_ segundos: Double) -> String { segundos <= 0 ? "" : formatoDeHora.string(from: Date(timeIntervalSince1970: segundos)) }

private func horaIso(_ iso: String) -> String {
    let comFracao = ISO8601DateFormatter()
    comFracao.formatOptions = [.withInternetDateTime, .withFractionalSeconds]
    guard let d = ISO8601DateFormatter().date(from: iso) ?? comFracao.date(from: iso) else { return iso }
    return String(formatoDeHora.string(from: d).dropLast(3))
}

/// Nome do evento em português simples. O que não estiver aqui aparece como veio do nó.
func nomeDoEvento(_ tipo: String) -> String {
    switch tipo {
    case "TOKEN_TRANSFER": return "Transferência"
    case "TOKEN_MINT": return "Emissão de moedas"
    case "TOKEN_BURN": return "Taxa queimada"
    case "AIRDROP_GRANTED": return "Moedas de teste entregues"
    case "CONSENSO_CONFIG": return "Configuração da rede"
    default: return tipo
    }
}

private struct Numero: View {
    let titulo: String, valor: String
    var body: some View {
        VStack(spacing: 2) {
            Text(valor).font(.system(size: 22, weight: .bold))
            Text(titulo).font(.caption).foregroundColor(Cor.fraco)
        }
        .frame(maxWidth: .infinity)
    }
}

struct Explorador: View {
    @EnvironmentObject var e: Estado

    var body: some View {
        Pagina(titulo: "Blockchain", voltar: { e.ir(.inicio) }) {
            CartaoSuperficie(destaque: true) {
                HStack {
                    Etiqueta(texto: "REDE DE TESTE DA CEDUCOIN", cor: Cor.nucleo)
                    Spacer()
                    Button("Atualizar") { e.carregarBlocos(doComeco: true) }.font(.footnote.weight(.medium))
                }
                HStack {
                    Numero(titulo: "Blocos", valor: e.resumo.map { "\($0.blocos)" } ?? "—")
                    Numero(titulo: "Registros", valor: e.resumo.map { "\($0.eventos)" } ?? "—")
                    Numero(titulo: "Carteiras", valor: e.resumo.map { "\($0.enderecos)" } ?? "—")
                }
                if let r = e.resumo, r.pendentes > 0 { Nota("\(r.pendentes) registro(s) esperando o próximo bloco.") }
                if e.ocupado { ProgressView().progressViewStyle(.linear).tint(Cor.nucleo) }
            }
            Aviso(texto: e.aviso)
            if e.blocos.isEmpty && !e.ocupado && e.aviso == nil { CartaoSuperficie { Nota("Nenhum bloco ainda.") } }
            ForEach(e.blocos) { b in
                Button(action: { e.abrirBloco(b) }) {
                    HStack(spacing: 12) {
                        Text("#\(b.indice)").font(.system(size: 16, weight: .bold, design: .monospaced)).foregroundColor(Cor.nucleo)
                        VStack(alignment: .leading, spacing: 2) {
                            Text(curtoHash(b.hash)).font(.system(.footnote, design: .monospaced)).foregroundColor(Cor.texto)
                            Text(hora(b.quando)).font(.caption2).foregroundColor(Cor.fraco)
                        }
                        Spacer()
                        Text("\(b.eventos) reg.").font(.caption).foregroundColor(Cor.fraco)
                        Text("›").font(.system(size: 18)).foregroundColor(Cor.marcaClara)
                    }
                    .padding(14)
                    .background(Cor.cartao.opacity(0.88))
                    .overlay(RoundedRectangle(cornerRadius: 14).stroke(Cor.borda.opacity(0.65), lineWidth: 1))
                    .clipShape(RoundedRectangle(cornerRadius: 14))
                }
                .disabled(e.ocupado)
                .accessibilityIdentifier("bloco-\(b.indice)")
            }
            if !e.blocos.isEmpty && e.blocos.count < e.totalDeBlocos {
                Botao(texto: "Carregar mais (\(e.totalDeBlocos - e.blocos.count) restantes)", ligado: !e.ocupado, fraco: true) { e.carregarBlocos(doComeco: false) }
            }
            Nota("Leitura direta do nó. Toque num bloco para ver o que ele registra.")
        }
    }
}

private struct Linha: View {
    let rotulo: String, valor: String
    var body: some View {
        VStack(alignment: .leading, spacing: 1) {
            Text(rotulo).font(.caption2).foregroundColor(Cor.fraco)
            Text(valor).font(.system(.caption, design: .monospaced)).fixedSize(horizontal: false, vertical: true)
        }
    }
}

struct BlocoAberto: View {
    @EnvironmentObject var e: Estado

    var body: some View {
        if let d = e.blocoAberto {
            let meu = e.carteira?.endereco
            Pagina(titulo: "Bloco #\(d.bloco.indice)", voltar: { e.ir(.explorador) }) {
                CartaoSuperficie(destaque: true) {
                    Etiqueta(texto: d.votos > 0 ? "CONFIRMADO POR \(d.votos) VALIDADOR(ES)" : "SEM CERTIFICADO", cor: d.votos > 0 ? Cor.verde : Cor.fraco)
                    Linha(rotulo: "Fechado em", valor: hora(d.bloco.quando))
                    Linha(rotulo: "Identificador (hash)", valor: d.bloco.hash)
                    Linha(rotulo: "Bloco anterior", valor: d.bloco.anterior)
                    if !d.raiz.isEmpty { Linha(rotulo: "Raiz dos registros", valor: d.raiz) }
                }
                Text("\(d.eventos.count) registro(s)").font(.headline)
                ForEach(d.eventos) { ev in
                    CartaoSuperficie(padding: 14) {
                        HStack {
                            Text(nomeDoEvento(ev.tipo)).font(.subheadline.weight(.semibold))
                            Spacer()
                            if let v = ev.valor {
                                Text(Valor.mostrar(v) + " CEDU").font(.system(.footnote, design: .monospaced).weight(.semibold)).foregroundColor(Cor.nucleo)
                            }
                        }
                        if !ev.de.isEmpty { Text("De: " + curto(ev.de) + (ev.de == meu ? "  (você)" : "")).font(.system(.caption, design: .monospaced)).foregroundColor(Cor.fraco) }
                        if !ev.para.isEmpty { Text("Para: " + curto(ev.para) + (ev.para == meu ? "  (você)" : "")).font(.system(.caption, design: .monospaced)).foregroundColor(Cor.fraco) }
                    }
                }
            }
        }
    }
}

// MARK: mensagens

struct Mensagens: View {
    @EnvironmentObject var e: Estado
    @State private var para = ""
    @State private var texto = ""

    private var destino: String { para.trimmingCharacters(in: .whitespacesAndNewlines) }
    private var pronto: Bool {
        Pedido.enderecoValido(destino) && destino != e.carteira?.endereco
            && !texto.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty && texto.count <= Chat.maxCaracteres
    }

    var body: some View {
        Pagina(titulo: "Mensagens", voltar: { e.ir(.inicio) }) {
            CartaoSuperficie {
                Etiqueta(texto: "NOVA MENSAGEM")
                Campo(rotulo: "Endereço da carteira (CAPS…)", texto: $para, id: "msg-para")
                VStack(alignment: .leading, spacing: 6) {
                    Text("Mensagem").font(.footnote).foregroundColor(Cor.fraco)
                    TextEditor(text: $texto)
                        .scrollContentBackground(.hidden)
                        .frame(minHeight: 96)
                        .padding(8)
                        .background(Cor.fundo.opacity(0.55))
                        .overlay(RoundedRectangle(cornerRadius: 12).stroke(Cor.borda, lineWidth: 1))
                        .clipShape(RoundedRectangle(cornerRadius: 12))
                        .accessibilityIdentifier("msg-texto")
                }
                Botao(texto: e.ocupado ? "Aguarde…" : "Enviar mensagem", ligado: pronto && !e.ocupado) {
                    e.mandarMensagem(para: destino, texto: texto.trimmingCharacters(in: .whitespacesAndNewlines)) { texto = "" }
                }
                if e.ocupado { ProgressView().progressViewStyle(.linear).tint(Cor.nucleo) }
                Nota("A mensagem é fechada neste aparelho para a carteira de destino e assinada por você. O nó só guarda a caixa fechada. A outra carteira precisa ter aberto as mensagens pelo menos uma vez.")
            }
            Aviso(texto: e.aviso, bom: e.avisoBom)
            HStack {
                Text("Conversas").font(.headline)
                Spacer()
                Button("Buscar novas") { e.lerCaixa() }.font(.footnote.weight(.medium)).disabled(e.ocupado)
                    .accessibilityIdentifier("msg-buscar")
            }
            if e.conversas.isEmpty { CartaoSuperficie { Nota("Nenhuma mensagem ainda.") } }
            ForEach(e.conversas.reversed()) { m in
                CartaoSuperficie(destaque: !m.minha, padding: 14) {
                    HStack {
                        Button((m.minha ? "Para " : "De ") + curto(m.outro)) { para = m.outro }
                            .font(.system(.caption, design: .monospaced))
                            .foregroundColor(m.minha ? Cor.fraco : Cor.marcaClara)
                        Spacer()
                        Text(horaIso(m.quando)).font(.caption2).foregroundColor(Cor.fraco)
                    }
                    Text(m.texto).font(.subheadline).fixedSize(horizontal: false, vertical: true)
                    if !m.minha {
                        Text(m.verificado ? "Remetente confirmado pela assinatura" : "Remetente NÃO confirmado: não confie em quem diz ter enviado")
                            .font(.caption2).foregroundColor(m.verificado ? Cor.fraco : Cor.vermelho)
                    }
                }
            }
            Nota("As mensagens abertas ficam guardadas só neste aparelho. Elas são fechadas com a chave de trancar da Capsula, que troca a cada 7 dias, e assinadas com a assinatura da Capsula.")
        }
    }
}
