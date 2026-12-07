import CapsulaCore
import CoreImage.CIFilterBuiltins
import CryptoKit
import SwiftUI
import UIKit
import VisionKit

enum Cor {
    static let fundo = Color(red: 0x09 / 255.0, green: 0x10 / 255.0, blue: 0x23 / 255.0)
    static let cartao = Color(red: 0x11 / 255.0, green: 0x1A / 255.0, blue: 0x33 / 255.0)
    static let cartaoElevado = Color(red: 0x16 / 255.0, green: 0x24 / 255.0, blue: 0x47 / 255.0)
    static let borda = Color(red: 0x23 / 255.0, green: 0x34 / 255.0, blue: 0x5F / 255.0)
    static let marca = Color(red: 0x5A / 255.0, green: 0x8B / 255.0, blue: 1.0)
    static let marcaClara = Color(red: 0x76 / 255.0, green: 0xA4 / 255.0, blue: 1.0)
    static let marcaEscura = Color(red: 0x2D / 255.0, green: 0x5B / 255.0, blue: 1.0)
    static let nucleo = Color(red: 0x8C / 255.0, green: 0xE8 / 255.0, blue: 1.0)
    static let texto = Color(red: 0xF0 / 255.0, green: 0xF4 / 255.0, blue: 1.0)
    static let fraco = Color(red: 0x8D / 255.0, green: 0x9B / 255.0, blue: 0xB8 / 255.0)
    static let verde = Color(red: 0x34 / 255.0, green: 0xD3 / 255.0, blue: 0x99 / 255.0)
    static let vermelho = Color(red: 0xF8 / 255.0, green: 0x71 / 255.0, blue: 0x71 / 255.0)
}

struct Raiz: View {
    @EnvironmentObject var e: Estado

    var body: some View {
        ZStack {
            Cor.fundo.ignoresSafeArea()
            Pontos(forte: e.tela == .boasVindas || e.tela == .abrindo || e.tela == .bloqueada, animado: !e.robo).ignoresSafeArea()
            switch e.tela {
            case .abrindo: Abrindo()
            case .bloqueada: Bloqueada()
            case .boasVindas: BoasVindas()
            case .criar: Criar()
            case .importar: Importar()
            case .inicio: Inicio()
            case .enviar: Enviar()
            case .receber: Receber()
            case .ajustes: Ajustes()
            case .explorador: Explorador()
            case .bloco: BlocoAberto()
            case .mensagens: Mensagens()
            }
        }
        .foregroundColor(Cor.texto)
        .tint(Cor.marcaClara)
    }
}

// MARK: marca e peças

/// Emblema vetorial oficial da Capsula: cápsula protetora encapsulando a matriz 3×3
/// de 9 reinos (constelação com núcleo luminoso central).
struct LogoCapsula: View {
    var altura: CGFloat = 88
    var comBrilho: Bool = true

    var body: some View {
        let largura = altura * 0.74
        Canvas { ctx, size in
            let w = size.width
            let h = size.height
            let traco = w * 0.115
            let inset = traco * 0.65
            let capRect = CGRect(x: inset, y: inset, width: w - inset * 2, height: h - inset * 2)
            let capPath = Path(roundedRect: capRect, cornerRadius: capRect.width / 2)

            if comBrilho {
                let haloGrad = Gradient(colors: [Cor.marca.opacity(0.28), .clear])
                ctx.fill(Path(CGRect(origin: .zero, size: size)),
                         with: .radialGradient(haloGrad, center: CGPoint(x: w / 2, y: h / 2), startRadius: 0, endRadius: h * 0.68))
            }

            ctx.fill(capPath, with: .color(Cor.fundo.opacity(0.72)))
            ctx.stroke(
                capPath,
                with: .linearGradient(
                    Gradient(colors: [Cor.marcaClara, Cor.marca, Cor.marcaEscura]),
                    startPoint: CGPoint(x: inset, y: inset),
                    endPoint: CGPoint(x: w - inset, y: h - inset)
                ),
                lineWidth: traco
            )

            let cx = w / 2
            let cy = h / 2
            let passo = capRect.width * 0.235
            let linhaCor = Cor.marca.opacity(0.40)
            let linhaLarg = max(1, w * 0.011)
            for k in -1...1 {
                let d = CGFloat(k) * passo
                var hLinha = Path()
                hLinha.move(to: CGPoint(x: cx - passo, y: cy + d))
                hLinha.addLine(to: CGPoint(x: cx + passo, y: cy + d))
                ctx.stroke(hLinha, with: .color(linhaCor), lineWidth: linhaLarg)

                var vLinha = Path()
                vLinha.move(to: CGPoint(x: cx + d, y: cy - passo))
                vLinha.addLine(to: CGPoint(x: cx + d, y: cy + passo))
                ctx.stroke(vLinha, with: .color(linhaCor), lineWidth: linhaLarg)
            }

            let nucleoGrad = Gradient(colors: [Color(red: 0xDD / 255.0, green: 0xF6 / 255.0, blue: 1.0).opacity(0.72), Cor.marca.opacity(0.20), .clear])
            let nucleoRect = CGRect(x: cx - passo, y: cy - passo, width: passo * 2, height: passo * 2)
            ctx.fill(Path(ellipseIn: nucleoRect),
                     with: .radialGradient(nucleoGrad, center: CGPoint(x: cx, y: cy), startRadius: 0, endRadius: passo * 0.95))

            let tons: [Color] = [
                Color(red: 0x4D / 255.0, green: 0x7C / 255.0, blue: 0xFE / 255.0),
                Color(red: 0x3F / 255.0, green: 0x70 / 255.0, blue: 1.0),
                Color(red: 0x4C / 255.0, green: 0x82 / 255.0, blue: 1.0),
                Color(red: 0x3B / 255.0, green: 0x68 / 255.0, blue: 0xF5 / 255.0),
                Color(red: 0xE6 / 255.0, green: 0xFB / 255.0, blue: 1.0),
                Color(red: 0x8C / 255.0, green: 0xB8 / 255.0, blue: 1.0),
                Color(red: 0x5E / 255.0, green: 0x92 / 255.0, blue: 1.0),
                Color(red: 0x73 / 255.0, green: 0xA3 / 255.0, blue: 1.0),
                Color(red: 0x93 / 255.0, green: 0xC0 / 255.0, blue: 1.0),
            ]
            let rNo = passo * 0.36
            let curva = rNo * 0.32
            for lin in -1...1 {
                for col in -1...1 {
                    let idx = (lin + 1) * 3 + (col + 1)
                    let nx = cx + CGFloat(col) * passo
                    let ny = cy + CGFloat(lin) * passo
                    let r = idx == 4 ? rNo * 1.12 : rNo
                    let c = idx == 4 ? curva * 1.12 : curva
                    var p = Path()
                    p.move(to: CGPoint(x: nx, y: ny - r))
                    p.addCurve(to: CGPoint(x: nx + r, y: ny), control1: CGPoint(x: nx + c, y: ny - c), control2: CGPoint(x: nx + c, y: ny - c))
                    p.addCurve(to: CGPoint(x: nx, y: ny + r), control1: CGPoint(x: nx + c, y: ny + c), control2: CGPoint(x: nx + c, y: ny + c))
                    p.addCurve(to: CGPoint(x: nx - r, y: ny), control1: CGPoint(x: nx - c, y: ny + c), control2: CGPoint(x: nx - c, y: ny + c))
                    p.addCurve(to: CGPoint(x: nx, y: ny - r), control1: CGPoint(x: nx - c, y: ny - c), control2: CGPoint(x: nx - c, y: ny - c))
                    p.closeSubpath()
                    ctx.fill(p, with: .color(tons[idx]))
                }
            }
        }
        .frame(width: largura, height: altura)
        .accessibilityHidden(true)
    }
}

