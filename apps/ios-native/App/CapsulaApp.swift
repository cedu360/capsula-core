import SwiftUI

@main
struct CapsulaApp: App {
    @StateObject private var estado = Estado()
    @Environment(\.scenePhase) private var fase

    var body: some Scene {
        WindowGroup {
            Raiz()
                .environmentObject(estado)
                .preferredColorScheme(.dark)
                .tint(Cor.marca)
                .onChange(of: fase) { nova in
                    // um minuto fora da frente fecha a sessão (ver Estado.voltouParaFrente)
                    if nova == .background { estado.saiuDaFrente() }
                    if nova == .active { estado.voltouParaFrente() }
                }
        }
    }
}
