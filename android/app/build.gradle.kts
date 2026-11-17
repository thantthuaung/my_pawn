// Boss OK (PHONE_APP_PLAN.md). Kotlin comes with the Android Gradle plugin 9.
plugins {
    id("com.android.application")
}

// The version. scripts/build_boss_app.py can build another one to test an update
// (--version-code, --version-name); a phone only takes a higher code.
val bossVersionCode = (findProperty("bossVersionCode") as String?)?.toInt() ?: 2
val bossVersionName = (findProperty("bossVersionName") as String?) ?: "0.0.2"

android {
    // Never change it: a phone treats another one as another app (and loses its setup).
    namespace = "com.thantthuaung.pawnshop.boss"
    compileSdk = 36
    buildToolsVersion = "36.1.0"

    defaultConfig {
        applicationId = "com.thantthuaung.pawnshop.boss"
        minSdk = 30 // Android 11: a key unlocked by the fingerprint or the phone's PIN
        targetSdk = 36
        versionCode = bossVersionCode
        versionName = bossVersionName
    }

    // The app's own key (PHONE_APP_PLAN.md, "The signing key"). It is never in the project
    // folder: scripts/build_boss_app.py passes where it is and its password (from the Mac's
    // Keychain) to this build, and nothing is written down.
    signingConfigs {
        create("release") {
            val keyFile = System.getenv("BOSS_KEY_FILE")
            val password = System.getenv("BOSS_KEY_PASSWORD")
            if (keyFile != null && password != null) {
                storeFile = file(keyFile)
                storeType = "PKCS12"
                storePassword = password
                keyAlias = "boss-ok"
                keyPassword = password
            }
        }
    }

    // The Kotlin tests run against the release build: the one that goes on the phones.
    testBuildType = "release"

    buildTypes {
        release {
            isMinifyEnabled = false
            signingConfig = signingConfigs.getByName("release")
        }
    }

    compileOptions {
        sourceCompatibility = JavaVersion.VERSION_17
        targetCompatibility = JavaVersion.VERSION_17
    }
}

dependencies {
    testImplementation("junit:junit:4.13.2")
}
