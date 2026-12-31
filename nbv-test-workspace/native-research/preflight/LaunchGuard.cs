// Neither the worker nor the recovery executable may forward a Steam request.
using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.IO;
using System.Threading;
using System.Text;
#if CANDIDATE && RECOVERY
using System.Windows.Forms;
#endif

internal static class LaunchGuard
{
    internal static readonly string Launcher = Path.Combine(Lab.Game, "dowser.exe");
    internal static readonly string Worker = Path.Combine(Lab.Local, "NBVUpdate.exe");
    internal static readonly string Start = Path.Combine(Lab.Local, "Entry.exe");

    internal static void CheckLauncher()
    {
        Lab.Plain(Launcher);
#if LAB
        Lab.Plain(Lab.Recorder);
        Entry.Need(Entry.FileHash(Launcher) == Pins.FakeLauncher &&
                   Entry.FileHash(Lab.Recorder) == Pins.FakeLauncher, "untrusted-launcher");
#else
        Entry.Need(Entry.FileHash(Launcher) == Pins.Launcher ||
                   OfficialFile.Trusted(Launcher, true), "untrusted-launcher");
#endif
    }

    private static string Text(string path)
    {
        Lab.Plain(path);
        Entry.Need(new FileInfo(path).Length <= 262144, "wrong-installation");
        return File.ReadAllText(path, new UTF8Encoding(false, true));
    }

    // No patch, receipt, playset, DLC or Internet is needed for this decision.
    // A previously unknown version can use Windows publisher verification.
    internal static bool Official()
    {
        Lab.Plain(Lab.Exe);
        string digest = Entry.FileHash(Lab.Exe);
#if LAB
        string build = Entry.Field(Text(Lab.Manifest), "buildid");
        return Array.IndexOf(Pins.Retail.Split('|'), build + ":" + digest) >= 0;
#else
#if STEAM_OPTIONS_FIXTURE
        string build = Entry.Field(Text(Lab.Manifest), "buildid");
        using (var data = new MemoryStream(Encoding.ASCII.GetBytes("fixture second official")))
            if (Int32.Parse(build) > Int32.Parse(Pins.Build) && digest == Entry.Hash(data)) return true;
#endif
        if (digest == Pins.Retail || OfficialFile.Trusted(Lab.Exe, false)) return true;
        try { return Lab.KnownOriginalDigest() == digest; }
        catch (Exception) { return false; }
#endif
    }