struct CartaoSuperficie<Conteudo: View>: View {
    var destaque = false
    var padding: CGFloat = 16
    @ViewBuilder var conteudo: () -> Conteudo

    var body: some View {
        VStack(alignment: .leading, spacing: 10) {
            conteudo()
        }
        .frame(maxWidth: .infinity, alignment: .leading)
        .padding(padding)
        .background(
            LinearGradient(
                colors: destaque
                    ? [Cor.cartaoElevado, Color(red: 0x0E / 255.0, green: 0x17 / 255.0, blue: 0x30 / 255.0)]
                    : [Cor.cartao.opacity(0.92), Color(red: 0x0D / 255.0, green: 0x15 / 255.0, blue: 0x2C / 255.0).opacity(0.92)],
                startPoint: .topLeading,
                endPoint: .bottomTrailing
            )
        )
        .overlay(
            RoundedRectangle(cornerRadius: 18)
                .stroke(destaque ? Cor.marca.opacity(0.35) : Cor.borda.opacity(0.7), lineWidth: 1)
        )
        .clipShape(RoundedRectangle(cornerRadius: 18))
    }
}

struct Etiqueta: View {
    let texto: String
    var cor: Color = Cor.marcaClara

    var body: some View {
        Text(texto)
            .font(.system(size: 11, weight: .semibold))
            .tracking(0.8)
            .foregroundColor(cor)
            .padding(.horizontal, 10)
            .padding(.vertical, 4)
            .background(cor.opacity(0.12))
            .overlay(Capsule().stroke(cor.opacity(0.28), lineWidth: 1))
            .clipShape(Capsule())
    }
}

struct Pagina<Conteudo: View>: View {
    let titulo: String
    var voltar: (() -> Void)?
    @ViewBuilder var conteudo: () -> Conteudo

    var body: some View {
        ScrollView {
            VStack(alignment: .leading, spacing: 12) {
                HStack(spacing: 10) {
                    if let voltar {
                        Button(action: voltar) {
                            Text("‹ Voltar")
                                .font(.system(size: 13, weight: .medium))
                                .foregroundColor(Cor.texto)
                                .padding(.horizontal, 12)
                                .padding(.vertical, 6)
                                .background(Cor.cartao.opacity(0.8))
                                .overlay(RoundedRectangle(cornerRadius: 10).stroke(Cor.borda, lineWidth: 1))
                                .clipShape(RoundedRectangle(cornerRadius: 10))
                        }
                        .accessibilityIdentifier("voltar")
                    }
                    Text(titulo).font(.title3.bold())
                    Spacer()
                }
                Rectangle().fill(Cor.borda.opacity(0.45)).frame(height: 1)
                conteudo()
            }
            .padding(.horizontal, 20)
            .padding(.vertical, 16)
        }
    }
}

struct Botao: View {
    let texto: String
    var ligado = true
    var fraco = false
    let aoTocar: () -> Void

    var body: some View {
        Button(action: aoTocar) {
            Text(texto)
                .fontWeight(.semibold)
                .frame(maxWidth: .infinity, minHeight: 50)
                .foregroundColor(fraco ? (ligado ? Cor.marcaClara : Cor.fraco.opacity(0.5)) : (ligado ? .white : Cor.fraco.opacity(0.55)))
                .background(
                    Group {
                        if fraco {
                            Cor.cartao.opacity(0.55)
                        } else if ligado {
                            LinearGradient(colors: [Cor.marca, Cor.marcaEscura], startPoint: .leading, endPoint: .trailing)
                        } else {
                            Cor.cartaoElevado.opacity(0.55)
                        }
                    }
                )
                .overlay(
                    RoundedRectangle(cornerRadius: 14)
                        .stroke(fraco ? (ligado ? Cor.marca.opacity(0.38) : Cor.borda.opacity(0.4)) : Color.clear, lineWidth: 1)
                )
                .clipShape(RoundedRectangle(cornerRadius: 14))
        }
        .disabled(!ligado)
        .accessibilityIdentifier(texto)
    }
}

