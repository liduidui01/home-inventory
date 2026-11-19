using System;
using System.Runtime.InteropServices;
using System.Text;
using System.Threading.Tasks;
using NAudio.CoreAudioApi;
using NAudio.Wave;
using Vosk;

namespace HomeInventory.Desktop
{
    internal sealed class SpeechDecoder : IDisposable
    {
        internal const int SampleRate = 16000;
        private readonly VoskRecognizer recognizer;
        private readonly byte[] frame = new byte[SampleRate / 5];
        private readonly StringBuilder transcript = new StringBuilder();
        private int filled;

        internal SpeechDecoder(Model model) { recognizer = new VoskRecognizer(model, SampleRate); }

        internal void Accept(byte[] pcm, int count)
        {
            for (int offset = 0; offset < count;)
            {
                int length = Math.Min(count - offset, frame.Length - filled);
                Buffer.BlockCopy(pcm, offset, frame, filled, length);
                filled += length;
                offset += length;
                if (filled == frame.Length) Submit();
            }
        }

        private void Submit()
        {
            BoostQuietSpeech(frame, filled);
            if (recognizer.AcceptWaveform(frame, filled)) Append(recognizer.Result());
            filled = 0;
        }

        private void Append(string response)
        {
            var result = SyncJson.Decode(response);
            var text = SyncJson.Text(result, "text");
            foreach (char c in text)
            {
                if (transcript.Length >= 12000) break;
                if (!Char.IsWhiteSpace(c)) transcript.Append(c);
            }
        }

        internal string Finish()
        {
            if (filled > 0) Submit();
            Append(recognizer.FinalResult());
            return transcript.ToString();
        }

        private static void BoostQuietSpeech(byte[] bytes, int count)
        {
            int peak = 0;
            for (int i = 0; i < count; i += 2) peak = Math.Max(peak, Math.Abs((int)BitConverter.ToInt16(bytes, i)));
            if (peak < 32 || peak >= 3000) return;
            double gain = Math.Min(8.0, 3000.0 / peak);
            for (int i = 0; i < count; i += 2)
            {
                int sample = (int)Math.Floor(BitConverter.ToInt16(bytes, i) * gain + 0.5);
                bytes[i] = unchecked((byte)sample);
                bytes[i + 1] = unchecked((byte)(sample >> 8));
            }
        }

        public void Dispose() { recognizer.Dispose(); }
    }

    internal static class SpeechHost
    {
        private static object Error(string code) { return SyncJson.Map("code", code); }

        public static int Main()
        {
            Console.OutputEncoding = new UTF8Encoding(false);
            object result;
            try { result = Record(); }
            catch (COMException error)
            {
                result = Error(error.ErrorCode == unchecked((int)0x80070005) ? "permission" :
                    error.ErrorCode == unchecked((int)0x80070490) ? "no_device" : "unavailable");
            }
            catch { result = Error("unavailable"); }
            Console.WriteLine(SyncJson.Encode(result));
            return 0;
        }

        private static object Record()
        {
            var stop = Task.Run(() => Console.ReadLine());
            Vosk.Vosk.SetLogLevel(-1);
            // The worker starts in the installed speech directory. The relative
            // ASCII path also works when the installation's parent is Unicode.
            using (var model = new Model("model"))
            using (var decoder = new SpeechDecoder(model))
            using (var capture = new WasapiCapture())
            {
                if (stop.IsCompleted) return SyncJson.Map("text", "");
                var completed = new TaskCompletionSource<Exception>();
                Exception decodeError = null;
                capture.WaveFormat = new WaveFormat(SpeechDecoder.SampleRate, 16, 1);
                capture.DataAvailable += delegate(object sender, WaveInEventArgs args)
                {
                    try { decoder.Accept(args.Buffer, args.BytesRecorded); }
                    catch (Exception error) { decodeError = error; capture.StopRecording(); }
                };
                capture.RecordingStopped += delegate(object sender, StoppedEventArgs args) { completed.TrySetResult(decodeError ?? args.Exception); };
                capture.StartRecording();
                Task.WaitAny(stop, completed.Task, Task.Delay(60000));
                capture.StopRecording();
                if (!completed.Task.Wait(2500)) return Error("device_lost");
                if (completed.Task.Result != null) return Error("device_lost");
                string transcript = decoder.Finish();
                return String.IsNullOrWhiteSpace(transcript) ? Error("no_speech") : SyncJson.Map("text", transcript);
            }
        }
    }
}
