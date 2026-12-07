import CapsulaCore
import Foundation
import LocalAuthentication
import Security

/// Fora do @MainActor, para as contas em segundo plano poderem usar.
enum Apoio {

    static func aleatorio(_ n: Int) -> [UInt8] {
        var b = [UInt8](repeating: 0, count: n)
        precondition(SecRandomCopyBytes(kSecRandomDefault, n, &b) == errSecSuccess)
        return b
    }
}

enum Tela { case abrindo, bloqueada, boasVindas, criar, importar, inicio, enviar, receber, ajustes, explorador, bloco, mensagens }

/// Mensagem já aberta, guardada neste aparelho. `minha` = fui eu que mandei.
struct Conversa: Codable, Identifiable {
    var id = UUID()
    let minha: Bool
    let outro: String, texto: String, quando: String
    let verificado: Bool
}

/// Estado do app inteiro. As contas pesadas (árvores da chave) rodam fora da tela.
@MainActor
final class Estado: ObservableObject {
    @Published var tela = Tela.abrindo
    @Published var carteira: Carteira?
    @Published var saldo: Double?
    /// Moedas travadas pelo nó (ex.: airdrop) e por quantos dias ainda.
    @Published var preso = 0.0
    @Published var diasPreso = 0
    @Published var historico: [Movimento] = []
    /// Moedas que ficaram no endereço antigo (carteira de uma árvore só) e já dá para trazer; e as que ainda estão presas lá.
    @Published var antigoLivre = 0.0
    @Published var antigoPreso = 0.0
    @Published var aviso: String?
    @Published var avisoBom = false
    @Published var ocupado = false
    @Published var no: String = UserDefaults.standard.string(forKey: "no") ?? (Bundle.main.object(forInfoDictionaryKey: "CapsulaNo") as? String ?? "")

    // explorador
    @Published var resumo: Resumo?
    @Published var blocos: [Bloco] = []
    @Published var totalDeBlocos = 0
    @Published var blocoAberto: DetalheDoBloco?

    // mensagens
    @Published var conversas: [Conversa] = []
    /// Época em que a chave de mensagens foi publicada nesta sessão (-1 = ainda não). Publica de novo quando a época vira (7 dias).
    private var epocaPublicada = -1

    /// Modo do robô de telas: carteira de demonstração, sem rede e sem Keychain.
    let robo = ProcessInfo.processInfo.arguments.contains("-robo")

    init() {
        if robo {
            if ProcessInfo.processInfo.arguments.contains("-robo-com-carteira") { abrirDemo() } else { tela = .boasVindas }
        } else if Cofre.temCarteira {
            // a frase guardada só é lida depois do Face ID, do Touch ID ou do código do iPhone
            tela = .bloqueada
        } else {
            tela = .boasVindas
        }
    }

    /// Quando o app saiu da frente (nil = está na frente).
    private var saiuEm: Date?
    private var pedindo = false

    /// Pede o Face ID, o Touch ID ou o código do iPhone. Só depois do "sim" do sistema a frase
    /// é lida do Keychain. A biometria não sai do aparelho nem passa pelo app.
    /// iPhone sem código configurado abre direto (não há o que pedir).
    func pedirDesbloqueio() {
        guard tela == .bloqueada, !pedindo else { return }
        pedindo = true
        Task {
            defer { pedindo = false }
            let ctx = LAContext()
            var erro: NSError?
            if ctx.canEvaluatePolicy(.deviceOwnerAuthentication, error: &erro) {
                let ok = (try? await ctx.evaluatePolicy(.deviceOwnerAuthentication, localizedReason: "Abrir a carteira Capsula")) ?? false
                guard ok else { return }
            }
            guard tela == .bloqueada else { return }
            if let frase = Cofre.frase {
                abrir(frase: frase, nova: false, importada: false)
            } else {
                aviso = "Não consegui ler a carteira guardada."; avisoBom = false
            }
        }
    }

    /// Fecha a sessão: a chave e os dados saem da memória. A frase continua no Keychain.
    func bloquear() {
        guard !robo, carteira != nil, Cofre.temCarteira else { return }
        limparSessao()
        tela = .bloqueada
    }

    func saiuDaFrente() { if saiuEm == nil { saiuEm = Date() } }

    /// Voltou para a frente: depois de um minuto fora, a sessão fecha sozinha.
    func voltouParaFrente() {
        let fora = saiuEm.map { Date().timeIntervalSince($0) } ?? 0
        saiuEm = nil
        if fora > 60 { bloquear() }
    }

