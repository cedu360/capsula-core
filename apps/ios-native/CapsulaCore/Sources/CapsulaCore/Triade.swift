// Tríade Capsula: três pontas, um centro. Porta de capsula/estudos/triade_capsula.py,
// byte a byte (vetores em vetores_triade.json).
//
// As três pontas ficam com a pessoa. Cada árvore de assinatura nasce de um lado
// (duas pontas juntas) ou de uma ponta só, e as três se encontram no centro, que
// é o número público e vira o endereço CAPS.
//
// ESTUDO: desenho e código sem revisão de especialista. A tríade não deixa a
// assinatura mais forte; o que ela dá é depender de mais de um papel.

public enum ErroTriade: Error, Equatable {
    case modoDesconhecido, pontasInvalidas, pontasIguais, identInvalido
    case fichaInvalida, pedeFrase, naoFecha, faltamPontas
}

public enum Triade {
    public static let versao: UInt8 = 1
    public static let pontas: UInt8 = 1
    public static let lados: UInt8 = 2
    public static let voltasDaFrase = 1 << 20
    public static let menorPonta = 11
    static let n = 32
    static let cab = 4
    static let semRamo: UInt8 = 0xFF
    static let pares = [(0, 1), (1, 2), (2, 0)]

    static func m(_ rotulo: String, _ partes: [[UInt8]], n: Int = 32) -> [UInt8] {
        var b: [UInt8] = [UInt8(rotulo.utf8.count)] + Array(rotulo.utf8)
        for p in partes { b += p }
        return shake256(b, saida: n)
    }

    static func medido(_ d: [UInt8]) -> [UInt8] {
        [UInt8((d.count >> 24) & 255), UInt8((d.count >> 16) & 255), UInt8((d.count >> 8) & 255), UInt8(d.count & 255)] + d
    }

    static func limpa(_ frase: String) -> String {
        frase.split(whereSeparator: { $0 == " " || $0 == "\n" || $0 == "\t" || $0 == "\r" }).joined(separator: " ")
    }

    public static func selo(ident: [UInt8], frase: String, voltas: Int = voltasDaFrase) -> [UInt8] {
        let f = limpa(frase)
        if f.isEmpty { return [UInt8](repeating: 0, count: n) }
        var x = m("triade-frase", [ident, medido(Array(f.utf8))])
        let pre: [UInt8] = [UInt8("triade-volta".utf8.count)] + Array("triade-volta".utf8) + ident
        var buf = pre + [UInt8](repeating: 0, count: n)
        var estado = [UInt64](repeating: 0, count: 25)
        for _ in 0..<voltas {
            buf.replaceSubrange(pre.count..<(pre.count + n), with: x)
            x = shake256Rapido(buf, buf.count, saida: n, estado: &estado)
        }
        return x
    }

    static func segredoDaPonta(_ ident: [UInt8], _ v: Int, _ ponta: [UInt8], _ selo: [UInt8]) -> [UInt8] {
        m("triade-ponta", [ident, [UInt8(v)], medido(ponta), selo])
    }

    static func sementeDoRamo(_ modo: UInt8, _ ident: [UInt8], _ ramo: Int, _ k: [[UInt8]?]) -> [UInt8] {
        if modo == lados {
            let (i, j) = pares[ramo]
            return m("triade-lado", [ident, [UInt8(ramo)], k[i]!, k[j]!])
        }
        return m("triade-so", [ident, [UInt8(ramo)], k[ramo]!])
    }

    static func compromisso(_ ident: [UInt8], _ ramo: Int, _ pub: [UInt8]) -> [UInt8] {
        m("triade-ramo", [ident, [UInt8(ramo)], pub])
    }

    static func centro(_ modo: UInt8, _ nivel: Nivel, _ temFrase: UInt8, _ ident: [UInt8], _ c: [[UInt8]]) -> [UInt8] {
        m("triade-centro", [[modo], nivel.cabecalho, [temFrase], ident, c[0], c[1], c[2]])
    }

