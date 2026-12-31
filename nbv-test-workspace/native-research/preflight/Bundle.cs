// The release record ties the declared game build, complete program,
// manifest and required game files. No commands or installation paths in it.
using System;
using System.Collections.Generic;
using System.IO;
using System.Text;
using System.Text.RegularExpressions;

internal static class Bundle
{
    internal static string Root { get { return Path.GetDirectoryName(Lab.Download); } }
    internal static bool Workshop
    {
        get
        {
            var item = new DirectoryInfo(Root);
            var app = item.Parent;
            if (app == null || app.Parent == null || app.Parent.Parent == null ||
                !InstallPaths.Same(app.Parent.Name, "content") ||
                !InstallPaths.Same(app.Parent.Parent.Name, "workshop")) return false;
            ulong id;
            var apps = app.Parent.Parent.Parent;
            Entry.Need(apps != null && InstallPaths.Same(apps.Name, "steamapps") &&
                app.Name == "394360" && UInt64.TryParse(item.Name, out id) && id > 0 &&
                id.ToString() == item.Name, "wrong-workshop-directory");
            return true;
        }
    }
    private static readonly Regex Hash = new Regex(@"\A[0-9a-f]{64}\z");

    internal static void Verify(Lab.Release r, string digest)
    {
        Entry.Need(r.format == 5 && r.app == 394360 && r.edition == "single-player-ae" &&
            r.length > 0 && r.length <= 128*1024*1024 && Hash.IsMatch(r.manifest) &&
            Hash.IsMatch(r.rules)
            && r.required != null && r.required.Count > 0, "unsupported-release");
        VersionPolicy.Component(r.release);
        VersionPolicy.Component(r.runtime);
        int floor = Int32.Parse(Pins.Sequence, System.Globalization.CultureInfo.InvariantCulture);
        Entry.Need(r.sequence > floor || (r.sequence == floor && digest == Pins.Initial), "rollback-or-conflict");
        if (r.build.ToString() == Pins.Build)
            Entry.Need(r.game == Pins.StartGame && r.input == Pins.Retail && r.revision == Pins.Revision,
                       "build-conflict");
    }

    // Resolve only relative payload names, never a path supplied by the user
    // or an arbitrary absolute path from the package.
    internal static string Resolve(string root, string name)
    {
        string path = ReleaseFile.Child(root, name);
        Lab.Plain(path);
        return path;
    }

    private static FileStream Manifest(Lab.Release r)
    {
        var stream = File.OpenRead(Resolve(Root, "manifest.json"));
        try
        {
            Entry.Need(stream.Length <= 262144 && Entry.Hash(stream) == r.manifest, "manifest-mismatch");
            stream.Position = 0;
            return stream;
        }
        catch { stream.Dispose(); throw; }
    }

    internal static void CheckFiles(Lab.Release r)
    {
        Entry.Need(Entry.FileHash(Resolve(Root, "nbv-release.json")) == r.proof, "release-mismatch");
        foreach (var item in r.required)
        {
            string path = Resolve(Lab.Game, item.Key);
            if (item.Value.StartsWith("size:", StringComparison.Ordinal))
                Entry.Need("size:" + new FileInfo(path).Length == item.Value, "dlc-changed");
            else
                Entry.Need(Entry.FileHash(path) == item.Value, "game-files-changed");
        }
        using (var stream = Manifest(r))
        using (var reader = new StreamReader(stream, new UTF8Encoding(false,true)))
        {
            var m = Entry.Json.Deserialize<Dictionary<string,object>>(reader.ReadToEnd());
            var files = (Dictionary<string,object>)m["sha256"];
            Entry.Need((string)m["edition"] == r.edition && (string)m["release"] == r.release
                && (string)m["runtime"] == r.runtime && (string)m["game_version"] == r.game
                && (int)m["steam_build"] == r.build && (string)m["source_sha256"] == r.output
                && (string)m["rules_sha256"] == r.rules && (string)files["game/hoi4.exe"] == r.output
                && (string)m["mod"] == "nbv-native" && (string)m["layout"] == "shared"
                && (string)files[ManagedMods.Achievement] == r.rules
                && (string)m["trigger_sha256"] == (string)files[ManagedMods.Trigger]
                && Hash.IsMatch((string)m["trigger_sha256"])
                && (string)files["mod/nbv-native/descriptor.mod"] == (string)files["descriptor.mod"]
                && files.ContainsKey("mod/nbv-native.mod"), "mixed-package");
            var order = m["vanilla_order"] as System.Collections.ArrayList;
            Entry.Need(order != null && order.Count == 1 && (string)order[0] == "nbv-native", "wrong-playset");
            ManagedMods.Plan(Lab.Local, Root);
            string desc = File.ReadAllText(Resolve(Root, "descriptor.mod"), new UTF8Encoding(false,true));
            Entry.Need(desc.StartsWith("name=\"国家修正统计\"\nversion=\"" + r.release +
                "\"\nsupported_version=\"" + r.game + "\"\n", StringComparison.Ordinal) &&
                !Regex.IsMatch(desc, @"(?mi)^\s*(?:path|archive|remote_file_id|replace_path)\s*=") &&
                File.ReadAllText(Resolve(Root, "mod/nbv-native.mod"), new UTF8Encoding(false,true))
                    == desc + "path=\"mod/nbv-native\"\n", "wrong-descriptor");
            foreach (var item in files)
            {
                string path = Resolve(Root, item.Key);
                Entry.Need(Entry.FileHash(path) == (string)item.Value, "bundle-file-mismatch");
            }
        }
    }

    internal static byte[] Image(Lab.Release r)
    {
        string path = Resolve(Root, "game/hoi4.exe");
        using (var data = new BinaryReader(File.OpenRead(path)))
        {
            Entry.Need(data.BaseStream.Length == r.length, "wrong-result");
            return data.ReadBytes(r.length);
        }
    }

    // The caller verifies the installed receipt and executable together.
    // During a handoff both the launcher and game remain open read-only.
    internal static void Activate(Lab.Release r, bool first = false, bool paused = false)
    {
        string cached = Path.Combine(Lab.Local, r.manifest + ".manifest");
        if (paused)
        {
            Lab.Plain(cached);
            using (var data = File.OpenRead(cached))
            {
                Entry.Need(data.Length <= 262144 && Entry.Hash(data) == r.manifest, "manifest-mismatch");
                data.Position = 0;
                using (var reader = new StreamReader(data, new UTF8Encoding(false,true)))
                    ManagedMods.CheckExisting(Lab.Local, Root, Workshop ? Pins.Instance : null, reader.ReadToEnd());
            }
            return;
        }
        using (var data = Manifest(r))
        using (var reader = new BinaryReader(data))
        {
            Lab.Retain(cached, reader.ReadBytes((int)data.Length), r.manifest, "manifest-mismatch");
            if (first) ManagedMods.Initialize(Lab.Local, Root);
            ManagedMods.Enable(Lab.Local, Root, Workshop ? Pins.Instance : null, first);
        }
    }
}