struct Nota: View {
    let texto: String
    init(_ texto: String) { self.texto = texto }
    var body: some View {
        Text(texto).font(.footnote).foregroundColor(Cor.fraco).fixedSize(horizontal: false, vertical: true)
    }
}

struct Aviso: View {
    let texto: String?
    var bom = false
    var body: some View {
        if let texto, !texto.isEmpty {
            let cor = bom ? Cor.verde : Cor.vermelho
            Text(texto)
                .font(.footnote)
                .foregroundColor(cor)
                .fixedSize(horizontal: false, vertical: true)
                .frame(maxWidth: .infinity, alignment: .leading)
                .padding(.horizontal, 12)
                .padding(.vertical, 10)
                .background(cor.opacity(0.10))
                .overlay(RoundedRectangle(cornerRadius: 12).stroke(cor.opacity(0.30), lineWidth: 1))
                .clipShape(RoundedRectangle(cornerRadius: 12))
                .accessibilityIdentifier("aviso")
        }
    }
}

func curto(_ endereco: String) -> String {
    endereco.count > 24 ? "\(endereco.prefix(10))…\(endereco.suffix(6))" : endereco
}

/// As 24 palavras na ordem, em 3 colunas (cabe na tela sem rolar). Com `numeros`, mostra o número de cada uma embaixo.
struct GradeDePalavras: View {
    let palavras: [String]
    var numeros: [Int]?

    var body: some View {
        LazyVGrid(columns: Array(repeating: GridItem(.flexible(), spacing: 6), count: 3), spacing: 5) {
            ForEach(palavras.indices, id: \.self) { i in
                HStack(spacing: 4) {
                    Text("\(i + 1)")
                        .font(.system(size: 10, weight: .medium))
                        .foregroundColor(Cor.marcaClara.opacity(0.75))
                        .frame(width: 17, alignment: .leading)
                    VStack(alignment: .leading, spacing: 1) {
                        Text(palavras[i])
                            .font(.system(size: 14, weight: .semibold, design: .monospaced))
                            .lineLimit(1).minimumScaleFactor(0.6)
                        if let numeros, i < numeros.count {
                            Text("\(numeros[i])").font(.system(size: 11, design: .monospaced)).foregroundColor(Cor.fraco)
                        }
                    }
                    Spacer(minLength: 0)
                }
                .padding(.vertical, 6).padding(.horizontal, 7)
                .background(Cor.cartao.opacity(0.92))
                .overlay(RoundedRectangle(cornerRadius: 9).stroke(Cor.borda.opacity(0.75), lineWidth: 1))
                .clipShape(RoundedRectangle(cornerRadius: 9))
            }
        }
    }
}

// MARK: telas

/// Sessão fechada: a carteira está guardada no Keychain e só abre com o Face ID, o Touch ID ou o código do iPhone.
struct Bloqueada: View {
    @EnvironmentObject var e: Estado

    var body: some View {
        VStack(spacing: 14) {
            LogoCapsula(altura: 88, comBrilho: true)
            Text("Carteira bloqueada").font(.title3.weight(.semibold)).foregroundStyle(Cor.texto)
            Nota("Sua carteira está guardada cifrada neste iPhone. Abra com o Face ID, o Touch ID ou o código do aparelho.")
            Aviso(texto: e.aviso)
            Botao(texto: "Desbloquear") { e.pedirDesbloqueio() }
        }
        .padding(28)
        .frame(maxWidth: .infinity, maxHeight: .infinity)
        .onAppear { e.pedirDesbloqueio() }
    }
}

struct Abrindo: View {
    var body: some View {
        VStack(spacing: 14) {
            LogoCapsula(altura: 88, comBrilho: true)
            ProgressView()
                .tint(Cor.marcaClara)
                .padding(.top, 6)
            Text("Abrindo a carteira…").font(.headline)
            Nota("Calculando as árvores da chave neste aparelho.")
        }
        .padding(28)
    }
}

struct BoasVindas: View {
    @EnvironmentObject var e: Estado
    var body: some View {
        ScrollView {
            VStack(spacing: 12) {
                Spacer(minLength: 28)
                LogoCapsula(altura: 96, comBrilho: true)
                    .padding(.bottom, 4)
                Text("Capsula").font(.system(size: 38, weight: .bold))
                Text("Carteira de CEDUCOIN").font(.subheadline).foregroundColor(Cor.fraco)
                Etiqueta(texto: "PÓS-QUÂNTICA · SLH-DSA", cor: Cor.nucleo)
                    .padding(.top, 2)
                Spacer().frame(height: 18)
                Botao(texto: "Criar carteira nova") { e.ir(.criar) }
                Botao(texto: "Já tenho minhas 24 palavras", fraco: true) { e.ir(.importar) }
                Aviso(texto: e.aviso)
                CartaoSuperficie(padding: 14) {
                    Nota("Capsula é um modelo de criptografia pós-quântica. Foi desenhado para resistir aos ataques de Shor e de Grover, que ameaçam o RSA e a curva elíptica. A CEDUCOIN é a moeda que roda sobre ele.")
                    Rectangle().fill(Cor.borda.opacity(0.45)).frame(height: 1)
                    Nota("Neste app, a sua carteira é uma tríade: das 24 palavras saem três pontas, de cada lado nasce uma árvore de assinatura e as três se encontram no centro, que é o seu endereço. Cada envio é assinado só com a função de hash SHAKE-256, sem curva elíptica, e as mensagens são fechadas com a chave do Mapa dos 9 Reinos.")
                    Rectangle().fill(Cor.borda.opacity(0.45)).frame(height: 1)
                    Nota("Sua chave nasce de 24 palavras e fica só neste aparelho. Versão beta, na rede de teste da CEDUCOIN.")
                }
                .padding(.top, 6)
                Spacer(minLength: 16)
            }
            .padding(24)
        }
    }
}

