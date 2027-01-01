package org.vrps.app.ui

import android.net.Uri
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.contract.ActivityResultContracts
import androidx.annotation.StringRes
import androidx.compose.foundation.Image
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.heightIn
import androidx.compose.material3.Button
import androidx.compose.material3.LinearProgressIndicator
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.ImageBitmap
import androidx.compose.ui.graphics.asImageBitmap
import androidx.compose.ui.layout.ContentScale
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.unit.dp
import androidx.core.content.FileProvider
import org.vrps.app.R
import org.vrps.app.ml.ClassResult
import org.vrps.app.ml.LeafImage
import org.vrps.app.ml.Vrps
import java.io.File

@Composable
fun diseaseText(label: String) = stringResource(
    when (label) {
        "Blast" -> R.string.dis_blast
        "Downy mildew" -> R.string.dis_downy
        "Healthy" -> R.string.dis_healthy
        "Mottle streak" -> R.string.dis_mottle
        "Seedling blight" -> R.string.dis_seedling
        "Smut" -> R.string.dis_smut
        "Wilt" -> R.string.dis_wilt
        else -> R.string.dis_rust
    },
)

@StringRes
fun diseaseAdvice(label: String) = when (label) {
    "Blast" -> R.string.adv_blast
    "Downy mildew" -> R.string.adv_downy
    "Healthy" -> R.string.adv_healthy
    "Mottle streak" -> R.string.adv_mottle
    "Seedling blight" -> R.string.adv_seedling
    "Smut" -> R.string.adv_smut
    "Wilt" -> R.string.adv_wilt
    else -> R.string.adv_rust
}

private class Checked(val preview: ImageBitmap, val result: ClassResult)

@Composable
fun DiseaseScreen(vrps: Vrps, onBack: () -> Unit) {
    val ctx = LocalContext.current
    val runner = rememberRunner()
    var checked by remember { mutableStateOf<Checked?>(null) }

    fun analyse(uri: Uri) {
        checked = null
        runner.run({
            val bytes = ctx.contentResolver.openInputStream(uri)!!.use { it.readBytes() }
            val preview = LeafImage.decode(bytes, maxSide = 1024).asImageBitmap()
            Checked(preview, vrps.disease.predict(bytes))
        }) { checked = it }
    }

    val photoFile = remember { File(ctx.cacheDir, "photos/leaf.jpg").apply { parentFile?.mkdirs() } }
    val photoUri = remember { FileProvider.getUriForFile(ctx, "${ctx.packageName}.photos", photoFile) }
    val camera = rememberLauncherForActivityResult(ActivityResultContracts.TakePicture()) { ok ->
        if (ok) analyse(photoUri)
    }
    val gallery = rememberLauncherForActivityResult(ActivityResultContracts.GetContent()) { uri ->
        if (uri != null) analyse(uri)
    }

    ModuleScaffold(stringResource(R.string.m6_title), onBack) {
        Hint(R.string.m6_hint)
        Row(horizontalArrangement = Arrangement.spacedBy(12.dp)) {
            Button(onClick = { camera.launch(photoUri) }, enabled = !runner.busy, modifier = Modifier.weight(1f)) {
                Text(stringResource(R.string.take_photo))
            }
            OutlinedButton(onClick = { gallery.launch("image/*") }, enabled = !runner.busy, modifier = Modifier.weight(1f)) {
                Text(stringResource(R.string.from_gallery))
            }
        }
        if (runner.busy) {
            Text(stringResource(R.string.analysing))
            LinearProgressIndicator(Modifier.fillMaxWidth())
        }
        ErrorText(runner.error)
        checked?.let { c ->
            Image(
                c.preview, contentDescription = null, contentScale = ContentScale.Fit,
                modifier = Modifier.fillMaxWidth().heightIn(max = 280.dp),
            )
            ResultCard { RankedResult(c.result.ranked, show = 4) { diseaseText(it) } }
            InfoCard(R.string.advice, stringResource(diseaseAdvice(c.result.best.label)))
        }
        AccuracyNote(R.string.m6_acc)
    }
}