    static func mensagem(_ modo: UInt8, _ ramo: UInt8, _ ident: [UInt8], _ centro: [UInt8], _ dados: [UInt8]) -> [UInt8] {
        [UInt8("triade-msg".utf8.count)] + Array("triade-msg".utf8) + [versao, modo, ramo] + ident + centro + dados
    }

    /// A parte pública da tríade. Não abre nada.
    public struct Ficha: Equatable, Sendable {
        public let modo: UInt8
        public let nivel: Nivel
        public let temFrase: UInt8
        public let ident: [UInt8]
        public let compromissos: [[UInt8]]

        public var centro: [UInt8] { Triade.centro(modo, nivel, temFrase, ident, compromissos) }
        public var endereco: String { enderecoDe(publica: centro) }

        public func texto() -> String {
            let corpo: [UInt8] = [Triade.versao, modo, temFrase] + nivel.cabecalho + ident + compromissos[0] + compromissos[1] + compromissos[2]
            return "CAPSULA-TRIADE-1:" + hex(corpo) + ":" + hex(Triade.m("triade-ficha", [corpo], n: 6))
        }

        public init(modo: UInt8, nivel: Nivel, temFrase: UInt8, ident: [UInt8], compromissos: [[UInt8]]) {
            self.modo = modo; self.nivel = nivel; self.temFrase = temFrase; self.ident = ident; self.compromissos = compromissos
        }

        public init(texto: String) throws {
            let p = texto.trimmingPrefixESufixo().split(separator: ":", omittingEmptySubsequences: false).map(String.init)
            guard p.count == 3, p[0] == "CAPSULA-TRIADE-1", let corpo = deHex(p[1]), let conf = deHex(p[2]),
                  corpo.count == 8 + 4 * Triade.n, conf == Triade.m("triade-ficha", [corpo], n: 6),
                  let nivel = Nivel.doCabecalho(Array(corpo[3..<8])),
                  corpo[0] == Triade.versao, corpo[1] == Triade.pontas || corpo[1] == Triade.lados, corpo[2] <= 1
            else { throw ErroTriade.fichaInvalida }
            let r = Array(corpo[8...]); let n = Triade.n
            self.init(modo: corpo[1], nivel: nivel, temFrase: corpo[2], ident: Array(r[0..<n]),
                      compromissos: [Array(r[n..<(2 * n)]), Array(r[(2 * n)..<(3 * n)]), Array(r[(3 * n)..<(4 * n)])])
        }
    }

    /// Monta a tríade a partir das três pontas e devolve a ficha pública.
    public static func criar(pontas p: [[UInt8]], ident: [UInt8], modo: UInt8 = lados, frase: String = "",
                             nivel: Nivel = .forte, voltas: Int = voltasDaFrase) throws -> Ficha {
        guard modo == pontas || modo == lados else { throw ErroTriade.modoDesconhecido }
        guard p.count == 3, p.allSatisfy({ $0.count >= menorPonta }) else { throw ErroTriade.pontasInvalidas }
        guard p[0] != p[1], p[1] != p[2], p[0] != p[2] else { throw ErroTriade.pontasIguais }
        guard ident.count == n else { throw ErroTriade.identInvalido }
        let s = selo(ident: ident, frase: frase, voltas: voltas)
        let k: [[UInt8]?] = (0..<3).map { segredoDaPonta(ident, $0, p[$0], s) }
        var c = [[UInt8]]()
        for r in 0..<3 { c.append(compromisso(ident, r, try ChaveCapsula(semente: sementeDoRamo(modo, ident, r, k), nivel: nivel).publica)) }
        return Ficha(modo: modo, nivel: nivel, temFrase: limpa(frase).isEmpty ? 0 : 1, ident: ident, compromissos: c)
    }

    /// Quem assina: a ficha e os ramos já abertos. Nasce de `abrir` (pontas em mãos) ou de `daSeed` (24 palavras).
    public final class Assinante {
        public let ficha: Ficha
        public let lado: Int
        private let chaves: [Int: ChaveCapsula]
        private let centro: [UInt8]

