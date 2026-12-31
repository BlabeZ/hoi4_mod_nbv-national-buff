// The only installer action after extracting the three embedded programs is
// invoking our own verified recovery tool. Never execute a Workshop executable.
using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.IO;
using System.Reflection;
using System.Runtime.InteropServices;
using System.Text;
using System.Web.Script.Serialization;
using System.Windows.Forms;

internal static class Setup
{
    private const string Title = "国家修正统计 · 首次安装";
    private const string GameName = "Hearts of Iron IV";
    private const string Daily = "%USER_DOCUMENTS%/Paradox Interactive/Hearts of Iron IV";
    private static readonly string[] Tools = { "NBVRecovery.exe", "Entry.exe", "NBVUpdate.exe" };

    [DefaultDllImportSearchPaths(DllImportSearchPath.System32)]
    [DllImport("kernel32.dll", CharSet = CharSet.Unicode, ExactSpelling = true, SetLastError = true)]
    private static extern bool CreateDirectoryW(string path, IntPtr security);

    private static void Check(bool condition, string reason) { InstallPaths.Require(condition, reason); }
    private static bool Same(string a, string b) { return InstallPaths.Same(a, b); }

    private static FileStream Verified(string file, string expected)
    {
        InstallPaths.Existing(file, false);
        FileStream stream = File.OpenRead(file);
        try
        {
            Check(stream.Length > 0 && stream.Length <= 16*1024*1024 &&
                  Same(ReleaseFile.Digest(stream), expected), "setup-file-mismatch");
            return stream;
        }
        catch { stream.Dispose(); throw; }
    }

    private static string Steam(string source)
    {
#if STEAM_OPTIONS_FIXTURE
        for (var dir = new DirectoryInfo(source); dir != null; dir = dir.Parent)
            if (File.Exists(Path.Combine(dir.FullName, "nbv-steam.fixture"))) return dir.FullName;
        throw new InvalidDataException("missing-fixture");
#else
        using (var key = Microsoft.Win32.Registry.CurrentUser.OpenSubKey(@"Software\Valve\Steam"))
        {
            Check(key != null, "missing-steam");
            return InstallPaths.Absolute(key.GetValue("SteamPath", null,
                Microsoft.Win32.RegistryValueOptions.DoNotExpandEnvironmentNames) as string);
        }
#endif
    }

    private static string DefaultGame(string source, string steam)
    {
        string apps = Path.Combine(steam, "steamapps");
        var item = new DirectoryInfo(source);
        if (item.Parent != null && item.Parent.Parent != null && Same(item.Parent.Parent.Name, "content") &&
            item.Parent.Parent.Parent != null && Same(item.Parent.Parent.Parent.Name, "workshop"))
        {
            ulong id;
            var library = item.Parent.Parent.Parent.Parent;
            Check(library != null && Same(library.Name, "steamapps") && item.Parent.Name == "394360" &&
                  UInt64.TryParse(item.Name, out id) && id != 0 && id.ToString() == item.Name,
                  "wrong-workshop-directory");
            apps = library.FullName;
        }
        return Path.Combine(apps, "common", GameName);
    }

    private static string UniqueConfig(string steam)
    {
        string users = Path.Combine(steam, "userdata");
        InstallPaths.Existing(users, true);
        string found = null;
        foreach (string dir in Directory.GetDirectories(users))
        {
            uint account;
            if (!UInt32.TryParse(Path.GetFileName(dir), out account) || account == 0) continue;
            InstallPaths.Existing(dir, true);
            string config = Path.Combine(dir, "config", "localconfig.vdf");
            // Do not silently discard an inaccessible account and pick another one.
            try { InstallPaths.Existing(config, false); }
            catch (FileNotFoundException) { continue; }
            catch (DirectoryNotFoundException) { continue; }
            Check(found == null, "ambiguous-steam-account");
            found = config;
        }
        Check(found != null, "missing-steam-account");
        return found;
    }

