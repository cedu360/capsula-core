// Mensagens entre carteiras, no mesmo formato do site (frontend/chaves.js) e do
// nó (crypto/chat_crypto.py e crypto/chat_provas.py). Formato exato em TRANCA.md.
//
//   semente do chat = SHA-256("capsula_tranca_v1:" + seed BIP-39 de 64 bytes)
//   chave da época  = chave de trancar da Capsula (Tranca.swift) da semente da época (troca a cada 7 dias)
//   cifra           = segredo da tranca + HKDF-SHA256(info "CAPSULA_CHAT_AES_v2") + AES-256-GCM
//   provas          = assinatura Capsula do dono no cartão da chave, em cada mensagem
//                     e na confirmação de leitura
//
// Sem curva elíptica. ESTUDO: a chave de trancar não teve revisão de especialista.
import Foundation

/// Cartão de chat: a chave de trancar de um endereço numa época, com a prova assinada pelo dono.
public struct CartaoChat {
    public let endereco: String, epoca: Int, pubkey: String, chave: String, assinatura: String
    public init(endereco: String, epoca: Int, pubkey: String, chave: String, assinatura: String) {
        self.endereco = endereco; self.epoca = epoca; self.pubkey = pubkey; self.chave = chave; self.assinatura = assinatura
    }
}

/// Mensagem fechada: `token` = pacote da tranca, mais a prova de quem mandou.
public struct Cifrado {
    public let epoca: Int
    public let token: String, nonce: String, ciphertext: String
    public let remetenteChave: String, remetenteAssinatura: String
    public init(epoca: Int, token: String, nonce: String, ciphertext: String, remetenteChave: String = "", remetenteAssinatura: String = "") {
        self.epoca = epoca; self.token = token; self.nonce = nonce; self.ciphertext = ciphertext
        self.remetenteChave = remetenteChave; self.remetenteAssinatura = remetenteAssinatura
    }
}

public struct MensagemAberta {
    public let texto: String
    public let verificado: Bool
}

public enum ErroChat: Error, Equatable {
    case cartaoSemProva, textoInvalido, semChaveDeChat, naoAbriu, idsInvalidos, horarioInvalido
}

public enum Chat {
    public static let maxCaracteres = 4096

    public static func sementeDoChat(seed: [UInt8]) -> [UInt8] { sha256(Array("capsula_tranca_v1:".utf8) + seed) }

    public static func mensagemCartao(endereco: String, epoca: Int, pubkey: String) -> [UInt8] {
        Array("capsula-chat-chave-v2\n\(endereco)\n\(epoca)\n\(pubkey.lowercased())".utf8)
    }

    public static func mensagemRemetente(de: String, para: String, ts: String, _ c: Cifrado) -> [UInt8] {
        Array(["capsula-chat-msg-v2", de, para, ts, String(c.epoca), c.token.lowercased(), c.nonce.lowercased(), c.ciphertext.lowercased()].joined(separator: "\n").utf8)
    }

    public static func mensagemConfirmacao(endereco: String, ts: String, ids: [String]) -> [UInt8] {
        Array(["capsula-chat-ack-v1", endereco, ts, Set(ids).sorted().joined(separator: ",")].joined(separator: "\n").utf8)
    }

    private static func confere(_ chaveHex: String, _ dados: [UInt8], _ assinaturaHex: String) -> Bool {
        guard let chave = deHex(chaveHex), let a = deHex(assinaturaHex) else { return false }
        return conferirDono(chave: chave, dados: dados, assinatura: a)
    }

    /// O cartão é mesmo do endereço que diz ser, com chave bem formada e época que não está no futuro?
    /// (um nó não consegue trocar a chave de alguém). `epocaDeAgora` = Tranca.epoca(unix: agora).
    public static func cartaoValido(_ c: CartaoChat, epocaDeAgora: Int) -> Bool {
        guard c.epoca >= 0, c.epoca <= epocaDeAgora + 1, let pub = deHex(c.pubkey), Tranca.publicaValida(pub),
              let chave = deHex(c.chave), chave.count == 32, enderecoDe(publica: chave) == c.endereco else { return false }
        return confere(c.chave, mensagemCartao(endereco: c.endereco, epoca: c.epoca, pubkey: c.pubkey), c.assinatura)
    }