struct Criar: View {
    @EnvironmentObject var e: Estado
    // Dois passos (decisão do Carlos): primeiro a pessoa escolhe com ou sem foto,
    // e só depois as 24 palavras aparecem. Assim nunca existem duas listas na tela.
    @State private var frase = ""
    @State private var comNumeros = false
    @State private var anotei = false
    @State private var comFoto = false
    @State private var abrirCamera = false

    var body: some View {
        Group {
            if frase.isEmpty { escolha } else { palavras }
        }
        .fullScreenCover(isPresented: $abrirCamera) {
            Camera { imagem in
                abrirCamera = false
                guard let imagem, let resumo = resumoDosPixels(imagem) else { return }
                frase = e.novaFrase(resumoDaFoto: resumo)
                comFoto = true
            }
            .ignoresSafeArea()
        }
    }

    private var escolha: some View {
        Pagina(titulo: "Criar carteira", voltar: { e.ir(.boasVindas) }) {
            CartaoSuperficie(destaque: true) {
                Etiqueta(texto: "ENTROPIA LOCAL")
                Nota("O app vai sortear as 24 palavras da sua carteira. Antes, se quiser, tire uma foto de qualquer coisa: o ruído da câmera é misturado ao sorteio do aparelho.")
                Nota("A foto é opcional, não é guardada e não serve para recuperar a carteira. O que recupera são só as 24 palavras.")
            }
            if UIImagePickerController.isSourceTypeAvailable(.camera) {
                Botao(texto: "Tirar uma foto e gerar as palavras") { abrirCamera = true }
            }
            Botao(texto: "Gerar sem foto", fraco: true) { frase = e.novaFrase(); comFoto = false }
        }
    }

    private var palavras: some View {
        Pagina(titulo: "Suas 24 palavras", voltar: { frase = ""; anotei = false }) {
            Nota("Anote as 24 palavras no papel, na ordem. Quem tiver as palavras tem as moedas, e sem elas não dá para recuperar.")
            if let numeros = try? Frase.numeros(frase) {
                SemPrint(ligado: !e.robo) {
                    GradeDePalavras(palavras: frase.split(separator: " ").map(String.init), numeros: comNumeros ? numeros : nil)
                }
            }
            AvisoDePrint()
            Botao(texto: "Imprimir o QR", fraco: true) { imprimirQr(frase) }
            Nota((comFoto ? "Foto misturada no sorteio e descartada. " : "") + "O QR sai só em papel. Voltar descarta estas palavras.")
            Button(comNumeros ? "Esconder os números" : "Mostrar também em números (opcional)") { comNumeros.toggle() }
                .font(.footnote.weight(.medium))
            Toggle("Anotei as 24 palavras na ordem", isOn: $anotei)
                .font(.subheadline)
                .padding(.horizontal, 12)
                .padding(.vertical, 10)
                .background(Cor.cartao.opacity(0.7))
                .overlay(RoundedRectangle(cornerRadius: 12).stroke(anotei ? Cor.verde.opacity(0.45) : Cor.borda.opacity(0.6), lineWidth: 1))
                .clipShape(RoundedRectangle(cornerRadius: 12))
                .accessibilityIdentifier("anotei")
            Botao(texto: "Criar carteira", ligado: anotei) { e.abrir(frase: frase, nova: true, importada: false) }
        }
    }
}

/// SHA-256 dos pixels da foto (ou do arquivo da imagem, se os pixels não estiverem à mão).
func resumoDosPixels(_ imagem: UIImage) -> [UInt8]? {
    if let dados = imagem.cgImage?.dataProvider?.data as Data? { return Array(SHA256.hash(data: dados)) }
    if let dados = imagem.jpegData(compressionQuality: 1) { return Array(SHA256.hash(data: dados)) }
    return nil
}

/// Câmera do sistema. A foto vem na hora, só na memória: não é salva na galeria nem enviada.
struct Camera: UIViewControllerRepresentable {
    let aoTerminar: (UIImage?) -> Void

    func makeCoordinator() -> Coordenador { Coordenador(aoTerminar) }

    func makeUIViewController(context: Context) -> UIImagePickerController {
        let c = UIImagePickerController()
        c.sourceType = .camera
        c.delegate = context.coordinator
        return c
    }

    func updateUIViewController(_ c: UIImagePickerController, context: Context) {}

    final class Coordenador: NSObject, UIImagePickerControllerDelegate, UINavigationControllerDelegate {
        let aoTerminar: (UIImage?) -> Void
        init(_ f: @escaping (UIImage?) -> Void) { aoTerminar = f }

        func imagePickerController(_ picker: UIImagePickerController, didFinishPickingMediaWithInfo info: [UIImagePickerController.InfoKey: Any]) {
            aoTerminar(info[.originalImage] as? UIImage)
        }

        func imagePickerControllerDidCancel(_ picker: UIImagePickerController) { aoTerminar(nil) }
    }
}

