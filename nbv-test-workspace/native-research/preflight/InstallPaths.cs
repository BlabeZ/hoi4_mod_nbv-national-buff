// Shared with the installed tools. Offline recovery only needs the local
// record; a missing Workshop subscription must never prevent reading it.
using System;
using System.Collections.Generic;
using System.IO;
using System.Text;
using System.Web.Script.Serialization;

internal static class InstallPaths
{
    internal const string DirectoryName = "NBV";
    internal const string RecordName = "install.json";
    internal sealed class Backup
    {
        public string game { get; set; }
        public int build { get; set; }
        public string revision { get; set; }
        public string sha256 { get; set; }
        public long length { get; set; }
        public string utc { get; set; }

        internal byte[] Encode()
        {
            return Utf8.GetBytes(new JavaScriptSerializer().Serialize(this));
        }
    }
    internal static readonly UTF8Encoding Utf8 = new UTF8Encoding(false, true);
    private static readonly Lazy<Dictionary<string,string>> Record =
        new Lazy<Dictionary<string,string>>(Load);

    internal static void Require(bool value, string reason)
    {
        if (!value) throw new InvalidDataException(reason);
    }

    internal static bool Same(string left, string right)
    {
        return String.Equals(left, right, StringComparison.OrdinalIgnoreCase);
    }

    internal static string Absolute(string value)
    {
        Require(!String.IsNullOrEmpty(value), "invalid-install-path");
        string path = value.Replace('/', '\\').TrimEnd('\\');
        Require(path.Length > 3 && path[1] == ':' && path[2] == '\\' &&
                path.IndexOf(':', 2) < 0 && path.IndexOfAny(new[] {'*', '?', '"'}) < 0 &&
                Same(path, Path.GetFullPath(path)), "invalid-install-path");
        foreach (string part in path.Substring(3).Split('\\'))
            Require(part.Length > 0 && part.TrimEnd(' ', '.') == part, "invalid-install-path");
        return path;
    }

    // Only use for paths actually being touched, never during record parsing.
    internal static void Existing(string path, bool directory)
    {
        Require(new DriveInfo(path.Substring(0, 3)).DriveType != DriveType.Network,
                "redirected-install-path");
        for (string p = path; p != null; p = Path.GetDirectoryName(p))
        {
            FileAttributes attributes = File.GetAttributes(p);
            Require((attributes & FileAttributes.ReparsePoint) == 0, "redirected-install-path");
            Require(((attributes & FileAttributes.Directory) != 0) == (p != path || directory),
                    "invalid-install-path");
        }
    }

    internal static string SteamRoot(string config)
    {
        var file = new FileInfo(config);
        var dir = file.Directory;
        uint number;
        Require(Same(file.Name, "localconfig.vdf") && Same(dir.Name, "config") &&
                dir.Parent != null && UInt32.TryParse(dir.Parent.Name, out number) &&
                number != 0 && number.ToString() == dir.Parent.Name && dir.Parent.Parent != null &&
                Same(dir.Parent.Parent.Name, "userdata") && dir.Parent.Parent.Parent != null,
                "invalid-steam-config");
        return dir.Parent.Parent.Parent.FullName;
    }

    internal static string ManifestFor(string game)
    {
        Require(game.EndsWith(@"\steamapps\common\Hearts of Iron IV", StringComparison.OrdinalIgnoreCase),
                "wrong-game-directory");
        return Path.Combine(Path.GetDirectoryName(Path.GetDirectoryName(game)), "appmanifest_394360.acf");
    }

    internal static void RequireVacant(string profile)
    {
        string mods = Path.Combine(profile, "mod");
        if (Directory.Exists(mods) || File.Exists(mods)) Existing(mods, true);
        foreach (string name in new[] { "nbv-native", "nbv-vanilla-achievements" })
        {
            string dir = Path.Combine(mods, name);
            Require(!File.Exists(dir + ".mod") && !Directory.Exists(dir + ".mod") &&
                !Directory.Exists(dir) && !File.Exists(dir), "registration-exists");
        }
    }

    internal static byte[] Encode(string game, string config, string download, string initial)
    {
        ManifestFor(Absolute(game));
        SteamRoot(Absolute(config));
        Require(Same(Path.GetFileName(Absolute(download)), "update.nbv"), "wrong-package");
        var values = new Dictionary<string,string> {
            {"game", game}, {"config", config}, {"download", download}
        };
        if (initial != null)
        {
            Require(System.Text.RegularExpressions.Regex.IsMatch(initial, @"\A[0-9a-f]{64}\z"),
                    "invalid-install-record");
            values.Add("initial", initial);
        }
        return Utf8.GetBytes(new JavaScriptSerializer().Serialize(values));
    }

    private static Dictionary<string,string> Load()
    {
        string file = Path.Combine(Local, RecordName);
        Existing(file, false);
        Require(Same(Path.GetFileName(Local), DirectoryName) &&
                new FileInfo(file).Length <= 16384, "invalid-install-record");
        string text = Utf8.GetString(File.ReadAllBytes(file));
        var values = new JavaScriptSerializer { MaxJsonLength = 16384, RecursionLimit = 3 }
            .Deserialize<Dictionary<string,string>>(text);
        // Require the installer's exact representation. A duplicate field or
        // an ambiguous path must not silently select another Steam account.
        // Keep older three-field records usable for standalone maintenance.
        Require(values != null && (values.Count == 3 || (values.Count == 4 && values.ContainsKey("initial"))) &&
                values.ContainsKey("game") &&
                values.ContainsKey("config") && values.ContainsKey("download") &&
                Utf8.GetString(Encode(values["game"], values["config"], values["download"],
                                      values.Count == 4 ? values["initial"] : null)) == text,
                "invalid-install-record");
        return values;
    }

    internal static string Local { get { return Absolute(AppDomain.CurrentDomain.BaseDirectory); } }
    internal static string Profile { get { return Path.GetDirectoryName(Local); } }
    internal static string Game { get { return Absolute(Record.Value["game"]); } }
    internal static string Config { get { return Absolute(Record.Value["config"]); } }
    internal static string Download { get { return Absolute(Record.Value["download"]); } }
    internal static string Initial { get { return Record.Value["initial"]; } }
    internal static string Manifest { get { return ManifestFor(Game); } }
}
