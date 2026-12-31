// Explicit offline installation/removal only. No client API or account discovery.
using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.IO;
using System.Linq;
using System.Text;
using System.Text.RegularExpressions;

internal static class SteamOptions
{
    private const StringComparison IgnoreCase = StringComparison.OrdinalIgnoreCase;
    private const string Command = "%command%";
    private static readonly UTF8Encoding Utf8 = new UTF8Encoding(false, true);
#if STEAM_OPTIONS_FIXTURE
    internal static Action<string, bool> SimulateWriter { get; set; }
#endif

    private static void Require(bool condition, string reason = "invalid-steam-config")
    {
        if (!condition) throw new InvalidDataException(reason);
    }

    private static bool Space(char c) { return c == ' ' || c == '\t'; }

    // Only the literal pair installed by NBV belongs to us. Do not tokenize and
    // re-quote the other arguments, or replace them with a stale saved string.
    private static bool Wrapper(string options, string entryPath, out int start, out int end)
    {
        const string ambiguous = "ambiguous-steam-options";
        Require(!String.IsNullOrEmpty(entryPath) && entryPath.Length > 3 &&
                entryPath[1] == ':' && entryPath[2] == '\\' &&
                String.Equals(Path.GetFullPath(entryPath), entryPath, IgnoreCase) &&
                entryPath.EndsWith(".exe", IgnoreCase), "invalid-steam-entry");
        string token = "\"" + entryPath + "\"";
        start = options.IndexOf(token, IgnoreCase);
        end = -1;
        if (start < 0)
        {
            // A changed or unquoted wrapper must not be treated as safely detached.
            string normalized = options.Replace('/', '\\');
            int index = normalized.IndexOf(entryPath, IgnoreCase);
            if (index >= 0 && options.IndexOf(Command, IgnoreCase) >= 0)
            {
                int after = index + entryPath.Length;
                Require(after < options.Length && options[after] != '"' && !Space(options[after]), ambiguous);
            }
            return false;
        }
        Require((start == 0 || Space(options[start-1])) &&
                options.IndexOf(entryPath, IgnoreCase) == start+1 &&
                options.LastIndexOf(entryPath, IgnoreCase) == start+1 &&
                options.IndexOfAny(new[] {'\r', '\n', '\0'}) < 0, ambiguous);
        bool quoted = false;
        int slashes = 0;
        for (int i = 0; i < start; i++)
        {
            if (options[i] == '"' && slashes % 2 == 0) quoted = !quoted;
            slashes = options[i] == '\\' ? slashes+1 : 0;
        }
        Require(!quoted, ambiguous);
        int afterEntry = start + token.Length;
        int command = afterEntry;
        while (command < options.Length && Space(options[command])) command++;
        end = command + Command.Length;
        Require(command > afterEntry && options.IndexOf(Command, IgnoreCase) == command &&
                options.LastIndexOf(Command, IgnoreCase) == command &&
                (end == options.Length || Space(options[end])), ambiguous);
        if (end < options.Length) end++;
        else if (start > 0) start--;
        return true;
    }

    internal static string Strip(string options, string entryPath)
    {
        int start, end;
        return Wrapper(options, entryPath, out start, out end)
            ? options.Remove(start, end-start) : options;
    }

    // An existing command override belongs to the player. Never wrap it, even
    // when its syntax happens to resemble a normal list of game arguments.
    private static void CheckArguments(string options)
    {
        const string conflict = "ambiguous-steam-options";
        string trimmed = options.TrimStart(' ', '\t');
        if (trimmed.Length == 0) return;
        bool quoted = false;
        int slashes = 0;
        foreach (char c in options)
        {
            Require(!Char.IsControl(c) || c == '\t', conflict);
            if (c == '"' && slashes % 2 == 0) quoted = !quoted;
            if (!quoted) Require("&|<>".IndexOf(c) < 0, conflict);
            slashes = c == '\\' ? slashes+1 : 0;
        }
        string flat = trimmed.Replace("\"", "");
        Require(!quoted && flat.Length > 0 && "-+/".IndexOf(flat[0]) >= 0 &&
                flat.IndexOf(Command, IgnoreCase) < 0 &&
                !Regex.IsMatch(flat, @"\.(exe|bat|cmd|com|ps1|vbs|msi|lnk|url|scr|js)\b|://|(?:^|\s)[-/]+(?:skip[-_]?launcher|launcher[-_]?skip|nolauncher)\b",
                               RegexOptions.IgnoreCase | RegexOptions.CultureInvariant), conflict);
    }