    public static func remetenteValido(de: String, para: String, ts: String, _ c: Cifrado) -> Bool {
        guard let chave = deHex(c.remetenteChave), chave.count == 32, enderecoDe(publica: chave) == de else { return false }
        return confere(c.remetenteChave, mensagemRemetente(de: de, para: para, ts: ts, c), c.remetenteAssinatura)
    }
}

extension Carteira {
    /// Cartão de chat: a chave de trancar da época com a prova de que é deste endereço.
    public func cartaoChat(epoca: Int) throws -> CartaoChat {
        guard let k = chaveDoChat(epoca: epoca) else { throw ErroChat.semChaveDeChat }
        let pub = hex(k.publica)
        return CartaoChat(endereco: endereco, epoca: epoca, pubkey: pub, chave: chavePublica,
                          assinatura: hex(assinar(Chat.mensagemCartao(endereco: endereco, epoca: epoca, pubkey: pub))))
    }
}

#if canImport(CryptoKit)
import CryptoKit

extension Chat {
    /// HKDF-SHA256 sem sal (32 zeros, RFC 5869), igual ao HKDF do Python com salt=None.
    static func chaveAes(_ segredo: [UInt8]) -> SymmetricKey {
        HKDF<SHA256>.deriveKey(inputKeyMaterial: SymmetricKey(data: Data(segredo)), salt: Data(count: 32),
                               info: Data("CAPSULA_CHAT_AES_v2".utf8), outputByteCount: 32)
    }

    /// Cifra sem assinar. `mu` (16 bytes) e `nonce` (12 bytes) vêm do gerador seguro.
    public static func cifrar(_ texto: String, epoca: Int, pubkeyDestino: String, mu: [UInt8], nonce: [UInt8]) throws -> Cifrado {
        guard let pub = deHex(pubkeyDestino), nonce.count == 12, let t = Tranca.trancar(publica: pub, mu: mu) else { throw ErroChat.cartaoSemProva }
        let caixa = try AES.GCM.seal(Data(texto.utf8), using: chaveAes(t.segredo), nonce: AES.GCM.Nonce(data: Data(nonce)))
        return Cifrado(epoca: epoca, token: hex(t.pacote), nonce: hex(nonce), ciphertext: hex(Array(caixa.ciphertext + caixa.tag)))
    }

    public static func abrir(_ c: Cifrado, chaveDaEpoca: Tranca.Chave) throws -> String {
        guard let token = deHex(c.token), let segredo = Tranca.abrir(chaveDaEpoca, pacote: token), let nonce = deHex(c.nonce), nonce.count == 12,
              let ct = deHex(c.ciphertext), ct.count >= 16 else { throw ErroChat.naoAbriu }
        let caixa = try AES.GCM.SealedBox(nonce: AES.GCM.Nonce(data: Data(nonce)), ciphertext: Data(ct.dropLast(16)), tag: Data(ct.suffix(16)))
        let claro = try AES.GCM.open(caixa, using: chaveAes(segredo))
        guard let texto = String(data: claro, encoding: .utf8) else { throw ErroChat.naoAbriu }
        return texto
    }
}

extension Carteira {
    /// Cifra para o dono do cartão, só depois de conferir que o cartão é dele, e assina como remetente.
    public func cifrarPara(_ cartao: CartaoChat, texto: String, ts: String, mu: [UInt8], nonce: [UInt8], epocaDeAgora: Int) throws -> Cifrado {
        guard Chat.cartaoValido(cartao, epocaDeAgora: epocaDeAgora) else { throw ErroChat.cartaoSemProva }
        guard !texto.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty, texto.count <= Chat.maxCaracteres else { throw ErroChat.textoInvalido }
        let c = try Chat.cifrar(texto, epoca: cartao.epoca, pubkeyDestino: cartao.pubkey, mu: mu, nonce: nonce)
        let a = assinar(Chat.mensagemRemetente(de: endereco, para: cartao.endereco, ts: ts, c))
        return Cifrado(epoca: c.epoca, token: c.token, nonce: c.nonce, ciphertext: c.ciphertext, remetenteChave: chavePublica, remetenteAssinatura: hex(a))
    }

    /// Abre uma mensagem recebida e confere o remetente AQUI (o "verificado" do nó não conta).
    public func decifrar(de: String, ts: String, _ c: Cifrado) throws -> MensagemAberta {
        guard (0...100000).contains(c.epoca), let k = chaveDoChat(epoca: c.epoca) else { throw ErroChat.semChaveDeChat }
        return MensagemAberta(texto: try Chat.abrir(c, chaveDaEpoca: k), verificado: Chat.remetenteValido(de: de, para: endereco, ts: ts, c))
    }
}