        init(ficha: Ficha, lado: Int, chaves: [Int: ChaveCapsula]) {
            self.ficha = ficha; self.lado = lado; self.chaves = chaves; centro = ficha.centro
        }

        public func assinar(_ dados: [UInt8]) -> [UInt8] {
            let f = ficha
            if f.modo == Triade.lados {
                let ch = chaves[lado]!
                let outros = (0..<3).filter { $0 != lado }.map { f.compromissos[$0] }
                return [Triade.versao, f.modo, UInt8(lado), f.temFrase] + f.ident + ch.publica + outros[0] + outros[1]
                    + ch.assinar(Triade.mensagem(Triade.lados, UInt8(lado), f.ident, centro, dados))
            }
            var s: [UInt8] = [Triade.versao, f.modo, Triade.semRamo, f.temFrase] + f.ident
            for r in 0..<3 { s += chaves[r]!.publica }
            for r in 0..<3 { s += chaves[r]!.assinar(Triade.mensagem(Triade.pontas, UInt8(r), f.ident, centro, dados)) }
            return s
        }
    }

    /// Abre os ramos com as pontas que a pessoa tem em mãos e confere que fecham com o centro da ficha.
    public static func abrir(ficha: Ficha, pontas p: [Int: [UInt8]], frase: String = "", voltas: Int = voltasDaFrase) throws -> Assinante {
        guard p.keys.allSatisfy({ (0...2).contains($0) }) else { throw ErroTriade.pontasInvalidas }
        guard ficha.temFrase == 0 || !limpa(frase).isEmpty else { throw ErroTriade.pedeFrase }
        let s = selo(ident: ficha.ident, frase: ficha.temFrase == 1 ? frase : "", voltas: voltas)
        var k = [[UInt8]?](repeating: nil, count: 3)
        for (v, ponta) in p { k[v] = segredoDaPonta(ficha.ident, v, ponta, s) }
        func ramo(_ r: Int) throws -> ChaveCapsula {
            let ch = try ChaveCapsula(semente: sementeDoRamo(ficha.modo, ficha.ident, r, k), nivel: ficha.nivel)
            guard compromisso(ficha.ident, r, ch.publica) == ficha.compromissos[r] else { throw ErroTriade.naoFecha }
            return ch
        }
        if ficha.modo == lados {
            guard let l = pares.firstIndex(where: { k[$0.0] != nil && k[$0.1] != nil }) else { throw ErroTriade.faltamPontas }
            return Assinante(ficha: ficha, lado: l, chaves: [l: try ramo(l)])
        }
        guard k.allSatisfy({ $0 != nil }) else { throw ErroTriade.faltamPontas }
        return Assinante(ficha: ficha, lado: Int(semRamo), chaves: [0: try ramo(0), 1: try ramo(1), 2: try ramo(2)])
    }

    // ---- A carteira da rede: das 24 palavras às três pontas (TRIADE.md) ----

    public static func baseDaSeed(_ seed: [UInt8]) -> [UInt8] { sha256(Array("capsula_triade_v1:".utf8) + seed) }

    public static func pontasDaSeed(_ seed: [UInt8]) -> [[UInt8]] {
        let base = baseDaSeed(seed)
        return (0..<3).map { m("triade-origem", [base, [UInt8($0)]]) }
    }

    public static func identDasPontas(_ p: [[UInt8]]) -> [UInt8] {
        m("triade-ident", [medido(p[0]), medido(p[1]), medido(p[2])])
    }

    /// A carteira em tríade de uma seed do BIP-39 (64 bytes): modo lados, nível forte, sem frase.
    /// Calcula os três lados para chegar ao centro e assina sempre com o lado 0.
    public static func daSeed(_ seed: [UInt8]) throws -> Assinante {
        guard seed.count == 64 else { throw ErroTriade.identInvalido }
        let p = pontasDaSeed(seed)
        let ident = identDasPontas(p)
        let zeros = [UInt8](repeating: 0, count: n)
        let k: [[UInt8]?] = (0..<3).map { segredoDaPonta(ident, $0, p[$0], zeros) }
        var chaves = [ChaveCapsula]()
        for r in 0..<3 { chaves.append(try ChaveCapsula(semente: sementeDoRamo(lados, ident, r, k), nivel: .forte)) }
        let ficha = Ficha(modo: lados, nivel: .forte, temFrase: 0, ident: ident, compromissos: (0..<3).map { compromisso(ident, $0, chaves[$0].publica) })
        return Assinante(ficha: ficha, lado: 0, chaves: [0: chaves[0]])
    }

