// Caller holds the installation lock and the verified package manifest open.
// One identity per installation. Keep the downloaded payload immutable. In an
// actual Workshop item, publish only derived game folders under its existing
// registration. Never edit playsets, Steam registrations or game files here.
using System;
using System.Collections.Generic;
using System.IO;
using System.Linq;
using System.Security.Cryptography;
using System.Text;
using System.Text.RegularExpressions;
using System.Web.Script.Serialization;
using Files = System.Collections.Generic.SortedDictionary<string, string>;

internal static class ManagedMods
{
    private const string Ui = "nbv-native/";
    internal const string Achievement = "mod/nbv-native/common/nbv_achieves.txt";
    internal const string Trigger = "mod/nbv-native/common/scripted_triggers/nbv_achievements.txt";
    private const string Receipt = ".nbv-files.json";
    // Expose scripts last, withdraw them first. Only these fixed children of
    // the verified subscription are ever candidates for a directory switch.
    private static readonly string[] Folders = { "gfx", "localisation", "interface", "events", "common" };
    private const string Template = "managed-mods";
    private static readonly string[] Descriptors = { Ui + "descriptor.mod" };
    private static readonly JavaScriptSerializer Json = new JavaScriptSerializer {
        MaxJsonLength = 262144, RecursionLimit = 8
    };

    private sealed class Manifest
    {
        public Dictionary<string, string> sha256 { get; set; }
    }

    private static void Need(bool ok, string reason)
    {
        if (!ok) throw new InvalidDataException(reason);
    }

    private static void Plain(string path)
    {
        for (string p = path; p != null; p = Path.GetDirectoryName(p))
            Need((File.GetAttributes(p) & FileAttributes.ReparsePoint) == 0, "redirected-path");
    }

    private static void Root(string path)
    {
        Need(path.Length > 3 && path[1] == ':' && path[2] == '\\' && path.IndexOf(':', 2) < 0 &&
             !path.Split('\\').Any(p => p.TrimEnd(' ', '.') != p) &&
             path == Path.GetFullPath(path) && Directory.Exists(path), "invalid-mod-root");
        Plain(path);
    }

    private static void StageDirectory(string stage, string dir)
    {
        if (dir.Length > stage.Length && !Directory.Exists(dir))
        {
            StageDirectory(stage, Path.GetDirectoryName(dir));
            Directory.CreateDirectory(dir);
        }
        Plain(dir);
    }

    private static void Home(string home)
    {
        Root(home);
        Need(Path.GetFileName(home) == "NBV" && !home.Split('\\')
             .Intersect(new[] {"mod", "workshop", "steamapps"}, StringComparer.OrdinalIgnoreCase).Any(),
             "invalid-mod-home");
    }

    private static string Hash(Stream input)
    {
        using (var sha = SHA256.Create())
            return BitConverter.ToString(sha.ComputeHash(input)).Replace("-", "").ToLowerInvariant();
    }

    private static string Digest(string file)
    {
        Plain(file);
        using (var input = File.OpenRead(file)) return Hash(input);
    }

    // The current payload uses simple ASCII names. Reject device names,
    // alternate streams, short-name aliases and Win32-normalized components.
    private static bool SafePath(string name)
    {
        return name.Split('/').All(p => Regex.IsMatch(p, @"\A[A-Za-z0-9_-][A-Za-z0-9_.-]*\z") &&
            !p.EndsWith(".") && !Regex.IsMatch(p, @"(?i)^(CON|PRN|AUX|NUL|COM\d|LPT\d)(\.|$)"));
    }

    private static bool ModFile(string name)
    {
        return name.StartsWith(Ui, StringComparison.Ordinal)
            && (Descriptors.Contains(name) || (Folders.Any(folder => name.StartsWith(Ui + folder + "/",
                StringComparison.Ordinal)) && Regex.IsMatch(name, @"\.(txt|yml|gui|gfx|dds)\z")));
    }

    internal static Files Plan(string home, string package)
    {
        Root(package);
        Need(!(package + "\\").StartsWith(home + "\\", StringComparison.OrdinalIgnoreCase) &&
             !(home + "\\").StartsWith(package + "\\", StringComparison.OrdinalIgnoreCase),
             "overlapping-mod-roots");
        string manifest = Path.Combine(package, "manifest.json");
        Plain(manifest);
        Need(new FileInfo(manifest).Length <= Json.MaxJsonLength, "invalid-mod-manifest");
        return Parse(File.ReadAllText(manifest, new UTF8Encoding(false, true)));
    }