    private static string Profile(string game, string steam, out string version)
    {
        string file = Path.Combine(game, "launcher-settings.json");
        InstallPaths.Existing(file, false);
        Check(new FileInfo(file).Length <= 262144, "wrong-launcher-settings");
        string text = File.ReadAllText(file, InstallPaths.Utf8);
        var json = new JavaScriptSerializer { MaxJsonLength = 262144, RecursionLimit = 16 };
        var data = json.Deserialize<Dictionary<string,object>>(text);
        // JavaScriptSerializer accepts duplicate keys. Reject ambiguous values,
        // including escaped spellings, before using any settings as a path.
        var required = new HashSet<string>(new[] {"gameId", "exePath", "gameDataPath", "rawVersion"},
                                           StringComparer.OrdinalIgnoreCase);
        var seen = new HashSet<string>(StringComparer.OrdinalIgnoreCase);
        // The launcher's alternate launch entries legitimately have their own
        // exePath. Only the root object selects the normal game and profile.
        int depth = 0;
        bool rootKey = false;
        for (int i = 0; i < text.Length; i++)
        {
            if (Char.IsWhiteSpace(text[i])) continue;
            if (depth == 1 && rootKey)
            {
                Check(text[i] == '"' || text[i] == '}', "wrong-launcher-settings");
                rootKey = false;
            }
            if (text[i] == '{' || text[i] == '[') { rootKey = ++depth == 1; continue; }
            if (text[i] == '}' || text[i] == ']') { depth--; continue; }
            if (depth == 1 && text[i] == ',') { rootKey = true; continue; }
            Check(text[i] != '\'', "wrong-launcher-settings");
            if (text[i] != '"') continue;
            int start = i;
            while (++i < text.Length && text[i] != '"') if (text[i] == '\\') i++;
            if (depth != 1) continue;
            int next = i+1;
            while (next < text.Length && Char.IsWhiteSpace(text[next])) next++;
            if (next >= text.Length || text[next] != ':') continue;
            string key = json.Deserialize<string>(text.Substring(start, i+1-start));
            if (required.Contains(key)) Check(seen.Add(key), "ambiguous-launcher-settings");
        }
        Check(seen.Count == 4 && data != null && (string)data["gameId"] == "hoi4" &&
              (string)data["exePath"] == "./hoi4.exe", "wrong-launcher-settings");
        version = data["rawVersion"] as string;
        string value = data["gameDataPath"] as string;
        if (value != null && Same(value.Replace('\\', '/'), Daily))
        {
#if STEAM_OPTIONS_FIXTURE
            string documents = Path.Combine(steam, "Documents");
#else
            string documents = Environment.GetFolderPath(Environment.SpecialFolder.MyDocuments);
#endif
            value = Path.Combine(documents, "Paradox Interactive", GameName);
        }
        string profile = InstallPaths.Absolute(value);
        Check(!profile.Contains("%") && !Same(profile, game) &&
              !profile.StartsWith(game + "\\", StringComparison.OrdinalIgnoreCase), "invalid-profile");
        return profile;
    }

    // Early, read-only refusal. The installed program repeats its own full
    // checks inside the update lock before writing the game or Steam options.
    private static byte[] Contents(FileStream input)
    {
        Check(input.Length <= ReleaseFile.Maximum, "setup-file-mismatch");
        input.Position = 0;
        using (var reader = new BinaryReader(input, InstallPaths.Utf8, true))
            return reader.ReadBytes((int)input.Length);
    }

    private static void Fingerprint(string path, string expected, string error)
    {
        InstallPaths.Existing(path, false);
        using (var f = File.OpenRead(path))
            Check(f.Length <= 128 * 1024 * 1024 && ReleaseFile.Digest(f) == expected, error);
    }

