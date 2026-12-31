// No build symbol = non-forwarding probe. Candidate builds have separate
// binaries for Steam handoff, bounded update work and independent recovery.
using System;
using System.Diagnostics;
using System.IO;
using System.Linq;
using System.Security.Cryptography;
using System.Text;
using System.Web.Script.Serialization;

internal static class Entry
{
    internal static readonly string Home = AppDomain.CurrentDomain.BaseDirectory;
    internal static readonly JavaScriptSerializer Json =
        new JavaScriptSerializer { MaxJsonLength = 262144, RecursionLimit = 8 };

    internal static void Need(bool ok, string reason)
    {
        if (!ok) throw new InvalidDataException(reason);
    }

    internal static bool Same(string a, string b)
    {
        return String.Equals(a, b, StringComparison.OrdinalIgnoreCase);
    }

    internal static string Hash(Stream stream)
    {
        using (var sha = new SHA256CryptoServiceProvider())
            return BitConverter.ToString(sha.ComputeHash(stream)).Replace("-", "").ToLowerInvariant();
    }

    internal static string FileHash(string path)
    {
        using (var stream = File.OpenRead(path)) return Hash(stream);
    }

    // Require Steam to supply the normal absolute launcher path. No shell,
    // Steam URL, direct game executable or alternate launcher is accepted.
    internal static string Launcher(string[] args)
    {
        Need(args.Length > 0 && args[0].Length > 3, "missing-command");
        string path = Path.GetFullPath(args[0]);
        Need(Same(args[0], path) && path[1] == ':' && path[2] == '\\'
             && Same(Path.GetFileName(path), "dowser.exe"), "wrong-entry");
        Need(File.Exists(path), "missing-launcher");
        return path;
    }

#if LAB || TRIAL || CANDIDATE
    // Rebuild Windows argv, including empty strings, literal quotes and
    // trailing backslashes. Do not interpolate into a command interpreter.
    private static string Quote(string value)
    {
        var result = new StringBuilder().Append('"');
        int slashes = 0;
        foreach (char c in value)
        {
            if (c == '\\') { slashes++; continue; }
            result.Append('\\', c == '"' ? slashes * 2 + 1 : slashes);
            result.Append(c);
            slashes = 0;
        }
        return result.Append('\\', slashes * 2).Append('"').ToString();
    }

    internal static void Forward(string file, string[] args)
    {
        using (var child = Process.Start(new ProcessStartInfo {
            FileName = file, WorkingDirectory = Path.GetDirectoryName(file),
            Arguments = String.Join(" ", args.Skip(1).Select(Quote)),
            UseShellExecute = false
        })) Need(child != null, "launch-failed");
    }

    internal static string Field(string acf, string key)
    {
        return ReleaseFile.Field(acf, key);
    }
#endif

#if LAB || CANDIDATE
    [STAThread]
    public static int Main(string[] args)
    {
        try
        {
            Need(Same(Home.TrimEnd('\\'), Lab.Local), "wrong-home");
            Lab.Plain(Lab.Local);
#if RECOVERY
            return Recovery.Run(args);
#elif WORKER
            Need(args.Length == 1 && args[0] == "--repair-only", "wrong-action");
#if LAB
            if (File.Exists(Path.Combine(Lab.Local, "simulate-hang")))
                System.Threading.Thread.Sleep(12000);
            if (File.Exists(Path.Combine(Lab.Local, "simulate-crash"))) return 3;
#endif
            using (Lab.Lock()) Console.WriteLine(Lab.Update(false));
#else
            LaunchGuard.Run(args);
#endif
#if !RECOVERY
            return 0;
#endif
        }
        catch (Exception ex)
        {
            Console.Error.WriteLine(ex.Message);
#if CANDIDATE && !WORKER && !RECOVERY
            LaunchGuard.Report("stopped", ex.Message);
#elif CANDIDATE && RECOVERY
            // The menu handles its own errors. CLI callers use the exit code
            // and stderr and must not hang waiting for a modal dialog.
            if (args.Length == 0) LaunchGuard.Error(ex.Message);
#endif
            return 2;
        }
    }
#elif TRIAL
    public static int Main(string[] args) { return Trial.Run(args); }
#else
    // The receipt is next to the probe, never in the current directory.
    // Do not save paths, raw arguments, account identifiers or tokens.
    public static int Main(string[] args)
    {
        string status = "ok";
        bool workingDirMatches = false;
        try
        {
            string file = Launcher(args);
            workingDirMatches = Same(Path.GetDirectoryName(file), Environment.CurrentDirectory);
        }
        catch (InvalidDataException error) { status = error.Message; }
        catch (Exception) { status = "invalid-command"; }
        try
        {
            var receipt = new {
                utc = DateTime.UtcNow.ToString("o"), entry = status,
                pid = Process.GetCurrentProcess().Id,
                steamAppMatches = Environment.GetEnvironmentVariable("SteamAppId") == "394360",
                workingDirMatches, argumentsAfterEntry = Math.Max(0, args.Length - 1),
                hasSeparator = args.Length > 1 && args[1] == "--"
            };
            using (var output = new FileStream(Path.Combine(Home, "entry-probe.json"),
                                               FileMode.CreateNew, FileAccess.Write, FileShare.None))
            using (var writer = new StreamWriter(output, new UTF8Encoding(false)))
                writer.WriteLine(Json.Serialize(receipt));
            return status == "ok" ? 0 : 2;
        }
        catch (Exception) { return 3; }
    }
#endif
}
