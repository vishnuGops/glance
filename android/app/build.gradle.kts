plugins {
    id("com.android.application")
    id("org.jetbrains.kotlin.plugin.compose")
}

android {
    namespace = "io.github.vishnugops.glance"
    compileSdk = 36

    defaultConfig {
        applicationId = "io.github.vishnugops.glance"
        minSdk = 28
        targetSdk = 36
        versionCode = 1
        versionName = "0.1.0"
    }
    buildFeatures { compose = true }
    compileOptions {
        sourceCompatibility = JavaVersion.VERSION_17
        targetCompatibility = JavaVersion.VERSION_17
    }
    packaging { resources.excludes += "META-INF/{AL2.0,LGPL2.1,DEPENDENCIES}" }
}

dependencies {
    implementation(platform("androidx.compose:compose-bom:2025.12.00"))
    implementation("androidx.compose.ui:ui")
    implementation("androidx.compose.foundation:foundation")
    implementation("androidx.compose.animation:animation")
    implementation("androidx.activity:activity-compose:1.12.0")
    implementation("androidx.lifecycle:lifecycle-runtime-compose:2.10.0")
    implementation("com.squareup.okhttp3:okhttp:5.1.0")
    implementation("io.coil-kt.coil3:coil-compose:3.3.0")
    implementation("io.coil-kt.coil3:coil-network-okhttp:3.3.0")
    implementation("org.tomlj:tomlj:1.1.1")

    testImplementation("junit:junit:4.13.2")
    testImplementation("org.json:json:20240303")  // android.jar only has stubs
}

// Both apps are tested against the same saved API responses.
tasks.withType<Test>().configureEach {
    val samples = rootProject.file("../shared/samples")
    inputs.dir(samples)
    systemProperty("samples", samples.path)
    systemProperty("exampleConfig", file("src/main/assets/config.example.toml").path)
}
