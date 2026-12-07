// Assinatura da Capsula, sem contador. Mesma conta, byte a byte, de
// capsula/crypto/capsula_assinatura.py do nó (formato em capsula/ASSINATURA.md).
//
// Só usa a mistura SHAKE-256. Não guarda nada entre uma assinatura e outra: a
// folha usada sai da própria mensagem. Peças: correntes de uso único (W = 16),
// árvores de pais e filhos em `d` andares, e na base uma floresta de `k` árvores
// de 2^a segredos (a mensagem escolhe um de cada).
//
// ESTUDO: desenho e código sem revisão de especialista.

import Foundation

/// Nível da assinatura: n bytes por mistura, 2^h folhas, d andares, floresta de k árvores de 2^a.
public struct Nivel: Equatable, Sendable {
    public let nome: String
    public let n: Int, h: Int, d: Int, a: Int, k: Int

    public var hl: Int { h / d }                    // altura de cada árvore de um andar
    public var correntes: Int { 2 * n + 3 }
    public var cabecalho: [UInt8] { [UInt8(n), UInt8(h), UInt8(d), UInt8(a), UInt8(k)] }
    public var tamanho: Int { 5 + n * (3 + k * (a + 1) + d * (correntes + hl)) }

    public static let rapida = Nivel(nome: "rapida", n: 16, h: 66, d: 22, a: 6, k: 33)   // 17.125 bytes
    public static let media = Nivel(nome: "media", n: 24, h: 66, d: 22, a: 8, k: 33)     // 35.717 bytes
    public static let forte = Nivel(nome: "forte", n: 32, h: 68, d: 17, a: 9, k: 35)     // 49.925 bytes: o da rede
    public static let todos = [rapida, media, forte]

    public static func porNome(_ nome: String) -> Nivel? { todos.first { $0.nome == nome } }
    /// Só estes três conferem.
    public static func doCabecalho(_ b: [UInt8]) -> Nivel? {
        guard b.count >= 5 else { return nil }
        return todos.first { $0.cabecalho == Array(b[0..<5]) }
    }
}

public enum ErroCapsula: Error, Equatable {
    case sementeInvalida
}

private let w = 16
private let tCorrente: UInt8 = 0, tPonta: UInt8 = 1, tPai: UInt8 = 2
private let tFSegredo: UInt8 = 3, tFFolha: UInt8 = 4, tFPai: UInt8 = 5, tFRaiz: UInt8 = 6

func rot(_ r: String) -> [UInt8] {
    let u = Array(r.utf8)
    return [UInt8(u.count)] + u
}

/// 2n algarismos de 0 a 15 mais a soma de conferência (impede aumentar os passos).
private func passos(_ dados: [UInt8]) -> [Int] {
    var p = [Int]()
    p.reserveCapacity(dados.count * 2 + 3)
    var falta = 0
    for b in dados {
        let alto = Int(b >> 4), baixo = Int(b & 15)
        p.append(alto); p.append(baixo)
        falta += (w - 1 - alto) + (w - 1 - baixo)
    }
    p.append((falta >> 8) & 15); p.append((falta >> 4) & 15); p.append(falta & 15)
    return p
}

private func publicaDe(_ nivel: Nivel, _ ident: [UInt8], _ topo: [UInt8]) -> [UInt8] {
    shake256(rot("endereco") + nivel.cabecalho + ident + topo, saida: 32)
}

/// O que a mensagem sorteia: um segredo de cada árvore da floresta, a árvore e a folha.
struct Lugar {
    let indices: [Int]
    let arvore: UInt64
    let folha: Int
}

/// As misturas de uma chave: todas levam o identificador dela. Reaproveita um
/// rascunho e o estado do Keccak, então cada objeto serve a uma conta por vez.
final class Misturas {
    let nivel: Nivel
    let ident: [UInt8]
    private let n: Int
    private var rascunho: [UInt8]
    private var estado = [UInt64](repeating: 0, count: 25)

