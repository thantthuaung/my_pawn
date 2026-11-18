// Pawn Shop Counter, made by Thant Thu Aung (Teddy).
// Copyright © 2026 Thant Thu Aung. All rights reserved. Proprietary: see LICENSE.
package com.thantthuaung.pawnshop.boss

import androidx.activity.ComponentActivity
import androidx.camera.core.CameraSelector
import androidx.camera.core.ImageAnalysis
import androidx.camera.core.ImageProxy
import androidx.camera.core.Preview
import androidx.camera.lifecycle.ProcessCameraProvider
import androidx.camera.view.PreviewView
import com.google.zxing.BinaryBitmap
import com.google.zxing.DecodeHintType
import com.google.zxing.PlanarYUVLuminanceSource
import com.google.zxing.ReaderException
import com.google.zxing.common.HybridBinarizer
import com.google.zxing.qrcode.QRCodeReader
import java.util.concurrent.Executors
import java.util.concurrent.atomic.AtomicBoolean

/** The camera, reading Admin's QR code (ZXing, on the phone: no internet, no Google services). */
class Scanner(private val activity: ComponentActivity, private val found: (String) -> Unit) {
    val view = PreviewView(activity).apply { scaleType = PreviewView.ScaleType.FILL_CENTER }
    private val worker = Executors.newSingleThreadExecutor()
    private val done = AtomicBoolean(false)
    private var provider: ProcessCameraProvider? = null

    fun start() {
        val future = ProcessCameraProvider.getInstance(activity)
        future.addListener({
            val cameras = future.get()
            provider = cameras
            val preview = Preview.Builder().build().also { it.setSurfaceProvider(view.surfaceProvider) }
            val analysis = ImageAnalysis.Builder()
                .setBackpressureStrategy(ImageAnalysis.STRATEGY_KEEP_ONLY_LATEST)
                .build()
            analysis.setAnalyzer(worker) { image -> image.use { read(it) } }
            cameras.unbindAll()
            cameras.bindToLifecycle(activity, CameraSelector.DEFAULT_BACK_CAMERA, preview, analysis)
        }, activity.mainExecutor)
    }

    fun stop() {
        done.set(true)
        provider?.unbindAll()
        worker.shutdown()
    }

    private fun read(image: ImageProxy) {
        if (done.get()) return
        val plane = image.planes[0] // the brightness: all a QR code needs
        val width = image.width
        val height = image.height
        val data = ByteArray(width * height)
        val buffer = plane.buffer
        for (row in 0 until height) {
            buffer.position(row * plane.rowStride)
            buffer.get(data, row * width, width)
        }
        val source = PlanarYUVLuminanceSource(data, width, height, 0, 0, width, height, false)
        val text = try {
            QRCodeReader().decode(BinaryBitmap(HybridBinarizer(source)), mapOf(DecodeHintType.TRY_HARDER to true)).text
        } catch (error: ReaderException) {
            return
        }
        if (done.compareAndSet(false, true)) activity.runOnUiThread { found(text) }
    }
}
