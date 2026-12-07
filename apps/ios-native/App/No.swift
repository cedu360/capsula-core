import CapsulaCore
import Foundation

struct ErroDoNo: LocalizedError {
    let texto: String
    var errorDescription: String? { texto }
}

/// `livre` = o que dá para enviar agora; `preso` = moedas travadas (ex.: airdrop) por mais `dias`.
struct Saldo {
    let livre: Double
    let preso: Double
    let dias: Int
}

/// Um bloco da corrente, como o nó lista em /chain/blocks.
struct Bloco: Identifiable {
    let indice: Int
    let hash: String, anterior: String
    let quando: Double
    let eventos: Int
    let caminho: String
    var id: Int { indice }
}

struct Resumo {
    let blocos: Int, eventos: Int, enderecos: Int, pendentes: Int
}

struct EventoDoBloco: Identifiable {
    let id = UUID()
    let tipo: String, de: String, para: String
    let valor: Double?
}

struct DetalheDoBloco {
    let bloco: Bloco
    let raiz: String
    let votos: Int
    let eventos: [EventoDoBloco]
}

/// Mensagem que chegou, ainda fechada.
struct Fechada {
    let id: String, de: String, ts: String
    let cifrado: Cifrado
}

struct Movimento: Identifiable {
    let id = UUID()
    let recebido: Bool
    let outro: String
    let valor: Double
    let quando: Double
}

/// Conversa com o nó da Capsula. Saldo e histórico são leituras públicas (sem assinatura).
struct No {
    let base: String

    private func chamar(_ metodo: String, _ caminho: String, corpo: [UInt8]? = nil, cabecalhos: [String: String] = [:]) async throws -> [String: Any] {
        guard !base.isEmpty else { throw ErroDoNo(texto: "Falta o endereço do nó. Preencha em Ajustes.") }
        guard let url = URL(string: base + caminho) else { throw ErroDoNo(texto: "Endereço do nó inválido.") }
        var req = URLRequest(url: url, timeoutInterval: 30)
        req.httpMethod = metodo
        req.setValue("application/json", forHTTPHeaderField: "Accept")
        for (k, v) in cabecalhos { req.setValue(v, forHTTPHeaderField: k) }
        if let corpo { req.httpBody = Data(corpo) }
        let dados: Data, resposta: URLResponse
        do { (dados, resposta) = try await URLSession.shared.data(for: req) } catch {
            throw ErroDoNo(texto: "Não consegui falar com o nó. Confira a internet e o endereço em Ajustes.")
        }
        let json = (try? JSONSerialization.jsonObject(with: dados)) as? [String: Any] ?? [:]
        let codigo = (resposta as? HTTPURLResponse)?.statusCode ?? 0
        guard (200...299).contains(codigo) else {
            let detalhe = json["detail"] as? String
            throw ErroDoNo(texto: (detalhe?.isEmpty == false ? detalhe! : "O nó respondeu com erro \(codigo)."))
        }
        return json
    }

    func saldo(_ endereco: String) async throws -> Saldo {
        let j = try await chamar("GET", "/token/balance?address=\(endereco)")
        let livre = (j["free"] as? NSNumber)?.doubleValue ?? 0
        let total = (j["balance"] as? NSNumber)?.doubleValue ?? livre
        let dias = ((j["lock"] as? [String: Any])?["days_left"] as? NSNumber)?.intValue ?? 0
        return Saldo(livre: livre, preso: max(0, total - livre), dias: dias)
    }

    @discardableResult
    func enviar(_ p: PedidoAssinado) async throws -> [String: Any] {
        try await chamar(p.metodo, p.caminho, corpo: p.corpo, cabecalhos: p.cabecalhos)
    }

    func historico(_ endereco: String) async throws -> [Movimento] {
        let evs = try await chamar("GET", "/events/feed?limit=100&q=\(endereco)")["events"] as? [[String: Any]] ?? []
        var out = [Movimento]()
        for e in evs {
            let tipo = (e["type"] as? String) ?? (e["event"] as? String) ?? ""
            guard tipo == "TOKEN_TRANSFER", let m = e["meta"] as? [String: Any] else { continue }
            let de = m["from"] as? String ?? "", para = m["to"] as? String ?? ""
            guard de == endereco || para == endereco else { continue }
            out.append(Movimento(recebido: para == endereco, outro: para == endereco ? de : para,
                                 valor: (m["amount"] as? NSNumber)?.doubleValue ?? 0,
                                 quando: (e["timestamp"] as? NSNumber)?.doubleValue ?? 0))
        }
        return out.sorted { $0.quando > $1.quando }
    }

