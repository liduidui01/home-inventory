using System;
using System.Threading.Tasks;
using NAudio.CoreAudioApi;
using NAudio.Wave;
using Vosk;

namespace HomeInventory.Desktop
{
    internal static class WindowsDictationProbe
    {
        private static int ChineseCharacters(string text)
        {
            int count = 0;
            foreach (char c in text) if (c >= '\u4e00' && c <= '\u9fff') count++;
            return count;
        }

        private static string Decode(Model model, string path, int attenuation)
        {
            using (var source = new WaveFileReader(path))
            using (var decoder = new SpeechDecoder(model))
            {
                var format = source.WaveFormat;
                if (format.SampleRate != 16000 || format.Channels != 1 || format.BitsPerSample != 16)
                    throw new ArgumentException("Expected mono 16 kHz PCM fixture.");
                byte[] frame = new byte[3200];
                int count;
                while ((count = source.Read(frame, 0, frame.Length)) > 0)
                {
                    for (int i = 0; i < count; i += 2)
                    {
                        int sample = BitConverter.ToInt16(frame, i) / attenuation;
                        frame[i] = unchecked((byte)sample);
                        frame[i + 1] = unchecked((byte)(sample >> 8));
                    }
                    decoder.Accept(frame, count);
                }
                return decoder.Finish();
            }
        }

        private static void CheckCapture()
        {
            try
            {
                using (var capture = new WasapiCapture())
                {
                    var data = new TaskCompletionSource<bool>();
                    var stopped = new TaskCompletionSource<Exception>();
                    capture.WaveFormat = new WaveFormat(16000, 16, 1);
                    capture.DataAvailable += delegate(object sender, WaveInEventArgs args) {
                        if (args.BytesRecorded > 0) data.TrySetResult(true);
                    };
                    capture.RecordingStopped += delegate(object sender, StoppedEventArgs args) { stopped.TrySetResult(args.Exception); };
                    capture.StartRecording();
                    bool frames = data.Task.Wait(1500);
                    capture.StopRecording();
                    if (!stopped.Task.Wait(2000)) throw new InvalidOperationException("Recording failed to close.");
                    Console.WriteLine(frames && stopped.Task.Result == null
                        ? "PASS Windows default microphone produced PCM and stopped"
                        : "MICROPHONE_UNVERIFIED Windows did not provide PCM");
                }
            }
            catch (System.Runtime.InteropServices.COMException failure)
            {
                Console.WriteLine("MICROPHONE_UNVERIFIED HRESULT 0x" + failure.ErrorCode.ToString("x8"));
            }
        }

        public static int Main(string[] args)
        {
            Vosk.Vosk.SetLogLevel(-1);
            using (var model = new Model("model"))
            {
                if (ChineseCharacters(Decode(model, args[0], 1)) < 4) return 1;
                Console.WriteLine("PASS packaged Windows Vosk decoded ordinary Mandarin offline");
                if (ChineseCharacters(Decode(model, args[0], 48)) < 4) return 2;
                Console.WriteLine("PASS packaged Windows Vosk decoded the reduced-volume fixture offline");
            }
            CheckCapture();
            return 0;
        }
    }
}
