// Shared by the pre-launch updater and the standalone maintenance executable.
// Both take paths from the local installation, never from the update record.
#if LAB || CANDIDATE
using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.IO;
using System.Linq;
using System.Text;
using System.Text.RegularExpressions;

internal static class Lab
{
#if LAB
    internal sealed class Part
    {
        public int offset { get; set; }
        public string data { get; set; }
    }

    // A second, explicitly selected route to the same integrated build.
    // No downloaded path or script is accepted. These are file digests.
    internal sealed class Companion
    {
        public string item { get; set; }
        public string image { get; set; }
        public string descriptor { get; set; }
        public string rules { get; set; }
        public string originalRules { get; set; }
    }

#endif
    internal sealed class Release
    {
        public int format { get; set; }
        public string game { get; set; }
        public string revision { get; set; }
        public int build { get; set; }
        public string edition { get; set; }
        public string rollout { get; set; }
        public int sequence { get; set; }
        public string input { get; set; }
        public string output { get; set; }
        public int length { get; set; }
#if LAB
        public Part[] parts { get; set; }
        public Companion companion { get; set; }
#else
        public int app { get; set; }
        public string release { get; set; }
        public string runtime { get; set; }
        public string manifest { get; set; }
        internal string proof;
        public string rules { get; set; }
        public Dictionary<string,string> required { get; set; }
#endif
    }

#if LAB
    private static readonly string Root = Path.GetFullPath(Pins.Root);
    internal static readonly string Game = Path.Combine(Root, "game");
    internal static readonly string Local = Path.Combine(Root, "local");
    internal static readonly string Profile = Path.Combine(Root, "profile");
    internal static readonly string Manifest = Path.Combine(Root, "appmanifest_394360.acf");
    private static readonly string Workshop = Path.Combine(Root, "workshop");
    internal static readonly string Download = Path.Combine(Workshop, "update.nbv");
    internal static readonly string Recorder = Path.Combine(Game, "NBVLabChild.exe");
#else
    internal static readonly string Game = Path.GetFullPath(Pins.Game);
    internal static readonly string Local = Path.GetFullPath(Pins.Local);
    internal static readonly string Profile = Path.GetFullPath(Pins.Profile);
    internal static readonly string Manifest = Path.GetFullPath(Pins.Manifest);
    internal static readonly string Download = Path.GetFullPath(Pins.Download);
    internal static readonly string Recorder = Path.Combine(Game, "dowser.exe");
#endif
    internal static readonly string Exe = Path.Combine(Game, "hoi4.exe");
    internal static readonly string Active = Path.Combine(Local, "last-good.nbv");
    internal static readonly string Paused = Path.Combine(Local, "paused");
    internal static readonly string Pending = Path.Combine(Local, "receipt.pending");
    private static readonly string Prior = Path.Combine(Game, "nbv.prior");
    private static readonly string Staging = Path.Combine(Game, "nbv.pending");

    private static void Check(bool condition, string reason) { Entry.Need(condition, reason); }

    internal static void Plain(string path)
    {
        for (string p = path; p != null; p = Path.GetDirectoryName(p))
            Check((File.GetAttributes(p) & FileAttributes.ReparsePoint) == 0, "redirected-path");
    }

    private static byte[] Read(string path, int limit)
    {
        Plain(path);
        using (var f = File.OpenRead(path))
        {
            Check(f.Length > 0 && f.Length <= limit, "bad-size");
            using (var reader = new BinaryReader(f))
                return reader.ReadBytes((int)f.Length);
        }
    }

    private static string Digest(byte[] data)
    {
        using (var stream = new MemoryStream(data, false)) return Entry.Hash(stream);
    }

