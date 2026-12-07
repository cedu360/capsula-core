// Chave de trancar da Capsula (nível 640, sem blocos), com troca de matriz por época.
// Mesma conta de capsula/crypto/capsula_tranca.py (nó) e frontend/chaves.js (site);
// formato em TRANCA.md e respostas certas em vetores_tranca.json.
//
// ESTUDO: desenho e parâmetros sem revisão de especialista; a conta não é de tempo constante.
import Foundation

public enum Tranca {
    public static let n = 640, nb = 8, q = 32768, len = 16
    public static let bytesDaPublica = 2 * 640 * 8          // 10.240
    public static let bytesDoPacote = 2 * 8 * 640 + 2 * 8 * 8   // 10.368
    public static let segundosDaEpoca: Int64 = 604800
    private static let tRuido = [4643, 13363, 20579, 25843, 29227, 31145, 32103, 32525, 32688, 32744, 32761, 32766]

    /// M(p1 | "|" | p2 | ..., t): SHAKE-256 das partes coladas com o byte 7c entre elas.
    public static func h(_ saida: Int, _ partes: [UInt8]...) -> [UInt8] {
        var tudo = [UInt8]()
        for (i, p) in partes.enumerated() {
            if i > 0 { tudo.append(0x7c) }
            tudo += p
        }
        return shake256(tudo, saida: saida)
    }

    private static func asc(_ s: String) -> [UInt8] { Array(s.utf8) }

    @inline(__always) private static func u16(_ b: [UInt8], _ i: Int) -> Int { (Int(b[2 * i]) << 8) | Int(b[2 * i + 1]) }

    private static func deU16(_ v: [Int]) -> [UInt8] {
        var out = [UInt8](repeating: 0, count: v.count * 2)
        for i in v.indices { out[2 * i] = UInt8(truncatingIfNeeded: v[i] >> 8); out[2 * i + 1] = UInt8(truncatingIfNeeded: v[i]) }
        return out
    }

    /// Tabela dos 9 reinos: raiz digital de i*j (9 quando é múltiplo de 9, inclusive zero).
    public static let mapa: [UInt8] = (0..<100).map { let p = ($0 / 10) * ($0 % 10); return UInt8(p % 9 == 0 ? 9 : p % 9) }

    /// Tabela pública A (640 x 640), igual para todos. A[i][j] em a[i*640 + j]. Feita uma vez.
    public static let a: [Int] = {
        let fluxo = shake256(asc("capsula-ref-640") + mapa, saida: 2 * n * n)
        return (0..<(n * n)).map { u16(fluxo, $0) & 32767 }
    }()

    /// `quantos` números de -12 a 12.
    public static func ruido(_ etiqueta: String, _ semente: [UInt8], _ quantos: Int) -> [Int] {
        let f = h(2 * quantos, asc(etiqueta), semente)
        return (0..<quantos).map { i in
            let r = u16(f, i), t = r >> 1
            var tam = 0
            for lim in tRuido where t > lim { tam += 1 }
            return r & 1 == 1 ? -tam : tam
        }
    }

    public static func digital(_ publica: [UInt8]) -> [UInt8] { h(32, asc("digital"), publica) }

    /// Uma pública só vale com 10.240 bytes e todo número abaixo de 32.768.
    public static func publicaValida(_ p: [UInt8]) -> Bool {
        guard p.count == bytesDaPublica else { return false }
        for i in stride(from: 0, to: p.count, by: 2) where p[i] & 0x80 != 0 { return false }
        return true
    }

    /// Chave de uma semente de 32 bytes: privada (S, recusa) e pública.
    public final class Chave {
        /// S[k][j] em s[k*8 + j], zeros e uns.
        let s: [UInt8]
        public let publica: [UInt8]
        let recusa: [UInt8]