/// Entrada em blocos: 24 caixinhas numeradas. Não pula sozinho nem marca erro por
/// caixa (decisão do Carlos): a conferência é uma só, no fim. Colar a lista inteira
/// numa caixa espalha pelas seguintes.
struct Importar: View {
    @EnvironmentObject var e: Estado
    @State private var caixas = [String](repeating: "", count: 24)
    @State private var comPalavras = true
    @FocusState private var foco: Int?
    @State private var lendoQr = false

    private static let separadores: Set<Character> = [" ", "\n", "\t", ",", ";"]

    private func limpa(_ v: String) -> String {
        comPalavras ? String(v.lowercased().filter { $0 >= "a" && $0 <= "z" }.prefix(8))
                    : String(v.filter { $0 >= "0" && $0 <= "9" }.prefix(4))
    }

    private func mudou(_ i: Int, _ bruto: String) {
        e.aviso = nil
        let pedacos = bruto.split(whereSeparator: { Importar.separadores.contains($0) }).map(String.init)
        if pedacos.count > 1 || (bruto.last.map { Importar.separadores.contains($0) } ?? false) {
            // colou vários, ou apertou espaço: espalha e segue para a próxima caixa
            for (k, t) in pedacos.enumerated() where i + k < 24 { caixas[i + k] = limpa(t) }
            foco = min(i + max(pedacos.count, 1), 23)
            return
        }
        // sem pulo automático: a pessoa toca na próxima caixa (ou usa o "Próximo" do teclado)
        caixas[i] = limpa(bruto)
    }

    private func caixa(_ i: Int) -> some View {
        let preenchida = !caixas[i].isEmpty
        return HStack(spacing: 4) {
            Text("\(i + 1)")
                .font(.system(size: 10, weight: .medium))
                .foregroundColor(preenchida ? Cor.marcaClara : Cor.fraco)
                .frame(width: 17, alignment: .leading)
            TextField("", text: Binding(get: { caixas[i] }, set: { mudou(i, $0) }))
                .keyboardType(comPalavras ? .asciiCapable : .numberPad)
                .autocorrectionDisabled()
                .textInputAutocapitalization(.never)
                .font(.system(size: 14, weight: .semibold, design: .monospaced))
                .focused($foco, equals: i)
                .submitLabel(i < 23 ? .next : .done)
                .onSubmit { if i < 23 { foco = i + 1 } }
                .accessibilityIdentifier("n\(i + 1)")
        }
        .padding(.vertical, 8).padding(.horizontal, 7)
        .background(Cor.cartao.opacity(0.92))
        .overlay(RoundedRectangle(cornerRadius: 9).stroke(preenchida ? Cor.marca.opacity(0.38) : Cor.borda.opacity(0.7), lineWidth: 1))
        .clipShape(RoundedRectangle(cornerRadius: 9))
    }

    var body: some View {
        let cheias = caixas.filter { !$0.isEmpty }
        let doze = cheias.count == 12 && caixas.prefix(12).allSatisfy { !$0.isEmpty }
        // nenhuma caixa avisa erro sozinha: a conferência é uma só, no fim, ao tocar em Entrar
        let pronta = cheias.count == 24 || doze
        Pagina(titulo: comPalavras ? "Entrar com as 24 palavras" : "Entrar com os 24 números", voltar: { e.ir(.boasVindas) }) {
            Nota(comPalavras ? "Digite cada palavra em inglês na sua caixa, na ordem. Carteira antiga de 12 palavras: preencha só as 12 primeiras."
                             : "Digite cada número na sua caixa, na ordem. A conferência é feita no fim, quando você tocar em Entrar.")
            LazyVGrid(columns: Array(repeating: GridItem(.flexible(), spacing: 6), count: comPalavras ? 3 : 4), spacing: 5) {
                ForEach(0..<24, id: \.self) { i in caixa(i) }
            }
            if DataScannerViewController.isSupported && DataScannerViewController.isAvailable {
                Botao(texto: "Ler o QR impresso", fraco: true) { lendoQr = true }
            }
            HStack {
                Text("\(cheias.count) de 24").font(.footnote.weight(.semibold)).foregroundColor(pronta ? Cor.verde : Cor.fraco)
                Spacer()
                if pronta { Etiqueta(texto: "Pronto para entrar", cor: Cor.verde) }
            }
            Aviso(texto: e.aviso)
            Botao(texto: "Entrar", ligado: pronta) { e.importar(cheias) }
            Button(comPalavras ? "Prefiro digitar os números (opcional)" : "Digitar as palavras") {
                comPalavras.toggle()
                caixas = [String](repeating: "", count: 24)
                e.aviso = nil
            }
            .font(.footnote.weight(.medium))
            .accessibilityIdentifier("trocar")
        }
        .fullScreenCover(isPresented: $lendoQr) {
            LeitorDeQr { texto in
                lendoQr = false
                guard let texto else { return }
                do {
                    let ps = try Frase.deQr(texto).split(separator: " ").map(String.init)
                    comPalavras = true
                    caixas = (0..<24).map { $0 < ps.count ? ps[$0] : "" }
                    e.aviso = nil
                } catch {
                    e.recusar(error)
                }
            }
            .ignoresSafeArea()
        }
        .toolbar {
            ToolbarItemGroup(placement: .keyboard) {
                Spacer()
                Button("Próximo") { foco = min((foco ?? -1) + 1, 23) }
            }
        }
    }
}

struct Inicio: View {
    @EnvironmentObject var e: Estado

    private static let data: DateFormatter = {
        let f = DateFormatter()
        f.locale = Locale(identifier: "pt_BR")
        f.dateFormat = "dd/MM/yyyy HH:mm"
        return f
    }()

