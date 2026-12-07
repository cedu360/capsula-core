import XCTest

/// Robô de telas: abre o app no simulador com uma carteira de demonstração
/// (sem rede e sem Keychain), passa por todas as telas e guarda uma foto de cada.
final class RoboDeTelas: XCTestCase {
    override func setUp() { continueAfterFailure = false }

    private func foto(_ app: XCUIApplication, _ nome: String) {
        let a = XCTAttachment(screenshot: app.screenshot())
        a.name = nome
        a.lifetime = .keepAlways
        add(a)
    }

    func testCriarEImportar() {
        let app = XCUIApplication()
        app.launchArguments = ["-robo"]
        app.launch()
        XCTAssertTrue(app.buttons["Criar carteira nova"].waitForExistence(timeout: 20))
        foto(app, "1-boas-vindas")

        app.buttons["Criar carteira nova"].tap()
        // Primeiro a escolha (com ou sem foto); as palavras só aparecem depois.
        XCTAssertTrue(app.buttons["Gerar sem foto"].waitForExistence(timeout: 10))
        XCTAssertFalse(app.buttons["Criar carteira"].exists)
        foto(app, "2a-criar-escolha")
        app.buttons["Gerar sem foto"].tap()
        XCTAssertTrue(app.buttons["Criar carteira"].waitForExistence(timeout: 10))
        XCTAssertFalse(app.buttons["Criar carteira"].isEnabled)          // só libera depois de anotar
        foto(app, "2-criar")
        app.buttons["voltar"].tap()                                       // volta para a escolha
        app.buttons["voltar"].tap()

        app.buttons["Já tenho minhas 24 palavras"].tap()
        XCTAssertTrue(app.textFields["n1"].waitForExistence(timeout: 10))
        XCTAssertFalse(app.buttons["Entrar"].isEnabled)
        app.buttons["trocar"].tap()                                  // números são opcionais
        for i in 1...24 {
            let caixa = app.textFields["n\(i)"]
            caixa.tap()
            caixa.typeText("\(i)")
        }
        foto(app, "3-importar-em-blocos")
        app.buttons["Entrar"].tap()
        XCTAssertTrue(app.staticTexts["aviso"].waitForExistence(timeout: 10))   // conferência não bate
        foto(app, "3-importar-recusado")
    }

    func testCarteiraAberta() {
        let app = XCUIApplication()
        app.launchArguments = ["-robo", "-robo-com-carteira"]
        app.launch()
        XCTAssertTrue(app.staticTexts["saldo"].waitForExistence(timeout: 60))   // calcula a chave de verdade
        foto(app, "4-inicio")

        app.buttons["Enviar"].tap()
        XCTAssertTrue(app.buttons["Continuar"].waitForExistence(timeout: 10))
        XCTAssertFalse(app.buttons["Continuar"].isEnabled)
        app.textFields["destino"].tap()
        app.textFields["destino"].typeText("CAPS" + String(repeating: "a1", count: 20))
        app.textFields["valor"].tap()
        app.textFields["valor"].typeText("12.5")
        XCTAssertTrue(app.buttons["Continuar"].isEnabled)
        foto(app, "5-enviar")
        app.buttons["voltar"].tap()

        app.buttons["Receber"].tap()
        XCTAssertTrue(app.staticTexts["endereco"].waitForExistence(timeout: 10))
        foto(app, "6-receber")
        app.buttons["voltar"].tap()

        app.buttons["Ajustes"].tap()
        XCTAssertTrue(app.textFields["no"].waitForExistence(timeout: 10))
        foto(app, "7-ajustes")
        app.buttons["voltar"].tap()

        app.buttons["Blockchain"].tap()
        XCTAssertTrue(app.buttons["bloco-7"].waitForExistence(timeout: 10))
        foto(app, "8-explorador")
        app.buttons["bloco-7"].tap()
        XCTAssertTrue(app.staticTexts["Transferência"].waitForExistence(timeout: 10))
        foto(app, "9-bloco")
        app.buttons["voltar"].tap()
        XCTAssertTrue(app.buttons["bloco-7"].waitForExistence(timeout: 10))
        app.buttons["voltar"].tap()

        app.buttons["Mensagens"].tap()
        XCTAssertTrue(app.buttons["Enviar mensagem"].waitForExistence(timeout: 10))
        XCTAssertFalse(app.buttons["Enviar mensagem"].isEnabled)
        XCTAssertTrue(app.staticTexts["Remetente confirmado pela assinatura"].exists)
        foto(app, "10-mensagens")
    }
}
