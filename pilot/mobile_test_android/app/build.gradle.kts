plugins {
    id("com.android.application")
    id("org.jetbrains.kotlin.android")
}

android {
    namespace = "org.vrps.modeltest"
    compileSdk = 36

    defaultConfig {
        applicationId = "org.vrps.modeltest"
        minSdk = 24
        targetSdk = 36
        versionCode = 1
        versionName = "1.0"
    }

    compileOptions {
        sourceCompatibility = JavaVersion.VERSION_17
        targetCompatibility = JavaVersion.VERSION_17
    }

    // .onnx files must stay uncompressed so ONNX Runtime can read them straight from the APK
    androidResources {
        noCompress += "onnx"
    }
}

kotlin {
    compilerOptions {
        jvmTarget.set(org.jetbrains.kotlin.gradle.dsl.JvmTarget.JVM_17)
    }
}

dependencies {
    // Full package: includes the ai.onnx.ml operators (TreeEnsemble, Imputer, Scaler, OneHotEncoder)
    implementation("com.microsoft.onnxruntime:onnxruntime-android:1.22.0")
}
