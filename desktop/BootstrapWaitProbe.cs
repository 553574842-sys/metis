using System;
using System.Diagnostics;
using System.Reflection;

internal static class BootstrapWaitProbe
{
    private static int Main(string[] args)
    {
        var type = Assembly.LoadFile(args[0]).GetType("Launcher", true);
        var flags = BindingFlags.NonPublic | BindingFlags.Static;
        string[] names = { "AtlasRoot", "BrainRoot", "Runtime", "Bootstrap", "PowerShell" };
        string[] values = { args[1], args[1], args[1], System.IO.Path.Combine(args[1], "bootstrap.ps1"), args[2] };
        for (int i = 0; i < names.Length; i++) type.GetField(names[i], flags).SetValue(null, values[i]);
        var watch = Stopwatch.StartNew();
        int code = (int)type.GetMethod("Run", flags).Invoke(null, new object[] { false, null });
        watch.Stop();
        bool old = args[3] == "old";
        bool passed = code == 0 && (old ? watch.Elapsed.TotalSeconds >= 7 : watch.Elapsed.TotalSeconds < 5);
        Console.WriteLine("{\"passed\":" + passed.ToString().ToLowerInvariant() + ",\"expected_old_wait\":" + old.ToString().ToLowerInvariant() + ",\"seconds\":" + watch.Elapsed.TotalSeconds.ToString(System.Globalization.CultureInfo.InvariantCulture) + "}");
        return passed ? 0 : 1;
    }
}
