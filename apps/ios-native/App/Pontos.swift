import SwiftUI

/// Número entre 0 e 1 que depende só de `n` (cada ponto tem sempre o mesmo jeito).
private func acaso(_ n: Int) -> Double {
    var x = UInt32(truncatingIfNeeded: n) &* 374761393 &+ 668265263
    x = (x ^ (x >> 13)) &* 1274126177
    return Double((x ^ (x >> 16)) & 0xFFFF) / 65535
}

/// Fundo de constelação inspirado na matriz de 9 reinos da Capsula.
/// Cada ponto boia suavemente em volta do seu lugar; perto do dedo os pontos se
/// afastam, crescem, acendem e revelam linhas sutis de conexão. `forte` = tela de
/// abertura (halo atmosférico + constelação mais presente); nas outras fica discreto.
/// `animado = false` desenha parado (robô de telas).
struct Pontos: View {
    var forte: Bool
    var animado = true
    @State private var toque: CGPoint?
    @State private var ultimo = CGPoint.zero
    @State private var mudou = Date.distantPast
    @State private var inicio = Date()

    var body: some View {
        TimelineView(.animation(minimumInterval: 1.0 / 30, paused: !animado)) { linha in
            Canvas { tela, tamanho in
                let tempo = animado ? linha.date.timeIntervalSince(inicio) : 0
                let desde = linha.date.timeIntervalSince(mudou)
                // acende rápido ao tocar e apaga aos poucos ao soltar
                let forca = toque != nil ? min(1, desde / 0.18) : max(0, 1 - desde / 0.9)
                desenhar(&tela, tamanho, tempo, forca)
            }
        }
        .contentShape(Rectangle())
        .gesture(
            DragGesture(minimumDistance: 0)
                .onChanged { g in
                    if toque == nil { mudou = Date() }
                    toque = g.location
                    ultimo = g.location
                }
                .onEnded { _ in
                    toque = nil
                    mudou = Date()
                }
        )
        .accessibilityHidden(true)
    }

    private func corInter(_ perto: Double) -> Color {
        if perto > 0.55 {
            let t = (perto - 0.55) / 0.45
            return Color(red: (0x8C + (0xE6 - 0x8C) * t) / 255,
                         green: (0xE8 + (0xFB - 0xE8) * t) / 255,
                         blue: 1)
        }
        return Color(red: (0x5A + (0x8C - 0x5A) * perto) / 255,
                     green: (0x8B + (0xE8 - 0x8B) * perto) / 255,
                     blue: 1)
    }

    private func desenhar(_ tela: inout GraphicsContext, _ tamanho: CGSize, _ tempo: Double, _ forca: Double) {
        // Halo atmosférico suave atrás do topo, ancorado na paleta oficial da logo
        let haloAlfa = forte ? 0.16 : 0.08
        let centroTopo = CGPoint(x: tamanho.width * 0.5, y: tamanho.height * 0.18)
        let gradTopo = Gradient(colors: [Cor.marca.opacity(haloAlfa), .clear])
        tela.fill(Path(CGRect(origin: .zero, size: tamanho)),
                  with: .radialGradient(gradTopo, center: centroTopo, startRadius: 0, endRadius: tamanho.width * 0.95))
        if forte {
            let centroBase = CGPoint(x: tamanho.width * 0.85, y: tamanho.height * 0.82)
            let gradBase = Gradient(colors: [Cor.nucleo.opacity(0.07), .clear])
            tela.fill(Path(CGRect(origin: .zero, size: tamanho)),
                      with: .radialGradient(gradBase, center: centroBase, startRadius: 0, endRadius: tamanho.width * 0.75))
        }

        let passo = 34.0, boia = 6.5, alcance = 115.0, empurra = 24.0
        let colunas = Int(tamanho.width / passo) + 2
        let linhas = Int(tamanho.height / passo) + 2
        let brilho = forte ? 1.0 : 0.42
        let total = linhas * colunas

        var posX = [Double](repeating: 0, count: total)
        var posY = [Double](repeating: 0, count: total)
        var pertoArr = [Double](repeating: 0, count: total)

        for l in 0..<linhas {
            for c in 0..<colunas {
                let idx = l * colunas + c
                let n = l * 131 + c
                let a = acaso(n), b = acaso(n + 7919)
                let fase = a * 2 * Double.pi
                var x = (Double(c) - 0.5 + (a - 0.5) * 0.85) * passo + cos(tempo * (0.35 + b * 0.4) + fase) * boia
                var y = (Double(l) - 0.5 + (b - 0.5) * 0.85) * passo + sin(tempo * (0.30 + a * 0.4) + fase * 1.7) * boia
                var perto = 0.0
                if forca > 0.01 {
                    let dx = x - Double(ultimo.x), dy = y - Double(ultimo.y)
                    let d = max(1, (dx * dx + dy * dy).squareRoot())
                    perto = forca * exp(-(d * d) / (alcance * alcance))
                    x += dx / d * empurra * perto
                    y += dy / d * empurra * perto
                }
                posX[idx] = x; posY[idx] = y; pertoArr[idx] = perto
            }
        }

        // Linhas finas de constelação entre vizinhos próximos (acendem perto do dedo)
        let visivelBase = forte ? 0.055 : 0.018
        for l in 0..<linhas {
            for c in 0..<colunas {
                let idx = l * colunas + c
                let p1 = pertoArr[idx]
                if c + 1 < colunas {
                    let viz = idx + 1
                    let link = max(p1, pertoArr[viz])
                    if forte || link > 0.08 {
                        var path = Path()
                        path.move(to: CGPoint(x: posX[idx], y: posY[idx]))
                        path.addLine(to: CGPoint(x: posX[viz], y: posY[viz]))
                        tela.stroke(path, with: .color(corInter(link).opacity(min(0.45, visivelBase + link * 0.34))), lineWidth: 0.8)
                    }
                }
                if l + 1 < linhas {
                    let viz = idx + colunas
                    let link = max(p1, pertoArr[viz])
                    if forte || link > 0.08 {
                        var path = Path()
                        path.move(to: CGPoint(x: posX[idx], y: posY[idx]))
                        path.addLine(to: CGPoint(x: posX[viz], y: posY[viz]))
                        tela.stroke(path, with: .color(corInter(link).opacity(min(0.45, visivelBase + link * 0.34))), lineWidth: 0.8)
                    }
                }
            }
        }

        for l in 0..<linhas {
            for c in 0..<colunas {
                let idx = l * colunas + c
                let n = l * 131 + c
                let a = acaso(n), b = acaso(n + 7919)
                let fase = a * 2 * Double.pi
                let perto = pertoArr[idx]
                let pisca = 0.11 + 0.10 * (0.5 + 0.5 * sin(tempo * 0.8 + fase)) + b * 0.07
                let raio = 1.1 + b * 0.8 + perto * 1.9
                tela.fill(Path(ellipseIn: CGRect(x: posX[idx] - raio, y: posY[idx] - raio, width: raio * 2, height: raio * 2)),
                          with: .color(corInter(perto).opacity(min(1, pisca * brilho + perto * 0.78))))
            }
        }
    }
}
