// Carteira: 24 números (ou 24 palavras em inglês) → semente → chave Capsula →
// endereço CAPS. Mesma derivação do navegador (frontend/chaves.js) e do Python
// (wallet/capsula_wallet.py, wallet/endereco.py): a mesma carteira abre nos três.
//
//   números 1..2048  = posição da palavra BIP-39 em inglês + 1
//   seed             = PBKDF2-HMAC-SHA512(frase, "mnemonic", 2048), 64 bytes
//   semente          = SHA-256("capsula_auth_v1:" + seed)
//   endereço         = "CAPS" + 40 primeiros hex de SHA-256("capsula_endereco_v3:" + pública)

import Foundation

public enum ErroFrase: Error, Equatable {
    case quantidade          // precisa de 12, 15, 18, 21 ou 24
    case numeroForaDaFaixa(Int)
    case palavraDesconhecida(String)
    case conferencia         // a última palavra/número não bate
    case qrDesconhecido      // o QR não é de uma carteira Capsula
    case qrIncompleto
}

public enum Frase {
    static let indice: [String: Int] = {
        var d = [String: Int]()
        for (i, p) in listaDePalavras.enumerated() { d[p] = i }
        return d
    }()

    public static var palavras: [String] { listaDePalavras }

    /// Minúsculas, um espaço entre palavras (como o servidor faz).
    public static func normalizar(_ frase: String) -> String {
        frase.lowercased().split(whereSeparator: { $0 == " " || $0 == "\n" || $0 == "\t" }).joined(separator: " ")
    }

    public static func deNumeros(_ numeros: [Int]) throws -> String {
        guard [12, 15, 18, 21, 24].contains(numeros.count) else { throw ErroFrase.quantidade }
        let ps = try numeros.map { n -> String in
            guard (1...2048).contains(n) else { throw ErroFrase.numeroForaDaFaixa(n) }
            return listaDePalavras[n - 1]
        }
        let frase = ps.joined(separator: " ")
        try validar(frase)
        return frase
    }

    public static func numeros(_ frase: String) throws -> [Int] {
        try normalizar(frase).split(separator: " ").map { p in
            guard let i = indice[String(p)] else { throw ErroFrase.palavraDesconhecida(String(p)) }
            return i + 1
        }
    }

    /// Número com 4 algarismos: 7 → "0007". É assim que o app mostra e pede para digitar.
    public static func quatro(_ numero: Int) -> String {
        let t = String(numero)
        return String(repeating: "0", count: max(0, 4 - t.count)) + t
    }

    /// Texto do QR para imprimir: "CAPSULA-24:0001 0065 ..." (os mesmos números, nada além).
    public static func paraQr(_ frase: String) throws -> String {
        let ns = try numeros(frase)
        return "CAPSULA-\(ns.count):" + ns.map(quatro).joined(separator: " ")
    }

    /// Lê o texto de um QR impresso pelo app e devolve a frase, já conferida.
    public static func deQr(_ texto: String) throws -> String {
        let t = texto.trimmingCharacters(in: .whitespacesAndNewlines)
        let partes = t.split(separator: ":", maxSplits: 1, omittingEmptySubsequences: false).map(String.init)
        guard partes.count == 2, partes[0].hasPrefix("CAPSULA-"), let quantos = Int(partes[0].dropFirst(8)),
              partes[1].utf8.allSatisfy({ ($0 >= 48 && $0 <= 57) || $0 == 32 }) else { throw ErroFrase.qrDesconhecido }
        let ns = partes[1].split(separator: " ").map { Int($0) ?? 0 }
        guard ns.count == quantos else { throw ErroFrase.qrIncompleto }
        return try deNumeros(ns)
    }

    /// Confere tamanho, palavras e o código de conferência do fim.
    public static func validar(_ frase: String) throws {
        let ps = normalizar(frase).split(separator: " ").map(String.init)
        guard [12, 15, 18, 21, 24].contains(ps.count) else { throw ErroFrase.quantidade }
        var bits = [Bool]()
        for p in ps {
            guard let i = indice[p] else { throw ErroFrase.palavraDesconhecida(p) }
            for k in (0..<11).reversed() { bits.append((i >> k) & 1 == 1) }
        }
        let nCs = ps.count * 11 / 33
        let nEnt = bits.count - nCs
        var ent = [UInt8](repeating: 0, count: nEnt / 8)
        for i in 0..<nEnt where bits[i] { ent[i / 8] |= 0x80 >> UInt8(i % 8) }
        let hsh = sha256(ent)
        for i in 0..<nCs where ((hsh[0] >> UInt8(7 - i)) & 1 == 1) != bits[nEnt + i] { throw ErroFrase.conferencia }
    }