    private static Files Parse(string text)
    {
        var data = Json.Deserialize<Manifest>(text);
        Need(data != null && data.sha256 != null, "invalid-mod-manifest");
        var files = new Files(StringComparer.Ordinal);
        var names = new HashSet<string>(StringComparer.OrdinalIgnoreCase);
        foreach (var item in data.sha256)
        {
            string key = item.Key;
            Need(SafePath(key) && names.Add(key), "invalid-mod-path");
            if (!key.StartsWith("mod/", StringComparison.OrdinalIgnoreCase) || key == "mod/nbv-native.mod")
                continue;
            Need(key.StartsWith("mod/" + Ui, StringComparison.Ordinal), "unexpected-registration");
            string name = key.Substring(4);
            Need(ModFile(name) && item.Value != null && Regex.IsMatch(item.Value, @"\A[a-f0-9]{64}\z"),
                 "invalid-mod-file");
            files.Add(name, item.Value);
        }
        Need(!names.Contains("mod/nbv-native/common/achievements.txt") &&
             Descriptors.All(files.ContainsKey) && files.ContainsKey(Achievement.Substring(4)) &&
             files.ContainsKey(Trigger.Substring(4)) && files.ContainsKey(Ui + "interface/nbv.gui") &&
             !files.ContainsKey(Ui + "interface/topbar.gui") && !files.ContainsKey(Ui + "interface/alerts.gui"),
             "incomplete-managed-mods");
        return files;
    }

    // The receipt is compared as bytes only. No name from an old receipt
    // can direct a file operation, even during offline recovery.
    private static byte[] Record(Files files, string marker = Receipt)
    {
        var content = new Files(files, StringComparer.Ordinal);
        content.Remove(marker);
        return Encoding.UTF8.GetBytes(Json.Serialize(content));
    }

    private static bool Recorded(Files files)
    {
        if (!files.ContainsKey(Receipt) || !Descriptors.All(files.ContainsKey) ||
            !files.Keys.All(k => k == Receipt || (ModFile(k) && SafePath(k)))) return false;
        using (var bytes = new MemoryStream(Record(files)))
            return files[Receipt] == Hash(bytes);
    }

    private static Files Inventory(string root)
    {
        var files = new Files(StringComparer.Ordinal);
        var dirs = new Stack<string>();
        dirs.Push(root);
        while (dirs.Count != 0)
        {
            string dir = dirs.Pop();
            Plain(dir);
            foreach (string path in Directory.GetFileSystemEntries(dir))
            {
                var attrs = File.GetAttributes(path);
                Need((attrs & FileAttributes.ReparsePoint) == 0, "redirected-path");
                if ((attrs & FileAttributes.Directory) != 0) dirs.Push(path);
                else files.Add(path.Substring(root.Length + 1).Replace('\\', '/'), Digest(path));
            }
        }
        return files;
    }

    private static Files Originals(string home)
    {
        Home(home);
        var files = new Files(StringComparer.Ordinal);
        foreach (string name in Descriptors.Concat(new[] { Receipt }))
            files.Add(name, Digest(Path.Combine(home, Template, name)));
        Need(Recorded(files), "mod-descriptors-changed");
        files.Remove(Receipt);
        return files;
    }

    // Only remove known, unchanged files in a private, displaced tree.
    // Foreign edits, redirects and non-empty directories stay recoverable.
    private static void Reclaim(string root, Files expected, Files layout)
    {
        try
        {
            if (!Inventory(root).SequenceEqual(expected)) return;
            var dirs = new HashSet<string>();
            foreach (string key in layout.Keys)
                for (string p = Path.GetDirectoryName(Path.Combine(root, key.Replace('/', '\\')));
                     p.Length > root.Length; p = Path.GetDirectoryName(p)) dirs.Add(p);
            foreach (var item in expected)
            {
                string path = Path.Combine(root, item.Key.Replace('/', '\\'));
                if (Digest(path) != item.Value) return;
                File.Delete(path);
            }
            foreach (string dir in dirs.OrderByDescending(p => p.Length))
            {
                if (!Directory.Exists(dir)) continue;
                Plain(dir);
                Directory.Delete(dir, false);
            }
            Plain(root);
            Directory.Delete(root, false);
        }
        catch (IOException) { }
        catch (InvalidDataException) { }
        catch (UnauthorizedAccessException) { }
    }

