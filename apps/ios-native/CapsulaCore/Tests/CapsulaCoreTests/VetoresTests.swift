// Confere o núcleo com os vetores gerados pelo Python do nó:
//   vetores_assinatura.json = cópia de capsula/tests/vetores_assinatura.json
//   vetores_carteira.json   = números → frase → semente → pública → endereço
import Foundation
import XCTest
@testable import CapsulaCore

final class VetoresTests: XCTestCase {
    func json(_ nome: String) throws -> [String: Any] {
        let url = Bundle.module.url(forResource: "Vetores/\(nome)", withExtension: "json")!
        return try JSONSerialization.jsonObject(with: Data(contentsOf: url)) as! [String: Any]
    }

    func testMistura() throws {
        for v in try json("vetores_assinatura")["mistura"] as! [[String: Any]] {
            XCTAssertEqual(hex(shake256(deHex(v["entrada"] as! String)!, saida: v["saida"] as! Int)), v["shake256"] as! String)
        }
    }

    func testSha() {
        XCTAssertEqual(hex(sha256(Array("abc".utf8))), "ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad")
        XCTAssertEqual(hex(sha512(Array("abc".utf8))),
                       "ddaf35a193617abacc417349ae20413112e6fa4e89a97ea20a9eeee64b55d39a2192992a274fc1a836ba3c23a3feebbd454d4423643ce80e2a9ac94fa54ca49f")
    }

    /// Os três níveis, byte a byte iguais ao Python do nó, e as fraudes recusadas.
    func testAssinaturaDoNo() throws {
        let v = try json("vetores_assinatura")
        for c in v["chaves"] as! [[String: Any]] {
            let nivel = Nivel.porNome(c["nivel"] as! String)!
            let chave = try ChaveCapsula(semente: deHex(c["semente"] as! String)!, nivel: nivel)
            XCTAssertEqual(hex(chave.ident), c["ident"] as! String)
            XCTAssertEqual(hex(chave.topo), c["topo"] as! String)
            XCTAssertEqual(hex(chave.publica), c["publica"] as! String)
            XCTAssertEqual(enderecoDe(publica: chave.publica), c["endereco"] as! String)
            for a in c["assinaturas"] as! [[String: Any]] {
                let msg = deHex(a["mensagem"] as! String)!
                let s = chave.assinar(msg)
                XCTAssertEqual(s.count, nivel.tamanho)
                // o sorteio: R, os índices da floresta, a árvore (64 bits sem sinal) e a folha
                let R = Array(s[(5 + 2 * nivel.n)..<(5 + 3 * nivel.n)])
                XCTAssertEqual(hex(R), a["R"] as! String)
                let lugar = Misturas(nivel, chave.ident).sortear(R, chave.topo, msg)
                XCTAssertEqual(lugar.indices, a["floresta"] as! [Int])
                XCTAssertEqual(String(lugar.arvore), "\(a["arvore"]!)")
                XCTAssertEqual(lugar.folha, a["folha"] as! Int)
                XCTAssertEqual(hex(sha256(s)), a["sha256_da_assinatura"] as! String, nivel.nome)
                if let inteira = a["assinatura"] as? String { XCTAssertEqual(hex(s), inteira) }
                XCTAssertTrue(conferir(publica: chave.publica, dados: msg, assinatura: s))
                XCTAssertEqual(chave.assinar(msg), s)              // sem contador: a mesma mensagem dá a mesma assinatura
                // fraudes: mensagem trocada, um byte trocado (no começo, no meio e no fim), outra chave, tamanho errado
                XCTAssertFalse(conferir(publica: chave.publica, dados: msg + [1], assinatura: s))
                for onde in [3, 40, s.count / 2, s.count - 1] {
                    var ruim = s; ruim[onde] ^= 1
                    XCTAssertFalse(conferir(publica: chave.publica, dados: msg, assinatura: ruim), "byte \(onde)")
                }
                var outra = chave.publica; outra[0] ^= 1
                XCTAssertFalse(conferir(publica: outra, dados: msg, assinatura: s))
                XCTAssertFalse(conferir(publica: chave.publica, dados: msg, assinatura: Array(s.dropLast())))
                XCTAssertFalse(conferir(publica: chave.publica, dados: msg, assinatura: s + [0]))
            }
        }
        XCTAssertEqual(v["nivel_da_rede"] as! String, "forte")
        XCTAssertEqual(Nivel.forte.tamanho, 49925)
    }