    var body: some View {
        ScrollView {
            VStack(alignment: .leading, spacing: 16) {
                // Barra superior com a marca Capsula
                HStack(spacing: 10) {
                    LogoCapsula(altura: 30, comBrilho: false)
                    Text("Capsula").font(.title3.bold())
                    Spacer()
                    Button("Atualizar") { e.atualizar() }
                        .font(.footnote.weight(.medium))
                    Button(action: { e.ir(.ajustes) }) {
                        Text("Ajustes")
                            .font(.footnote.weight(.medium))
                            .foregroundColor(Cor.texto)
                            .padding(.horizontal, 12)
                            .padding(.vertical, 6)
                            .background(Cor.cartao.opacity(0.75))
                            .overlay(RoundedRectangle(cornerRadius: 10).stroke(Cor.borda, lineWidth: 1))
                            .clipShape(RoundedRectangle(cornerRadius: 10))
                    }
                    .accessibilityIdentifier("Ajustes")
                }

                // Cartão principal do saldo (Cofre Capsula)
                CartaoSuperficie(destaque: true, padding: 20) {
                    HStack {
                        Text("Saldo disponível").font(.footnote.weight(.medium)).foregroundColor(Cor.fraco)
                        Spacer()
                        Etiqueta(texto: "CEDUCOIN", cor: Cor.nucleo)
                    }
                    HStack(alignment: .lastTextBaseline, spacing: 6) {
                        Text(e.saldo.map { Valor.mostrar($0) } ?? "—")
                            .font(.system(size: 36, weight: .bold))
                            .accessibilityIdentifier("saldo")
                        Text("CEDU").font(.subheadline.weight(.semibold)).foregroundColor(Cor.marcaClara)
                    }
                    if e.preso > 0 {
                        Nota("\(Valor.mostrar(e.preso)) CEDU bloqueados" + (e.diasPreso > 0 ? " por mais \(e.diasPreso) dia(s)" : "") + ". Ainda não dá para enviar essa parte.")
                    }
                    Text(curto(e.carteira?.endereco ?? ""))
                        .font(.system(.footnote, design: .monospaced))
                        .foregroundColor(Cor.fraco)
                        .frame(maxWidth: .infinity, alignment: .leading)
                        .padding(.horizontal, 12)
                        .padding(.vertical, 8)
                        .background(Cor.fundo.opacity(0.55))
                        .overlay(RoundedRectangle(cornerRadius: 10).stroke(Cor.borda.opacity(0.65), lineWidth: 1))
                        .clipShape(RoundedRectangle(cornerRadius: 10))
                    if e.ocupado { ProgressView().progressViewStyle(.linear).tint(Cor.nucleo) }
                }

                // Moedas que ficaram no endereço de antes da tríade
                if e.antigoLivre > 0 || e.antigoPreso > 0 {
                    CartaoSuperficie {
                        Etiqueta(texto: "ENDEREÇO ANTIGO", cor: Cor.nucleo)
                        Nota("Esta versão passou a sua carteira para a tríade e o endereço mudou. As mesmas 24 palavras continuam abrindo o endereço antigo.")
                        if e.antigoLivre > 0 {
                            Text("\(Valor.mostrar(e.antigoLivre)) CEDU para trazer").font(.subheadline.weight(.semibold)).foregroundColor(Cor.texto)
                            Botao(texto: "Trazer para o endereço novo", ligado: !e.ocupado) { e.trazerSaldoAntigo() }
                            Nota("A rede cobra 0,02 CEDU de taxa por esse envio.")
                        } else {
                            Nota("\(Valor.mostrar(e.antigoPreso)) CEDU ainda estão bloqueados lá. Quando a rede liberar, o botão de trazer aparece aqui.")
                        }
                    }
                }

                HStack(spacing: 12) {
                    Botao(texto: "Enviar") { e.ir(.enviar) }
                    Botao(texto: "Receber", fraco: true) { e.ir(.receber) }
                }
                HStack(spacing: 12) {
                    Botao(texto: "Mensagens", fraco: true) { e.abrirMensagens() }
                    Botao(texto: "Blockchain", fraco: true) { e.abrirExplorador() }
                }
                Aviso(texto: e.aviso, bom: e.avisoBom)

                HStack {
                    Text("Histórico").font(.headline)
                    Spacer()
                    if !e.historico.isEmpty {
                        Text("\(e.historico.count) registro(s)").font(.caption).foregroundColor(Cor.fraco)
                    }
                }
                if e.historico.isEmpty {
                    CartaoSuperficie(padding: 18) {
                        Nota("Nenhuma movimentação ainda.")
                    }
                }
                ForEach(e.historico) { m in
                    let corSelo = m.recebido ? Cor.verde : Cor.marcaClara
                    HStack(spacing: 12) {
                        ZStack {
                            Circle()
                                .fill(corSelo.opacity(0.14))
                                .overlay(Circle().stroke(corSelo.opacity(0.32), lineWidth: 1))
                                .frame(width: 36, height: 36)
                            Text(m.recebido ? "↓" : "↑")
                                .font(.system(size: 16, weight: .bold))
                                .foregroundColor(corSelo)
                        }
                        VStack(alignment: .leading, spacing: 2) {
                            Text(m.recebido ? "Recebido" : "Enviado").font(.subheadline.weight(.semibold))
                            Text(curto(m.outro)).font(.system(.caption, design: .monospaced)).foregroundColor(Cor.fraco)
                            if m.quando > 0 {
                                Text(Inicio.data.string(from: Date(timeIntervalSince1970: m.quando))).font(.caption2).foregroundColor(Cor.fraco.opacity(0.8))
                            }
                        }
                        Spacer()
                        Text((m.recebido ? "+" : "−") + Valor.mostrar(m.valor))
                            .font(.system(.subheadline, design: .monospaced).weight(.semibold))
                            .foregroundColor(m.recebido ? Cor.verde : Cor.texto)
                    }
                    .padding(14)
                    .background(Cor.cartao.opacity(0.88))
                    .overlay(RoundedRectangle(cornerRadius: 14).stroke(Cor.borda.opacity(0.65), lineWidth: 1))
                    .clipShape(RoundedRectangle(cornerRadius: 14))
                }
            }
            .padding(20)
        }
    }
}

