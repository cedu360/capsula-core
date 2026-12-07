plugins {
    id("com.android.application")
    id("org.jetbrains.kotlin.android")
    id("org.jetbrains.kotlin.plugin.compose")
    id("io.github.takahirom.roborazzi")
}

// Assinatura de loja: chave PRÓPRIA do Capsula, passada por variáveis de ambiente
// (nunca dentro do repositório). Sem elas, só o build de teste (debug) funciona.
val ksArquivo: String? = System.getenv("CAPSULA_KEYSTORE")

android {
    namespace = "app.capsula.carteira"
    compileSdk = 35

    defaultConfig {
        applicationId = "app.capsula.carteira"
        minSdk = 26
        targetSdk = 35
        versionCode = (System.getenv("CAPSULA_VERSION_CODE") ?: "3").toInt()
        versionName = "0.3.0"
        // endereço do nó que já vem preenchido (pode trocar nos Ajustes do app)
        buildConfigField("String", "NO_PADRAO", "\"${System.getenv("CAPSULA_NO") ?: "https://no-capsula-production.up.railway.app"}\"")
    }
    signingConfigs {
        if (ksArquivo != null) create("loja") {
            storeFile = file(ksArquivo)
            storePassword = System.getenv("CAPSULA_KEYSTORE_SENHA")
            keyAlias = System.getenv("CAPSULA_KEY_ALIAS") ?: "capsula"
            keyPassword = System.getenv("CAPSULA_KEY_SENHA") ?: System.getenv("CAPSULA_KEYSTORE_SENHA")
        }
    }
    buildTypes {
        release {
            isMinifyEnabled = false
            if (ksArquivo != null) signingConfig = signingConfigs.getByName("loja")
        }
    }
    buildFeatures { compose = true; buildConfig = true }
    compileOptions {
        sourceCompatibility = JavaVersion.VERSION_17
        targetCompatibility = JavaVersion.VERSION_17
    }
    kotlinOptions { jvmTarget = "17" }
    testOptions {
        unitTests {
            isIncludeAndroidResources = true
            all { it.systemProperty("robolectric.dependency.repo.url", "https://maven-central.storage-download.googleapis.com/maven2") }
        }
    }
}

dependencies {
    implementation(project(":core"))
    implementation(platform("androidx.compose:compose-bom:2024.12.01"))
    implementation("androidx.activity:activity-compose:1.9.3")
    implementation("androidx.compose.material3:material3")
    implementation("androidx.compose.ui:ui")
    implementation("androidx.compose.ui:ui-tooling-preview")
    implementation("org.jetbrains.kotlinx:kotlinx-coroutines-android:1.9.0")
    implementation("com.google.zxing:core:3.5.3")          // desenha os QR
    implementation("androidx.biometric:biometric:1.1.0")   // digital, rosto ou senha do aparelho para abrir a sessão
    implementation("androidx.print:print:1.1.0")           // imprime o QR dos 24 números
    // leitor de QR do Google: abre a câmera numa tela própria, sem o app pedir permissão de câmera
    implementation("com.google.android.gms:play-services-code-scanner:16.1.0")

    // robô de telas: desenha cada tela sem aparelho e grava a imagem (gradle :app:recordRoborazziDebug)
    testImplementation("junit:junit:4.13.2")
    testImplementation("org.robolectric:robolectric:4.14.1")
    testImplementation("androidx.compose.ui:ui-test-junit4")
    debugImplementation("androidx.compose.ui:ui-test-manifest")
    testImplementation("io.github.takahirom.roborazzi:roborazzi:1.32.2")
    testImplementation("io.github.takahirom.roborazzi:roborazzi-compose:1.32.2")
}