    private func limparSessao() {
        carteira = nil; saldo = nil; preso = 0; diasPreso = 0; historico = []; aviso = nil; avisoBom = false; antigoLivre = 0; antigoPreso = 0
        conversas = []; epocaPublicada = -1; blocos = []; resumo = nil; blocoAberto = nil
    }

    /// Frase nova. Com foto, os pixels entram na mistura junto com o sorteio do aparelho (nunca no lugar dele).
    func novaFrase(resumoDaFoto: [UInt8]? = nil) -> String {
        let doSistema = Apoio.aleatorio(32)
        guard let resumoDaFoto else { return Frase.deEntropia(doSistema) }
        return Frase.deEntropia(Sorteio.misturar(doSistema: doSistema, resumoDaFoto: resumoDaFoto))
    }

    private func abrirDemo() {
        tela = .abrindo
        Task {
            let c = await Task.detached { try? Carteira(frase: Frase.deEntropia(Array(0..<32))) }.value
            carteira = c
            saldo = 1250.5
            historico = [
                Movimento(recebido: true, outro: "CAPS" + String(repeating: "3f", count: 20), valor: 1000, quando: 1796583000),
                Movimento(recebido: false, outro: "CAPS" + String(repeating: "a1", count: 20), valor: 49.5, quando: 1796586600),
            ]
            tela = .inicio
        }
    }

    /// Abre a carteira. `nova`/`importada` gravam a frase no cofre antes.
    func abrir(frase: String, nova: Bool, importada: Bool) {
        tela = .abrindo
        let robo = robo
        Task {
            do {
                let c = try await Task.detached { () throws -> Carteira in
                    if !robo, nova || importada { try Cofre.guardarFrase(Frase.normalizar(frase)) }
                    return try Carteira(frase: frase)
                }.value
                carteira = c
                tela = .inicio
                atualizar()
            } catch {
                mostrar(erro: error, padrao: "Não consegui abrir a carteira.")
                tela = .boasVindas
            }
        }
    }

    private func mostrar(erro: Error, padrao: String) {
        avisoBom = false
        switch erro {
        case ErroFrase.quantidade: aviso = "São 24 palavras (ou 24 números)."
        case ErroFrase.numeroForaDaFaixa(let n): aviso = "O número \(n) não existe: vai de 1 a 2048."
        case ErroFrase.palavraDesconhecida(let p): aviso = "A palavra \"\(p)\" não está na lista."
        case ErroFrase.qrDesconhecido: aviso = "Esse QR não é de uma carteira Capsula."
        case ErroFrase.qrIncompleto: aviso = "O QR está incompleto."
        case ErroFrase.conferencia: aviso = "A conferência não bate: confira as palavras, uma delas está trocada ou fora de ordem."
        case ErroChat.cartaoSemProva: aviso = "A chave de mensagens dessa carteira não tem prova válida do dono. Mensagem não enviada."
        case ErroChat.textoInvalido: aviso = "Mensagem vazia ou longa demais."
        case ErroPedido.enderecoInvalido: aviso = "Endereço de destino inválido."
        default: aviso = (erro as? LocalizedError)?.errorDescription ?? padrao
        }
    }

    /// Confere e abre o que foi digitado na tela de entrar (números ou palavras).
    func importar(_ partes: [String]) {
        do {
            let frase: String
            if partes.allSatisfy({ !$0.isEmpty && $0.allSatisfy(\.isNumber) }) {
                frase = try Frase.deNumeros(partes.map { Int($0) ?? 0 })
            } else {
                frase = Frase.normalizar(partes.joined(separator: " "))
                try Frase.validar(frase)
            }
            aviso = nil
            abrir(frase: frase, nova: false, importada: true)
        } catch {
            mostrar(erro: error, padrao: "Não consegui ler os números.")
        }
    }

    /// Mostra o motivo de um QR recusado na tela de entrar.
    func recusar(_ erro: Error) { mostrar(erro: erro, padrao: "Não consegui ler o QR.") }

    func atualizar() {
        guard let c = carteira, !robo else { return }
        ocupado = true
        Task {
            do {
                let n = No(base: no)
                async let s = n.saldo(c.endereco)
                async let h = n.historico(c.endereco)
                let (sal, his) = (try await s, try await h)
                saldo = sal.livre; preso = sal.preso; diasPreso = sal.dias; historico = his
                if !avisoBom { aviso = nil }
                // endereço antigo das mesmas palavras: o nó cobra 0,02 de gas além do valor enviado
                if let antiga = await Task.detached(operation: { c.antiga() }).value, let a = try? await n.saldo(antiga.endereco) {
                    antigoLivre = max(0, min(a.livre, a.livre + a.preso - Estado.gas))
                    antigoPreso = a.preso
                } else {
                    antigoLivre = 0; antigoPreso = 0
                }
            } catch {
                mostrar(erro: error, padrao: "Não consegui atualizar.")
            }
            ocupado = false
        }
    }

