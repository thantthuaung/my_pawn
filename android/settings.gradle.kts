// Boss OK: the boss's phone app (PHONE_APP_PLAN.md). Built with the Gradle wrapper
// (gradlew), whose download is checked by its SHA-256 (gradle/wrapper).
pluginManagement {
    repositories {
        google()
        mavenCentral()
        gradlePluginPortal()
    }
}

dependencyResolutionManagement {
    repositoriesMode.set(RepositoriesMode.FAIL_ON_PROJECT_REPOS)
    repositories {
        google()
        mavenCentral()
    }
}

rootProject.name = "BossOK"
include(":app")