    /// 24 palavras a partir de 32 bytes do gerador seguro do aparelho.
    public static func deEntropia(_ ent: [UInt8]) -> String {
        precondition(ent.count == 32)
        var bits = [Bool]()
        for b in ent { for k in (0..<8).reversed() { bits.append((b >> UInt8(k)) & 1 == 1) } }
        let hsh = sha256(ent)
        for k in (0..<8).reversed() { bits.append((hsh[0] >> UInt8(k)) & 1 == 1) }
        return (0..<24).map { i in
            var v = 0
            for k in 0..<11 { v = v << 1 | (bits[i * 11 + k] ? 1 : 0) }
            return listaDePalavras[v]
        }.joined(separator: " ")
    }

    public static func seed(_ frase: String, senhaExtra: String = "") -> [UInt8] {
        pbkdf2Sha512(senha: Array(normalizar(frase).utf8), sal: Array(("mnemonic" + senhaExtra.decomposedStringWithCompatibilityMapping).utf8), iteracoes: 2048)
    }

    public static func sementeDaAssinatura(seed: [UInt8]) -> [UInt8] {
        sha256(Array("capsula_auth_v1:".utf8) + seed)
    }
}

public func hex(_ b: [UInt8]) -> String {
    let t = Array("0123456789abcdef".utf8)
    var s = [UInt8]()
    s.reserveCapacity(b.count * 2)
    for x in b { s.append(t[Int(x >> 4)]); s.append(t[Int(x & 15)]) }
    return String(decoding: s, as: UTF8.self)
}

public func deHex(_ s: String) -> [UInt8]? {
    let u = Array(s.utf8)
    guard u.count % 2 == 0 else { return nil }
    func v(_ c: UInt8) -> UInt8? {
        switch c {
        case 48...57: return c - 48
        case 97...102: return c - 87
        case 65...70: return c - 55
        default: return nil
        }
    }
    var out = [UInt8]()
    var i = 0
    while i < u.count {
        guard let a = v(u[i]), let b = v(u[i + 1]) else { return nil }
        out.append(a << 4 | b)
        i += 2
    }
    return out
}

/// Sorteio da carteira. A base são 32 bytes do gerador seguro do aparelho. Uma
/// foto tirada na hora pode entrar na MISTURA (nunca no lugar): o resultado é no
/// mínimo tão imprevisível quanto o melhor dos dois. A foto não recupera a
/// carteira; só os 24 números recuperam.
public enum Sorteio {
    /// `resumoDaFoto` = SHA-256 dos pixels da foto.
    public static func misturar(doSistema: [UInt8], resumoDaFoto: [UInt8]) -> [UInt8] {
        precondition(doSistema.count == 32 && resumoDaFoto.count == 32)
        return shake256(rot("sorteio") + doSistema + resumoDaFoto, saida: 32)
    }
}

public func enderecoDe(publica: [UInt8]) -> String {
    "CAPS" + String(hex(sha256(Array("capsula_endereco_v3:".utf8) + publica)).prefix(40))
}

/// Mensagens assinadas, no mesmo formato do nó (auth/requisicao_assinada.py e
/// consenso/autorizacao.py).
public enum Mensagem {
    public static func requisicao(metodo: String, caminho: String, ts: String, nonce: String, hashCorpo: String) -> [UInt8] {
        Array(["capsula-req-v1", metodo.uppercased(), caminho, ts, nonce, hashCorpo].joined(separator: "\n").utf8)
    }

    /// `valor` em micro-unidades (1 CEDU = 100.000.000).
    public static func tx(de: String, nonce: String, para: String, valor: Int64, token: String = "CEDUCOIN") -> [UInt8] {
        Array(["capsula-tx-v1", de, nonce, para, String(valor), token].joined(separator: "\n").utf8)
    }
}