    private static void Validate()
    {
        Lab.Idle();
        // This path never installs anything. CheckManaged still requires a
        // clean transaction, and retail is verified again before forwarding.
        Lab.CheckPending(true);
        CheckLauncher();
        Lab.Plain(Lab.Exe);
        string acf = Text(Lab.Manifest);
        // A pending Steam update must forbid writes (Lab.CheckBuild), but
        // Steam may already have handed off a usable official installation.
        // Never use this exception for a managed or unidentified executable.
        string state = Entry.Field(acf, "StateFlags");
        string target = Entry.Field(acf, "TargetBuildID");
        Entry.Need(Entry.Field(acf, "appid") == "394360" &&
                   ((state == "4" && target == "0") || Official()), "wrong-or-pending-build");
        var config = Entry.Json.Deserialize<Dictionary<string,object>>(
            Text(Path.Combine(Lab.Game,"launcher-settings.json")));
        Entry.Need((string)config["gameId"] == "hoi4" &&
                   (string)config["exePath"] == "./hoi4.exe", "wrong-installation");
    }

#if CANDIDATE && RECOVERY
    internal static string Reason(string reason)
    {
        switch (reason)
        {
            case "waiting-for-patch": return "本地没有适配当前游戏的更新包。";
            case "waiting-for-game": return "补丁与当前游戏版本不一致。";
            case "component-downgrade": return "模组或程序版本低于上次安装的版本。";
            case "release-conflict": return "同一模组版本对应了不同内容。";
            case "invalid-component-version": return "模组或程序版本号格式不正确。";
            case "missing-package": return "没有找到更新包。";
            case "package-fingerprint-mismatch": case "short-package": return "更新包不完整或指纹不符。";
            case "wrong-result": case "original-mismatch": case "unknown-program":
                return "本次补丁与游戏文件不匹配。";
            case "commit-failed-rolled-back": return "无法保存更新记录，已撤回本次替换。";
            case "bad-pause-state": case "bad-size": return "更新文件或本地记录不完整。";
            case "unverified-program": case "paused-file-mismatch": case "prelaunch-mismatch":
                return "无法确认当前游戏程序的来源，已停止启动。";
            case "steam-config-changed": return "Steam 设置在操作期间发生了变化，请检查启动选项。";
            case "invalid-steam-config": return "无法识别 Steam 配置，请手动检查启动选项。";
            case "worker-timeout": return "更新程序没有及时响应，已停止本次更新。";
            case "worker-unavailable": return "更新程序缺失或未通过核对。";
            case "worker-failed": return "更新程序提前退出。";
            case "worker-still-running": return "更新程序未能停止。请先撤回启动设置，确认程序退出后再检查游戏文件。";
            case "update-read-only": return "无法写入更新目录。";
            case "wrong-or-pending-build": return "游戏构建与补丁不匹配，或 Steam 仍在更新。";
            case "game-changed": return "游戏文件在检查期间已更新。";
            case "changed-tool": return "发现其他版本的工具，已保留文件。";
            case "ambiguous-steam-options": return "启动参数已被修改，无法确定本工具的范围，未删除任何参数。";
            case "backup-missing": return "找不到对应备份。若首次安装时使用第三方成就程序，可选择还原安装前程序。官方程序可通过 Steam 核验恢复。";
            case "initial-build-mismatch": return "当前游戏与首次安装时的构建不同，不能还原旧程序。";
            case "not-managed": return "没有匹配的安装记录，已保留游戏文件。";
            case "busy": return "已打开游戏、启动器或维护工具，请勿重复启动。";
            case "steam-running": return "请在 Steam 菜单里退出 Steam 后再撤回启动设置。";
            case "untrusted-launcher": return "无法确认启动器的来源。";
            case "recovery-needed": return "发现未完成的文件替换，请保留备份。";
            case "backup-mismatch": return "同版本备份丢失或内容不符，已停止还原。";
            case "non-retail-backup": return "备份是成就模组版，无法用它还原官方程序。";
            default:
                if (reason.EndsWith(" / unverified-program", StringComparison.Ordinal))
                    return Reason("unverified-program") + "\n更新停止原因：" +
                           Reason(reason.Substring(0, reason.Length - " / unverified-program".Length));
                return "操作未完成（" + reason + "）。";
        }
    }

