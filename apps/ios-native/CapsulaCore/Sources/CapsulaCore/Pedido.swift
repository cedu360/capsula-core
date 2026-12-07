import Foundation

/// Um pedido HTTP já assinado, pronto para mandar ao nó. `corpo` é o que viaja:
/// as assinaturas na frente e o corpo de verdade depois (ver Pedido.embrulhar).
public struct PedidoAssinado {
    public let metodo: String, caminho: String
    public let corpo: [UInt8]
    public let cabecalhos: [String: String]
}

public enum ErroPedido: Error, Equatable {
    case enderecoInvalido, valorInvalido, nonceInvalido
}

public enum Pedido {
    public static func enderecoValido(_ e: String) -> Bool {
        let u = Array(e.utf8)
        guard u.count == 44, e.hasPrefix("CAPS") else { return false }
        return u[4...].allSatisfy { ($0 >= 48 && $0 <= 57) || ($0 >= 97 && $0 <= 102) }
    }

    private static func be32(_ v: Int) -> [UInt8] {
        [UInt8(truncatingIfNeeded: v >> 24), UInt8(truncatingIfNeeded: v >> 16), UInt8(truncatingIfNeeded: v >> 8), UInt8(truncatingIfNeeded: v)]
    }

    /// A assinatura tem dezenas de KB e não cabe em cabeçalho, então vai NA FRENTE do corpo:
    /// 4 bytes tamanho + assinatura do pedido, 4 bytes tamanho + assinatura da transação
    /// (0 se não houver), depois o corpo de verdade.
    public static func embrulhar(assinatura: [UInt8], corpo: [UInt8] = [], assinaturaTx: [UInt8] = []) -> [UInt8] {
        be32(assinatura.count) + assinatura + be32(assinaturaTx.count) + assinaturaTx + corpo
    }

    /// Pedido assinado comum (sem débito): uma assinatura só, na frente do corpo.
    public static func assinado(carteira: Carteira, metodo: String, caminho: String, corpo: [UInt8], ts: Int64, nonce: String) throws -> PedidoAssinado {
        guard nonce.utf8.count == 32, deHex(nonce) != nil, nonce == nonce.lowercased() else { throw ErroPedido.nonceInvalido }
        let a = carteira.assinar(Mensagem.requisicao(metodo: metodo, caminho: caminho, ts: String(ts), nonce: nonce, hashCorpo: hex(sha256(corpo))))
        return PedidoAssinado(metodo: metodo, caminho: caminho, corpo: embrulhar(assinatura: a, corpo: corpo), cabecalhos: [
            "Content-Type": "application/json",
            "X-Capsula-Chave": carteira.chavePublica,
            "X-Capsula-Ts": String(ts),
            "X-Capsula-Nonce": nonce,
            "X-Capsula-Assinatura": "corpo",
        ])
    }

    /// Transferência de CEDUCOIN (POST /token/transfer). Leva DUAS assinaturas: a do
    /// pedido e a do débito exato, presas ao mesmo nonce.
    /// `nonce` = 16 bytes aleatórios em hex; `ts` = horário unix em segundos.
    public static func transferencia(carteira: Carteira, para: String, micro: Int64, ts: Int64, nonce: String) throws -> PedidoAssinado {
        guard enderecoValido(para) else { throw ErroPedido.enderecoInvalido }
        guard micro > 0 else { throw ErroPedido.valorInvalido }
        guard nonce.utf8.count == 32, deHex(nonce) != nil, nonce == nonce.lowercased() else { throw ErroPedido.nonceInvalido }
        let caminho = "/token/transfer"
        let corpo = Array("{\"to\":\"\(para)\",\"amount\":\(Valor.decimal(micro)),\"token\":\"CEDUCOIN\"}".utf8)
        let aReq = carteira.assinar(Mensagem.requisicao(metodo: "POST", caminho: caminho, ts: String(ts), nonce: nonce, hashCorpo: hex(sha256(corpo))))
        let aTx = carteira.assinar(Mensagem.tx(de: carteira.endereco, nonce: nonce, para: para, valor: micro))
        return PedidoAssinado(metodo: "POST", caminho: caminho, corpo: embrulhar(assinatura: aReq, corpo: corpo, assinaturaTx: aTx), cabecalhos: [
            "Content-Type": "application/json",
            "X-Capsula-Chave": carteira.chavePublica,
            "X-Capsula-Ts": String(ts),
            "X-Capsula-Nonce": nonce,
            "X-Capsula-Assinatura": "corpo",
            "X-Capsula-Tx": "{\"para\":\"\(para)\",\"valor\":\(micro),\"token\":\"CEDUCOIN\"}",
        ])
    }
}
