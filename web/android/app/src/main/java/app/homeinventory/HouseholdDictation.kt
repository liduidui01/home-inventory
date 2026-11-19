package app.homeinventory

import android.annotation.SuppressLint
import android.content.Context
import android.media.AudioFormat
import android.media.AudioRecord
import android.media.MediaRecorder
import android.os.Handler
import android.os.Looper
import org.json.JSONObject
import org.vosk.LibVosk
import org.vosk.LogLevel
import org.vosk.Model
import org.vosk.Recognizer
import java.io.File
import java.util.concurrent.Executors
import java.util.zip.ZipInputStream
import kotlin.math.abs
import kotlin.math.roundToInt

/**
 * Lift quiet PCM before it reaches Vosk. Leave an inaudible noise floor and
 * ordinary speech alone, and cap the gain so quiet input cannot clip.
 */
internal fun boostQuietSpeech(samples: ShortArray, count: Int) {
    var peak = 0
    for (index in 0 until count) peak = maxOf(peak, abs(samples[index].toInt()))
    if (peak !in 32 until 3000) return
    val gain = minOf(8.0, 3000.0 / peak)
    for (index in 0 until count) samples[index] = (samples[index] * gain).roundToInt().toShort()
}

/** Microphone buffers go straight to the bundled recognizer and are never stored. */
internal class HouseholdDictation(private val context: Context) : AutoCloseable {
    private class Session(val complete: (String, String?) -> Unit) {
        @Volatile var stopped = false
    }

    private val worker = Executors.newSingleThreadExecutor()
    private val main = Handler(Looper.getMainLooper())
    // The session is owned by the UI thread, the model by the worker.
    private var session: Session? = null
    private var occupied = false
    private var model: Model? = null

    fun start(complete: (String, String?) -> Unit) {
        if (occupied) {
            complete("", "busy")
            return
        }
        val active = Session(complete)
        session = active
        occupied = true
        worker.execute {
            val result = runCatching { record(active) }
            main.post {
                occupied = false
                if (session === active) {
                    session = null
                    val text = result.getOrNull().orEmpty()
                    val error = when {
                        result.exceptionOrNull() is SecurityException -> "permission"
                        result.isFailure -> "unavailable"
                        text.isBlank() -> "no_speech"
                        else -> null
                    }
                    active.complete(text, error)
                }
            }
        }
    }

    fun stop() {
        session?.stopped = true
    }

    fun cancel() {
        val active = session ?: return
        session = null
        active.stopped = true
        active.complete("", null)
    }

    override fun close() {
        cancel()
        worker.execute {
            model?.close()
            model = null
        }
        worker.shutdown()
    }

    @SuppressLint("MissingPermission")
    private fun record(active: Session): String {
        if (active.stopped) return ""
        val localModel = model ?: run {
            LibVosk.setLogLevel(LogLevel.WARNINGS)
            Model(installModel().absolutePath).also { model = it }
        }
        if (active.stopped) return ""

        val minimum = AudioRecord.getMinBufferSize(SAMPLE_RATE, AudioFormat.CHANNEL_IN_MONO, AudioFormat.ENCODING_PCM_16BIT)
        check(minimum > 0)
        val audio = AudioRecord(MediaRecorder.AudioSource.VOICE_RECOGNITION, SAMPLE_RATE,
            AudioFormat.CHANNEL_IN_MONO, AudioFormat.ENCODING_PCM_16BIT, maxOf(minimum * 2, SAMPLE_RATE))
        try {
            check(audio.state == AudioRecord.STATE_INITIALIZED)
            return Recognizer(localModel, SAMPLE_RATE.toFloat()).use { recognizer ->
                if (active.stopped) return@use ""
                audio.startRecording()
                check(audio.recordingState == AudioRecord.RECORDSTATE_RECORDING)
                val input = ShortArray(SAMPLE_RATE / 10)
                val segments = StringBuilder()
                var remaining = SAMPLE_RATE * 60
                while (!active.stopped && remaining > 0) {
                    val count = audio.read(input, 0, minOf(input.size, remaining), AudioRecord.READ_BLOCKING)
                    check(count > 0)
                    boostQuietSpeech(input, count)
                    if (recognizer.acceptWaveForm(input, count)) appendResult(segments, recognizer.result)
                    remaining -= count
                }
                appendResult(segments, recognizer.finalResult)
                segments.toString()
            }
        } finally {
            try {
                if (audio.recordingState == AudioRecord.RECORDSTATE_RECORDING) audio.stop()
            } finally {
                audio.release()
            }
        }
    }

    private fun appendResult(output: StringBuilder, result: String) {
        val text = JSONObject(result).optString("text").filterNot(Char::isWhitespace)
        output.append(text)
    }

    private fun installModel(): File {
        val root = context.noBackupFilesDir
        val destination = File(root, MODEL)
        if (destination.isDirectory) return destination
        val staging = File(root, "$MODEL.extracting")
        staging.deleteRecursively()
        check(staging.mkdirs())
        try {
            ZipInputStream(context.assets.open("$MODEL.zip").buffered()).use { archive ->
                while (true) {
                    val entry = archive.nextEntry ?: break
                    check(entry.name.startsWith("$MODEL/"))
                    val file = File(staging, entry.name.removePrefix("$MODEL/"))
                    if (entry.isDirectory && file == staging) continue
                    check(file.canonicalPath.startsWith(staging.canonicalPath + File.separator))
                    if (entry.isDirectory) {
                        file.mkdirs()
                    } else {
                        file.parentFile?.mkdirs()
                        file.outputStream().buffered().use { archive.copyTo(it) }
                    }
                }
            }
            check(File(staging, "am/final.mdl").isFile && File(staging, "conf/model.conf").isFile)
            check(staging.renameTo(destination))
            return destination
        } finally {
            staging.deleteRecursively()
        }
    }

    companion object {
        private const val SAMPLE_RATE = 16000
        private const val MODEL = "vosk-model-small-cn-0.22"
    }
}