    func testEmbrulho() throws {
        let e = try json("vetores_assinatura")["embrulho"] as! [String: String]
        XCTAssertEqual(hex(Pedido.embrulhar(assinatura: deHex(e["assinatura"]!)!, corpo: deHex(e["corpo"]!)!, assinaturaTx: deHex(e["assinatura_tx"]!)!)), e["viaja"]!)
    }

    func testCarteira() throws {
        let v = try json("vetores_carteira")
        let numeros = v["numeros"] as! [Int]
        let frase = try Frase.deNumeros(numeros)
        XCTAssertEqual(frase, v["frase"] as! String)
        XCTAssertEqual(try Frase.numeros(frase), numeros)
        let seed = Frase.seed(frase)
        XCTAssertEqual(hex(seed), v["seed"] as! String)
        let sem = Frase.sementeDaAssinatura(seed: seed)
        XCTAssertEqual(hex(sem), v["semente_assinatura"] as! String)
        let carteira = try Carteira(frase: frase).antiga()!   // este vetor é o da carteira comum (endereço antigo)
        XCTAssertEqual(carteira.chavePublica, v["publica"] as! String)
        XCTAssertEqual(carteira.endereco, v["endereco"] as! String)
        for a in v["assinaturas"] as! [[String: Any]] {
            let s = carteira.assinar(deHex(a["mensagem_hex"] as! String)!)
            XCTAssertEqual(s.count, a["tamanho"] as! Int)
            XCTAssertEqual(hex(sha256(s)), a["sha256"] as! String)
        }
        XCTAssertEqual(Frase.deEntropia(Array(0..<32)), frase)
        // 12 palavras (carteira criada no site) também valem, por palavras ou por números
        let doze = "abandon abandon abandon abandon abandon abandon abandon abandon abandon abandon abandon about"
        try Frase.validar(doze)
        XCTAssertEqual(try Frase.deNumeros(try Frase.numeros(doze)), doze)
        XCTAssertEqual(hex(Frase.seed(doze)), "5eb00bbddcf069084889a8ab9155568165f5c453ccb85e70811aaed6f6da5fc19a5ac40b389cd370d086206dec8aa6c43daea6690f20ad3d8d48b2d2ce9e38e4")
    }

    func testFraseErrada() {
        XCTAssertThrowsError(try Frase.deNumeros([1, 2, 3]))
        XCTAssertThrowsError(try Frase.deNumeros(Array(repeating: 2049, count: 24)))
        XCTAssertThrowsError(try Frase.deNumeros(Array(1...24)))            // conferência não bate
        XCTAssertThrowsError(try Frase.validar("abandon banana"))
    }

    func testMensagens() {
        XCTAssertEqual(String(decoding: Mensagem.tx(de: "CAPSa", nonce: "ff", para: "CAPSb", valor: 150000000), as: UTF8.self),
                       "capsula-tx-v1\nCAPSa\nff\nCAPSb\n150000000\nCEDUCOIN")
        XCTAssertEqual(String(decoding: Mensagem.requisicao(metodo: "post", caminho: "/token/transfer", ts: "1", nonce: "ab", hashCorpo: "00"), as: UTF8.self),
                       "capsula-req-v1\nPOST\n/token/transfer\n1\nab\n00")
    }
}

