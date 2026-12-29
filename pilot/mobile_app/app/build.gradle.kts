plugins {
    id("com.android.application")
    id("org.jetbrains.kotlin.android")
    id("org.jetbrains.kotlin.plugin.compose")
}

// The app ships the models straight from each module's artifacts folder,
// so a retrained model is picked up by the next build with no manual copy.
val modelDirs = mapOf(
    "m1" to "module_01_soil_fertility",
    "m2" to "module_02_soil_moisture",
    "m3" to "module_03_crop_recommendation",
    "m4" to "module_04_fertilizer_recommendation",
    "m5" to "module_05_crop_yield",
    "m6" to "module_06_pearl_millet_disease",
)
val generatedAssets = layout.buildDirectory.dir("generated/vrpsAssets")
val syncModels by tasks.registering(Sync::class) {
    modelDirs.forEach { (key, module) ->
        from(rootProject.file("../$module/artifacts")) {
            include("*.onnx", "schema.json", "labels.json", "dose_table.json")
            into("models/$key")
        }
    }
    into(generatedAssets)
}
tasks.named("preBuild") { dependsOn(syncModels) }

android {
    namespace = "org.vrps.app"
    compileSdk = 36

    defaultConfig {
        applicationId = "org.vrps.app"
        minSdk = 24
        targetSdk = 36
        versionCode = 1
        versionName = "0.1.0-pilot"
    }

    buildTypes {
        release {
            isMinifyEnabled = false
        }
    }

    sourceSets {
        getByName("main") { assets.srcDir(generatedAssets) }
    }

    compileOptions {
        sourceCompatibility = JavaVersion.VERSION_17
        targetCompatibility = JavaVersion.VERSION_17
    }

    buildFeatures { compose = true }

    // ONNX Runtime reads the model bytes; keep them uncompressed in the APK
    androidResources { noCompress += "onnx" }

    // Name the APK file VRPS.apk instead of app-debug.apk
    applicationVariants.all {
        outputs.all {
            (this as com.android.build.gradle.internal.api.BaseVariantOutputImpl).outputFileName =
                if (buildType.name == "debug") "VRPS.apk" else "VRPS-${buildType.name}.apk"
        }
    }
}

kotlin {
    compilerOptions {
        jvmTarget.set(org.jetbrains.kotlin.gradle.dsl.JvmTarget.JVM_17)
    }
}

dependencies {
    // Full package: models 1-5 need the ai.onnx.ml operators the reduced mobile build leaves out
    implementation("com.microsoft.onnxruntime:onnxruntime-android:1.22.0")

    implementation(platform("androidx.compose:compose-bom:2025.06.00"))
    implementation("androidx.compose.ui:ui")
    implementation("androidx.compose.material3:material3")
    implementation("androidx.compose.material:material-icons-core")
    implementation("androidx.activity:activity-compose:1.10.1")
}