    static let gas = 0.02

    /// Manda para o endereço novo (tríade) tudo o que dá para enviar do endereço antigo. Assina a carteira antiga.
    func trazerSaldoAntigo() {
        guard let c = carteira, !robo else { return }
        let micro = Int64((antigoLivre * 100_000_000).rounded(.down))
        guard micro > 0 else { return }
        ocupado = true
        let n = No(base: no)
        Task {
            do {
                let pedido = try await Task.detached { () throws -> PedidoAssinado in
                    guard let antiga = c.antiga() else { throw ErroPedido.enderecoInvalido }
                    return try Pedido.transferencia(carteira: antiga, para: c.endereco, micro: micro,
                                                    ts: Int64(Date().timeIntervalSince1970), nonce: hex(Apoio.aleatorio(16)))
                }.value
                try await n.enviar(pedido)
                ocupado = false
                antigoLivre = 0
                atualizar()
                aviso = "Saldo a caminho do endereço novo."; avisoBom = true
                try? await Task.sleep(nanoseconds: 6_000_000_000)
                atualizar()
            } catch {
                ocupado = false
                mostrar(erro: error, padrao: "Não consegui trazer o saldo.")
            }
        }
    }

    func enviar(para: String, micro: Int64) {
        guard let c = carteira else { return }
        ocupado = true
        let n = No(base: no)
        Task {
            do {
                let pedido = try await Task.detached {
                    try Pedido.transferencia(carteira: c, para: para, micro: micro,
                                             ts: Int64(Date().timeIntervalSince1970), nonce: hex(Apoio.aleatorio(16)))
                }.value
                try await n.enviar(pedido)
                ocupado = false
                tela = .inicio
                atualizar()
                aviso = "Enviado."; avisoBom = true
                // o bloco fecha alguns segundos depois do "ok" do nó: olha o saldo de novo
                try? await Task.sleep(nanoseconds: 6_000_000_000)
                atualizar()
            } catch {
                ocupado = false
                mostrar(erro: error, padrao: "Não consegui enviar.")
            }
        }
    }

    // MARK: explorador

    func abrirExplorador() {
        ir(.explorador)
        if robo {
            resumo = Resumo(blocos: 7, eventos: 17, enderecos: 3, pendentes: 0)
            blocos = (0..<3).map { Bloco(indice: 7 - $0, hash: String(repeating: "\($0)a", count: 32), anterior: String(repeating: "\($0)b", count: 32), quando: 1796594022 - Double($0) * 5, eventos: 2, caminho: "") }
            totalDeBlocos = 7
        } else { carregarBlocos(doComeco: true) }
    }

    func carregarBlocos(doComeco: Bool) {
        guard !robo else { return }
        ocupado = true
        let n = No(base: no), pular = doComeco ? 0 : blocos.count
        Task {
            do {
                if doComeco { resumo = try await n.resumo() }
                let (pagina, total) = try await n.blocos(pular: pular)
                blocos = doComeco ? pagina : blocos + pagina
                totalDeBlocos = total
                aviso = nil
            } catch { mostrar(erro: error, padrao: "Não consegui ler a blockchain.") }
            ocupado = false
        }
    }

    func abrirBloco(_ b: Bloco) {
        if robo {
            let eu = carteira?.endereco ?? ""
            blocoAberto = DetalheDoBloco(bloco: b, raiz: String(repeating: "c", count: 64), votos: 1, eventos: [
                EventoDoBloco(tipo: "TOKEN_TRANSFER", de: eu, para: "CAPS" + String(repeating: "db", count: 20), valor: 1.5),
                EventoDoBloco(tipo: "TOKEN_BURN", de: eu, para: "", valor: 0.02),
            ])
            tela = .bloco
            return
        }
        ocupado = true
        let n = No(base: no)
        Task {
            do {
                blocoAberto = try await n.bloco(b)
                aviso = nil
                tela = .bloco
            } catch { mostrar(erro: error, padrao: "Não consegui abrir o bloco.") }
            ocupado = false
        }
    }

