package app.capsula.carteira

import android.os.Bundle
import android.view.WindowManager
import androidx.activity.ComponentActivity
import androidx.activity.compose.BackHandler
import androidx.activity.compose.setContent

class MainActivity : ComponentActivity() {
    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        // as 24 palavras aparecem na tela: sem print e sem miniatura nos apps recentes
        window.setFlags(WindowManager.LayoutParams.FLAG_SECURE, WindowManager.LayoutParams.FLAG_SECURE)
        val estado = (lastCustomNonConfigurationInstance as? Estado) ?: Estado(this)
        guardado = estado
        setContent {
            BackHandler(enabled = estado.tela !in setOf(Tela.INICIO, Tela.BOAS_VINDAS, Tela.ABRINDO)) {
                estado.aviso = null
                estado.tela = when {
                    estado.carteira == null -> Tela.BOAS_VINDAS
                    estado.tela == Tela.BLOCO -> Tela.EXPLORADOR
                    else -> Tela.INICIO
                }
            }
            App(estado)
        }
    }

    private var guardado: Estado? = null
    @Deprecated("mantém o estado ao girar a tela")
    override fun onRetainCustomNonConfigurationInstance(): Any? = guardado
}