        public init(semente: [UInt8]) {
            precondition(semente.count == 32, "semente da tranca tem 32 bytes")
            let bits = Tranca.h(Tranca.n, Tranca.asc("matriz"), semente)
            let s = (0..<(Tranca.n * Tranca.nb)).map { UInt8((bits[$0 / 8] >> UInt8(7 - $0 % 8)) & 1) }
            let e = Tranca.ruido("e", semente, Tranca.n * Tranca.nb)
            let a = Tranca.a, n = Tranca.n, nb = Tranca.nb
            var b = [Int](repeating: 0, count: n * nb)
            a.withUnsafeBufferPointer { pa in
                s.withUnsafeBufferPointer { ps in
                    for i in 0..<n {
                        let linha = i * n
                        for j in 0..<nb {
                            var soma = e[i * nb + j]
                            for k in 0..<n where ps[k * nb + j] == 1 { soma += pa[linha + k] }
                            b[i * nb + j] = soma & (Tranca.q - 1)
                        }
                    }
                }
            }
            self.s = s
            publica = Tranca.deU16(b)
            recusa = Tranca.h(Tranca.len, Tranca.asc("recusa"), semente)
        }
    }

    /// Devolve (pacote, k): o pacote e a metade que entra no segredo.
    private static func fechar(_ publica: [UInt8], _ mu: [UInt8]) -> ([UInt8], [UInt8]) {
        let g = h(48, asc("g"), digital(publica), mu)
        let sem = Array(g[0..<32]), k = Array(g[32..<48])
        let s1 = ruido("s1", sem, nb * n), e1 = ruido("e1", sem, nb * n), e2 = ruido("e2", sem, nb * nb)
        let b = (0..<(n * nb)).map { u16(publica, $0) }
        var c1 = [Int](repeating: 0, count: nb * n)
        a.withUnsafeBufferPointer { pa in
            for i in 0..<nb {
                var acum = [Int](repeating: 0, count: n)
                for x in 0..<n {
                    let v = s1[i * n + x]
                    if v == 0 { continue }
                    let linha = x * n
                    for j in 0..<n { acum[j] += v * pa[linha + j] }
                }
                for j in 0..<n { c1[i * n + j] = (acum[j] + e1[i * n + j]) & (q - 1) }
            }
        }
        var c2 = [Int](repeating: 0, count: nb * nb)
        for i in 0..<nb {
            for j in 0..<nb {
                var soma = e2[i * nb + j]
                for x in 0..<n { soma += s1[i * n + x] * b[x * nb + j] }
                // mu é um número de 128 bits (byte mais alto primeiro); m = os 2 bits na posição 2*(i*8+j)
                let pos = 2 * (i * nb + j)
                let m = (Int(mu[15 - pos / 8]) >> (pos % 8)) & 3
                c2[i * nb + j] = (soma + m * 8192) & (q - 1)
            }
        }
        return (deU16(c1) + deU16(c2), k)
    }

    /// Devolve (segredo de 16 bytes, pacote de 10.368 bytes). `mu` = 16 bytes do gerador seguro. Nulo se a pública não vale.
    public static func trancar(publica: [UInt8], mu: [UInt8]) -> (segredo: [UInt8], pacote: [UInt8])? {
        guard publicaValida(publica), mu.count == len else { return nil }
        let (pacote, k) = fechar(publica, mu)
        return (h(len, asc("ss"), pacote, k), pacote)
    }

    /// Segredo do pacote. Pacote mexido devolve um segredo que não serve (sem avisar). Nulo só se o tamanho estiver errado.
    public static func abrir(_ chave: Chave, pacote: [UInt8]) -> [UInt8]? {
        guard pacote.count == bytesDoPacote else { return nil }
        var mu = [UInt8](repeating: 0, count: len)
        let base = nb * n
        for i in 0..<nb {
            for j in 0..<nb {
                var soma = 0
                for x in 0..<n where chave.s[x * nb + j] == 1 { soma += u16(pacote, i * n + x) }
                let d = (u16(pacote, base + i * nb + j) - soma) & (q - 1)
                let m = ((d + 4096) >> 13) & 3
                let pos = 2 * (i * nb + j)
                mu[15 - pos / 8] |= UInt8(m << (pos % 8))
            }
        }
        let (pacote2, k) = fechar(chave.publica, mu)
        return h(len, asc("ss"), pacote, pacote2 == pacote ? k : chave.recusa)
    }

    public static func epoca(unix: Int64) -> Int { Int(unix / segundosDaEpoca) }

    public static func sementeDaEpoca(sementeDoChat: [UInt8], epoca: Int) -> [UInt8] {
        h(32, asc("epoca"), sementeDoChat, asc(String(epoca)))
    }
}
