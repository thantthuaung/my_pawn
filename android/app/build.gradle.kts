// Boss OK (PHONE_APP_PLAN.md). Kotlin comes with the Android Gradle plugin 9.
plugins {
    id("com.android.application")
}

// The version. scripts/build_boss_app.py can build another one to test an update
// (--version-code, --version-name); a phone only takes a higher code.
val bossVersionCode = (findProperty("bossVersionCode") as String?)?.toInt() ?: 13
val bossVersionName = (findProperty("bossVersionName") as String?) ?: "0.3.0"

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

// Exact versions, each at least two weeks old when chosen (18 Nov 2026).
dependencies {
    implementation("androidx.activity:activity:1.13.0") // permissions, Back, the camera's lifecycle
    implementation("androidx.camera:camera-camera2:1.6.2") // reading Admin's QR code
    implementation("androidx.camera:camera-lifecycle:1.6.2")
    implementation("androidx.camera:camera-view:1.6.2")
    implementation("com.google.zxing:core:3.5.4") // QR codes, on the phone (no internet)
    implementation("androidx.swiperefreshlayout:swiperefreshlayout:1.2.0") // pull to refresh (0.2.3)
    // 0.3.0: the copy of the records, encrypted (SQLCipher for Android; released 27 Oct 2026). It brings
    // androidx.sqlite 2.7.0 (1 Jul 2026), its own SQLite, built with the encryption.
    implementation("net.zetetic:sqlcipher-android:4.20.0")
    implementation("androidx.sqlite:sqlite:2.7.0")
    testImplementation("junit:junit:4.13.2")
    testImplementation("org.json:json:20260814") // Android's own JSON, for the tests on the Mac
    // 0.3.0: SQLite on the Mac, for the tests only: the phone's answers are checked on a copy of the
    // records the PC made (tests/shared/). Released 29 Oct 2026.
    testImplementation("org.xerial:sqlite-jdbc:3.54.1.0")
}

// 0.3.0: the cases the PC and the phone both pass (the PC's tests/shared/, made by
// scripts/make_shared_cases.py): section 4's tables, 10,000 random loans, a copy and its answers.
val sharedCases = rootProject.file("../tests/shared")
tasks.withType<Test>().configureEach {
    systemProperty("boss.shared", sharedCases.absolutePath)
    inputs.dir(sharedCases)
}