final class QrTests: XCTestCase {
    func testIdaEVolta() throws {
        let frase = Frase.deEntropia(Array(0..<32))
        let qr = try Frase.paraQr(frase)
        XCTAssertTrue(qr.hasPrefix("CAPSULA-24:0001 0065 1031 0065 "))
        XCTAssertEqual(qr.count, 10 + 1 + 24 * 5 - 1)
        XCTAssertEqual(try Frase.deQr(qr), frase)
        XCTAssertEqual(try Frase.deQr("  \(qr)\n"), frase)
        XCTAssertEqual(Frase.quatro(7), "0007"); XCTAssertEqual(Frase.quatro(2048), "2048")
        XCTAssertThrowsError(try Frase.deQr("https://exemplo.com"))
        XCTAssertThrowsError(try Frase.deQr(String(qr.dropLast(5))))
        XCTAssertThrowsError(try Frase.deQr(qr.replacingOccurrences(of: "0065 1031", with: "0066 1031")))
        let doze = "abandon abandon abandon abandon abandon abandon abandon abandon abandon abandon abandon about"
        XCTAssertEqual(try Frase.deQr(try Frase.paraQr(doze)), doze)
    }
}

final class SorteioTests: XCTestCase {
    func testMistura() throws {
        let sistema = [UInt8](0..<32)
        let foto = sha256(Array("foto de teste".utf8))
        // mesmo valor do Python: shake_256(b"\\x07sorteio" + sistema + foto)
        XCTAssertEqual(hex(Sorteio.misturar(doSistema: sistema, resumoDaFoto: foto)), "44772345d39d68d0174f7ae8a2028bf974e3109d883c52c39fd237d1fcf287ec")
        XCTAssertNotEqual(Sorteio.misturar(doSistema: sistema, resumoDaFoto: sha256([1])), Sorteio.misturar(doSistema: sistema, resumoDaFoto: foto))
        XCTAssertNotEqual(Sorteio.misturar(doSistema: [UInt8](repeating: 0, count: 32), resumoDaFoto: foto), Sorteio.misturar(doSistema: sistema, resumoDaFoto: foto))
        try Frase.validar(Frase.deEntropia(Sorteio.misturar(doSistema: sistema, resumoDaFoto: foto)))
    }
}

final class ValorTests: XCTestCase {
    func testValores() {
        XCTAssertEqual(Valor.paraMicro("1,5"), 150000000)
        XCTAssertEqual(Valor.paraMicro("0.00000001"), 1)
        XCTAssertEqual(Valor.paraMicro("10000"), 1000000000000)
        for ruim in ["", "0", "-1", "1.123456789", "abc", "1e5", "1..2", " "] { XCTAssertNil(Valor.paraMicro(ruim), ruim) }
        XCTAssertEqual(Valor.decimal(150000000), "1.5")
        XCTAssertEqual(Valor.decimal(1), "0.00000001")
        XCTAssertEqual(Valor.decimal(1000000000000), "10000")
        XCTAssertEqual(Valor.mostrar(1.5), "1,5")
        XCTAssertEqual(Valor.mostrar(0), "0")
    }
}