    private static InstallPaths.Backup Precheck(string game, string version, string profile, string source,
                                                FileStream packet, FileStream manifest, out bool alternate,
                                                out string initial)
    {
        var json = new JavaScriptSerializer { MaxJsonLength = ReleaseFile.Maximum, RecursionLimit = 8 };
        byte[] body = ReleaseFile.Body(Contents(packet));
        var release = json.Deserialize<Dictionary<string,object>>(InstallPaths.Utf8.GetString(body));
        Check((int)release["format"] == 5 && (int)release["app"] == 394360 &&
              (string)release["edition"] == "single-player-ae" && (string)release["manifest"] == SetupPins.Manifest,
              "setup-file-mismatch");
        string acfPath = InstallPaths.ManifestFor(game);
        Check(new FileInfo(acfPath).Length <= ReleaseFile.Maximum, "wrong-or-pending-build");
        string acf = File.ReadAllText(acfPath, InstallPaths.Utf8);
        string revision = Path.Combine(game, "hoi4_rev.txt");
        InstallPaths.Existing(revision, false);
        Check(ReleaseFile.Field(acf,"appid") == "394360" && ReleaseFile.Field(acf,"StateFlags") == "4" &&
              ReleaseFile.Field(acf,"TargetBuildID") == "0" &&
              ReleaseFile.Field(acf,"buildid") == ((int)release["build"]).ToString() &&
              version == (string)release["game"] && new FileInfo(revision).Length <= 128 &&
              File.ReadAllText(revision, InstallPaths.Utf8).Trim() == (string)release["revision"],
              "wrong-or-pending-build");
        InstallPaths.RequireVacant(profile);
        using (var data = new MemoryStream(body, false))
            Fingerprint(Path.Combine(source, "nbv-release.json"), ReleaseFile.Digest(data), "setup-file-mismatch");
        var catalog = json.Deserialize<Dictionary<string,object>>(InstallPaths.Utf8.GetString(Contents(manifest)));
        var files = (Dictionary<string,object>)catalog["sha256"];
        Check((string)files["game/hoi4.exe"] == (string)release["output"], "setup-file-mismatch");
        foreach (var item in files)
            Fingerprint(ReleaseFile.Child(source,item.Key), (string)item.Value, "setup-file-mismatch");
        string exe = Path.Combine(game, "hoi4.exe");
        InstallPaths.Existing(exe, false);
        using (var input = File.OpenRead(exe))
        {
            Check(input.Length <= 128*1024*1024, "original-mismatch");
            var image = new InstallPaths.Backup {
                game = version, build = (int)release["build"], revision = (string)release["revision"],
                sha256 = ReleaseFile.Digest(input), length = input.Length, utc = DateTime.UtcNow.ToString("o")
            };
            string retail = (string)release["input"];
            initial = image.sha256;
            alternate = ReleaseFile.KnownAchievement(image.sha256, version, image.build, image.revision, retail);
            return image.sha256 == retail || alternate ? null : image;
        }
    }

    // Unrecognized bytes are never placed in NBV, executable, or eligible for
    // restoration. An explicit install can save a copy without blocking retry.
    private static void ArchiveUnknown(string game, string profile, InstallPaths.Backup image)
    {
        string exe = Path.Combine(game, "hoi4.exe");
        InstallPaths.Existing(exe, false);
        using (var input = File.OpenRead(exe))
        {
            Check(input.Length == image.length && ReleaseFile.Digest(input) == image.sha256, "game-changed");
            InstallPaths.Existing(profile, true);
            string folder = Path.Combine(profile, "NBV-Backups");
            Directory.CreateDirectory(folder);
            InstallPaths.Existing(folder, true);
            string name = Path.Combine(folder, image.sha256);
            string path = name + ".unverified";
            if (!File.Exists(path))
            {
                string temp = path + "." + Guid.NewGuid().ToString("N");
                using (var output = new FileStream(temp, FileMode.CreateNew, FileAccess.Write, FileShare.None))
                {
                    input.Position = 0;
                    input.CopyTo(output);
                    output.Flush(true);
                }
                Fingerprint(temp, image.sha256, "backup-mismatch");
                File.Move(temp, path);
            }
            Fingerprint(path, image.sha256, "backup-mismatch");
            if (!File.Exists(name + ".json"))
                using (Write(folder, image.sha256 + ".json", image.Encode())) { }
        }
    }

    private static void Idle(string steam)
    {
#if STEAM_OPTIONS_FIXTURE
        InstallPaths.Existing(Path.Combine(steam, "nbv-steam.fixture"), false);
        foreach (string name in new[] {"steam.running", "game.running", "launcher.running"})
            Check(!File.Exists(Path.Combine(steam, name)), "setup-busy");
#else
        foreach (string name in new[] {"steam", "hoi4", "dowser", "Paradox Launcher"})
        {
            var processes = Process.GetProcessesByName(name);
            foreach (var p in processes) p.Dispose();
            Check(processes.Length == 0, "setup-busy");
        }
#endif
    }

    private static byte[] Payload(string name)
    {
        using (var resource = Assembly.GetExecutingAssembly().GetManifestResourceStream(name))
        {
            Check(resource != null && resource.Length > 0 && resource.Length <= 16*1024*1024,
                  "missing-setup-resource");
            using (var copy = new MemoryStream())
            {
                resource.CopyTo(copy);
                return copy.ToArray();
            }
        }
    }