    let corrente: [UInt8], ponta: [UInt8], pai: [UInt8], ffolha: [UInt8], fpai: [UInt8], fraiz: [UInt8]

    init(_ nivel: Nivel, _ ident: [UInt8]) {
        self.nivel = nivel; self.ident = ident; n = nivel.n
        rascunho = [UInt8](repeating: 0, count: 64 + 22 + max(nivel.correntes, nivel.k) * nivel.n)
        corrente = rot("corrente") + ident
        ponta = rot("ponta") + ident
        pai = rot("pai") + ident
        ffolha = rot("ffolha") + ident
        fpai = rot("fpai") + ident
        fraiz = rot("fraiz") + ident
    }

    /// M(pre | ender(camada, arvore, tipo, x, y, z) | partes, n). O endereço são 22 bytes,
    /// inteiros com o byte mais alto primeiro; `arvore` são 64 bits sem sinal.
    func h(_ pre: [UInt8], _ camada: Int, _ arvore: UInt64, _ tipo: UInt8, _ x: Int, _ y: Int, _ z: Int, _ partes: [[UInt8]]) -> [UInt8] {
        var o = 0
        rascunho.withUnsafeMutableBufferPointer { b in
            for v in pre { b[o] = v; o += 1 }
            b[o] = UInt8(camada); o += 1
            var s = 56
            while s >= 0 { b[o] = UInt8(truncatingIfNeeded: arvore >> UInt64(s)); o += 1; s -= 8 }
            b[o] = tipo; o += 1
            for v in [x, y, z] {
                let u = UInt32(v)
                b[o] = UInt8(truncatingIfNeeded: u >> 24); b[o + 1] = UInt8(truncatingIfNeeded: u >> 16)
                b[o + 2] = UInt8(truncatingIfNeeded: u >> 8); b[o + 3] = UInt8(truncatingIfNeeded: u)
                o += 4
            }
            for p in partes { for v in p { b[o] = v; o += 1 } }
        }
        return shake256Rapido(rascunho, o, saida: n, estado: &estado)
    }

    /// Anda `quantos` passos de uma corrente, a partir do passo `de`.
    func andar(_ valor: [UInt8], _ de: Int, _ quantos: Int, _ camada: Int, _ arvore: UInt64, _ folha: Int, _ i: Int) -> [UInt8] {
        var v = valor
        var j = de
        while j < de + quantos {
            v = h(corrente, camada, arvore, tCorrente, folha, i, j, [v])
            j += 1
        }
        return v
    }

    func sortear(_ R: [UInt8], _ topo: [UInt8], _ dados: [UInt8]) -> Lugar {
        let p = nivel
        let bytesF = (p.k * p.a + 7) / 8
        let bytesH = (p.h + 7) / 8
        let md = shake256(rot("msg") + p.cabecalho + R + ident + topo + dados, saida: bytesF + bytesH)
        // k índices de `a` bits, do bit mais alto para o mais baixo
        var indices = [Int]()
        var bit = 0
        for _ in 0..<p.k {
            var v = 0
            for _ in 0..<p.a {
                v = (v << 1) | Int((md[bit >> 3] >> UInt8(7 - (bit & 7))) & 1)
                bit += 1
            }
            indices.append(v)
        }
        // os últimos bytes como um inteiro de até 128 bits (alto, baixo); ficam só os h bits de baixo
        var alto: UInt64 = 0, baixo: UInt64 = 0
        for i in bytesF..<md.count {
            alto = (alto << 8) | (baixo >> 56)
            baixo = (baixo << 8) | UInt64(md[i])
        }
        if p.h > 64 { alto &= (UInt64(1) << UInt64(p.h - 64)) - 1 } else { alto = 0 }
        if p.h < 64 { baixo &= (UInt64(1) << UInt64(p.h)) - 1 }
        let hl = UInt64(p.hl)
        let folha = Int(baixo & ((UInt64(1) << hl) - 1))
        let arvore = (baixo >> hl) | (alto << (64 - hl))
        return Lugar(indices: indices, arvore: arvore, folha: folha)
    }
}