    private static Release Verify(byte[] packet)
    {
        byte[] body = ReleaseFile.Body(packet);
        var release = Entry.Json.Deserialize<Release>(new UTF8Encoding(false,true).GetString(body));
        Check(release.sequence > 0 && release.build > 0 &&
              Regex.IsMatch(release.revision, @"\A[0-9a-f]{40}\z"), "unsupported-release");
        VersionPolicy.Parse(release.game);
        Check(release.rollout == "auto", "unknown-rollout");
        Check(release.edition == Pins.Edition, "wrong-edition");
#if LAB
        Check(release.format == 2, "unsupported-release");
        Check((release.edition == "ae-workshop") == (release.companion != null), "wrong-source");
        if (release.companion != null)
        {
            var c = release.companion;
            Check(c.item == "3854830857" && c.image != release.input &&
                  new[] {c.image, c.descriptor, c.rules, c.originalRules}.All(
                      value => value != null && Regex.IsMatch(value, @"\A[0-9a-f]{64}\z")),
                  "bad-companion");
        }
#else
        release.proof = Digest(body);
        Bundle.Verify(release, Digest(packet));
#endif
        Check(release.output != release.input &&
              Regex.IsMatch(release.input, @"\A[0-9a-f]{64}\z") &&
              Regex.IsMatch(release.output, @"\A[0-9a-f]{64}\z"), "bad-hash");
        return release;
    }

#if LAB
    private static byte[] CompanionImage(Companion c)
    {
        if (c == null) return null;
        string item = Path.Combine(Workshop, "3854830857");
        string exe = Path.Combine(item, "hoi4.exe");
        string descriptor = Path.Combine(item, "descriptor.mod");
        string rules = Path.Combine(item, "common", "achievements.txt");
        string baseRules = Path.Combine(Game, "common", "achievements.txt");
        Check(new[] {exe, descriptor, rules, baseRules}.All(File.Exists), "missing-companion");
        Check(Digest(Read(descriptor,65536)) == c.descriptor &&
              Digest(Read(rules,1048576)) == c.rules &&
              Digest(Read(baseRules,1048576)) == c.originalRules, "companion-rules-mismatch");
        byte[] data = Read(exe,128*1024*1024);
        Check(Digest(data) == c.image, "companion-image-mismatch");
        return data;
    }

    private static byte[] Render(Release release, byte[] original, byte[] companion)
    {
        Check(Digest(original) == release.input, "original-mismatch");
        byte[] source = companion ?? original;
        Check(release.length > 0 && release.length <= source.Length &&
              release.parts.Length > 0 && release.parts.Length <= 128, "bad-layout");
        var data = new byte[release.length];
        Buffer.BlockCopy(source, 0, data, 0, data.Length);
        int end = 0;
        foreach (Part part in release.parts)
        {
            var bytes = Convert.FromBase64String(part.data);
            Check(bytes.Length > 0 && part.offset >= end && part.offset <= data.Length - bytes.Length,
                  "overlap-or-bounds");
            Buffer.BlockCopy(bytes, 0, data, part.offset, bytes.Length);
            end = part.offset + bytes.Length;
        }
        Check(Digest(data) == release.output, "wrong-result");
        return data;
    }

#else
    private static byte[] CheckedImage(Release release)
    {
        // The entire image is delivered by the package. Never transform the
        // user's existing EXE or pass an alternate input off as retail.
        byte[] data = Bundle.Image(release);
        Check(data.Length == release.length && Digest(data) == release.output, "wrong-result");
        return data;
    }
#endif

    private static void WriteNew(string path, byte[] data)
    {
        // A short write (for example a full disk) must not leave a partial
        // stop marker, backup or transaction file under its reserved name.
        string temp = Path.Combine(Path.GetDirectoryName(path), "nbv-" + Guid.NewGuid().ToString("N") + ".tmp");
        bool created = false;
        try
        {
            using (var f = new FileStream(temp, FileMode.CreateNew, FileAccess.Write, FileShare.None))
            {
                created = true;
                f.Write(data, 0, data.Length);
                f.Flush(true);
            }
            File.Move(temp, path); // Same directory, never overwrite a concurrent file.
        }
        catch
        {
            if (created && Present(temp))
            {
                Plain(temp);
                bool ours = false;
                using (var f = File.OpenRead(temp))
                    if (f.Length <= data.Length)
                        using (var prefix = new MemoryStream(data, 0, (int)f.Length, false))
                            ours = Entry.Hash(f) == Entry.Hash(prefix);
                if (ours) File.Delete(temp);
            }
            throw;
        }
    }