    private static FileStream Write(string local, string name, byte[] data)
    {
        InstallPaths.Existing(local, true);
        string file = Path.Combine(local, name);
        using (var output = new FileStream(file, FileMode.CreateNew, FileAccess.Write, FileShare.None))
        {
            output.Write(data, 0, data.Length);
            output.Flush(true);
        }
        using (var original = new MemoryStream(data, false)) return Verified(file, ReleaseFile.Digest(original));
    }

    private static void Register(string local)
    {
        var start = new ProcessStartInfo {
            FileName = Path.Combine(local, Tools[0]), Arguments = "--install", WorkingDirectory = local,
            UseShellExecute = false, CreateNoWindow = true, WindowStyle = ProcessWindowStyle.Hidden,
            RedirectStandardError = true, RedirectStandardOutput = true
        };
        using (var child = Process.Start(start))
        {
            Check(child != null, "install-start-failed");
            var output = child.StandardOutput.ReadToEndAsync();
            var error = child.StandardError.ReadToEndAsync();
            // Do not kill an in-progress file replacement or launch a second one.
            Check(child.WaitForExit(120000), "install-still-running");
            Check(output.Wait(3000) && error.Wait(3000), "install-output-timeout");
            if (child.ExitCode != 0)
            {
                string detail = error.Result.Trim();
                throw new InvalidDataException("install-failed " +
                    (detail.Length > 0 && detail.Length < 512 ? detail : child.ExitCode.ToString()));
            }
        }
    }

    private static string Explain(string reason)
    {
        switch (reason)
        {
            case "setup-busy": return "请先在 Steam 菜单里退出 Steam，并关闭游戏和 Paradox 启动器。";
            case "destination-exists": return "NBV 目录已存在，未覆盖。请先检查原目录和备份，使用其中的恢复工具。";
            case "missing-steam-account": case "ambiguous-steam-account":
                return "无法唯一确定登录账号。请明确指定游戏目录和对应账号的 localconfig.vdf。";
            case "original-mismatch": return "无法确认游戏程序来源，已停止安装。请备份已有修改，再通过 Steam 核对游戏文件。";
            case "original-mismatch-archived": return "已将未识别的游戏程序另存至游戏资料目录下的 NBV-Backups。未替换游戏程序或修改启动设置。";
            case "registration-exists": return "已有本地版登记或文件，请先备份并移出旧版，避免启动器出现重复模组。";
            case "wrong-or-pending-build": return "游戏版本或构建不符，或 Steam 仍在下载。请等游戏和模组更新到相互匹配的版本。";
            case "setup-file-mismatch": return "安装文件不完整或内容已变动，已停止。";
            case "install-still-running": return "安装仍可能在运行，请保持 Steam 关闭，等安装进程退出再检查。";
            default: return "安装未完成。请核对目录、文件和写入权限。\n" + reason;
        }
    }

