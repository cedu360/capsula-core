package app.capsula.carteira

import android.app.KeyguardManager
import android.os.Build
import android.os.Bundle
import android.view.WindowManager
import androidx.activity.compose.BackHandler
import androidx.activity.compose.setContent
import androidx.activity.result.contract.ActivityResultContracts
import androidx.biometric.BiometricManager
import androidx.biometric.BiometricManager.Authenticators.BIOMETRIC_WEAK
import androidx.biometric.BiometricManager.Authenticators.DEVICE_CREDENTIAL
import androidx.biometric.BiometricPrompt
import androidx.core.content.ContextCompat
import androidx.fragment.app.FragmentActivity

class MainActivity : FragmentActivity() {
    private lateinit var estado: Estado
    private val confirmar = registerForActivityResult(ActivityResultContracts.StartActivityForResult()) {
        if (it.resultCode == RESULT_OK) estado.desbloquear()
    }

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        // as 24 palavras aparecem na tela: sem print e sem miniatura nos apps recentes
        window.setFlags(WindowManager.LayoutParams.FLAG_SECURE, WindowManager.LayoutParams.FLAG_SECURE)
        estado = (lastCustomNonConfigurationInstance as? Estado) ?: Estado(this)
        estado.pedirDesbloqueio = ::pedirDesbloqueio
        setContent {
            BackHandler(enabled = estado.tela !in setOf(Tela.INICIO, Tela.BOAS_VINDAS, Tela.ABRINDO, Tela.BLOQUEADA)) {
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

    /**
     * Pede a digital, o rosto ou a senha do aparelho. Só depois do "sim" do Android
     * a frase é lida do cofre. A biometria não sai do aparelho nem passa pelo app.
     * Aparelho sem nenhum bloqueio de tela configurado abre direto (não há o que pedir).
     */
    private fun pedirDesbloqueio() {
        if (Build.VERSION.SDK_INT < Build.VERSION_CODES.P) {
            // Android 8: a tela do próprio sistema que pede a senha, o padrão ou a digital do aparelho
            val km = getSystemService(KeyguardManager::class.java)
            @Suppress("DEPRECATION")
            val pedido = if (km.isDeviceSecure) km.createConfirmDeviceCredentialIntent("Abrir a carteira Capsula", "Confirme que é você") else null
            if (pedido == null) estado.desbloquear() else confirmar.launch(pedido)
            return
        }
        val meios = BIOMETRIC_WEAK or DEVICE_CREDENTIAL
        if (BiometricManager.from(this).canAuthenticate(meios) != BiometricManager.BIOMETRIC_SUCCESS) {
            estado.desbloquear()
            return
        }
        val info = BiometricPrompt.PromptInfo.Builder()
            .setTitle("Abrir a carteira Capsula")
            .setSubtitle("Confirme que é você")
            .setAllowedAuthenticators(meios)
            .build()
        BiometricPrompt(this, ContextCompat.getMainExecutor(this), object : BiometricPrompt.AuthenticationCallback() {
            override fun onAuthenticationSucceeded(result: BiometricPrompt.AuthenticationResult) { estado.desbloquear() }
        }).authenticate(info)
    }

    override fun onStart() {
        super.onStart()
        estado.voltouParaFrente()
    }

    override fun onStop() {
        super.onStop()
        if (!isChangingConfigurations) estado.saiuDaFrente()
    }

    @Deprecated("mantém o estado ao girar a tela")
    override fun onRetainCustomNonConfigurationInstance(): Any? = estado
}
