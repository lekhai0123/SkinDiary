plugins {
    id("com.android.application")
    id("org.jetbrains.kotlin.android")
    id("org.jetbrains.kotlin.plugin.compose")
}
// Optional: only needed when the app talks to a backend published through a tunnel.
val backendApiToken = rootProject.file("../server/infra/runtime/cloudflare-api-token.txt")
    .takeIf { it.isFile }?.readText()?.trim().orEmpty()
if (backendApiToken.isNotEmpty() && !backendApiToken.matches(Regex("[a-f0-9]{64}"))) {
    throw GradleException("Invalid API token in server/infra/runtime/cloudflare-api-token.txt")
}
// Override with -PbackendUrl=https://your-host or from the app's Settings screen.
val backendUrl = (findProperty("backendUrl") as String?) ?: "http://127.0.0.1:8765"
android {
    namespace = "vn.datn.skindiary"
    compileSdk = 36
    defaultConfig {
        applicationId = "vn.datn.skindiary"
        minSdk = 26
        targetSdk = 36
        versionCode = 5
        versionName = "0.4.0-report"
        testInstrumentationRunner = "androidx.test.runner.AndroidJUnitRunner"
        buildConfigField("String", "BACKEND_BASE_URL", "\"$backendUrl\"")
        buildConfigField("String", "BACKEND_ACCESS_TOKEN", "\"\"")
    }
    buildTypes.getByName("debug") {
        buildConfigField("String", "BACKEND_ACCESS_TOKEN", "\"$backendApiToken\"")
    }
    buildFeatures {
        compose = true
        buildConfig = true
    }
    compileOptions {
        sourceCompatibility = JavaVersion.VERSION_17
        targetCompatibility = JavaVersion.VERSION_17
    }
    kotlinOptions { jvmTarget = "17" }
}
dependencies {
    implementation(platform("androidx.compose:compose-bom:2025.05.01"))
    implementation("androidx.activity:activity-compose:1.10.1")
    implementation("androidx.compose.material3:material3")
    implementation("androidx.compose.material:material-icons-extended")
    implementation("androidx.compose.animation:animation")
    implementation("androidx.compose.ui:ui-tooling-preview")
    implementation("androidx.camera:camera-camera2:1.4.2")
    implementation("androidx.camera:camera-lifecycle:1.4.2")
    implementation("androidx.camera:camera-view:1.4.2")
    implementation("androidx.exifinterface:exifinterface:1.4.1")
    implementation("com.google.ai.edge.litert:litert:1.4.2")
    debugImplementation("androidx.compose.ui:ui-tooling")
    testImplementation("junit:junit:4.13.2")
    androidTestImplementation(platform("androidx.compose:compose-bom:2025.05.01"))
    androidTestImplementation("androidx.compose.ui:ui-test-junit4")
    androidTestImplementation("androidx.test.ext:junit:1.2.1")
    debugImplementation("androidx.compose.ui:ui-test-manifest")
}