    private static void Publish(string home, string source, Files files, Files originals, string target,
                                bool first = false, string owner = null)
    {
        string dest = Path.Combine(home, target);
        string stage = Path.Combine(home, "nbv-stage-" + Guid.NewGuid().ToString("N"));
        string held = Path.Combine(home, "nbv-preserved-" + Guid.NewGuid().ToString("N"));
        var wanted = new Files(files, StringComparer.Ordinal);
        string marker = owner ?? Receipt;
        byte[] record = owner != null || target == Template || files.Count > Descriptors.Length
            ? Record(files, marker) : null;
        if (record != null)
            using (var bytes = new MemoryStream(record)) wanted.Add(marker, Hash(bytes));
        if (first) Need(!Directory.Exists(dest) && !File.Exists(dest), "mod-directory-exists");
        var old = !first && Directory.Exists(dest) ? Inventory(dest) : null;
        if (owner != null && old != null) Need(old.ContainsKey(owner), "unmanaged-workshop-folder");
        if (old != null && old.SequenceEqual(wanted)) return;
        var staged = new Files(StringComparer.Ordinal);
        Directory.CreateDirectory(stage);
        try
        {
            foreach (var item in wanted)
            {
                string path = Path.Combine(stage, item.Key);
                StageDirectory(stage, Path.GetDirectoryName(path));
                if (item.Key == marker)
                {
                    using (var output = new FileStream(path, FileMode.CreateNew, FileAccess.Write))
                        output.Write(record, 0, record.Length);
                }
                else
                {
                    string file = Path.Combine(source, item.Key);
                    Plain(file);
                    using (var input = File.OpenRead(file))
                    {
                        Need(Hash(input) == item.Value, "mod-file-mismatch");
                        input.Position = 0;
                        using (var output = new FileStream(path, FileMode.CreateNew, FileAccess.Write))
                            input.CopyTo(output);
                    }
                }
                staged.Add(item.Key, item.Value);
            }
            Need(Inventory(stage).SequenceEqual(wanted), "mod-copy-mismatch");
#if MANAGED_MODS_FIXTURE
            if (BeforeSwitch != null) BeforeSwitch(dest, stage);
#endif
            if (old != null)
            {
                if (owner != null) Need(Inventory(dest).SequenceEqual(old), "workshop-folder-changed");
                Directory.Move(dest, held);
            }
            try { Directory.Move(stage, dest); }
            catch
            {
                if (old != null && !Directory.Exists(dest) && !File.Exists(dest))
                    Directory.Move(held, dest);
                throw;
            }
            Need(Inventory(dest).SequenceEqual(wanted), "mod-activation-changed");
            if (old != null && (owner == null ? old.SequenceEqual(originals) || Recorded(old)
                                              : Projected(old, owner, target)))
                Reclaim(held, old, old);
        }
        finally
        {
            if (Directory.Exists(stage)) Reclaim(stage, staged, wanted);
        }
    }

#if MANAGED_MODS_FIXTURE
    internal static Action<string,string> BeforeSwitch;
#endif

    internal static bool Initialized(string home)
    {
        if (!Directory.Exists(Path.Combine(home, Template))) return false;
        Home(home);
        Plain(Path.Combine(home, Template));
        return true;
    }

    internal static void Initialize(string home, string package)
    {
        Home(home);
        string active = Path.Combine(home, "active");
        Need(!Directory.Exists(active) && !File.Exists(active), "mod-directory-exists");
        var plan = Plan(home, package);
        var original = new Files(StringComparer.Ordinal);
        foreach (string name in Descriptors) original.Add(name, plan[name]);
        Publish(home, Path.Combine(package, "mod"), original, original, Template, true);
        Publish(home, Path.Combine(home, Template), original, original, "active", true);
    }

    private static bool Projected(Files files, string marker, string folder)
    {
        if (!files.ContainsKey(marker) || !files.Keys.All(k => k == marker ||
            (SafePath(k) && ModFile(Ui + folder + "/" + k)))) return false;
        using (var bytes = new MemoryStream(Record(files, marker)))
            return files[marker] == Hash(bytes);
    }

    // The receipt name binds generated folders to these installed tools.
    // Content supplied by a previous manual install is never adopted.
    private static string Marker(string owner)
    {
        Need(Regex.IsMatch(owner, @"\A[a-f0-9]{32}\z"), "invalid-owner");
        return ".nbv-" + owner + ".json";
    }

    internal static void CheckVacant(string package)
    {
        Root(package);
        foreach (string name in Folders)
        {
            string path = Path.Combine(package, name);
            Need(!Directory.Exists(path) && !File.Exists(path), "unmanaged-workshop-folder");
        }
    }

    internal static void Withdraw(string package, string owner)
    {
        // Unsubscribing removes the entire item. Recovery remains offline.
        if (!Directory.Exists(package)) return;
        Root(package);
        string marker = Marker(owner);
        bool complete = true;
        foreach (string name in Folders.Reverse())
        {
            string path = Path.Combine(package, name);
            if (!Directory.Exists(path)) continue;
            try
            {
                Plain(path);
                var old = Inventory(path);
                Need(old.ContainsKey(marker), "unmanaged-workshop-folder");
                string held = Path.Combine(package, "nbv-preserved-" + Guid.NewGuid().ToString("N"));
                Directory.Move(path, held);
                if (Projected(old, marker, name)) Reclaim(held, old, old);
                Need(!Directory.Exists(path), "workshop-folder-changed");
            }
            catch (Exception) { complete = false; }
        }
        Need(complete, "workshop-disable-incomplete");
    }