    internal static void Error(string reason)
    {
        MessageBox.Show(Reason(reason) + "\n\n可单独打开 NBVRecovery.exe 撤回 Steam 入口。" +
            "\n也可在游戏属性的启动选项里仅去掉本工具路径和紧随的 %command%，保留其余参数。" +
            "\n程序来源不明或恢复未完成时，请先备份，再通过 Steam 校验游戏文件。",
            "国家修正统计", MessageBoxButtons.OK, MessageBoxIcon.Warning);
    }
#endif

#if !WORKER && !RECOVERY
    // One local status for manual diagnosis. Do not persist argv, account
    // identifiers, paths or exception strings containing personal data.
    internal static void Report(string result, string detail)
    {
        try
        {
            string code = System.Text.RegularExpressions.Regex.IsMatch(detail ?? "", @"^[a-z0-9-]{1,64}$")
                ? detail : "check-failed";
            Lab.Plain(Lab.Local);
            string dest = Path.Combine(Lab.Local, "last-launch.json");
            string scratch = dest + "." + Guid.NewGuid().ToString("N");
            using (var file = new FileStream(scratch, FileMode.CreateNew, FileAccess.Write, FileShare.None))
            using (var writer = new StreamWriter(file, new UTF8Encoding(false)))
                writer.WriteLine(Entry.Json.Serialize(new {utc=DateTime.UtcNow.ToString("o"), result, code}));
            try {
                if (File.Exists(dest)) { Lab.Plain(dest); File.Replace(scratch, dest, null); }
                else File.Move(scratch, dest);
            } finally { if (File.Exists(scratch)) File.Delete(scratch); }
        }
        catch (Exception) { } // Diagnostics must never block a working launcher.
    }
    // The worker has no launcher code. Even after timeout it cannot cause
    // a second handoff. Never proceed while a writer could still be active.
    private static string TryUpdate(out bool success)
    {
        success = false;
        if (!File.Exists(Worker)) return "worker-unavailable";
        Lab.Plain(Worker);
        using (var f = File.OpenRead(Worker))
        {
            if (Entry.Hash(f) != Pins.Worker) return "worker-unavailable";
            using (var p = Process.Start(new ProcessStartInfo {
                FileName = Worker, Arguments = "--repair-only", WorkingDirectory = Lab.Local,
                UseShellExecute = false, CreateNoWindow = true, RedirectStandardOutput = true,
                RedirectStandardError = true
            }))
            {
                if (p == null) return "worker-unavailable";
#if LAB
                int timeout = File.Exists(Path.Combine(Lab.Local, "simulate-hang")) ? 500 : 15000;
#else
                int timeout = 30000;
#endif
                try
                {
                    if (!p.WaitForExit(timeout))
                    {
                        if (!p.HasExited) p.Kill();
                        if (!p.WaitForExit(3000)) throw new TimeoutException();
                        return "worker-timeout";
                    }
                }
                catch (Exception e) { throw new TimeoutException("worker-still-running", e); }
                string status = p.StandardOutput.ReadToEnd().Trim();
                if (p.ExitCode == 0 && status.Length != 0) { success = true; return status; }
                if (!File.Exists(Lab.Download)) return "missing-package";
                string error = p.StandardError.ReadToEnd().Trim();
                return error == "" ? "worker-failed" : error;
            }
        }
    }

    private static bool Continue(string reason, bool restore)
    {
#if LAB
        string choice = Environment.GetEnvironmentVariable("NBV_FIXTURE_CHOICE");
        if (choice == "exit") return false;
        Entry.Need(choice == (restore ? "restore" : "continue"), reason);
        return true;
#else
        // Explicitly opted in at installation. Never prompt during Steam launch.
        return true;
#endif
    }

    private static string Recover(string reason)
    {
        bool restore = !Official();
        if (restore)
        {
#if CANDIDATE
            if (Lab.AlternateInUse()) return "continued-initial";
#else
            // Only offer a write after proving this is our exact installed output.
            try { Lab.CheckManaged(); }
            catch (Exception) { throw new InvalidDataException(reason + " / unverified-program"); }
#endif
        }
        if (!Continue(reason, restore)) return null;
        if (restore)
        {
#if CANDIDATE
            // Without a usable retail backup, keep our verified same-build
            // image. Never auto-restore third-party code. Withdraw the mod.
            if (!Lab.TryRestoreForLaunch()) return "continued-installed";
#else
            Lab.RestoreOriginal();
#endif
            Entry.Need(Official(), "unverified-program");
        }
        else
        {
            Entry.Need(Official(), "unverified-program");
#if CANDIDATE
            // A missing feed, incomplete Steam download, lock or full disk
            // must never make the verified retail launcher unavailable.
            if (reason != "update-read-only")
                try { Lab.ArchiveOfficial(); }
                catch (Exception) { }
#endif
        }
        return "continued-original";
    }