    // GetAttributes also rejects access failures. File.Exists would silently
    // treat an unreadable stop marker (or an interrupted swap) as absent.
    private static bool Present(string path)
    {
        try { File.GetAttributes(path); return true; }
        catch (FileNotFoundException) { return false; }
        catch (DirectoryNotFoundException) { return false; }
    }

    internal static IDisposable Lock()
    {
        Plain(Local);
        string guard = Path.Combine(Local, "guard.lock");
        if (Present(guard)) Plain(guard);
        return new FileStream(guard, FileMode.OpenOrCreate, FileAccess.ReadWrite, FileShare.None);
    }

    internal static bool IsPaused
    {
        get
        {
            Plain(Local);
            if (!Present(Paused)) return false;
            Check(Read(Paused, 1)[0] == 1, "bad-pause-state");
            return true;
        }
    }

    // Callers hold Lock across each operation. Pausing never touches the EXE.
    internal static void SetPaused(bool pause)
    {
        if (IsPaused == pause) return;
        if (pause) WriteNew(Paused, new byte[] { 1 });
        else File.Delete(Paused);
        Check(IsPaused == pause, "pause-change-failed");
    }

    internal static void Idle()
    {
#if CANDIDATE && STEAM_OPTIONS_FIXTURE
        string root = InstallPaths.SteamRoot(Pins.Config);
        InstallPaths.Existing(Path.Combine(root, "nbv-steam.fixture"), false);
        Check(Game.StartsWith(root + "\\", StringComparison.OrdinalIgnoreCase) &&
              Profile.StartsWith(root + "\\", StringComparison.OrdinalIgnoreCase), "outside-fixture");
        foreach (string marker in new[] { "game.running", "launcher.running" })
            Check(!Present(Path.Combine(root, marker)), "busy");
#else
#if LAB
        string[] names = { "NBVLabChild" };
#else
        string[] names = { "hoi4", "dowser", "Paradox Launcher" };
#endif
        foreach (string name in names)
        {
            var running = Process.GetProcessesByName(name);
            foreach (var process in running) process.Dispose();
            Check(running.Length == 0, "busy");
        }
#endif
    }

    // Restoration only needs the previous local receipt and exact installed
    // build. It must work after unsubscribing or removing a profile or DLC.
    private static string CheckBuild(Release release)
    {
        Plain(Game);
        Plain(Local);
        Plain(Exe);
        var config = Entry.Json.Deserialize<Dictionary<string,object>>(
            Encoding.UTF8.GetString(Read(Path.Combine(Game, "launcher-settings.json"),65536)));
        string acf = Encoding.UTF8.GetString(Read(Manifest,262144));
        Check(Entry.Field(acf,"appid") == "394360" && Entry.Field(acf,"StateFlags") == "4"
              && Entry.Field(acf,"TargetBuildID") == "0", "wrong-or-pending-build");
        VersionPolicy.MatchInstallation((string)config["rawVersion"], release.game);
        Check(Entry.Field(acf,"buildid") == release.build.ToString(), "wrong-or-pending-build");
        Check((string)config["gameId"] == "hoi4" && (string)config["exePath"] == "./hoi4.exe"
              && Encoding.ASCII.GetString(Read(Path.Combine(Game, "hoi4_rev.txt"),128)).Trim() == release.revision,
              "wrong-installation");
        return config.ContainsKey("gameDataPath") ? config["gameDataPath"] as string : null;
    }

    private static void EnvironmentOK(Release release)
    {
        string profile = CheckBuild(release);
        Plain(Profile);
        const string daily = "%USER_DOCUMENTS%/";
        if (profile != null && profile.StartsWith(daily, StringComparison.OrdinalIgnoreCase))
            profile = Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.MyDocuments),
                                   profile.Substring(daily.Length));
        Check(!String.IsNullOrEmpty(profile) && Path.IsPathRooted(profile)
              && Entry.Same(Path.GetFullPath(profile), Profile), "wrong-installation");
        var dlc = Entry.Json.Deserialize<Dictionary<string,object>>(
            Encoding.UTF8.GetString(Read(Path.Combine(Profile, "dlc_load.json"),262144)));
        Check(dlc["disabled_dlcs"] is System.Collections.ArrayList
              && ((System.Collections.ArrayList)dlc["disabled_dlcs"]).Count == 0, "disabled-dlc");
        LaunchGuard.CheckLauncher();