    private static Files FolderFiles(Files files, string name)
    {
        string prefix = Ui + name + "/";
        var wanted = new Files(StringComparer.Ordinal);
        foreach (var item in files)
            if (item.Key.StartsWith(prefix, StringComparison.Ordinal))
                wanted.Add(item.Key.Substring(prefix.Length), item.Value);
        return wanted;
    }

    private static void MatchExisting(string directory, Files expected, string marker)
    {
        using (var bytes = new MemoryStream(Record(expected, marker))) expected.Add(marker, Hash(bytes));
        Need(Inventory(directory).SequenceEqual(expected), "paused-content-changed");
    }

    // No reactivation or update while paused, even if a newer release arrived.
    // Only continue with the already active copies matching the installed receipt.
    internal static void CheckExisting(string home, string package, string owner, string manifest)
    {
        Home(home);
        var files = Parse(manifest);
        MatchExisting(Path.Combine(home, "active"), files, Receipt);
        if (owner == null) return;
        Root(package);
        foreach (string name in Folders)
        {
            var wanted = FolderFiles(files, name);
            string dir = Path.Combine(package, name);
            if (wanted.Count > 0 || Directory.Exists(dir)) MatchExisting(dir, wanted, Marker(owner));
        }
    }

    private static void Project(string package, Files files, string owner, bool first)
    {
        string marker = Marker(owner);
        foreach (string name in Folders)
        {
            string prefix = Ui + name + "/";
            var wanted = FolderFiles(files, name);
            // Empty directories are skipped only on the first clean install.
            if (wanted.Count == 0 && !Directory.Exists(Path.Combine(package, name))) continue;
            string src = Path.Combine(package, "mod", prefix);
            Publish(package, src, wanted, null, name, first, marker);
        }
    }

    internal static void Enable(string home, string package, string owner = null, bool first = false)
    {
        var originals = Originals(home);
        var files = Plan(home, package);
        string source = Path.Combine(package, "mod");
        var updated = new Files(StringComparer.Ordinal);
        foreach (string name in Descriptors) updated.Add(name, files[name]);
        // Offline fallback and removal must know the last verified descriptors,
        // including any version or dependency changes in the new package.
        if (!updated.SequenceEqual(originals))
            Publish(home, source, updated, originals, Template);
        Publish(home, source, files, originals, "active");
        if (owner != null) Project(package, files, owner, first);
    }

    // Paradox Launcher rewrites the .mod file from descriptor.mod. Accept
    // only its observed serialization and the exact local path. Reject edits,
    // redirected files and unknown fields instead of guessing ownership.
    internal static byte[] LauncherRegistration(string home, string folder)
    {
        var originals = Originals(home);
        string name = folder + "/descriptor.mod";
        string file = Path.Combine(home, Template, name);
        Need(originals.ContainsKey(name) && new FileInfo(file).Length < 65536, "changed-registration");
        string text;
        using (var stream = File.OpenRead(file))
        {
            Need(Hash(stream) == originals[name], "changed-registration");
            stream.Position = 0;
            using (var reader = new StreamReader(stream, new UTF8Encoding(false,true)))
                text = reader.ReadToEnd().Trim();
        }
        var fields = new Dictionary<string,string>();
        const string field = @"\G\s*(name|version|tags|dependencies|supported_version)\s*=\s*(""[^""\r\n]+""|\{(?:\s*""[^""\r\n]+"")+\s*\})";
        int offset = 0;
        foreach (Match m in Regex.Matches(text, field))
        {
            string key = m.Groups[1].Value, value = m.Groups[2].Value;
            Need(!fields.ContainsKey(key), "changed-registration");
            if (value.StartsWith("{"))
            {
                var parts = Regex.Matches(value, @"""[^""]+""").Cast<Match>().Select(x => x.Value);
                value = "{\n\t" + String.Join("\n\t", parts) + "\n}";
            }
            fields.Add(key, key + "=" + value + "\n");
            offset = m.Index + m.Length;
        }
        Need(offset == text.Length && fields.ContainsKey("name") && fields.ContainsKey("version") &&
             fields.ContainsKey("supported_version"), "changed-registration");
        var order = new[] {"name", "version", "tags", "dependencies", "supported_version"};
        string header = String.Concat(order.Where(fields.ContainsKey).Select(key => fields[key]));
        return Encoding.UTF8.GetBytes(header + "path=\"" + Path.Combine(home,"active",folder).Replace('\\','/') + "\"");
    }

    internal static void Disable(string home)
    {
        var originals = Originals(home);
        Publish(home, Path.Combine(home, Template), originals, originals, "active");
    }
}