struct Campo: View {
    let rotulo: String
    @Binding var texto: String
    var teclado: UIKeyboardType = .asciiCapable
    var errado = false
    let id: String

    var body: some View {
        VStack(alignment: .leading, spacing: 6) {
            Text(rotulo).font(.footnote).foregroundColor(Cor.fraco)
            TextField("", text: $texto)
                .keyboardType(teclado)
                .autocorrectionDisabled()
                .textInputAutocapitalization(.never)
                .font(.system(.body, design: .monospaced))
                .padding(12)
                .background(Cor.fundo.opacity(0.55))
                .overlay(RoundedRectangle(cornerRadius: 12).stroke(errado ? Cor.vermelho : Cor.borda, lineWidth: 1))
                .clipShape(RoundedRectangle(cornerRadius: 12))
                .accessibilityIdentifier(id)
        }
    }
}

struct Enviar: View {
    @EnvironmentObject var e: Estado
    @State private var para = ""
    @State private var valor = ""
    @State private var confirmar = false

    var body: some View {
        let destino = para.trimmingCharacters(in: .whitespacesAndNewlines)
        let micro = Valor.paraMicro(valor)
        let meu = e.carteira?.endereco
        let pode = !e.ocupado && Pedido.enderecoValido(destino) && micro != nil && destino != meu
        Pagina(titulo: "Enviar", voltar: { e.ir(.inicio) }) {
            CartaoSuperficie(destaque: true) {
                Campo(rotulo: "Endereço de destino (CAPS…)", texto: $para, errado: !destino.isEmpty && !Pedido.enderecoValido(destino), id: "destino")
                Campo(rotulo: "Quanto (CEDU)", texto: $valor, teclado: .decimalPad, id: "valor")
                if let s = e.saldo { Nota("Disponível: \(Valor.mostrar(s)) CEDU. O nó cobra uma pequena taxa por envio.") }
            }
            if destino == meu { Aviso(texto: "Esse é o seu próprio endereço.") }
            Aviso(texto: e.aviso, bom: e.avisoBom)
            Botao(texto: e.ocupado ? "Assinando e enviando…" : "Continuar", ligado: pode) { confirmar = true }
            CartaoSuperficie(padding: 14) {
                Nota("Cada envio leva duas assinaturas Capsula, feitas neste aparelho. A carteira não tem limite de envios.")
            }
        }
        .alert("Confirmar envio", isPresented: $confirmar) {
            Button("Cancelar", role: .cancel) {}
            Button("Enviar") { if let micro { e.enviar(para: destino, micro: micro) } }
        } message: {
            Text("Enviar \(Valor.decimal(micro ?? 0).replacingOccurrences(of: ".", with: ",")) CEDU para\n\(destino)?\n\nNão dá para desfazer.")
        }
    }
}

/// Manda para a impressora uma folha com o QR da carteira. É a única saída
/// das palavras além da tela: o app não salva a imagem.
func imprimirQr(_ frase: String) {
    guard let texto = try? Frase.paraQr(frase), let codigo = qr(texto) else { return }
    let folha = CGRect(x: 0, y: 0, width: 595, height: 842)          // A4 em pontos
    let imagem = UIGraphicsImageRenderer(bounds: folha).image { ctx in
        UIColor.white.setFill()
        ctx.fill(folha)
        let centro = NSMutableParagraphStyle()
        centro.alignment = .center
        ("Carteira Capsula" as NSString).draw(in: CGRect(x: 0, y: 60, width: 595, height: 40),
            withAttributes: [.font: UIFont.boldSystemFont(ofSize: 28), .paragraphStyle: centro, .foregroundColor: UIColor.black])
        codigo.draw(in: CGRect(x: 87, y: 120, width: 420, height: 420))
        let aviso = "Este código é a carteira inteira: quem ler leva as moedas.\nGuarde o papel como dinheiro. Não fotografe e não envie.\nPara entrar: app Capsula > Já tenho minhas 24 palavras > Ler o QR impresso."
        (aviso as NSString).draw(in: CGRect(x: 40, y: 580, width: 515, height: 120),
            withAttributes: [.font: UIFont.systemFont(ofSize: 14), .paragraphStyle: centro, .foregroundColor: UIColor.black])
    }
    let info = UIPrintInfo(dictionary: nil)
    info.jobName = "Carteira Capsula"
    info.outputType = .grayscale
    let impressao = UIPrintInteractionController.shared
    impressao.printInfo = info
    impressao.printingItem = imagem
    impressao.present(animated: true, completionHandler: nil)
}

/// Leitor de QR do sistema (VisionKit). Devolve o texto lido, ou nil se a pessoa fechou.
struct LeitorDeQr: UIViewControllerRepresentable {
    let aoLer: (String?) -> Void

    func makeCoordinator() -> Coordenador { Coordenador(aoLer) }