/// Carteira aberta. A da rede é uma TRÍADE: das 24 palavras saem três pontas, de cada
/// lado nasce uma árvore de assinatura e as três se encontram no centro, que é a chave
/// pública e dá o endereço (ver Triade.daSeed). A carteira comum, de uma árvore só,
/// continua existindo: é o endereço antigo das mesmas palavras (`antiga`).
/// A assinatura não tem contador: nada para guardar entre um envio e outro.
public final class Carteira {
    private let comum: ChaveCapsula?
    private let triade: Triade.Assinante?
    /// Chave pública: o centro da tríade, ou a pública da árvore na carteira comum.
    public let publica: [UInt8]
    public let endereco: String
    public var chavePublica: String { hex(publica) }
    public var emTriade: Bool { triade != nil }
    /// Semente das chaves de mensagens. Nula se a carteira foi aberta sem a seed.
    let sementeChat: [UInt8]?
    private let sementeAntiga: [UInt8]?
    private var antigaAberta: Carteira?
    private var chavesDoChat = [Int: Tranca.Chave]()
    private let trava = NSLock()

    /// Carteira comum (uma árvore), a partir da semente de 32 bytes.
    public init(semente: [UInt8], sementeChat: [UInt8]? = nil) throws {
        let chave = try ChaveCapsula(semente: semente)
        comum = chave; triade = nil
        publica = chave.publica
        endereco = enderecoDe(publica: chave.publica)
        self.sementeChat = sementeChat
        sementeAntiga = nil
    }

    /// A carteira da rede: tríade nascida das 24 palavras (com a senha extra do BIP-39, se houver).
    public init(frase: String, senhaExtra: String = "") throws {
        try Frase.validar(frase)
        let seed = Frase.seed(frase, senhaExtra: senhaExtra)
        let t = try Triade.daSeed(seed)
        comum = nil; triade = t
        publica = t.ficha.centro
        endereco = enderecoDe(publica: publica)
        sementeChat = Chat.sementeDoChat(seed: seed)
        sementeAntiga = Frase.sementeDaAssinatura(seed: seed)
    }

    /// O endereço antigo das mesmas 24 palavras (carteira comum). Abrir custa uma árvore: só quando for preciso.
    public func antiga() -> Carteira? {
        guard let s = sementeAntiga else { return nil }
        trava.lock(); defer { trava.unlock() }
        if antigaAberta == nil { antigaAberta = try? Carteira(semente: s, sementeChat: sementeChat) }
        return antigaAberta
    }

    /// Chave de trancar desta carteira numa época (guardada: refazer custa uns décimos de segundo).
    public func chaveDoChat(epoca: Int) -> Tranca.Chave? {
        guard let s = sementeChat else { return nil }
        trava.lock(); defer { trava.unlock() }
        if let c = chavesDoChat[epoca] { return c }
        let c = Tranca.Chave(semente: Tranca.sementeDaEpoca(sementeDoChat: s, epoca: epoca))
        chavesDoChat[epoca] = c
        return c
    }

    public func assinar(_ dados: [UInt8]) -> [UInt8] { triade?.assinar(dados) ?? comum!.assinar(dados) }
}

/// Valores em CEDUCOIN. Na chain o valor assinado é inteiro: 1 CEDU = 100.000.000 micro.
public enum Valor {
    public static let micro: Int64 = 100_000_000

    /// "1,5" ou "1.5" → 150000000. Nulo se não for um valor positivo com até 8 casas.
    public static func paraMicro(_ texto: String) -> Int64? {
        let t = texto.trimmingCharacters(in: .whitespaces).replacingOccurrences(of: ",", with: ".")
        let partes = t.split(separator: ".", omittingEmptySubsequences: false).map(String.init)
        guard partes.count == 1 || partes.count == 2 else { return nil }
        let inteiro = partes[0], frac = partes.count == 2 ? partes[1] : ""
        let soDigitos: (String) -> Bool = { !$0.isEmpty && $0.utf8.allSatisfy { $0 >= 48 && $0 <= 57 } }
        guard soDigitos(inteiro), inteiro.count <= 9 else { return nil }
        if partes.count == 2 { guard soDigitos(frac), frac.count <= 8 else { return nil } }
        let v = Int64(inteiro)! * micro + Int64(frac + String(repeating: "0", count: 8 - frac.count))!
        return v > 0 ? v : nil
    }

    /// 150000000 → "1.5" (o que vai no corpo do pedido).
    public static func decimal(_ m: Int64) -> String {
        let inteiro = m / micro
        var frac = String(m % micro)
        frac = String(repeating: "0", count: 8 - frac.count) + frac
        while frac.hasSuffix("0") { frac.removeLast() }
        return frac.isEmpty ? "\(inteiro)" : "\(inteiro).\(frac)"
    }

    /// Para mostrar na tela, com vírgula.
    public static func mostrar(_ cedu: Double) -> String {
        decimal(Int64((cedu * Double(micro)).rounded())).replacingOccurrences(of: ".", with: ",")
    }
}
