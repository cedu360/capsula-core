pluginManagement {
    repositories { google(); mavenCentral(); gradlePluginPortal() }
}
dependencyResolutionManagement {
    repositoriesMode.set(RepositoriesMode.FAIL_ON_PROJECT_REPOS)
    repositories {
        google()
        // espelho do Maven Central mantido pelo Google: o Central limita por IP os
        // arquivos grandes do Robolectric (robô de telas)
        maven("https://maven-central.storage-download.googleapis.com/maven2/")
        mavenCentral()
    }
}
rootProject.name = "capsula-carteira"
include(":core", ":app")