    func makeUIViewController(context: Context) -> UINavigationController {
        let leitor = DataScannerViewController(recognizedDataTypes: [.barcode(symbologies: [.qr])],
                                               qualityLevel: .balanced, recognizesMultipleItems: false,
                                               isHighlightingEnabled: true)
        leitor.delegate = context.coordinator
        leitor.navigationItem.title = "Aponte para o QR impresso"
        leitor.navigationItem.leftBarButtonItem = UIBarButtonItem(barButtonSystemItem: .cancel, target: context.coordinator,
                                                                  action: #selector(Coordenador.fechar))
        try? leitor.startScanning()
        return UINavigationController(rootViewController: leitor)
    }

    func updateUIViewController(_ c: UINavigationController, context: Context) {}

    final class Coordenador: NSObject, DataScannerViewControllerDelegate {
        let aoLer: (String?) -> Void
        private var feito = false
        init(_ f: @escaping (String?) -> Void) { aoLer = f }

        @objc func fechar() { if !feito { feito = true; aoLer(nil) } }

        func dataScanner(_ dataScanner: DataScannerViewController, didAdd addedItems: [RecognizedItem], allItems: [RecognizedItem]) {
            for item in addedItems {
                if case .barcode(let codigo) = item, let texto = codigo.payloadStringValue, !feito {
                    feito = true
                    dataScanner.stopScanning()
                    aoLer(texto)
                    return
                }
            }
        }
    }
}

func qr(_ texto: String) -> UIImage? {
    let filtro = CIFilter.qrCodeGenerator()
    filtro.message = Data(texto.utf8)
    filtro.correctionLevel = "M"
    guard let saida = filtro.outputImage?.transformed(by: CGAffineTransform(scaleX: 12, y: 12)),
          let cg = CIContext().createCGImage(saida, from: saida.extent) else { return nil }
    return UIImage(cgImage: cg)
}

struct Receber: View {
    @EnvironmentObject var e: Estado
    @State private var copiado = false

    var body: some View {
        let endereco = e.carteira?.endereco ?? ""
        Pagina(titulo: "Receber", voltar: { e.ir(.inicio) }) {
            Nota("Mostre este código ou passe o endereço para quem vai enviar.")
            CartaoSuperficie(destaque: true, padding: 18) {
                if let img = qr(endereco) {
                    Image(uiImage: img).interpolation(.none).resizable().scaledToFit()
                        .padding(14).background(Color.white).clipShape(RoundedRectangle(cornerRadius: 16))
                        .accessibilityLabel("QR do endereço")
                }
                Text(endereco).font(.system(.footnote, design: .monospaced)).multilineTextAlignment(.center)
                    .frame(maxWidth: .infinity)
                    .padding(.horizontal, 12).padding(.vertical, 10)
                    .background(Cor.fundo.opacity(0.6))
                    .overlay(RoundedRectangle(cornerRadius: 10).stroke(Cor.borda.opacity(0.7), lineWidth: 1))
                    .clipShape(RoundedRectangle(cornerRadius: 10))
                    .textSelection(.enabled)
                    .accessibilityIdentifier("endereco")
            }
            Botao(texto: copiado ? "Copiado" : "Copiar endereço") {
                UIPasteboard.general.string = endereco
                copiado = true
            }
        }
    }
}

struct Ajustes: View {
    @EnvironmentObject var e: Estado
    @State private var no = ""
    @State private var verNumeros = false
    @State private var sair = false

    var body: some View {
        Pagina(titulo: "Ajustes", voltar: { e.ir(.inicio) }) {
            CartaoSuperficie {
                Etiqueta(texto: "CONEXÃO COM A REDE")
                Campo(rotulo: "Endereço do nó (https://…)", texto: $no, teclado: .URL, id: "no")
                Botao(texto: "Salvar endereço do nó", ligado: no.trimmingCharacters(in: .whitespaces) != e.no) { e.salvarNo(no) }
                Nota("Carteira em tríade: das 24 palavras saem três pontas, de cada lado nasce uma árvore de assinatura e as três se encontram no centro, que dá o seu endereço. Sem limite de envios, e pode ser aberta em mais de um aparelho.")
            }
            CartaoSuperficie {
                Etiqueta(texto: "CHAVE E BACKUP", cor: Cor.nucleo)
                Botao(texto: verNumeros ? "Esconder as 24 palavras" : "Ver minhas 24 palavras", fraco: true) { verNumeros.toggle() }
                if verNumeros {
                    if let frase = e.robo ? Frase.deEntropia(Array(0..<32)) : Cofre.frase, let numeros = try? Frase.numeros(frase) {
                        SemPrint(ligado: !e.robo) {
                            GradeDePalavras(palavras: frase.split(separator: " ").map(String.init), numeros: numeros)
                        }
                        AvisoDePrint()
                        Botao(texto: "Imprimir o QR destas palavras", fraco: true) { imprimirQr(frase) }
                    } else {
                        Aviso(texto: "Não consegui ler a carteira guardada.")
                    }
                }
                Botao(texto: "Bloquear agora", fraco: true) { e.bloquear() }
                Nota("As 24 palavras entram uma vez só. Depois a carteira fica cifrada neste iPhone e abre com o Face ID, o Touch ID ou o código do aparelho. Ao bloquear, a chave sai da memória.")
                Botao(texto: "Sair desta carteira", fraco: true) { sair = true }
            }
            Nota("Estudo: desenho sem revisão de especialista. Rede de teste, moedas sem valor.")
        }
        .onAppear { no = e.no }
        .alert("Sair desta carteira?", isPresented: $sair) {
            Button("Cancelar", role: .cancel) {}
            Button("Apagar e sair", role: .destructive) { e.sair() }
        } message: {
            Text("O app apaga as 24 palavras deste aparelho. Só dá para voltar com as palavras anotadas.")
        }
    }
}
