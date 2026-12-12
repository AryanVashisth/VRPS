package org.vrps.app.ml

import ai.onnxruntime.OnnxTensor
import android.graphics.Bitmap
import android.graphics.BitmapFactory
import android.graphics.Matrix
import android.media.ExifInterface
import android.os.SystemClock
import android.util.Log
import java.nio.FloatBuffer
import kotlin.math.abs
import kotlin.math.max
import kotlin.math.min
import kotlin.math.roundToInt

/** Module 6: leaf photo -> 8 classes (Blast, Downy mildew, Healthy, Mottle streak, Rust, Seedling blight, Smut, Wilt). */
class DiseaseModel(private val store: ModelStore) {
    private val labels = store.labels("m6")
    private val size = 224

    fun predict(photo: ByteArray): ClassResult {
        val t0 = SystemClock.elapsedRealtime()
        val data = LeafImage.toTensorData(photo, size)
        val s = store.session("m6")
        val t1 = SystemClock.elapsedRealtime()
        OnnxTensor.createTensor(store.env, data, longArrayOf(1, 3, size.toLong(), size.toLong())).use { t ->
            s.run(mapOf(s.inputNames.first() to t)).use { r ->
                @Suppress("UNCHECKED_CAST")
                val probs = (r.get(0).value as Array<FloatArray>)[0]
                Log.d("VRPS", "disease: preprocess+load ${t1 - t0} ms, model ${SystemClock.elapsedRealtime() - t1} ms")
                return ClassResult(store.rank(labels, probs))
            }
        }
    }
}

/**
 * Same preprocessing as pilot/module_06_pearl_millet_disease/src/features.py:
 * EXIF-rotate, RGB, resize to 224x224 the way Pillow's BILINEAR does, /255, HWC -> CHW.
 * Pillow widens the filter when shrinking (antialiased), which Bitmap.createScaledBitmap does not,
 * so the resize below copies Pillow's algorithm. Verified against Python to ~1e-5 in probabilities.
 */
object LeafImage {
    /** Photos above this many pixels on the long side are decoded at 1/2, 1/4... to stay within memory. */
    private const val MAX_DECODE_SIDE = 4096

    fun toTensorData(bytes: ByteArray, size: Int): FloatBuffer {
        val bmp = decode(bytes)
        val w = bmp.width
        val h = bmp.height

        // horizontal pass, row by row, all three channels, rounded to 8 bit as Pillow does
        val (xb, xw) = coeffs(w, size)
        val tmp = Array(3) { IntArray(size * h) }
        val row = IntArray(w)
        for (y in 0 until h) {
            bmp.getPixels(row, 0, w, 0, y, w, 1)
            for (x in 0 until size) {
                var r = 0.0
                var g = 0.0
                var b = 0.0
                val k = xw[x]
                val start = xb[x]
                for (i in k.indices) {
                    val p = row[start + i]
                    val wt = k[i]
                    r += ((p shr 16) and 0xff) * wt
                    g += ((p shr 8) and 0xff) * wt
                    b += (p and 0xff) * wt
                }
                val o = y * size + x
                tmp[0][o] = clip8(r)
                tmp[1][o] = clip8(g)
                tmp[2][o] = clip8(b)
            }
        }
        bmp.recycle()

        // vertical pass straight into the CHW float buffer
        val (yb, yw) = coeffs(h, size)
        val buf = FloatBuffer.allocate(3 * size * size)
        for (c in 0 until 3) {
            val src = tmp[c]
            for (y in 0 until size) {
                val k = yw[y]
                val start = yb[y]
                for (x in 0 until size) {
                    var s = 0.0
                    for (i in k.indices) s += src[(start + i) * size + x] * k[i]
                    buf.put(clip8(s) / 255f)
                }
            }
        }
        buf.rewind()
        return buf
    }

    /** Decodes, applies the EXIF orientation. Throws IllegalArgumentException if not an image. */
    fun decode(bytes: ByteArray, maxSide: Int = MAX_DECODE_SIDE): Bitmap {
        val bounds = BitmapFactory.Options().apply { inJustDecodeBounds = true }
        BitmapFactory.decodeByteArray(bytes, 0, bytes.size, bounds)
        if (bounds.outWidth <= 0) throw IllegalArgumentException("not an image")
        var sample = 1
        while (max(bounds.outWidth, bounds.outHeight) / sample > maxSide) sample *= 2
        val opts = BitmapFactory.Options().apply {
            inSampleSize = sample
            inPreferredConfig = Bitmap.Config.ARGB_8888
        }
        val bmp = BitmapFactory.decodeByteArray(bytes, 0, bytes.size, opts)
            ?: throw IllegalArgumentException("not an image")
        return applyExif(bmp, bytes)
    }

    private fun applyExif(bmp: Bitmap, bytes: ByteArray): Bitmap {
        val o = try {
            ExifInterface(bytes.inputStream())
                .getAttributeInt(ExifInterface.TAG_ORIENTATION, ExifInterface.ORIENTATION_NORMAL)
        } catch (e: Exception) {
            ExifInterface.ORIENTATION_NORMAL
        }
        val m = Matrix()
        when (o) {
            ExifInterface.ORIENTATION_FLIP_HORIZONTAL -> m.setScale(-1f, 1f)
            ExifInterface.ORIENTATION_ROTATE_180 -> m.setRotate(180f)
            ExifInterface.ORIENTATION_FLIP_VERTICAL -> m.setScale(1f, -1f)
            ExifInterface.ORIENTATION_TRANSPOSE -> { m.setRotate(90f); m.postScale(-1f, 1f) }
            ExifInterface.ORIENTATION_ROTATE_90 -> m.setRotate(90f)
            ExifInterface.ORIENTATION_TRANSVERSE -> { m.setRotate(-90f); m.postScale(-1f, 1f) }
            ExifInterface.ORIENTATION_ROTATE_270 -> m.setRotate(-90f)
            else -> return bmp
        }
        val out = Bitmap.createBitmap(bmp, 0, 0, bmp.width, bmp.height, m, true)
        if (out != bmp) bmp.recycle()
        return out
    }

    private fun clip8(v: Double) = min(255, max(0, v.roundToInt()))

    /** Pillow precompute_coeffs with the triangle (bilinear) filter, support 1. */
    private fun coeffs(inSize: Int, outSize: Int): Pair<IntArray, Array<DoubleArray>> {
        val scale = inSize.toDouble() / outSize
        val filterScale = max(scale, 1.0)
        val support = filterScale
        val bounds = IntArray(outSize)
        val weights = Array(outSize) { DoubleArray(0) }
        for (xx in 0 until outSize) {
            val center = (xx + 0.5) * scale
            val xmin = max((center - support + 0.5).toInt(), 0)
            val xmax = min((center + support + 0.5).toInt(), inSize)
            val k = DoubleArray(xmax - xmin) { i ->
                val t = abs((i + xmin - center + 0.5) / filterScale)
                if (t < 1.0) 1.0 - t else 0.0
            }
            val total = k.sum()
            if (total != 0.0) for (i in k.indices) k[i] /= total
            bounds[xx] = xmin
            weights[xx] = k
        }
        return bounds to weights
    }
}