#if CANDIDATE
        Bundle.CheckFiles(release);
#endif
        Idle();
    }

    private static void CheckReceipt(byte[] previous)
    {
        Check(previous == null ? !Present(Active) : Read(Active, 262144).SequenceEqual(previous),
              "receipt-changed");
    }

    // File.Replace can overwrite its backup argument. Give each forward
    // replace and each rollback a fresh capture path on the same volume.
    private static string CapturePath(string folder)
    {
        return Path.Combine(folder, "nbv-" + Guid.NewGuid().ToString("N") + ".prior");
    }

    private static bool HasCapture(string folder)
    {
        // The standalone pause/resume tool also works after removing the game.
        if (!Present(folder)) return false;
        Plain(folder);
        return Directory.EnumerateFileSystemEntries(folder, "nbv-*.prior")
            .Any(p => Regex.IsMatch(Path.GetFileName(p), @"\Anbv-[0-9a-f]{32}\.prior\z",
                                    RegexOptions.IgnoreCase));
    }

    private static bool Rollback(string prior, string live, string captured, string ours)
    {
        if (!Matches(prior, captured) || !Matches(live, ours)) return false;
        string displaced = CapturePath(Path.GetDirectoryName(live));
        File.Replace(prior, live, displaced);
        // A second writer can race the rollback too. Retain unexpected bytes.
        Check(Matches(live, captured) && Matches(displaced, ours), "recovery-needed");
        File.Delete(displaced);
        return true;
    }

    private static string CommitReceipt(byte[] previous, byte[] packet)
    {
        CheckReceipt(previous);
        Check(Read(Pending, 262144).SequenceEqual(packet), "receipt-changed");
        if (previous == null)
        {
            File.Move(Pending, Active);
            CheckReceipt(packet);
            return null;
        }
        string prior = CapturePath(Local);
#if LAB
        // Deterministic writer between the final read and the atomic replace.
        string race = Path.Combine(Local, "simulate-receipt-change");
        if (File.Exists(race)) File.Replace(race, Active, null);
#endif
        File.Replace(Pending, Active, prior);
        Plain(prior);
        string captured = Entry.FileHash(prior);
        if (captured != Digest(previous))
        {
            Check(Rollback(prior, Active, captured, Digest(packet)), "recovery-needed");
            throw new InvalidDataException("receipt-changed");
        }
        CheckReceipt(packet);
        return prior;
    }

    private static void FinishReceipt(string prior, byte[] previous)
    {
        if (prior == null) return;
        Check(Matches(prior, Digest(previous)), "recovery-needed");
        File.Delete(prior);
    }

    private static bool Matches(string file, string expected)
    {
        if (!Present(file)) return false;
        Plain(file);
        return Entry.FileHash(file) == expected;
    }

    // A crash may leave .prior or .pending. Never overwrite such evidence.
    // A post-commit failure is rolled back only while our own output is live.
    private static void Swap(Release release, byte[] next, string oldHash, string newHash, byte[] previous,
                             byte[] receipt, bool automaticRestore = false)
    {
        CheckPending();
        bool staged = false, recorded = false, replaced = false, saved = false;
        string captured = null, prior = CapturePath(Game), receiptPrior = null;
        try
        {
            WriteNew(Staging, next);
            staged = true;
            if (receipt != null)
            {
                WriteNew(Pending, receipt);
                recorded = true;
                EnvironmentOK(release);
                Check(!IsPaused, "auto-disabled");
            }
            else
            {
                CheckBuild(release);
                Idle();
                Check(IsPaused != automaticRestore, automaticRestore ? "auto-disabled" : "not-paused");
            }
            CheckReceipt(previous);
            Check(Matches(Staging, newHash) && Matches(Exe, oldHash), "concurrent-change");
            Check(!Present(Prior) && !HasCapture(Game) && !HasCapture(Local), "recovery-needed");
            File.Replace(Staging, Exe, prior);
            replaced = true;
            staged = false;
            Plain(prior);
            captured = Entry.FileHash(prior);
            Check(captured == oldHash && Matches(Exe, newHash), "postcheck-failed");
            if (receipt != null)
            {
                receiptPrior = CommitReceipt(previous, receipt);
                recorded = false;
            }
            saved = true;
            Check(Matches(prior, oldHash) && Matches(Exe, newHash), "recovery-needed");
            File.Delete(prior);
            FinishReceipt(receiptPrior, previous);
        }
        catch (Exception cause)
        {
            if (replaced && !saved && captured != null && Rollback(prior, Exe, captured, newHash))
            {
                throw new InvalidDataException("commit-failed-rolled-back", cause);
            }
            throw;
        }
        finally
        {
            if (staged && File.Exists(Exe) && Matches(Staging, newHash)) File.Delete(Staging);
            if (recorded && Matches(Pending, Digest(receipt))) File.Delete(Pending);
        }
    }

    internal static void CheckPending(bool allowStaged = false)
    {
        // A .prior may be the sole copy displaced by an interrupted swap.
        // Pre-swap debris alone must not strand independently verified retail.
        Check(!Present(Prior) && !HasCapture(Game) &&
              (allowStaged || (!HasCapture(Local) && !Present(Staging) && !Present(Pending))),
              "recovery-needed");
    }

    private static void ReceiptOnly(Release current, byte[] previous, byte[] packet)
    {
        WriteNew(Pending, packet);
        try
        {
            EnvironmentOK(current);
            Check(!IsPaused, "auto-disabled");
            Check(Matches(Exe, current.output), "concurrent-change");
            FinishReceipt(CommitReceipt(previous, packet), previous);
        }
        finally
        {
            if (Matches(Pending, Digest(packet))) File.Delete(Pending);
        }
    }

    internal static void Retain(string path, byte[] data, string expected, string reason)
    {
        if (!File.Exists(path)) WriteNew(path, data);
        Plain(path);
        Check(Entry.FileHash(path) == expected, reason);
    }

    internal static Release Installed(out byte[] packet)
    {
        CheckPending();
        Check(Present(Active), "not-managed");
        packet = Read(Active, 262144);
        Release saved = Verify(packet);
        CheckBuild(saved);
        return saved;
    }