    // MARK: explorador (leituras públicas)

    private func inteiro(_ v: Any?) -> Int { (v as? NSNumber)?.intValue ?? 0 }

    func resumo() async throws -> Resumo {
        let j = try await chamar("GET", "/ledger/stats")
        return Resumo(blocos: inteiro(j["total_blocks"]), eventos: inteiro(j["total_events"]),
                      enderecos: inteiro(j["unique_addresses"]), pendentes: inteiro(j["pending_events"]))
    }

    /// Blocos do mais novo para o mais antigo, e o total que existe.
    func blocos(pular: Int, limite: Int = 12) async throws -> ([Bloco], Int) {
        let j = try await chamar("GET", "/chain/blocks?limit=\(limite)&offset=\(pular)")
        let lista = (j["blocks"] as? [[String: Any]] ?? []).map { b in
            Bloco(indice: inteiro(b["index"]), hash: b["hash"] as? String ?? "", anterior: b["prev_hash"] as? String ?? "",
                  quando: (b["timestamp"] as? NSNumber)?.doubleValue ?? 0, eventos: inteiro(b["events_count"]), caminho: b["path"] as? String ?? "")
        }
        return (lista, (j["total"] as? NSNumber)?.intValue ?? lista.count)
    }

    func bloco(_ b: Bloco) async throws -> DetalheDoBloco {
        let caminho = b.caminho.addingPercentEncoding(withAllowedCharacters: .alphanumerics) ?? ""
        let j = try await chamar("GET", "/chain/block?path=\(caminho)")
        let eventos = (j["events"] as? [[String: Any]] ?? []).map { e -> EventoDoBloco in
            let m = e["meta"] as? [String: Any]
            let de = (m?["from"] as? String).flatMap { $0.isEmpty ? nil : $0 } ?? (e["address"] as? String ?? "")
            return EventoDoBloco(tipo: (e["type"] as? String) ?? (e["event"] as? String) ?? "", de: de,
                                 para: m?["to"] as? String ?? "", valor: (m?["amount"] as? NSNumber)?.doubleValue)
        }
        let votos = ((j["certificado"] as? [String: Any])?["votos"] as? [Any])?.count ?? 0
        return DetalheDoBloco(bloco: b, raiz: j["merkle_root"] as? String ?? "", votos: votos, eventos: eventos)
    }

    // MARK: mensagens

    /// Cartão de chat de um endereço. Quem vai cifrar ainda confere a prova (Carteira.cifrarPara).
    func cartao(_ endereco: String) async throws -> CartaoChat {
        let j = try await chamar("GET", "/chat/pubkey/\(endereco)")
        return CartaoChat(endereco: j["address"] as? String ?? "", epoca: (j["epoca"] as? NSNumber)?.intValue ?? -1, pubkey: j["pubkey"] as? String ?? "",
                          chave: j["chave"] as? String ?? "", assinatura: j["assinatura"] as? String ?? "")
    }

    func caixa(_ p: PedidoAssinado) async throws -> [Fechada] {
        let ms = try await enviar(p)["messages"] as? [[String: Any]] ?? []
        return ms.compactMap { m -> Fechada? in
            guard let e = m["encrypted"] as? [String: Any] else { return nil }
            let r = e["remetente"] as? [String: Any]
            return Fechada(id: m["id"] as? String ?? "", de: m["from_address"] as? String ?? "", ts: m["timestamp"] as? String ?? "",
                           cifrado: Cifrado(epoca: (e["epoca"] as? NSNumber)?.intValue ?? -1, token: e["token"] as? String ?? "", nonce: e["nonce"] as? String ?? "", ciphertext: e["ciphertext"] as? String ?? "",
                                            remetenteChave: r?["chave"] as? String ?? "", remetenteAssinatura: r?["assinatura"] as? String ?? ""))
        }
    }
}
