package org.vrps.modeltest

import android.graphics.Bitmap
import android.graphics.BitmapFactory
import android.graphics.Matrix
import android.media.ExifInterface
import java.nio.FloatBuffer
import kotlin.math.abs
import kotlin.math.max
import kotlin.math.min
import kotlin.math.roundToInt

/**
 * Module 6 preprocessing, written to match pilot/module_06_pearl_millet_disease/src/features.py:
 * EXIF-rotate, RGB, resize to 224x224 the way Pillow's BILINEAR does it, /255, HWC -> CHW.
 *
 * Pillow's BILINEAR widens the filter when shrinking (an antialiased resize), so
 * Bitmap.createScaledBitmap gives different pixels. resizeLikePillow copies Pillow's algorithm.
 */
object LeafImage {

    fun toTensorData(bytes: ByteArray, size: Int): FloatBuffer {
        var bmp = BitmapFactory.decodeByteArray(bytes, 0, bytes.size)
            ?: throw IllegalArgumentException("not an image")
        bmp = applyExif(bmp, bytes)
        val w = bmp.width
        val h = bmp.height
        val px = IntArray(w * h)
        bmp.getPixels(px, 0, w, 0, 0, w, h)
        val rgb = Array(3) { IntArray(w * h) }
        for (i in px.indices) {
            rgb[0][i] = (px[i] shr 16) and 0xff
            rgb[1][i] = (px[i] shr 8) and 0xff
            rgb[2][i] = px[i] and 0xff
        }
        val buf = FloatBuffer.allocate(3 * size * size)
        for (c in 0 until 3) {
            val out = resizeLikePillow(rgb[c], w, h, size, size)
            for (v in out) buf.put(v / 255f)
        }
        buf.rewind()
        return buf
    }

    private fun applyExif(bmp: Bitmap, bytes: ByteArray): Bitmap {
        val o = ExifInterface(bytes.inputStream())
            .getAttributeInt(ExifInterface.TAG_ORIENTATION, ExifInterface.ORIENTATION_NORMAL)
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
        return Bitmap.createBitmap(bmp, 0, 0, bmp.width, bmp.height, m, true)
    }

    /** One channel, 0-255. Horizontal pass, round to 8 bit, vertical pass, round (as Pillow does). */
    fun resizeLikePillow(src: IntArray, w: Int, h: Int, outW: Int, outH: Int): IntArray {
        val (xb, xw) = coeffs(w, outW)
        val tmp = IntArray(outW * h)
        for (y in 0 until h) for (x in 0 until outW) {
            var s = 0.0
            val k = xw[x]
            for (i in k.indices) s += src[y * w + xb[x] + i] * k[i]
            tmp[y * outW + x] = clip8(s)
        }
        val (yb, yw) = coeffs(h, outH)
        val out = IntArray(outW * outH)
        for (y in 0 until outH) for (x in 0 until outW) {
            var s = 0.0
            val k = yw[y]
            for (i in k.indices) s += tmp[(yb[y] + i) * outW + x] * k[i]
            out[y * outW + x] = clip8(s)
        }
        return out
    }

    private fun clip8(v: Double) = min(255, max(0, v.roundToInt()))

    /** Pillow precompute_coeffs with the triangle (bilinear) filter, support 1. */
    private fun coeffs(inSize: Int, outSize: Int): Pair<IntArray, Array<DoubleArray>> {
        val scale = inSize.toDouble() / outSize
        val filterScale = max(scale, 1.0)
        val support = 1.0 * filterScale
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