    // MARK: mensagens

    private func guardarConversas(_ lista: [Conversa]) {
        conversas = Array(lista.suffix(200))
        if !robo { Cofre.conversas = try? JSONEncoder().encode(conversas) }
    }

    func abrirMensagens() {
        ir(.mensagens)
        if robo {
            conversas = [
                Conversa(minha: false, outro: "CAPS" + String(repeating: "3f", count: 20), texto: "Oi! Recebi as moedas, obrigado.", quando: "2026-12-07T03:10:00Z", verificado: true),
                Conversa(minha: true, outro: "CAPS" + String(repeating: "3f", count: 20), texto: "Que bom. Qualquer coisa me chama por aqui.", quando: "2026-12-07T03:12:00Z", verificado: true),
            ]
            return
        }
        conversas = Cofre.conversas.flatMap { try? JSONDecoder().decode([Conversa].self, from: $0) } ?? []
        lerCaixa()
    }

    /// Publica a chave de chat (uma vez por sessão), busca as mensagens, abre aqui e só então confirma ao nó.
    func lerCaixa() {
        guard let c = carteira, !robo else { return }
        ocupado = true
        let epocaDeAgora = Tranca.epoca(unix: Int64(Date().timeIntervalSince1970))
        let n = No(base: no), jaPublicado = epocaPublicada == epocaDeAgora
        Task {
            do {
                let agora = { Int64(Date().timeIntervalSince1970) }
                if !jaPublicado {
                    let p = try await Task.detached { try ChatPedidos.registrar(c, ts: agora(), nonce: hex(Apoio.aleatorio(16))) }.value
                    try await n.enviar(p)
                    epocaPublicada = epocaDeAgora
                }
                let pc = try await Task.detached { try ChatPedidos.caixa(c, ts: agora(), nonce: hex(Apoio.aleatorio(16))) }.value
                let fechadas = try await n.caixa(pc)
                let (novas, ids) = await Task.detached { () -> ([Conversa], [String]) in
                    var novas = [Conversa](), ids = [String]()
                    for f in fechadas {
                        guard let a = try? c.decifrar(de: f.de, ts: f.ts, f.cifrado) else { continue }
                        novas.append(Conversa(minha: false, outro: f.de, texto: a.texto, quando: f.ts, verificado: a.verificado))
                        ids.append(f.id)
                    }
                    return (novas, ids)
                }.value
                if !novas.isEmpty { guardarConversas(conversas + novas) }
                // sem confirmar, elas só aparecem de novo na próxima leitura
                if !ids.isEmpty, let conf = try? await Task.detached(operation: { try ChatPedidos.confirmar(c, ids: ids, ts: agora(), nonce: hex(Apoio.aleatorio(16))) }).value {
                    _ = try? await n.enviar(conf)
                }
                aviso = nil
            } catch { mostrar(erro: error, padrao: "Não consegui ler as mensagens.") }
            ocupado = false
        }
    }

    func mandarMensagem(para: String, texto: String, feito: @escaping () -> Void) {
        guard let c = carteira, !robo else { return }
        ocupado = true
        let n = No(base: no)
        let formato = ISO8601DateFormatter()
        let quando = formato.string(from: Date())
        Task {
            do {
                let cartao = try await n.cartao(para)
                let p = try await Task.detached {
                    try ChatPedidos.enviar(c, cartao: cartao, texto: texto, tsMensagem: quando, mu: Apoio.aleatorio(16), nonceAes: Apoio.aleatorio(12),
                                           ts: Int64(Date().timeIntervalSince1970), nonce: hex(Apoio.aleatorio(16)))
                }.value
                try await n.enviar(p)
                guardarConversas(conversas + [Conversa(minha: true, outro: para, texto: texto, quando: quando, verificado: true)])
                aviso = "Mensagem enviada."; avisoBom = true
                feito()
            } catch { mostrar(erro: error, padrao: "Não consegui mandar a mensagem.") }
            ocupado = false
        }
    }

    func salvarNo(_ endereco: String) {
        var e = endereco.trimmingCharacters(in: .whitespacesAndNewlines)
        while e.hasSuffix("/") { e.removeLast() }
        no = e
        UserDefaults.standard.set(e, forKey: "no")
        epocaPublicada = -1
        atualizar()
    }

    func sair() {
        if !robo { Cofre.apagarCarteira() }
        limparSessao()
        tela = .boasVindas
    }

    func ir(_ t: Tela) { aviso = nil; avisoBom = false; tela = t }
}
