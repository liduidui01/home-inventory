// Test-only entry point; compiled and run in a disposable Windows temporary directory.
using System;
using System.IO;

internal static class WindowsAiProbe
{
    private static int Main(string[] arguments)
    {
        if ((arguments.Length != 1 && arguments.Length != 2) || !Directory.Exists(arguments[0])) return 2;
        string suite = arguments.Length == 2 ? arguments[1] : "all";
        if (suite != "all" && suite != "store" && suite != "http" && suite != "bridge" && suite != "streaming" && suite != "assistant") return 2;
        try
        {
            int count = 0;
            if (suite == "all" || suite == "store") count += AiStoreProbe.Run(arguments[0]);
            if (suite == "all" || suite == "http") count += AiHttpProbe.Run(arguments[0]);
            if (suite == "all" || suite == "bridge") count += AiBridgeProbe.Run(arguments[0]);
            if (suite == "all" || suite == "streaming") count += AiStreamingProbe.Run(arguments[0]);
            if (suite == "all" || suite == "assistant") count += AiAssistantStoreProbe.Run(arguments[0]);
            Console.WriteLine(count + " Windows AI native checks passed (synthetic data only).");
            return 0;
        }
        catch (Exception error) { Console.Error.WriteLine(error); return 1; }
    }
}
