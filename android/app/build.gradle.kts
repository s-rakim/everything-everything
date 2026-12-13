import org.jetbrains.kotlin.gradle.dsl.JvmTarget

plugins {
    id("com.android.application")
    id("org.jetbrains.kotlin.android")
}

// Release signing comes from the environment (CI fills it in). Without it, release
// builds fall back to the debug key so local builds still install.
val keystore: String? = System.getenv("VOICETYPE_KEYSTORE")?.takeIf { it.isNotBlank() && file(it).exists() }

android {
    namespace = "io.github.srakim.voicetype"
    compileSdk = 35

    defaultConfig {
        applicationId = "io.github.srakim.voicetype"
        minSdk = 26
        targetSdk = 35
        versionCode = 10
        versionName = "0.6.2"
        ndk { abiFilters += listOf("arm64-v8a", "armeabi-v7a", "x86_64") }
    }

    signingConfigs {
        if (keystore != null) {
            create("release") {
                storeFile = file(keystore)
                storePassword = System.getenv("VOICETYPE_KEYSTORE_PASSWORD")
                keyAlias = System.getenv("VOICETYPE_KEY_ALIAS") ?: "voicetype"
                keyPassword = System.getenv("VOICETYPE_KEY_PASSWORD") ?: System.getenv("VOICETYPE_KEYSTORE_PASSWORD")
            }
        }
    }

    buildTypes {
        release {
            isMinifyEnabled = true
            isShrinkResources = true
            proguardFiles(getDefaultProguardFile("proguard-android-optimize.txt"), "proguard-rules.pro")
            signingConfig = signingConfigs.findByName("release") ?: signingConfigs.getByName("debug")
        }
    }

    compileOptions {
        sourceCompatibility = JavaVersion.VERSION_17
        targetCompatibility = JavaVersion.VERSION_17
    }
    buildFeatures { buildConfig = true }
    packaging { jniLibs { useLegacyPackaging = false } }
    // the optional on-device model's runner (llama.cpp), built by buildLlm below
    sourceSets["main"].jniLibs.srcDir(layout.buildDirectory.dir("llm-libs"))
    lint { abortOnError = false }
}

kotlin {
    compilerOptions { jvmTarget.set(JvmTarget.JVM_17) }
}

// The text engine (Rust) and the screens (TypeScript) are built from source first.
val buildCore by tasks.registering(Exec::class) {
    description = "Builds the Rust text engine for each phone CPU"
    workingDir = file("../core")
    commandLine(
        "cargo", "ndk", "-t", "arm64-v8a", "-t", "armeabi-v7a", "-t", "x86_64", "-P", "26",
        "-o", file("src/main/jniLibs").absolutePath, "build", "--release",
    )
    inputs.dir("../core/src")
    inputs.file("../core/Cargo.toml")
    outputs.dir("src/main/jniLibs")
    onlyIf { System.getenv("VOICETYPE_SKIP_CORE") == null }
    // cargo-ndk looks for ANDROID_NDK_HOME; without it, use the newest NDK in the Android SDK
    if (System.getenv("ANDROID_NDK_HOME").isNullOrBlank()) {
        androidComponents.sdkComponents.sdkDirectory.get().asFile.resolve("ndk").listFiles()
            ?.filter { it.isDirectory }
            ?.maxWithOrNull(compareBy({ it.name.substringBefore('.').toIntOrNull() ?: 0 }, { it.name }))
            ?.let { environment("ANDROID_NDK_HOME", it.absolutePath) }
    }
}

val buildUi by tasks.registering(Exec::class) {
    description = "Bundles the bubble and home screens"
    workingDir = file("../../ui")
    commandLine("node", "build.mjs", "android")
    inputs.dir("../../ui/android")
    inputs.dir("../../ui/shared")
    outputs.dir("src/main/assets/ui")
    onlyIf { System.getenv("VOICETYPE_SKIP_UI") == null }
}

// The runner for the optional on-device model: llama.cpp, pinned, built for phones and the
// emulator. LLAMA_CPP_DIR points at a local copy; otherwise the pinned source is downloaded once.
val buildLlm by tasks.registering(Exec::class) {
    description = "Builds the optional model runner (llama.cpp) for each phone CPU"
    workingDir = file("../llm")
    commandLine("python3", "build.py", "--out", layout.buildDirectory.dir("llm-libs").get().asFile.absolutePath)
    inputs.file("../llm/vtllm.cpp")
    inputs.file("../llm/CMakeLists.txt")
    inputs.file("../llm/build.py")
    outputs.dir(layout.buildDirectory.dir("llm-libs"))
    onlyIf { System.getenv("VOICETYPE_SKIP_LLM") == null }
    if (System.getenv("ANDROID_NDK_HOME").isNullOrBlank()) {
        androidComponents.sdkComponents.sdkDirectory.get().asFile.resolve("ndk").listFiles()
            ?.filter { it.isDirectory }
            ?.maxWithOrNull(compareBy({ it.name.substringBefore('.').toIntOrNull() ?: 0 }, { it.name }))
            ?.let { environment("ANDROID_NDK_HOME", it.absolutePath) }
    }
}

tasks.named("preBuild") { dependsOn(buildCore, buildUi, buildLlm) }