#if CANDIDATE
    private static readonly string InitialImage = Path.Combine(Local, "first-install.bak");
    private static readonly string InitialInfo = Path.Combine(Local, "first-install.json");

    private static string OfficialInfo(Release r)
    {
        return Path.Combine(Local, "official-" + r.build + ".json");
    }

    private static string OfficialImage(Release r)
    {
        return Path.Combine(Local, r.input + ".original");
    }

    private static bool Alternate(Release r, string digest)
    {
        return r.build.ToString() == Pins.Build &&
               ReleaseFile.KnownAchievement(digest, r.game, r.build, r.revision, r.input);
    }

    private static InstallPaths.Backup ReadInfo(Release r, bool initial)
    {
        string path = initial ? InitialInfo : OfficialInfo(r);
        Check(Present(path), "backup-missing");
        byte[] record = Read(path, 4096);
        var info = Entry.Json.Deserialize<InstallPaths.Backup>(InstallPaths.Utf8.GetString(record));
        DateTimeOffset utc;
        Check(info != null && info.Encode().SequenceEqual(record) &&
              DateTimeOffset.TryParseExact(info.utc, "o", System.Globalization.CultureInfo.InvariantCulture,
                  System.Globalization.DateTimeStyles.None, out utc) &&
              info.length > 0 && info.length <= 128*1024*1024 &&
              info.build == r.build && info.game == r.game && info.revision == r.revision &&
              (!initial || info.sha256 == InstallPaths.Initial) &&
              (info.sha256 == r.input || (initial && Alternate(r, info.sha256))), "backup-mismatch");
        return info;
    }

    private static FileStream HoldBackup(Release r, bool initial, string digest)
    {
        var info = ReadInfo(r, initial);
        Check(info.sha256 == digest, "backup-mismatch");
        string path = initial ? InitialImage : OfficialImage(r);
        Check(Present(path), "backup-missing");
        Plain(path);
        var image = File.OpenRead(path);
        try
        {
            Check(image.Length == info.length && Entry.Hash(image) == digest, "backup-mismatch");
            image.Position = 0;
            return image;
        }
        catch { image.Dispose(); throw; }
    }

    private static void Archive(Release r, bool initial, byte[] data, string digest)
    {
        Check(Digest(data) == digest && (digest == r.input || (initial && Alternate(r, digest))),
              "concurrent-change");
        string info = initial ? InitialInfo : OfficialInfo(r);
        string image = initial ? InitialImage : OfficialImage(r);
        if (!Present(image)) WriteNew(image, data);
        Check(Matches(image, digest), "backup-mismatch");
        if (!Present(info))
            WriteNew(info, new InstallPaths.Backup {
                game = r.game, build = r.build, revision = r.revision, length = data.Length,
                sha256 = digest, utc = DateTime.UtcNow.ToString("o")
            }.Encode());
        Check(ReadInfo(r, initial).sha256 == digest, "backup-mismatch");
    }

    // Steam may deliver retail before an updated mod exists. Archive it under
    // its own clean build, even with no download. The archive never authorizes
    // patching: a matching reviewed release is still required for a swap.
    internal static void ArchiveOfficial()
    {
        CheckPending();
        using (var file = File.OpenRead(Exe))
        {
            Check(file.Length > 0 && file.Length <= 128*1024*1024, "bad-size");
            var config = Entry.Json.Deserialize<Dictionary<string,object>>(
                InstallPaths.Utf8.GetString(Read(Path.Combine(Game, "launcher-settings.json"), 65536)));
            string acf = InstallPaths.Utf8.GetString(Read(Manifest, 262144));
            var observed = new Release {
                game = (string)config["rawVersion"], build = Int32.Parse(Entry.Field(acf, "buildid")),
                revision = Encoding.ASCII.GetString(Read(Path.Combine(Game, "hoi4_rev.txt"),128)).Trim(),
                input = Entry.Hash(file)
            };
            Check(observed.build >= Int32.Parse(Pins.Build) &&
                  Regex.IsMatch(observed.revision, @"\A[0-9a-f]{40}\z"), "wrong-installation");
            VersionPolicy.CheckProgress(Pins.StartGame, observed.game);
            CheckBuild(observed);
            if (observed.build.ToString() == Pins.Build)
                Check(observed.game == Pins.StartGame && observed.revision == Pins.Revision &&
                      observed.input == Pins.Retail, "build-conflict");
            Check(LaunchGuard.Official(), "unverified-program");
            if (Present(OfficialInfo(observed)) && Present(OfficialImage(observed)))
            {
                using (HoldBackup(observed, false, observed.input)) return;
            }
            file.Position = 0;
            var data = new BinaryReader(file).ReadBytes((int)file.Length);
            CheckBuild(observed);
            Archive(observed, false, data, observed.input);
        }
    }

    internal static bool AlternateInUse()
    {
        try
        {
            byte[] packet;
            var r = Installed(out packet);
            string digest = Entry.FileHash(Exe);
            return Alternate(r, digest) && ReadInfo(r, true).sha256 == digest;
        }
        catch (Exception) { return false; }
    }

    internal static bool OnlyInitial(Release r)
    {
        return r.build.ToString() == Pins.Build && !Present(OfficialInfo(r)) &&
               !Present(OfficialImage(r)) && Alternate(r, ReadInfo(r, true).sha256);
    }

    // Explicit rollback to the pre-install state is independent of Workshop
    // content. A Steam update invalidates the old snapshot as a restore target.
    internal static string RestoreInitial(bool disable = false)
    {
        byte[] packet;
        var saved = Installed(out packet);
        Check(saved.build.ToString() == Pins.Build, "initial-build-mismatch");
        var info = ReadInfo(saved, true);
        using (var image = HoldBackup(saved, true, info.sha256))
        {
            string present = Entry.FileHash(Exe);
            Check(present == info.sha256 || present == saved.output, "not-managed");
            SetPaused(true);
            if (disable) Registration.Disable();
            if (present == info.sha256) return "already-initial";
            var data = new BinaryReader(image).ReadBytes((int)image.Length);
            Swap(saved, data, present, info.sha256, packet, null);
            return "restored-initial";
        }
    }

    // One small local receipt per distinct integrated program. A mistaken
    // reissue must not resurrect a binary from two or more builds ago just
    // because the most recent receipt has moved on. A UI-only update on the
    // very same retail base can reuse the program.
    private static void CheckOutputOrigin(Release release, byte[] packet)
    {
        // Matching a package manifest is not enough if a publisher accidentally
        // shipped an older backup as the new integrated program. An initial
        // image or a known retail archive is never a valid mod output.
        Check(release.output != Pins.Retail && release.output != InstallPaths.Initial &&
              !ReleaseFile.KnownAchievement(release.output, Pins.StartGame, Int32.Parse(Pins.Build),
                                             Pins.Revision, Pins.Retail) &&
              !Present(Path.Combine(Local, release.output + ".original")), "build-conflict");
        string path = Path.Combine(Local, release.output + ".origin.nbv");
        if (!Present(path)) WriteNew(path, packet);
        Release origin = Verify(Read(path, 262144));
        Check(origin.output == release.output && origin.input == release.input &&
              origin.game == release.game && origin.revision == release.revision &&
              origin.build == release.build, "build-conflict");
    }

    private static IDisposable PrepareRecovery(Release current, Release previous, string present, bool first)
    {
        if (first) Check(present == InstallPaths.Initial, "concurrent-change");
        bool retail = present == current.input;
        bool managed = previous != null && previous.build == current.build &&
                       previous.input == current.input && present == previous.output;
        bool alternate = Alternate(current, present);
        // After first install the only permitted alternate is our own exact
        // pre-install file, e.g. when resuming after --restore-initial.
        Check(retail || managed || (alternate && (first || ReadInfo(current, true).sha256 == present)),
              "unknown-program");
        if (first || retail)
        {
            using (var file = File.OpenRead(Exe))
            {
                Check(file.Length > 0 && file.Length <= 128*1024*1024, "bad-size");
                if (retail) Check(LaunchGuard.Official(), "unverified-program");
                byte[] data = new BinaryReader(file).ReadBytes((int)file.Length);
                CheckBuild(current);
                if (first) Archive(current, true, data, present);
                if (retail) Archive(current, false, data, present);
            }
        }
        if (OnlyInitial(current) || (!retail && alternate))
            return HoldBackup(current, true, ReadInfo(current, true).sha256);
        return HoldBackup(current, false, current.input);
    }
