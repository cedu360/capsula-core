// swift-tools-version:5.9
// Núcleo da carteira Capsula: assinatura, 24 números/palavras e endereço.
// Sem dependências de fora. Roda no iPhone e também no Linux/Mac para os testes
// (`swift test`), que conferem tudo com os vetores gerados pelo Python do nó.
import PackageDescription

let package = Package(
    name: "CapsulaCore",
    platforms: [.iOS(.v16), .macOS(.v13)],
    products: [.library(name: "CapsulaCore", targets: ["CapsulaCore"])],
    targets: [
        .target(name: "CapsulaCore"),
        .testTarget(name: "CapsulaCoreTests", dependencies: ["CapsulaCore"],
                    resources: [.copy("Vetores")]),
    ]
)