final class PedidoTests: XCTestCase {
    func testTransferencia() throws {
        let c = try Carteira(semente: [UInt8](repeating: 9, count: 32))
        let para = "CAPS" + String(repeating: "ab", count: 20)
        let nonce = "00112233445566778899aabbccddeeff"
        let p = try Pedido.transferencia(carteira: c, para: para, micro: 150000000, ts: 1700000000, nonce: nonce)
        // o que viaja: tamanho + assinatura do pedido, tamanho + assinatura da transação, corpo de verdade
        let t = Nivel.forte.tamanho
        func be32(_ em: Int) -> Int { p.corpo[em..<(em + 4)].reduce(0) { $0 * 256 + Int($1) } }
        XCTAssertEqual(be32(0), t); XCTAssertEqual(be32(4 + t), t)
        let aReq = Array(p.corpo[4..<(4 + t)])
        let aTx = Array(p.corpo[(8 + t)..<(8 + 2 * t)])
        let corpo = Array(p.corpo[(8 + 2 * t)...])
        XCTAssertEqual(String(decoding: corpo, as: UTF8.self), "{\"to\":\"\(para)\",\"amount\":1.5,\"token\":\"CEDUCOIN\"}")
        XCTAssertEqual(p.cabecalhos["X-Capsula-Assinatura"], "corpo")
        let pub = deHex(c.chavePublica)!
        XCTAssertTrue(conferir(publica: pub, dados: Mensagem.requisicao(metodo: "POST", caminho: "/token/transfer", ts: "1700000000", nonce: nonce, hashCorpo: hex(sha256(corpo))), assinatura: aReq))
        let tx = try JSONSerialization.jsonObject(with: Data(p.cabecalhos["X-Capsula-Tx"]!.utf8)) as! [String: Any]
        XCTAssertEqual(tx["valor"] as! Int, 150000000)
        XCTAssertEqual(tx["para"] as! String, para)
        XCTAssertNil(tx["assinatura"])
        XCTAssertTrue(conferir(publica: pub, dados: Mensagem.tx(de: c.endereco, nonce: nonce, para: para, valor: 150000000), assinatura: aTx))
        XCTAssertFalse(conferir(publica: pub, dados: Mensagem.tx(de: c.endereco, nonce: nonce, para: para, valor: 150000001), assinatura: aTx))
        XCTAssertLessThan(p.cabecalhos.values.reduce(0) { $0 + $1.count }, 400, "cabeçalhos pequenos")
        XCTAssertThrowsError(try Pedido.transferencia(carteira: c, para: "CAPS\",\"x", micro: 1, ts: 1, nonce: nonce))
    }
}

final class TrancaTests: XCTestCase {
    func vetores() throws -> [String: Any] {
        let url = Bundle.module.url(forResource: "Vetores/vetores_tranca", withExtension: "json")!
        return try JSONSerialization.jsonObject(with: Data(contentsOf: url)) as! [String: Any]
    }

    func testMisturaTabelaERuido() throws {
        let v = try vetores()
        for m in v["mistura"] as! [[String: Any]] {
            let partes = (m["partes"] as! [String]).map { deHex($0)! }
            var tudo = [UInt8]()
            for (i, p) in partes.enumerated() { if i > 0 { tudo.append(0x7c) }; tudo += p }
            XCTAssertEqual(hex(shake256(tudo, saida: m["saida"] as! Int)), m["shake256"] as! String)
        }
        XCTAssertEqual(hex(Tranca.h(16, Array("teste".utf8))), "4d1787ac7071de5e692b26b99a091289")
        let t = v["tabela"] as! [String: Any]
        XCTAssertEqual(hex(Tranca.mapa), t["mapa"] as! String)
        XCTAssertEqual(Array(Tranca.a[0..<8]), t["primeiros_8"] as! [Int])
        var bytes = [UInt8](); bytes.reserveCapacity(Tranca.a.count * 2)
        for x in Tranca.a { bytes.append(UInt8(x >> 8)); bytes.append(UInt8(x & 255)) }
        XCTAssertEqual(hex(sha256(bytes)), t["sha256"] as! String)
        let r = (v["ruido"] as! [[String: Any]])[0]
        XCTAssertEqual(Array(Tranca.ruido(r["etiqueta"] as! String, deHex(r["semente"] as! String)!, 5120)[0..<24]), r["primeiros_24"] as! [Int])
    }

