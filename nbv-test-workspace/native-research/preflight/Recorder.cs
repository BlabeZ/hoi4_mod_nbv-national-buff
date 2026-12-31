// Test double. Always executed under the distinct name NBVLabChild.
using System;
using System.IO;
using System.Security.Cryptography;
using System.Web.Script.Serialization;

internal static class Recorder
{
    public static void Main(string[] args)
    {
        string digest;
        using (var f = File.OpenRead("hoi4.exe"))
        using (var sha = SHA256.Create())
            digest = BitConverter.ToString(sha.ComputeHash(f)).Replace("-", "").ToLowerInvariant();
        var observation = new { cwd = Environment.CurrentDirectory, args, digest,
                                pid = System.Diagnostics.Process.GetCurrentProcess().Id };
        File.WriteAllText("creating.json", new JavaScriptSerializer().Serialize(observation));
        File.Move("creating.json", "recorder.json");
        // The harness can keep this double alive to prove the entry process
        // exits independently. Never wait indefinitely if a test aborts.
        var timer = System.Diagnostics.Stopwatch.StartNew();
        while (File.Exists("hold-recorder") && timer.ElapsedMilliseconds < 10000)
            System.Threading.Thread.Sleep(25);
    }
}
