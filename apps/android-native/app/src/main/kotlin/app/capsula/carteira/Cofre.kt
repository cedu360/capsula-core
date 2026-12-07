package app.capsula.carteira

import android.content.Context
import android.security.keystore.KeyGenParameterSpec
import android.security.keystore.KeyProperties
import android.util.Base64
import java.security.KeyStore
import javax.crypto.Cipher
import javax.crypto.KeyGenerator
import javax.crypto.SecretKey
import javax.crypto.spec.GCMParameterSpec

/**
 * Guarda a frase da carteira cifrada com uma chave do Android Keystore (a chave
 * não sai do aparelho). Não entra em backup (ver AndroidManifest). A assinatura
 * não tem contador: além da frase, não há nada para guardar.
 */
class Cofre(ctx: Context) {
    private val prefs = ctx.getSharedPreferences("capsula_cofre", Context.MODE_PRIVATE)

    private fun chave(): SecretKey {
        val ks = KeyStore.getInstance("AndroidKeyStore").apply { load(null) }
        (ks.getKey(ALIAS, null) as? SecretKey)?.let { return it }
        return KeyGenerator.getInstance(KeyProperties.KEY_ALGORITHM_AES, "AndroidKeyStore").run {
            init(KeyGenParameterSpec.Builder(ALIAS, KeyProperties.PURPOSE_ENCRYPT or KeyProperties.PURPOSE_DECRYPT)
                .setBlockModes(KeyProperties.BLOCK_MODE_GCM)
                .setEncryptionPaddings(KeyProperties.ENCRYPTION_PADDING_NONE)
                .setKeySize(256).build())
            generateKey()
        }
    }

    fun temCarteira() = prefs.contains("frase")

    fun guardarFrase(frase: String) {
        val c = Cipher.getInstance("AES/GCM/NoPadding").apply { init(Cipher.ENCRYPT_MODE, chave()) }
        val dados = c.iv + c.doFinal(frase.toByteArray(Charsets.UTF_8))
        check(prefs.edit().putString("frase", Base64.encodeToString(dados, Base64.NO_WRAP)).commit()) { "não consegui gravar a carteira" }
    }

    fun lerFrase(): String? {
        val dados = Base64.decode(prefs.getString("frase", null) ?: return null, Base64.NO_WRAP)
        val c = Cipher.getInstance("AES/GCM/NoPadding").apply { init(Cipher.DECRYPT_MODE, chave(), GCMParameterSpec(128, dados, 0, 12)) }
        return String(c.doFinal(dados, 12, dados.size - 12), Charsets.UTF_8)
    }

    private fun fechar(texto: String): String {
        val c = Cipher.getInstance("AES/GCM/NoPadding").apply { init(Cipher.ENCRYPT_MODE, chave()) }
        return Base64.encodeToString(c.iv + c.doFinal(texto.toByteArray(Charsets.UTF_8)), Base64.NO_WRAP)
    }

    private fun abrir(guardado: String): String {
        val dados = Base64.decode(guardado, Base64.NO_WRAP)
        val c = Cipher.getInstance("AES/GCM/NoPadding").apply { init(Cipher.DECRYPT_MODE, chave(), GCMParameterSpec(128, dados, 0, 12)) }
        return String(c.doFinal(dados, 12, dados.size - 12), Charsets.UTF_8)
    }

    /** Conversas já abertas neste aparelho (JSON), cifradas com a mesma chave da frase. O nó apaga a mensagem depois de lida. */
    var conversas: String
        get() = runCatching { abrir(prefs.getString("conversas", null) ?: return "[]") }.getOrDefault("[]")
        set(v) { prefs.edit().putString("conversas", fechar(v)).apply() }

    var no: String
        get() = prefs.getString("no", null) ?: BuildConfig.NO_PADRAO
        set(v) { prefs.edit().putString("no", v.trim().trimEnd('/')).apply() }

    /** Apaga a frase deste aparelho. */
    fun apagarCarteira() {
        check(prefs.edit().remove("frase").remove("conversas").commit())
    }

    companion object { private const val ALIAS = "capsula_carteira_v1" }
}