private struct Onde: Hashable {
    let camada: Int
    let arvore: UInt64
}

/// Chave de assinatura: a semente de 32 bytes e o nível. Não guarda mais nada.
public final class ChaveCapsula {
    public let nivel: Nivel
    public private(set) var ident: [UInt8] = []
    public private(set) var topo: [UInt8] = []
    public private(set) var publica: [UInt8] = []
    private let semente: [UInt8]
    private let m: Misturas
    private let segredo: [UInt8], fsegredo: [UInt8]
    /// (andar, árvore) -> folhas. Só os três andares de cima voltam a ser usados.
    private var folhas = [Onde: [[UInt8]]]()
    private let trava = NSLock()

    public init(semente: [UInt8], nivel: Nivel = .forte) throws {
        guard semente.count == 32 else { throw ErroCapsula.sementeInvalida }
        self.semente = semente
        self.nivel = nivel
        let id = shake256(rot("id") + semente, saida: nivel.n)
        m = Misturas(nivel, id)
        segredo = rot("segredo") + id
        fsegredo = rot("fsegredo") + id
        ident = id
        topo = arvore(nivel.d - 1, 0, nil).topo
        publica = publicaDe(nivel, ident, topo)
    }

    private func seg(_ camada: Int, _ arvore: UInt64, _ folha: Int, _ i: Int) -> [UInt8] {
        m.h(segredo, camada, arvore, tCorrente, folha, i, 0, [semente])
    }

    private func folha(_ camada: Int, _ arvore: UInt64, _ folha: Int) -> [UInt8] {
        var pontas = [[UInt8]]()
        pontas.reserveCapacity(nivel.correntes)
        for i in 0..<nivel.correntes { pontas.append(m.andar(seg(camada, arvore, folha, i), 0, w - 1, camada, arvore, folha, i)) }
        return m.h(m.ponta, camada, arvore, tPonta, folha, 0, 0, pontas)
    }

    /// Topo de uma árvore de pais e filhos e, se pedido, o caminho de uma folha.
    private func arvore(_ camada: Int, _ arvore: UInt64, _ folha: Int?) -> (topo: [UInt8], caminho: [[UInt8]]) {
        let onde = Onde(camada: camada, arvore: arvore)
        var nivelAtual: [[UInt8]]
        if let guardado = folhas[onde] {
            nivelAtual = guardado
        } else {
            nivelAtual = (0..<(1 << nivel.hl)).map { self.folha(camada, arvore, $0) }
            if camada >= nivel.d - 3 {
                if folhas.count >= 512 { folhas.removeAll() }
                folhas[onde] = nivelAtual
            }
        }
        var caminho = [[UInt8]]()
        var idx = folha
        for altura in 0..<nivel.hl {
            if let i = idx { caminho.append(nivelAtual[i ^ 1]); idx = i >> 1 }
            let de = nivelAtual
            nivelAtual = (0..<(de.count / 2)).map { m.h(m.pai, camada, arvore, tPai, altura, $0, 0, [de[2 * $0], de[2 * $0 + 1]]) }
        }
        return (nivelAtual[0], caminho)
    }

    private func floresta(_ indices: [Int], _ arvore: UInt64, _ folha: Int, _ pedacos: inout [[UInt8]]) -> [UInt8] {
        var raizes = [[UInt8]]()
        for (t, escolhido) in indices.enumerated() {
            let segredos = (0..<(1 << nivel.a)).map { m.h(fsegredo, 0, arvore, tFSegredo, folha, t, $0, [semente]) }
            var nv = segredos.indices.map { m.h(m.ffolha, 0, arvore, tFFolha, folha, t, $0, [segredos[$0]]) }
            pedacos.append(segredos[escolhido])
            var i = escolhido
            for altura in 0..<nivel.a {
                pedacos.append(nv[i ^ 1])
                i >>= 1
                let de = nv
                nv = (0..<(de.count / 2)).map { m.h(m.fpai, 0, arvore, tFPai, folha, t * 64 + altura, $0, [de[2 * $0], de[2 * $0 + 1]]) }
            }
            raizes.append(nv[0])
        }
        return m.h(m.fraiz, 0, arvore, tFRaiz, folha, 0, 0, raizes)
    }