    func testChavesTrancarEAbrir() throws {
        for c in try vetores()["chaves"] as! [[String: Any]] {
            let chave = Tranca.Chave(semente: deHex(c["semente"] as! String)!)
            XCTAssertEqual(hex(sha256(chave.publica)), c["sha256_da_publica"] as! String)
            XCTAssertEqual(hex(Tranca.digital(chave.publica)), c["digital"] as! String)
            if let p = c["publica"] as? String { XCTAssertEqual(hex(chave.publica), p) }
            let t = Tranca.trancar(publica: chave.publica, mu: deHex(c["mu"] as! String)!)!
            XCTAssertEqual(hex(sha256(t.pacote)), c["sha256_do_pacote"] as! String)
            if let p = c["pacote"] as? String { XCTAssertEqual(hex(t.pacote), p) }
            XCTAssertEqual(hex(t.segredo), c["segredo"] as! String)
            XCTAssertEqual(hex(Tranca.abrir(chave, pacote: t.pacote)!), c["segredo"] as! String)
            var mexido = t.pacote; mexido[77] ^= 4
            XCTAssertEqual(hex(Tranca.abrir(chave, pacote: mexido)!), c["segredo_do_pacote_mexido_no_byte_77"] as! String)
        }
        XCTAssertFalse(Tranca.publicaValida([UInt8](repeating: 0x80, count: 10240)))
        XCTAssertFalse(Tranca.publicaValida([UInt8](repeating: 0, count: 10239)))
    }

    func testEpocasECarteiras() throws {
        let v = try vetores()
        for e in v["epocas"] as! [[String: Any]] {
            if let h = e["horario_unix"] as? NSNumber { XCTAssertEqual(Tranca.epoca(unix: h.int64Value), e["epoca"] as! Int) }
            else { XCTAssertEqual(hex(Tranca.sementeDaEpoca(sementeDoChat: deHex(e["semente"] as! String)!, epoca: e["epoca"] as! Int)), e["semente_da_epoca"] as! String) }
        }
        for c in v["carteiras"] as! [[String: Any]] {
            let sem = Chat.sementeDoChat(seed: Frase.seed(c["frase"] as! String, senhaExtra: c["senha_extra"] as! String))
            XCTAssertEqual(hex(sem), c["semente_do_chat"] as! String)
            XCTAssertEqual(hex(sha256(Tranca.Chave(semente: Tranca.sementeDaEpoca(sementeDoChat: sem, epoca: c["epoca"] as! Int)).publica)), c["sha256_da_publica_da_epoca"] as! String)
        }
    }

    /// Textos assinados do cartão e da mensagem, e o cartão com prova (sem depender do CryptoKit).
    func testTextosEProvas() throws {
        let v = try vetores()
        let k = v["cartao"] as! [String: Any]
        XCTAssertEqual(hex(sha256(Chat.mensagemCartao(endereco: k["endereco"] as! String, epoca: k["epoca"] as! Int, pubkey: k["pubkey"] as! String))), k["sha256_do_texto_assinado"] as! String)
        let m = v["mensagem"] as! [String: Any], e = m["encrypted"] as! [String: Any]
        let cif = Cifrado(epoca: e["epoca"] as! Int, token: e["token"] as! String, nonce: e["nonce"] as! String, ciphertext: e["ciphertext"] as! String)
        XCTAssertEqual(hex(sha256(Chat.mensagemRemetente(de: m["de"] as! String, para: m["para"] as! String, ts: m["timestamp"] as! String, cif))), m["sha256_do_texto_assinado_pelo_remetente"] as! String)
        let bob = try Carteira(frase: m["frase_de_quem_recebe"] as! String).antiga()!   // vetor do nó feito com a carteira comum
        XCTAssertEqual(bob.endereco, m["para"] as! String)
        // o token do vetor abre com a chave do Bob e dá o segredo do vetor
        XCTAssertEqual(hex(Tranca.abrir(bob.chaveDoChat(epoca: cif.epoca)!, pacote: deHex(cif.token)!)!), m["segredo"] as! String)
        let cartao = try bob.cartaoChat(epoca: 2976)
        XCTAssertTrue(Chat.cartaoValido(cartao, epocaDeAgora: 2976))
        XCTAssertFalse(Chat.cartaoValido(cartao, epocaDeAgora: 2974))   // época no futuro
        XCTAssertEqual(String(decoding: Chat.mensagemConfirmacao(endereco: "e", ts: "9", ids: ["bb", "aa", "bb"]), as: UTF8.self), "capsula-chat-ack-v1\ne\n9\naa,bb")
    }