    // Read KeyValues structurally. Only retain the span of the one matching leaf.
    // Even uncommon escapes in unrelated settings and appended flags survive.
    private sealed class Vdf
    {
        private static readonly string[] Keys = {
            "UserLocalConfigStore", "Software", "Valve", "Steam", "apps", "394360", "LaunchOptions"
        };
        private readonly string text;
        private int pos;
        private int value = -1;
        private int app = -1;

        internal Vdf(string source) { text = source; }

        private void Skip()
        {
            while (pos < text.Length)
            {
                if (Char.IsWhiteSpace(text[pos])) { pos++; continue; }
                if (text[pos] != '/' || pos+1 >= text.Length || text[pos+1] != '/') break;
                while (pos < text.Length && text[pos] != '\n') pos++;
            }
        }

        private string Quoted(List<int> offsets = null)
        {
            Require(pos < text.Length && text[pos++] == '"');
            var result = new StringBuilder();
            while (pos < text.Length)
            {
                if (offsets != null) offsets.Add(pos);
                char c = text[pos++];
                if (c == '"') return result.ToString();
                if (c == '\\' && pos < text.Length)
                {
                    char next = text[pos];
                    if (next == '\\' || next == '"') { c = next; pos++; }
                    else if (next == 't' || next == 'n' || next == 'r')
                    {
                        c = next == 't' ? '\t' : (next == 'n' ? '\n' : '\r');
                        pos++;
                    }
                }
                result.Append(c);
            }
            throw new InvalidDataException("invalid-steam-config");
        }

        private void Read(int depth, bool matching)
        {
            Require(depth <= 64);
            bool seen = false;
            while (true)
            {
                Skip();
                if (pos == text.Length) { Require(depth == 0 && seen); return; }
                if (text[pos] == '}') { Require(depth > 0); pos++; return; }
                string key = Quoted();
                bool match = matching && String.Equals(key, Keys[depth], IgnoreCase);
                Skip();
                Require(pos < text.Length);
                bool group = text[pos] == '{';
                if (match)
                {
                    Require(!seen && group == (depth < Keys.Length-1), "ambiguous-steam-options");
                    seen = true;
                    if (depth == Keys.Length-2) app = pos+1;
                    if (!group) value = pos;
                }
                if (group) { pos++; Read(depth+1, match); }
                else Quoted();
            }
        }

        internal string Edit(string entryPath, bool attach)
        {
            if (text.StartsWith("\uFEFF", StringComparison.Ordinal)) pos++;
            Read(0, true);
            var offsets = new List<int>();
            string options = "";
            if (value >= 0)
            {
                pos = value;
                options = Quoted(offsets);
            }
            int start, end;
            if (Wrapper(options, entryPath, out start, out end))
            {
                if (!attach) return text.Remove(offsets[start], offsets[end]-offsets[start]);
                Require(options.Substring(0, start).Trim(' ', '\t').Length == 0, "ambiguous-steam-options");
                CheckArguments(options.Substring(end));
                return text;
            }
            if (!attach) return text;
            Require(app >= 0, "missing-steam-app");
            CheckArguments(options);
            string prefix = "\\\"" + entryPath.Replace("\\", "\\\\") + "\\\" " + Command;
            // Insert before the original VDF bytes. Do not reserialize any
            // player arguments, including unusual escaping and leading spaces.
            if (value >= 0) return text.Insert(value+1, prefix + (options.Length > 0 ? " " : ""));
            string newline = text.Contains("\r\n") ? "\r\n" : "\n";
            return text.Insert(app, newline + "\t\"LaunchOptions\"\t\t\"" + prefix + "\" ");
        }
    }

    private static void Plain(string path)
    {
        for (string p = path; p != null; p = Path.GetDirectoryName(p))
            Require((File.GetAttributes(p) & FileAttributes.ReparsePoint) == 0, "redirected-steam-config");
    }

    private static void CheckPath(string path, bool writing)
    {
        Plain(path);
        var file = new FileInfo(path);
        DirectoryInfo config = file.Directory;
        uint account;
        Require(String.Equals(path, file.FullName, IgnoreCase) &&
                String.Equals(file.Name, "localconfig.vdf", IgnoreCase) &&
                String.Equals(config.Name, "config", IgnoreCase) && config.Parent != null &&
                UInt32.TryParse(config.Parent.Name, out account) && account > 0 &&
                account.ToString() == config.Parent.Name && config.Parent.Parent != null &&
                String.Equals(config.Parent.Parent.Name, "userdata", IgnoreCase));
#if STEAM_OPTIONS_FIXTURE
        string root = config.Parent.Parent.Parent.FullName;
        Require(File.Exists(Path.Combine(root, "nbv-steam.fixture")));
        Require(!writing || !File.Exists(Path.Combine(root, "steam.running")), "steam-running");
#else
        if (!writing) return;
        var clients = Process.GetProcessesByName("steam");
        foreach (var process in clients) process.Dispose();
        Require(clients.Length == 0, "steam-running");
#endif
    }

