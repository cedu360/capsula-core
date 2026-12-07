import SwiftUI

@main
struct CapsulaApp: App {
    @StateObject private var estado = Estado()

    var body: some Scene {
        WindowGroup {
            Raiz()
                .environmentObject(estado)
                .preferredColorScheme(.dark)
                .tint(Cor.marca)
        }
    }
}