    /// Verdadeiro só se a assinatura fecha no centro. Só usa o que é público.
    public static func conferir(centro c0: [UInt8], dados: [UInt8], assinatura s: [UInt8]) -> Bool {
        guard c0.count == n, s.count >= cab + 4 * n + 5 else { return false }
        let modo = s[1], ramo = s[2], temFrase = s[3]
        guard s[0] == versao, temFrase <= 1 else { return false }
        let ident = Array(s[cab..<(cab + n)])
        let resto = Array(s[(cab + n)...])
        if modo == lados {
            guard ramo <= 2 else { return false }
            let pub = Array(resto[0..<n]), sig = Array(resto[(3 * n)...])
            guard let nivel = Nivel.doCabecalho(sig), sig.count == nivel.tamanho else { return false }
            var c = [Array(resto[n..<(2 * n)]), Array(resto[(2 * n)..<(3 * n)])]
            c.insert(compromisso(ident, Int(ramo), pub), at: Int(ramo))
            guard centro(modo, nivel, temFrase, ident, c) == c0 else { return false }
            return CapsulaCore.conferir(publica: pub, dados: mensagem(lados, ramo, ident, c0, dados), assinatura: sig)
        }
        if modo == pontas {
            guard ramo == semRamo else { return false }
            let pubs = (0..<3).map { Array(resto[($0 * n)..<(($0 + 1) * n)]) }
            let sigs = Array(resto[(3 * n)...])
            guard let nivel = Nivel.doCabecalho(sigs), sigs.count == 3 * nivel.tamanho else { return false }
            let t = nivel.tamanho
            let c = (0..<3).map { compromisso(ident, $0, pubs[$0]) }
            guard centro(modo, nivel, temFrase, ident, c) == c0 else { return false }
            return (0..<3).allSatisfy {
                CapsulaCore.conferir(publica: pubs[$0], dados: mensagem(pontas, UInt8($0), ident, c0, dados), assinatura: Array(sigs[($0 * t)..<(($0 + 1) * t)]))
            }
        }
        return false
    }

    public static func tamanho(modo: UInt8, nivel: Nivel = .forte) -> Int {
        cab + 4 * n + (modo == lados ? nivel.tamanho : 3 * nivel.tamanho)
    }

    /// 24 palavras viram três pontas de 8 palavras, na ordem em que foram escritas.
    public static func pontasDe24Palavras(_ palavras: String) -> [[UInt8]]? {
        let p = limpa(palavras.lowercased()).split(separator: " ").map(String.init)
        guard p.count == 24 else { return nil }
        return [0, 8, 16].map { Array(p[$0..<($0 + 8)].joined(separator: " ").utf8) }
    }
}

private extension String {
    func trimmingPrefixESufixo() -> String {
        var s = Substring(self)
        while let f = s.first, f == " " || f == "\n" || f == "\t" || f == "\r" { s = s.dropFirst() }
        while let l = s.last, l == " " || l == "\n" || l == "\t" || l == "\r" { s = s.dropLast() }
        return String(s)
    }
}

/// Confere a assinatura do dono de um endereço, como o nó faz: o primeiro byte diz
/// qual é. 01 = tríade (a chave é o centro); 10, 18 e 20 = assinatura comum.
public func conferirDono(chave: [UInt8], dados: [UInt8], assinatura: [UInt8]) -> Bool {
    if assinatura.first == Triade.versao { return Triade.conferir(centro: chave, dados: dados, assinatura: assinatura) }
    return conferir(publica: chave, dados: dados, assinatura: assinatura)
}