    private static byte[] Snapshot(string file)
    {
        Plain(file);
        using (var input = File.OpenRead(file))
        {
            Require(input.Length > 0 && input.Length <= 64*1024*1024);
            return new BinaryReader(input).ReadBytes((int)input.Length);
        }
    }

    private static string Edited(byte[] original, string entryPath, bool attach)
    {
        string source = Utf8.GetString(original);
        string result = new Vdf(source).Edit(entryPath, attach);
        return result == source ? null : result;
    }

    internal static bool Attached(string localConfigPath, string entryPath)
    {
        CheckPath(localConfigPath, false);
        return Edited(Snapshot(localConfigPath), entryPath, false) != null;
    }

    // The installer pins Entry.exe before calling. Keep it open through commit;
    // detaching must remain possible after that same file has been deleted.
    internal static bool Attach(string localConfigPath, string entryPath)
    {
        CheckPath(localConfigPath, true);
        Require(!String.IsNullOrEmpty(entryPath) && entryPath.Length > 3 &&
                entryPath[1] == ':' && entryPath[2] == '\\' &&
                String.Equals(Path.GetFullPath(entryPath), entryPath, IgnoreCase) &&
                String.Equals(Path.GetFileName(entryPath), "Entry.exe", IgnoreCase) &&
                entryPath.IndexOf('%') < 0 && File.Exists(entryPath), "invalid-steam-entry");
        Plain(entryPath);
        using (var entry = File.OpenRead(entryPath))
        {
            Require(entry.Length > 0, "invalid-steam-entry");
            return Change(localConfigPath, entryPath, true);
        }
    }

    internal static bool Detach(string localConfigPath, string entryPath)
    {
        return Change(localConfigPath, entryPath, false);
    }

    private static bool Change(string file, string entryPath, bool attach)
    {
        CheckPath(file, true);
        byte[] original = Snapshot(file);
        string result = Edited(original, entryPath, attach);
        if (result == null)
        {
            CheckPath(file, true);
            Require(Snapshot(file).SequenceEqual(original), "steam-config-changed");
            return false;
        }
        Require(new Vdf(result).Edit(entryPath, attach) == result, "ambiguous-steam-options");
        byte[] updated = Utf8.GetBytes(result);
        string prefix = file + ".nbv-" + Guid.NewGuid().ToString("N");
        string stage = prefix + ".tmp", backup = prefix + ".bak";
        bool staged = false;
        try
        {
            using (var f = new FileStream(stage, FileMode.CreateNew, FileAccess.Write, FileShare.None))
            {
                staged = true;
                f.Write(updated, 0, updated.Length);
                f.Flush(true);
            }
            Require(Snapshot(stage).SequenceEqual(updated) && Snapshot(file).SequenceEqual(original),
                    "steam-config-changed");
            CheckPath(file, true);
#if STEAM_OPTIONS_FIXTURE
            if (SimulateWriter != null) SimulateWriter(file, false);
#endif
            File.Replace(stage, file, backup);
            staged = false;
#if STEAM_OPTIONS_FIXTURE
            if (SimulateWriter != null) SimulateWriter(file, true);
#endif
            // Replace captures the actual displaced bytes, even if an external
            // writer raced our last check. Never discard that writer's version.
            byte[] captured = Snapshot(backup);
            if (!captured.SequenceEqual(original))
            {
                CheckPath(file, true);
                if (Snapshot(file).SequenceEqual(updated) && Snapshot(backup).SequenceEqual(captured))
                {
                    File.Replace(backup, file, stage);
                    staged = true;
                    Require(Snapshot(file).SequenceEqual(captured), "steam-config-changed");
                }
                throw new InvalidDataException("steam-config-changed");
            }
            CheckPath(file, true);
            Require(Snapshot(file).SequenceEqual(updated) && Snapshot(backup).SequenceEqual(original),
                    "steam-config-changed");
            File.Delete(backup);
            return true;
        }
        catch (Exception ex)
        {
            if (File.Exists(backup))
                throw new IOException("steam-backup-retained: " + Path.GetFileName(backup), ex);
            throw;
        }
        finally
        {
            if (staged && File.Exists(stage) && Snapshot(stage).SequenceEqual(updated))
                File.Delete(stage);
        }
    }
}