    private static void Launch(string[] args)
    {
        string status;
        bool success = false;
        try
        {
            status = Lab.IsPaused ? "paused" : TryUpdate(out success);
        }
        catch (TimeoutException) { throw; }
        catch (Exception e) { status = e.Message; }
        IDisposable guard;
        try { guard = Lab.Lock(); }
        catch (UnauthorizedAccessException)
        {
            // A read-only tool directory must not strand verified retail.
            // A sharing violation (another writer) is deliberately not caught.
            Entry.Need(Official(), "update-read-only");
            guard = File.OpenRead(Lab.Exe);
            status = "update-read-only";
            success = false;
        }
        using (guard)
        {
            Validate();
            bool original = false;
            bool initial = false;
            bool paused = false;
            try { paused = Lab.IsPaused; }
            catch (Exception e) { status = e.Message; success = false; }
#if LAB
            if (success && Official()) { success = false; status = "game-changed"; }
#endif
            string reason = status;
            if (paused)
            {
                original = Official();
#if CANDIDATE
                initial = !original && Lab.AlternateInUse();
#endif
                if (!original && !initial)
                {
                    try { Lab.CheckManaged(); }
                    catch (Exception) {
                        throw new InvalidDataException(Pins.Edition == "ae" ?
                            "non-retail-backup" : "paused-file-mismatch");
                    }
                }
                status = initial ? "paused-initial" : original ? "paused-original" : "paused-installed";
            }
            else if (!success)
            {
                status = Recover(status);
                if (status == null) { Console.WriteLine("cancelled"); return; }
                original = status == "continued-original";
#if CANDIDATE
                initial = status == "continued-initial";
#endif
            }
            // Check again after the update, with the files held read-only
            // through the single handoff. No retry on Process.Start failure.
            using (var image = File.OpenRead(Lab.Exe))
            using (var launch = File.OpenRead(Launcher))
            {
                Validate();
#if CANDIDATE
                Lab.Release installed = null;
                if (initial) Entry.Need(Lab.AlternateInUse(), "prelaunch-mismatch");
                else if (!original)
                {
                    // A successful worker normally leaves the checked integrated
                    // program. Check it once before activation. Steam can still
                    // have restored or updated the game before we took the lock.
                    try { installed = Lab.CheckManaged(); }
                    catch (Exception)
                    {
                        if (!Official()) throw;
                        original = true;
                        reason = "game-changed";
                        status = paused ? "paused-original" : "continued-original";
                    }
                }
                else Entry.Need(Official(), "prelaunch-mismatch");
                try
                {
                    if (original || initial || status == "continued-installed") Registration.Disable();
                    else
                    {
                        try { Bundle.Activate(installed, paused:paused); }
                        catch (Exception e)
                        {
                            Registration.Disable();
                            reason = e.Message;
                            status = "interface-disabled";
                        }
                    }
                }
                catch (Exception e)
                {
                    // An external lock can prevent both directory switches.
                    // The player can still disable the single mod in the launcher.
                    reason = e.Message;
                    status = "interface-still-active";
                }
                Validate();
                if (initial) Entry.Need(Lab.AlternateInUse(), "prelaunch-mismatch");
                else
#endif
                if (original) Entry.Need(Official(), "prelaunch-mismatch");
                else Lab.CheckManaged();
                Entry.Forward(Lab.Recorder, args);
                Report(status, reason);
                Console.WriteLine(status);
            }
        }
    }

    internal static void Run(string[] args)
    {
        if (args.Length == 1 && (args[0] == "--repair-only"
#if LAB
                                || args[0] == "--restore"
#endif
                                ))
        {
            using (Lab.Lock())
                Console.WriteLine(Lab.Update(args[0] == "--restore"));
            return;
        }
        Entry.Need(Entry.Same(Entry.Launcher(args), Launcher), "outside-lab");
#if CANDIDATE
        Entry.Need(Environment.GetEnvironmentVariable("SteamAppId") == "394360" &&
            Entry.Same(Environment.CurrentDirectory, Lab.Game), "unexpected-command");
#endif
        bool created;
        using (var request = new Mutex(true, @"Local\NBV-394360-" + Pins.Instance, out created))
        {
            Entry.Need(created, "busy");
            try { Lab.Idle(); CheckLauncher(); Launch(args); }
            finally { request.ReleaseMutex(); }
        }
    }
#endif
}