    #if canImport(CryptoKit)
    /// Mensagem inteira do nó: abre com a frase de quem recebe, e refeita com o mesmo sorteio sai igual byte a byte.
    func testMensagemDoNo() throws {
        let m = try vetores()["mensagem"] as! [String: Any], e = m["encrypted"] as! [String: Any]
        let bob = try Carteira(frase: m["frase_de_quem_recebe"] as! String).antiga()!   // vetor do nó feito com a carteira comum
        let cif = Cifrado(epoca: e["epoca"] as! Int, token: e["token"] as! String, nonce: e["nonce"] as! String, ciphertext: e["ciphertext"] as! String)
        let aberta = try bob.decifrar(de: m["de"] as! String, ts: m["timestamp"] as! String, cif)
        XCTAssertEqual(aberta.texto, m["texto"] as! String)
        XCTAssertFalse(aberta.verificado)
        let meu = try Chat.cifrar(m["texto"] as! String, epoca: cif.epoca, pubkeyDestino: hex(bob.chaveDoChat(epoca: cif.epoca)!.publica), mu: deHex(m["mu"] as! String)!, nonce: deHex(cif.nonce)!)
        XCTAssertEqual(meu.token, cif.token)
        XCTAssertEqual(meu.ciphertext, cif.ciphertext)
    }

    func testIdaEVoltaComProvas() throws {
        let ana = try Carteira(frase: String(repeating: "abandon ", count: 23) + "art")
        let bia = try Carteira(frase: Frase.deEntropia([UInt8](repeating: 5, count: 32)))
        let cartao = try bia.cartaoChat(epoca: 2976)
        let ts = "2026-12-07T03:00:00.000Z"
        let cif = try ana.cifrarPara(cartao, texto: "oi, Bia", ts: ts, mu: [UInt8](repeating: 9, count: 16), nonce: [UInt8](repeating: 3, count: 12), epocaDeAgora: 2976)
        let aberta = try bia.decifrar(de: ana.endereco, ts: ts, cif)
        XCTAssertEqual(aberta.texto, "oi, Bia")
        XCTAssertTrue(aberta.verificado)
        XCTAssertFalse(try bia.decifrar(de: bia.endereco, ts: ts, cif).verificado)
        let p = try ChatPedidos.enviar(ana, cartao: cartao, texto: "oi", tsMensagem: ts, mu: [UInt8](repeating: 9, count: 16), nonceAes: [UInt8](repeating: 3, count: 12), ts: 2976 * 604800, nonce: String(repeating: "ab", count: 16))
        XCTAssertEqual(p.caminho, "/chat/send")
        XCTAssertNoThrow(try ChatPedidos.confirmar(bia, ids: [String(repeating: "a", count: 32)], ts: 1, nonce: String(repeating: "ab", count: 16)))
        XCTAssertThrowsError(try ChatPedidos.confirmar(bia, ids: ["xyz"], ts: 1, nonce: String(repeating: "ab", count: 16)))
    }
    #endif
}

/// Tríade igual ao protótipo do nó (capsula/estudos/triade_capsula.py), byte a byte.
final class TriadeTests: XCTestCase {
    func vetores() throws -> [String: Any] {
        let url = Bundle.module.url(forResource: "Vetores/vetores_triade", withExtension: "json")!
        return try JSONSerialization.jsonObject(with: Data(contentsOf: url)) as! [String: Any]
    }

