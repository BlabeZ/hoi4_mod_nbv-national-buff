// One-use, read-only handoff for a supervised, isolated all-DLC test.
// A distinct build from the probe and from the offline updater. No game edits.
#if TRIAL
using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.IO;
using System.Linq;
using System.Text;

internal static class Trial
{
    private static void Check(bool ok, string message) { Entry.Need(ok, message); }

    private static string CheckedFile(string path)
    {
        for (string p = path; p != null; p = Path.GetDirectoryName(p))
            Check((File.GetAttributes(p) & FileAttributes.ReparsePoint) == 0, "redirected-path");
        return path;
    }

    private static string Text(string file)
    {
        var f = new FileInfo(CheckedFile(file));
        Check(f.Length > 0 && f.Length <= 262144, "bad-size");
        return File.ReadAllText(file, new UTF8Encoding(false, true));
    }

    private static string Validate(string[] args)
    {
        string cmd = Entry.Launcher(args);
        string game = Pins.Game;
        Check(Entry.Same(cmd, Path.Combine(game, "dowser.exe")) &&
              Entry.Same(Environment.CurrentDirectory, game) &&
              args.Length == 2 && args[1] == "--", "unexpected-command");
#if !TRIAL_FIXTURE
        Check(Environment.GetEnvironmentVariable("SteamAppId") == "394360", "not-steam");
        foreach (string name in new[] {"hoi4", "dowser", "Paradox Launcher"})
        {
            var processes = Process.GetProcessesByName(name);
            foreach (var p in processes) p.Dispose();
            Check(processes.Length == 0, "already-running");
        }
#endif
        Check(Text(Path.Combine(Entry.Home, "ready")) == Pins.Session, "inactive-session");
        Check(Entry.FileHash(CheckedFile(cmd)) == Pins.Launcher, "changed-launcher");
        string settings = Path.Combine(game, "launcher-settings.json");
        Check(Entry.FileHash(CheckedFile(settings)) == Pins.Settings, "changed-settings");
        var config = Entry.Json.Deserialize<Dictionary<string,object>>(Text(settings));
        Check((string)config["gameId"] == "hoi4" && (string)config["exePath"] == "./hoi4.exe" &&
              Entry.Same(Path.GetFullPath((string)config["gameDataPath"]), Pins.Profile)
              && (string)config["rawVersion"] == Pins.GameVersion &&
              Text(Path.Combine(game,"hoi4_rev.txt")).Trim() == Pins.Revision, "wrong-installation");
        string acf = Text(Pins.Manifest);
        Check(Entry.Field(acf,"appid") == "394360" && Entry.Field(acf,"buildid") == Pins.Build &&
              Entry.Field(acf,"TargetBuildID") == "0" && Entry.Field(acf,"StateFlags") == "4", "pending-build");
        string dlc = Path.Combine(Pins.Profile, "dlc_load.json");
        Check(!Directory.Exists(Path.Combine(Pins.Profile, "logs")) &&
              Entry.FileHash(CheckedFile(dlc)) == Pins.Playset, "changed-profile");
        Check(Entry.FileHash(CheckedFile(Path.Combine(game, "hoi4.exe"))) == Pins.Program,
              "changed-program");
        Check(Text(Path.Combine(Entry.Home, "ready")) == Pins.Session, "expired-session");
        return cmd;
    }

    internal static int Run(string[] args)
    {
        if (!Entry.Same(Entry.Home.TrimEnd('\\'), Pins.Home)) return 3;
        string path = Path.Combine(Entry.Home, "handoff.json");
        try
        {
            // Exclusive creation prevents a second Steam click from reusing
            // this session. No command lines or account details are recorded.
            using (var f = new FileStream(path, FileMode.CreateNew, FileAccess.Write, FileShare.Read))
            using (var writer = new StreamWriter(f, new UTF8Encoding(false)))
            {
                string result = "verified";
                bool forwarded = false;
                try
                {
#if TRIAL_FIXTURE
                    Validate(args);
#else
                    string launcher = Validate(args);
                    Entry.Forward(launcher, args);
                    forwarded = true;
#endif
                }
                catch (InvalidDataException e) { result = e.Message; }
                catch (Exception e) { result = e.GetType().Name; }
                writer.WriteLine(Entry.Json.Serialize(new {
                    utc = DateTime.UtcNow.ToString("o"), result, forwarded,
                    pid = Process.GetCurrentProcess().Id
                }));
                return result == "verified" ? 0 : 2;
            }
        }
        catch (Exception) { return 3; }
    }
}
#endif