#endif

    internal static Release CheckManaged()
    {
        byte[] packet;
        Release saved = Installed(out packet);
        Check(Matches(Exe, saved.output), "prelaunch-mismatch");
        return saved;
    }

    // This proof is independent of the download and of DLC/playset state.
    // Legacy 'ae' backups are inputs supplied by a third party, never retail.
    internal static string KnownOriginalDigest()
    {
        byte[] packet;
        Release saved = Installed(out packet);
        Check(saved.edition != "ae", "non-retail-backup");
        return saved.input;
    }

    internal static string RestoreOriginal()
    {
        // Keep updates off even if a damaged backup requires manual repair.
        SetPaused(true);
        return Restore(false);
    }

    private static string Restore(bool allowTestSource, bool ifAvailable = false)
    {
        byte[] packet;
        Release saved = Installed(out packet);
        Check(allowTestSource || saved.edition != "ae", "non-retail-backup");
        Idle();
        string present = Entry.FileHash(Exe);
        if (present == saved.input)
        {
            if (!ifAvailable) SetPaused(true);
            return "already-original";
        }
        Check(present == saved.output, "not-managed");
#if CANDIDATE
        FileStream verified;
        try { verified = HoldBackup(saved, false, saved.input); }
        catch (Exception)
        {
            // The caller may still offer the verified installed program with
            // the UI withdrawn. Do not pause or alter files on this path.
            if (ifAvailable) return "no-retail-backup";
            throw;
        }
        using (var file = verified)
        {
            var original = new BinaryReader(file).ReadBytes((int)file.Length);
            // The launch path already holds the update lock. It must not
            // create a persistent user pause, even if Windows locks the EXE.
            if (!ifAvailable) SetPaused(true);
            Swap(saved, original, present, saved.input, packet, null, automaticRestore:ifAvailable);
        }
#else
        string backup = Path.Combine(Local, saved.input + ".original");
        Check(Present(backup), "backup-missing");
        byte[] pristine = Read(backup, 128*1024*1024);
        Check(Digest(pristine) == saved.input, "backup-mismatch");
        SetPaused(true);
        Swap(saved, pristine, present, saved.input, packet, null);
#endif
        return "restored";
    }

