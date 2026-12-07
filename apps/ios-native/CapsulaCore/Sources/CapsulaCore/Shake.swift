// SHAKE-256 (Keccak-f[1600]), escrito aqui para não depender de biblioteca.
// Conferido com o hashlib do Python nos testes.

private let rc: [UInt64] = [
    0x0000000000000001, 0x0000000000008082, 0x800000000000808A, 0x8000000080008000,
    0x000000000000808B, 0x0000000080000001, 0x8000000080008081, 0x8000000000008009,
    0x000000000000008A, 0x0000000000000088, 0x0000000080008009, 0x000000008000000A,
    0x000000008000808B, 0x800000000000008B, 0x8000000000008089, 0x8000000000008003,
    0x8000000000008002, 0x8000000000000080, 0x000000000000800A, 0x800000008000000A,
    0x8000000080008081, 0x8000000000008080, 0x0000000080000001, 0x8000000080008008,
]
private let rot: [UInt64] = [1, 3, 6, 10, 15, 21, 28, 36, 45, 55, 2, 14, 27, 41, 56, 8, 25, 43, 62, 18, 39, 61, 20, 44]
private let piLane: [Int] = [10, 7, 11, 17, 18, 3, 5, 16, 8, 21, 24, 4, 15, 23, 19, 13, 12, 2, 20, 14, 22, 9, 6, 1]

@inline(__always) private func rotl(_ x: UInt64, _ n: UInt64) -> UInt64 { (x << n) | (x >> (64 - n)) }

func keccakF(_ s: inout [UInt64]) {
    var c = [UInt64](repeating: 0, count: 5)
    for r in 0..<24 {
        for x in 0..<5 { c[x] = s[x] ^ s[x + 5] ^ s[x + 10] ^ s[x + 15] ^ s[x + 20] }
        for x in 0..<5 {
            let d = c[(x + 4) % 5] ^ rotl(c[(x + 1) % 5], 1)
            var y = 0
            while y < 25 { s[y + x] ^= d; y += 5 }
        }
        var t = s[1]
        for i in 0..<24 {
            let j = piLane[i]
            let tmp = s[j]
            s[j] = rotl(t, rot[i])
            t = tmp
        }
        var y = 0
        while y < 25 {
            let a0 = s[y], a1 = s[y + 1], a2 = s[y + 2], a3 = s[y + 3], a4 = s[y + 4]
            s[y] = a0 ^ (~a1 & a2)
            s[y + 1] = a1 ^ (~a2 & a3)
            s[y + 2] = a2 ^ (~a3 & a4)
            s[y + 3] = a3 ^ (~a4 & a0)
            s[y + 4] = a4 ^ (~a0 & a1)
            y += 5
        }
        s[0] ^= rc[r]
    }
}

/// SHAKE-256 de `m`, com `saida` bytes (padrão 32).
public func shake256(_ m: [UInt8], saida: Int = 32) -> [UInt8] {
    let taxa = 136
    var s = [UInt64](repeating: 0, count: 25)
    func absorve(_ b: ArraySlice<UInt8>) {
        let base = b.startIndex
        for i in 0..<(taxa / 8) {
            var v: UInt64 = 0
            for k in 0..<8 { v |= UInt64(b[base + i * 8 + k]) << (8 * UInt64(k)) }
            s[i] ^= v
        }
        keccakF(&s)
    }
    var pos = 0
    while m.count - pos >= taxa {
        absorve(m[pos..<(pos + taxa)])
        pos += taxa
    }
    var bloco = [UInt8](repeating: 0, count: taxa)
    let resto = m.count - pos
    for i in 0..<resto { bloco[i] = m[pos + i] }
    bloco[resto] ^= 0x1f
    bloco[taxa - 1] ^= 0x80
    absorve(bloco[0..<taxa])
    var out = [UInt8]()
    out.reserveCapacity(saida)
    while true {
        for i in 0..<(taxa / 8) {
            for k in 0..<8 where out.count < saida { out.append(UInt8(truncatingIfNeeded: s[i] >> (8 * UInt64(k)))) }
        }
        if out.count >= saida { break }
        keccakF(&s)
    }
    return out
}

/// Atalho rápido para entradas de menos de 136 bytes (um bloco só), saída de 32
/// bytes escrita em `destino[em..<em+32]`. A corrente da assinatura chama isto
/// centenas de milhares de vezes, então evita criar arrays.
func shake256Curto(_ m: [UInt8], destino: inout [UInt8], em: Int, estado s: inout [UInt64]) {
    precondition(m.count < 136)
    for i in 0..<25 { s[i] = 0 }
    let n = m.count
    m.withUnsafeBufferPointer { p in
        var i = 0
        while i + 8 <= n {
            var v: UInt64 = 0
            for k in 0..<8 { v |= UInt64(p[i + k]) << (8 * UInt64(k)) }
            s[i >> 3] = v
            i += 8
        }
        while i < n { s[i >> 3] |= UInt64(p[i]) << (8 * UInt64(i & 7)); i += 1 }
    }
    s[n >> 3] ^= UInt64(0x1f) << (8 * UInt64(n & 7))
    s[16] ^= UInt64(0x80) << 56
    keccakF(&s)
    for i in 0..<32 { destino[em + i] = UInt8(truncatingIfNeeded: s[i >> 3] >> (8 * UInt64(i & 7))) }
}

/// SHAKE-256 dos primeiros `tamanho` bytes de `m`, com saída de até 136 bytes.
/// Reaproveita `estado` (25 palavras): a assinatura chama isto centenas de
/// milhares de vezes, então não cria arrays além da saída.
func shake256Rapido(_ m: [UInt8], _ tamanho: Int, saida: Int, estado s: inout [UInt64]) -> [UInt8] {
    precondition(saida <= 136 && tamanho <= m.count)
    for i in 0..<25 { s[i] = 0 }
    m.withUnsafeBufferPointer { p in
        var pos = 0
        while tamanho - pos >= 136 {
            for i in 0..<17 {
                var v: UInt64 = 0
                let b = pos + i * 8
                for k in 0..<8 { v |= UInt64(p[b + k]) << (8 * UInt64(k)) }
                s[i] ^= v
            }
            keccakF(&s)
            pos += 136
        }
        var i = 0
        let resto = tamanho - pos
        while i < resto { s[i >> 3] ^= UInt64(p[pos + i]) << (8 * UInt64(i & 7)); i += 1 }
        s[resto >> 3] ^= UInt64(0x1f) << (8 * UInt64(resto & 7))
        s[16] ^= UInt64(0x80) << 56
        keccakF(&s)
    }
    var out = [UInt8](repeating: 0, count: saida)
    for i in 0..<saida { out[i] = UInt8(truncatingIfNeeded: s[i >> 3] >> (8 * UInt64(i & 7))) }
    return out
}
