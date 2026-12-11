package org.vrps.app

import android.os.Bundle
import androidx.activity.ComponentActivity
import androidx.activity.compose.BackHandler
import androidx.activity.compose.setContent
import androidx.activity.enableEdgeToEdge
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.platform.LocalContext
import org.vrps.app.ml.Vrps
import org.vrps.app.ui.CropRecommendationScreen
import org.vrps.app.ui.CropYieldScreen
import org.vrps.app.ui.DiseaseScreen
import org.vrps.app.ui.FertilizerScreen
import org.vrps.app.ui.HomeScreen
import org.vrps.app.ui.Screen
import org.vrps.app.ui.SelfTestScreen
import org.vrps.app.ui.SoilFertilityScreen
import org.vrps.app.ui.SoilMoistureScreen
import org.vrps.app.ui.VrpsTheme

class MainActivity : ComponentActivity() {
    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        enableEdgeToEdge()
        // adb shell am start -n org.vrps.app/.MainActivity --ez selftest true  -> opens and runs the self-test
        val selfTest = intent?.getBooleanExtra("selftest", false) == true
        setContent { VrpsTheme { App(startSelfTest = selfTest) } }
    }
}

private const val HOME = "home"
private const val SELF_TEST = "selftest"

@Composable
fun App(startSelfTest: Boolean) {
    val ctx = LocalContext.current
    val vrps = remember { Vrps(ctx) }
    var current by rememberSaveable { mutableStateOf(if (startSelfTest) SELF_TEST else HOME) }
    val back = { current = HOME }
    BackHandler(enabled = current != HOME) { back() }

    when (current) {
        HOME -> HomeScreen(onOpen = { current = it.name }, onSelfTest = { current = SELF_TEST })
        SELF_TEST -> SelfTestScreen(vrps, back, autoStart = startSelfTest)
        Screen.SoilFertility.name -> SoilFertilityScreen(vrps, back)
        Screen.SoilMoisture.name -> SoilMoistureScreen(vrps, back)
        Screen.CropRecommendation.name -> CropRecommendationScreen(vrps, back)
        Screen.Fertilizer.name -> FertilizerScreen(vrps, back)
        Screen.CropYield.name -> CropYieldScreen(vrps, back)
        Screen.Disease.name -> DiseaseScreen(vrps, back)
    }
}