    func testIgualAoPython() throws {
        let v = try vetores()
        let pontas = Triade.pontasDe24Palavras(v["palavras"] as! String)!
        let ident = deHex(v["ident"] as! String)!, msg = deHex(v["mensagem"] as! String)!
        for c in v["casos"] as! [[String: Any]] {
            let nivel = Nivel.porNome(c["nivel"] as! String)!, frase = c["frase"] as! String, voltas = c["voltas"] as! Int
            let ficha = try Triade.criar(pontas: pontas, ident: ident, modo: UInt8(c["modo"] as! Int), frase: frase, nivel: nivel, voltas: voltas)
            XCTAssertEqual(ficha.texto(), c["ficha"] as! String)
            XCTAssertEqual(hex(ficha.centro), c["centro"] as! String)
            XCTAssertEqual(ficha.endereco, c["endereco"] as! String)
            XCTAssertEqual(try Triade.Ficha(texto: c["ficha"] as! String), ficha)
            for a in c["assinaturas"] as! [[String: Any]] {
                var mapa = [Int: [UInt8]]()
                for q in a["pontas"] as! [Int] { mapa[q] = pontas[q] }
                var s = try Triade.abrir(ficha: ficha, pontas: mapa, frase: frase, voltas: voltas).assinar(msg)
                XCTAssertEqual(s.count, a["tamanho"] as! Int)
                XCTAssertEqual(hex(sha256(s)), a["sha256"] as! String)
                XCTAssertTrue(Triade.conferir(centro: ficha.centro, dados: msg, assinatura: s))
                XCTAssertFalse(Triade.conferir(centro: ficha.centro, dados: msg + [1], assinatura: s))
                s[200] ^= 1
                XCTAssertFalse(Triade.conferir(centro: ficha.centro, dados: msg, assinatura: s))
            }
        }
    }

    func testUmaPontaNaoAssina() throws {
        let v = try vetores()
        let pontas = Triade.pontasDe24Palavras(v["palavras"] as! String)!
        let f = try Triade.criar(pontas: pontas, ident: deHex(v["ident"] as! String)!, nivel: .rapida, voltas: 64)
        XCTAssertThrowsError(try Triade.abrir(ficha: f, pontas: [0: pontas[0]]))
        XCTAssertThrowsError(try Triade.abrir(ficha: f, pontas: [0: pontas[0], 1: Array("outra ponta qualquer".utf8)]))
    }

    /// A carteira da rede: das 24 palavras ao centro, ao endereço e à assinatura (vetores do nó).
    func testCarteiraDaRede() throws {
        let url = Bundle.module.url(forResource: "Vetores/vetores_triade_rede", withExtension: "json")!
        let v = try JSONSerialization.jsonObject(with: Data(contentsOf: url)) as! [String: Any]
        for c in v["casos"] as! [[String: Any]] {
            let palavras = c["palavras"] as! String, senha = c["senha_extra"] as! String
            let seed = Frase.seed(palavras, senhaExtra: senha)
            XCTAssertEqual(hex(seed), c["seed"] as! String)
            XCTAssertEqual(hex(Triade.baseDaSeed(seed)), c["base"] as! String)
            let pontas = Triade.pontasDaSeed(seed)
            XCTAssertEqual(pontas.map { hex($0) }, c["pontas"] as! [String])
            XCTAssertEqual(hex(Triade.identDasPontas(pontas)), c["ident"] as! String)
            let w = try Carteira(frase: palavras, senhaExtra: senha)
            XCTAssertTrue(w.emTriade)
            XCTAssertEqual(w.chavePublica, c["centro"] as! String)
            XCTAssertEqual(w.endereco, c["endereco"] as! String)
            let antiga = w.antiga()!
            XCTAssertEqual(antiga.chavePublica, c["chave_antiga"] as! String)
            XCTAssertEqual(antiga.endereco, c["endereco_antigo"] as! String)
            let msg = deHex(c["mensagem_hex"] as! String)!
            let s = w.assinar(msg)
            XCTAssertEqual(s.count, c["assinatura_tamanho"] as! Int)
            XCTAssertEqual(hex(Array(s[0..<4])), c["assinatura_cabecalho"] as! String)
            XCTAssertEqual(hex(sha256(s)), c["assinatura_sha256"] as! String)
            XCTAssertTrue(conferirDono(chave: w.publica, dados: msg, assinatura: s))
            XCTAssertFalse(conferirDono(chave: antiga.publica, dados: msg, assinatura: s))
            XCTAssertTrue(conferirDono(chave: antiga.publica, dados: msg, assinatura: antiga.assinar(msg)))
        }
    }
}
