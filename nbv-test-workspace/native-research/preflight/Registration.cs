// Reuse the existing Steam registration. A local package has one stable
// registration pointing to a managed directory. Never edit a playset.
using System;
using System.IO;
using System.Linq;
using System.Text;
using System.Collections.Generic;

internal static class Registration
{
    internal static void Disable()
    {
        try
        {
            if (Bundle.Workshop) ManagedMods.Withdraw(Bundle.Root, Pins.Instance);
        }
        finally { DisableLocal(); }
    }

    private static void DisableLocal()
    {
        string active = Path.Combine(Lab.Local, "active");
        try
        {
            if (ManagedMods.Initialized(Lab.Local)) ManagedMods.Disable(Lab.Local);
            else Entry.Need(!Directory.Exists(active), "mod-recovery-needed");
        }
        catch
        {
            // A damaged template must not keep scripts live. Preserve the
            // entire tree without following any of its descendants.
            Lab.Plain(Lab.Local);
            if (!Directory.Exists(active)) return;
            Lab.Plain(active);
            Directory.Move(active, Path.Combine(Lab.Local, "nbv-preserved-" + Guid.NewGuid().ToString("N")));
            Entry.Need(!Directory.Exists(active), "mod-recovery-needed");
        }
    }

#if RECOVERY
    private static Dictionary<string,byte[]> Entries()
    {
        var files = new Dictionary<string,byte[]>();
        if (!Bundle.Workshop)
        {
            string path = Path.Combine(Lab.Local, "active", "nbv-native").Replace('\\','/');
            string text = "name=\"国家修正统计\"\r\npath=\"" + path + "\"\r\n";
            files.Add(Path.Combine(Lab.Profile, "mod", "nbv-native.mod"), Encoding.UTF8.GetBytes(text));
        }
        return files;
    }

    private static void Remove(string path, byte[] content)
    {
        if (!File.Exists(path)) return;
        Lab.Plain(path);
        Entry.Need(new FileInfo(path).Length < 131072, "changed-registration");
        byte[] present = File.ReadAllBytes(path);
        if (!present.SequenceEqual(content))
        {
            content = ManagedMods.LauncherRegistration(Lab.Local, Path.GetFileNameWithoutExtension(path));
            Entry.Need(present.SequenceEqual(content), "changed-registration");
        }
        string moved = path + "." + Guid.NewGuid().ToString("N") + ".retired";
        File.Move(path, moved);
        try {
            Lab.Plain(moved);
            Entry.Need(File.ReadAllBytes(moved).SequenceEqual(content), "changed-registration");
            File.Delete(moved);
        }
        catch {
            if (!File.Exists(path) && File.Exists(moved)) File.Move(moved, path);
            throw;
        }
    }

    internal static void Unregister()
    {
        foreach (var file in Entries()) Remove(file.Key, file.Value);
    }

    // Invoked once by the installer. Keep the trusted packet and both tools
    // open until the Steam commit. No automatic takeover of manual installs.
    internal static string Install()
    {
        Lab.Idle();
        string mods = Path.Combine(Lab.Profile, "mod");
        Lab.Plain(Lab.Profile);
        var files = Entries();
        InstallPaths.RequireVacant(Lab.Profile);
        if (Bundle.Workshop) ManagedMods.CheckVacant(Bundle.Root);
        Entry.Need(!File.Exists(Lab.Active) && !ManagedMods.Initialized(Lab.Local) &&
            !SteamOptions.Attached(Pins.Config, LaunchGuard.Start), "existing-installation");
        Lab.Plain(Lab.Download);
        Lab.Plain(LaunchGuard.Start);
        Lab.Plain(LaunchGuard.Worker);
        using (var package = File.OpenRead(Lab.Download))
        using (var entry = File.OpenRead(LaunchGuard.Start))
        using (var worker = File.OpenRead(LaunchGuard.Worker))
        {
            Entry.Need(Entry.Hash(package) == Pins.Initial && Entry.Hash(entry) == Pins.Start &&
                       Entry.Hash(worker) == Pins.Worker, "mixed-installation");
            // Lab.Update verifies the current input and preserves it under
            // the installation lock, including known non-retail snapshots.
            var registered = new List<string>();
            bool installed = false;
            try
            {
                Entry.Need(Lab.Update(false, first:true) == "updated", "install-failed");
                installed = true;
                Bundle.Activate(Lab.CheckManaged(), first:true);
                Directory.CreateDirectory(mods);
                Lab.Plain(mods);
                foreach (var file in files)
                {
                    using (var output = new FileStream(file.Key, FileMode.CreateNew, FileAccess.Write))
                    {
                        registered.Add(file.Key);
                        output.Write(file.Value, 0, file.Value.Length);
                    }
                }
                Lab.Idle();
                Lab.CheckManaged();
                Entry.Need(SteamOptions.Attach(Pins.Config, LaunchGuard.Start), "existing-installation");
                return "installed";
            }
            catch
            {
                // Only undo the installation we just committed. Never erase
                // an external edit or remove the independent recovery tool.
                if (installed)
                {
                    try { Lab.RestoreInitial(); }
                    finally
                    {
                        Disable();
                        foreach (string path in registered) Remove(path, files[path]);
                    }
                }
                throw;
            }
        }
    }
#endif
}
