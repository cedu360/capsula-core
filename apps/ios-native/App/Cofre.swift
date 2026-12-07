import CapsulaCore
import Foundation
import Security

struct ErroCofre: LocalizedError {
    let status: OSStatus
    var errorDescription: String? { "Não consegui gravar no cofre do iPhone (erro \(status))." }
}

/// Guarda a frase da carteira no Keychain, só neste aparelho (não vai para o
/// iCloud nem para backup). A assinatura não tem contador: além da frase, não
/// há nada para guardar.
enum Cofre {
    private static let servico = "app.capsula.carteira"

    private static func base(_ conta: String) -> [String: Any] {
        [kSecClass as String: kSecClassGenericPassword, kSecAttrService as String: servico, kSecAttrAccount as String: conta]
    }

    static func ler(_ conta: String) -> Data? {
        var q = base(conta)
        q[kSecReturnData as String] = true
        q[kSecMatchLimit as String] = kSecMatchLimitOne
        var out: CFTypeRef?
        return SecItemCopyMatching(q as CFDictionary, &out) == errSecSuccess ? out as? Data : nil
    }

    /// Só volta depois de o Keychain confirmar a gravação.
    static func gravar(_ conta: String, _ dados: Data) throws {
        let novo: [String: Any] = [kSecValueData as String: dados,
                                   kSecAttrAccessible as String: kSecAttrAccessibleWhenUnlockedThisDeviceOnly]
        var status = SecItemUpdate(base(conta) as CFDictionary, novo as CFDictionary)
        if status == errSecItemNotFound {
            status = SecItemAdd(base(conta).merging(novo) { $1 } as CFDictionary, nil)
        }
        guard status == errSecSuccess else { throw ErroCofre(status: status) }
    }

    static func apagar(_ conta: String) { SecItemDelete(base(conta) as CFDictionary) }

    /// Há uma carteira guardada? Pergunta só se o item existe, sem ler a frase.
    static var temCarteira: Bool {
        var q = base("frase")
        q[kSecMatchLimit as String] = kSecMatchLimitOne
        return SecItemCopyMatching(q as CFDictionary, nil) == errSecSuccess
    }

    static var frase: String? { ler("frase").map { String(decoding: $0, as: UTF8.self) } }
    static func guardarFrase(_ f: String) throws { try gravar("frase", Data(f.utf8)) }

    /// Conversas já abertas neste aparelho (JSON). O nó apaga a mensagem depois de lida.
    static var conversas: Data? {
        get { ler("conversas") }
        set { if let newValue { try? gravar("conversas", newValue) } else { apagar("conversas") } }
    }

    /// Apaga a frase e as conversas deste aparelho.
    static func apagarCarteira() { apagar("frase"); apagar("conversas") }
}