    /// A mesma mensagem dá sempre a mesma assinatura. Cerca de 350 mil misturas no nível forte.
    public func assinar(_ dados: [UInt8]) -> [UInt8] {
        trava.lock(); defer { trava.unlock() }
        let p = nivel
        let R = shake256(rot("sorteio") + semente + ident + dados, saida: p.n)
        let lugar = m.sortear(R, topo, dados)
        var arv = lugar.arvore
        var fol = lugar.folha
        var partes: [[UInt8]] = [p.cabecalho, ident, topo, R]
        var raiz = floresta(lugar.indices, arv, fol, &partes)
        let mascara = (UInt64(1) << UInt64(p.hl)) - 1
        for camada in 0..<p.d {
            let ps = passos(raiz)
            for i in 0..<p.correntes { partes.append(m.andar(seg(camada, arv, fol, i), 0, ps[i], camada, arv, fol, i)) }
            let (topoDaqui, caminho) = arvore(camada, arv, fol)
            partes.append(contentsOf: caminho)
            raiz = topoDaqui
            fol = Int(arv & mascara)
            arv >>= UInt64(p.hl)
        }
        var out = [UInt8]()
        out.reserveCapacity(p.tamanho)
        for x in partes { out.append(contentsOf: x) }
        return out
    }
}

/// Verdadeiro só se `assinatura` foi feita por quem tem a semente de `publica`.
public func conferir(publica: [UInt8], dados: [UInt8], assinatura: [UInt8]) -> Bool {
    guard let p = Nivel.doCabecalho(assinatura), publica.count == 32, assinatura.count == p.tamanho else { return false }
    let n = p.n
    var pos = 5
    func ler() -> [UInt8] { pos += n; return Array(assinatura[(pos - n)..<pos]) }
    let ident = ler(), topo = ler()
    guard publicaDe(p, ident, topo) == publica else { return false }
    let m = Misturas(p, ident)
    let R = ler()
    let lugar = m.sortear(R, topo, dados)
    var arv = lugar.arvore
    var fol = lugar.folha
    var raizes = [[UInt8]]()
    for (t, indice) in lugar.indices.enumerated() {
        var idx = indice
        var no = m.h(m.ffolha, 0, arv, tFFolha, fol, t, idx, [ler()])
        for altura in 0..<p.a {
            let irmao = ler()
            let par = idx % 2 == 0
            idx >>= 1
            no = m.h(m.fpai, 0, arv, tFPai, fol, t * 64 + altura, idx, par ? [no, irmao] : [irmao, no])
        }
        raizes.append(no)
    }
    var raiz = m.h(m.fraiz, 0, arv, tFRaiz, fol, 0, 0, raizes)
    let mascara = (UInt64(1) << UInt64(p.hl)) - 1
    for camada in 0..<p.d {
        let ps = passos(raiz)
        var pontas = [[UInt8]]()
        for i in 0..<p.correntes { pontas.append(m.andar(ler(), ps[i], w - 1 - ps[i], camada, arv, fol, i)) }
        var no = m.h(m.ponta, camada, arv, tPonta, fol, 0, 0, pontas)
        var idx = fol
        for altura in 0..<p.hl {
            let irmao = ler()
            let par = idx % 2 == 0
            idx >>= 1
            no = m.h(m.pai, camada, arv, tPai, altura, idx, 0, par ? [no, irmao] : [irmao, no])
        }
        raiz = no
        fol = Int(arv & mascara)
        arv >>= UInt64(p.hl)
    }
    return pos == assinatura.count && raiz == topo
}