    [STAThread]
    public static int Main(string[] args)
    {
        bool interactive = args.Length == 0;
        string created = null, steam = null;
        try
        {
            bool check = args.Length > 0 && args[0] == "--check";
            bool automatic = interactive || (args.Length == 1 && check);
            Check(automatic || (args.Length == 3 && (check || args[0] == "--install")), "wrong-action");
            string source = InstallPaths.Local, download = Path.Combine(source, "update.nbv");
            string game = null, config = null;
            if (automatic)
            {
                steam = Steam(source);
                game = DefaultGame(source, steam);
                config = UniqueConfig(steam);
            }
            else { game = args[1]; config = args[2]; }
            game = InstallPaths.Absolute(game);
            config = InstallPaths.Absolute(config);
            steam = InstallPaths.SteamRoot(config);
#if STEAM_OPTIONS_FIXTURE
            Check(Same(steam, Steam(source)) && game.StartsWith(steam + "\\", StringComparison.OrdinalIgnoreCase),
                  "outside-fixture");
#endif
            using (var packet = Verified(download, SetupPins.Packet))
            using (var manifest = Verified(Path.Combine(source, "manifest.json"), SetupPins.Manifest))
            {
                InstallPaths.Existing(config, false);
                InstallPaths.Existing(InstallPaths.ManifestFor(game), false);
                InstallPaths.Existing(Path.Combine(game, "hoi4.exe"), false);
                InstallPaths.Existing(Path.Combine(game, "dowser.exe"), false);
                string version;
                string profile = Profile(game, steam, out version);
#if STEAM_OPTIONS_FIXTURE
                Check(profile.StartsWith(steam + "\\", StringComparison.OrdinalIgnoreCase), "outside-fixture");
#endif
                InstallPaths.Existing(profile, true);
                InstallPaths.Existing(Path.Combine(profile, "dlc_load.json"), false);
                string local = Path.Combine(profile, InstallPaths.DirectoryName);
                Check(!Directory.Exists(local) && !File.Exists(local), "destination-exists");
                if (check) Console.WriteLine("game=" + game + "\nprofile=" + profile + "\nlocal=" + local);
                else Idle(steam);
                bool alternate;
                string initial;
                var unknown = Precheck(game, version, profile, source, packet, manifest, out alternate, out initial);
                if (unknown != null)
                {
                    if (check) throw new InvalidDataException("original-mismatch");
                    if (interactive && MessageBox.Show("无法确认当前游戏程序来源，本次不会安装或替换游戏程序。\n" +
                        "要保留一份只供手动检查的副本吗？\n" + Path.Combine(profile, "NBV-Backups"),
                        Title, MessageBoxButtons.YesNo, MessageBoxIcon.Warning,
                        MessageBoxDefaultButton.Button2) != DialogResult.Yes) return 1;
                    Idle(steam);
                    ArchiveUnknown(game, profile, unknown);
                    throw new InvalidDataException("original-mismatch-archived");
                }
                if (check) { Console.WriteLine("precheck=matched"); return 0; }
                byte[] record = InstallPaths.Encode(game, config, download, initial);
                var files = Array.ConvertAll(Tools, Payload);
                if (interactive && MessageBox.Show("安装位置\n" + local + "\n游戏目录\n" + game +
                    (alternate ? "\n\n已识别同版第三方成就程序。首次备份可还原安装前的修改版。" +
                        "在 Steam 提供同版官方程序前，无法自动还原官方程序。" : "") +
                    "\n\n安装会备份并替换同版本游戏程序，维护“国家修正统计”一项的内容和启动设置，" +
                    "并在 Steam 启动选项中添加自动检查入口，保留原有参数和播放集。" +
                    "\n游戏或工坊文件不匹配时会静默停用受管界面，必要时还原同版程序，下次启动再检查。" +
                    "\n可用安装目录中的 NBVRecovery.exe 撤回入口和还原游戏。\n\n确定安装吗？",
                    Title, MessageBoxButtons.YesNo, MessageBoxIcon.Question,
                    MessageBoxDefaultButton.Button2) != DialogResult.Yes) return 1;
                string current;
                Check(Same(Profile(game, steam, out current), profile) && current == version, "changed-profile");
                Idle(steam);
                Fingerprint(Path.Combine(game, "hoi4.exe"), initial, "game-changed");
                InstallPaths.Existing(profile, true);
                // CreateDirectoryW fails if another installer won the race.
                Check(CreateDirectoryW(local, IntPtr.Zero), "cannot-create-directory");
                created = local;
                var held = new List<FileStream>();
                try
                {
                    held.Add(Write(local, InstallPaths.RecordName, record));
                    for (int i = 0; i < Tools.Length; i++)
                    {
                        Idle(steam);
                        held.Add(Write(local, Tools[i], files[i]));
                    }
                    Idle(steam);
                    Register(local);
                }
                finally { foreach (var file in held) file.Dispose(); }
                if (interactive) MessageBox.Show("安装完成。请从 Steam 正常启动游戏，在 Paradox 启动器中选择模组。\n" +
                    "独立恢复工具位于\n" + Path.Combine(local, Tools[0]), Title);
                else Console.WriteLine("installed");
                return 0;
            }
        }
        catch (Exception ex)
        {
            string reason = ex.Message;
            if (created != null)
            {
                // The child may have already attached. Never delete a possible
                // Steam entry, an original backup, or a newly arrived user file.
                try
                {
                    Idle(steam);
                    using (Write(created, "setup-error.txt", InstallPaths.Utf8.GetBytes(reason))) { }
                }
                catch (Exception) { /* Report the original failure even on a read-only disk. */ }
                reason += "\n" + created;
            }
            Console.Error.WriteLine(reason);
            if (interactive) MessageBox.Show(Explain(ex.Message) +
                (created == null ? "" : "\n已保留安装目录，请先检查恢复工具和备份。\n" + created),
                Title, MessageBoxButtons.OK, MessageBoxIcon.Warning);
            return 2;
        }
    }
}