#if CANDIDATE
    internal static bool TryRestoreForLaunch()
    {
        try { return Restore(false, true) != "no-retail-backup"; }
        catch (IOException) { }
        catch (UnauthorizedAccessException) { }
        // A sharing violation or read-only directory can prevent replacement.
        // Continue only after checking for pending files, a changed build,
        // live processes and unauthorized changes to the integrated image.
        Idle();
        CheckManaged();
        return false;
    }
#endif

    internal static string Update(bool restore, bool first = false)
    {
#if LAB
        // The historical replay also restores a non-retail input, as data.
        if (restore) return Restore(true);
#else
        if (restore) return RestoreOriginal();
#endif
        Check(!IsPaused, "auto-disabled");
        CheckPending();
        byte[] old = Present(Active) ? Read(Active,262144) : null;
        Release known = old == null ? null : Verify(old);
        Check(Present(Download), "missing-package");
        byte[] packet = Read(Download,262144);
        Release current = Verify(packet);
        EnvironmentOK(current);
        string present = Entry.FileHash(Exe);
        if (known != null)
            Check(current.sequence > known.sequence || packet.SequenceEqual(old), "rollback-or-conflict");
        bool accepted = old != null && packet.SequenceEqual(old);
#if CANDIDATE
        if (first) Check(old == null && Digest(packet) == Pins.Initial, "mixed-installation");
        else Check(old != null, "missing-install-record");
        if (known != null)
        {
            // A higher publication sequence cannot re-label the last binary
            // for a different Steam build, even if its manifest was regenerated.
            Check(current.build >= known.build, "game-downgrade");
            bool sameBase = current.build == known.build && current.game == known.game &&
                            current.revision == known.revision && current.input == known.input;
            Check(sameBase || (current.build != known.build && current.output != known.output),
                  "build-conflict");
            VersionPolicy.CheckComponents(known, current);
        }
#endif
        VersionPolicy.CheckProgress(known == null ? Pins.StartGame : known.game, current.game);
#if CANDIDATE
        using (PrepareRecovery(current, known, present, first))
        {
            if (present == current.output && accepted) return "current";
            byte[] data = CheckedImage(current);
            CheckOutputOrigin(current, packet);
            return Apply(current, old, packet, present, data);
        }
#else
        string backup = Path.Combine(Local, current.input + ".original");
        if (Present(backup)) Plain(backup);
        // A new approved build can also ship a changed NBV component on an
        // identical base. Never layer the new recipe over our previous output.
        // Render reads the matching original from the verified backup instead.
        bool managed = known != null && known.input == current.input && present == known.output;
        Check(present == current.input || managed, "unknown-program");
        byte[] companion = CompanionImage(current.companion);
        if (present == current.output && accepted)
        {
            Check(File.Exists(backup) && Entry.FileHash(backup) == current.input, "backup-mismatch");
            return "current";
        }
        byte[] source = Read(present == current.input ? Exe : backup, 128*1024*1024);
        byte[] data = Render(current, source, companion);
        Retain(backup, source, current.input, "backup-mismatch");
        return Apply(current, old, packet, present, data);
#endif
    }

    private static string Apply(Release current, byte[] old, byte[] packet, string present, byte[] data)
    {
        if (present == current.output)
        {
            ReceiptOnly(current, old, packet);
            return "metadata-only";
        }
        Swap(current, data, present, current.output, old, packet);
        return "updated";
    }
}
#endif
