// Test-only entry point; compiled and run in a disposable Windows temporary directory.
using System;
using System.IO;

internal static class WindowsAiProbe
{
    private static int Main(string[] arguments)
    {
        if (arguments.Length != 1 || !Directory.Exists(arguments[0])) return 2;
        try
        {
            int count = AiStoreProbe.Run(arguments[0]);
            count += AiHttpProbe.Run(arguments[0]);
            count += AiBridgeProbe.Run(arguments[0]);
            Console.WriteLine(count + " Windows AI native checks passed (synthetic data only).");
            return 0;
        }
        catch (Exception error) { Console.Error.WriteLine(error); return 1; }
    }
}