/// Pedidos do chat, já assinados, prontos para o nó (mesmas rotas e corpos do site).
public enum ChatPedidos {
    private static func soHex(_ s: String) -> Bool { !s.isEmpty && s.utf8.allSatisfy { ($0 >= 48 && $0 <= 57) || ($0 >= 97 && $0 <= 102) } }

    /// Publica a chave de chat com a prova de que é deste endereço.
    public static func registrar(_ c: Carteira, ts: Int64, nonce: String) throws -> PedidoAssinado {
        let cartao = try c.cartaoChat(epoca: Tranca.epoca(unix: ts))
        return try Pedido.assinado(carteira: c, metodo: "POST", caminho: "/chat/pubkey/register",
                                   corpo: Array("{\"epoca\":\(cartao.epoca),\"pubkey\":\"\(cartao.pubkey)\",\"assinatura\":\"\(cartao.assinatura)\"}".utf8), ts: ts, nonce: nonce)
    }

    /// `tsMensagem` = horário ISO 8601 com fuso (ex.: 2026-12-07T03:00:00Z); entra na prova do remetente.
    public static func enviar(_ c: Carteira, cartao: CartaoChat, texto: String, tsMensagem: String, mu: [UInt8], nonceAes: [UInt8], ts: Int64, nonce: String) throws -> PedidoAssinado {
        guard Pedido.enderecoValido(cartao.endereco) else { throw ErroPedido.enderecoInvalido }
        guard (20...35).contains(tsMensagem.utf8.count), tsMensagem.utf8.allSatisfy({ ($0 >= 48 && $0 <= 58) || [84, 90, 46, 43, 45].contains($0) }) else { throw ErroChat.horarioInvalido }
        let f = try c.cifrarPara(cartao, texto: texto, ts: tsMensagem, mu: mu, nonce: nonceAes, epocaDeAgora: Tranca.epoca(unix: ts))
        guard [f.token, f.nonce, f.ciphertext, f.remetenteChave, f.remetenteAssinatura].allSatisfy(soHex) else { throw ErroChat.textoInvalido }
        let corpo = "{\"to_address\":\"\(cartao.endereco)\",\"timestamp\":\"\(tsMensagem)\",\"encrypted\":{\"epoca\":\(f.epoca),\"token\":\"\(f.token)\",\"nonce\":\"\(f.nonce)\",\"ciphertext\":\"\(f.ciphertext)\",\"remetente\":{\"chave\":\"\(f.remetenteChave)\",\"assinatura\":\"\(f.remetenteAssinatura)\"}}}"
        return try Pedido.assinado(carteira: c, metodo: "POST", caminho: "/chat/send", corpo: Array(corpo.utf8), ts: ts, nonce: nonce)
    }

    /// Lê a caixa de entrada: as mensagens vêm fechadas e o nó não apaga nada.
    public static func caixa(_ c: Carteira, ts: Int64, nonce: String) throws -> PedidoAssinado {
        try Pedido.assinado(carteira: c, metodo: "POST", caminho: "/chat/inbox", corpo: Array("{}".utf8), ts: ts, nonce: nonce)
    }

    /// Confirma as mensagens que este aparelho conseguiu abrir, para os nós poderem apagar.
    public static func confirmar(_ c: Carteira, ids: [String], ts: Int64, nonce: String) throws -> PedidoAssinado {
        let lista = Set(ids).sorted()
        guard !lista.isEmpty, lista.count <= 500, lista.allSatisfy({ soHex($0) && (16...64).contains($0.utf8.count) }) else { throw ErroChat.idsInvalidos }
        let a = hex(c.assinar(Chat.mensagemConfirmacao(endereco: c.endereco, ts: String(ts), ids: lista)))
        let corpo = "{\"ids\":[\(lista.map { "\"\($0)\"" }.joined(separator: ","))],\"prova\":{\"chave\":\"\(c.chavePublica)\",\"ts\":\"\(ts)\",\"assinatura\":\"\(a)\"}}"
        return try Pedido.assinado(carteira: c, metodo: "POST", caminho: "/chat/confirmar", corpo: Array(corpo.utf8), ts: ts, nonce: nonce)
    }
}
#endif
