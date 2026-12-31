// Independent, offline evidence for forwarding to Steam's normal launcher.
// This does not authorize a patch, a downgrade, or replacement of any file.
using System;
using System.Diagnostics;
using System.IO;
using System.Runtime.InteropServices;
using System.Security.Cryptography.X509Certificates;
using System.Text;

internal static class OfficialFile
{
    private const string Publisher = "Paradox Interactive AB (publ)";

    [StructLayout(LayoutKind.Sequential)]
    private struct FileInfoNative
    {
        internal uint Size;
        internal IntPtr Path, Handle, Subject;
    }

    [StructLayout(LayoutKind.Sequential)]
    private struct TrustData
    {
        internal uint Size;
        internal IntPtr Policy, Client;
        internal uint UI, Revocation, Choice;
        internal IntPtr File;
        internal uint Action;
        internal IntPtr State, Url;
        internal uint Flags, Context;
        internal IntPtr SignatureSettings;
    }

    [DefaultDllImportSearchPaths(DllImportSearchPath.System32)]
    [DllImport("wintrust.dll", ExactSpelling = true)]
    private static extern int WinVerifyTrust(IntPtr window, ref Guid policy, ref TrustData data);

    [DefaultDllImportSearchPaths(DllImportSearchPath.System32)]
    [DllImport("wintrust.dll", ExactSpelling = true)]
    private static extern IntPtr WTHelperProvDataFromStateData(IntPtr state);

    [DefaultDllImportSearchPaths(DllImportSearchPath.System32)]
    [DllImport("wintrust.dll", ExactSpelling = true)]
    private static extern IntPtr WTHelperGetProvSignerFromChain(IntPtr provider, uint index,
                                                                int countersigner, uint counterIndex);

    [DefaultDllImportSearchPaths(DllImportSearchPath.System32)]
    [DllImport("wintrust.dll", ExactSpelling = true)]
    private static extern IntPtr WTHelperGetProvCertFromChain(IntPtr signer, uint index);

    private static bool VerifiedPublisher(FileStream file)
    {
        Guid policy = new Guid("00AAC56B-CD44-11D0-8CC2-00C04FC295EE"); // GENERIC_VERIFY_V2
        var info = new FileInfoNative {
            Size = (uint)Marshal.SizeOf(typeof(FileInfoNative)),
            Handle = file.SafeFileHandle.DangerousGetHandle()
        };
        var data = new TrustData {
            Size = (uint)Marshal.SizeOf(typeof(TrustData)),
            UI = 2, Choice = 1, Action = 1, // No UI, file, keep verified provider state.
            Flags = 0x1000 | 0x10 // CACHE_ONLY_URL_RETRIEVAL | REVOCATION_CHECK_NONE
        };
        try
        {
            info.Path = Marshal.StringToHGlobalUni(file.Name);
            data.File = Marshal.AllocHGlobal((int)info.Size);
            Marshal.StructureToPtr(info, data.File, false);
            if (WinVerifyTrust(new IntPtr(-1), ref policy, ref data) != 0 ||
                data.State == IntPtr.Zero) return false;

            // Inspect the trusted chain, not the unverified first certificate
            // carried in a file or the time-stamp authority's countersignature.
            IntPtr provider = WTHelperProvDataFromStateData(data.State);
            if (provider == IntPtr.Zero) return false;
            IntPtr signer = WTHelperGetProvSignerFromChain(provider, 0, 0, 0);
            if (signer == IntPtr.Zero) return false;
            IntPtr leaf = WTHelperGetProvCertFromChain(signer, 0);
            if (leaf == IntPtr.Zero) return false;
            // CRYPT_PROVIDER_CERT starts with DWORD cbStruct, followed by
            // a naturally aligned PCCERT_CONTEXT on both Win32 and Win64.
            if (Marshal.ReadInt32(leaf) < 2 * IntPtr.Size) return false;
            IntPtr context = Marshal.ReadIntPtr(leaf, IntPtr.Size);
            if (context == IntPtr.Zero) return false;
            var cert = new X509Certificate2(context);
            try
            {
                string[] subject = cert.SubjectName.Decode(X500DistinguishedNameFlags.UseNewLines)
                    .Split(new[] {'\r', '\n'}, StringSplitOptions.RemoveEmptyEntries);
                return cert.GetNameInfo(X509NameType.SimpleName, false) == Publisher &&
                       Array.IndexOf(subject, "O=" + Publisher) >= 0 &&
                       Array.IndexOf(subject, "C=SE") >= 0;
            }
            finally { cert.Reset(); }
        }
        finally
        {
            if (data.State != IntPtr.Zero)
            {
                data.Action = 2; // WTD_STATEACTION_CLOSE
                WinVerifyTrust(new IntPtr(-1), ref policy, ref data);
            }
            Marshal.FreeHGlobal(data.File);
            Marshal.FreeHGlobal(info.Path);
            GC.KeepAlive(file);
        }
    }

    // Dowser has no Windows version resources. Its signed read-only section
    // identifies the launcher. Never search the certificate table or overlay.
    private static bool IsDowser(FileStream file)
    {
        using (var reader = new BinaryReader(file, Encoding.ASCII, true))
        {
            file.Position = 0x3c;
            int pe = reader.ReadInt32();
            if (pe < 64 || pe > file.Length - 24) return false;
            file.Position = pe;
            if (reader.ReadUInt32() != 0x4550 || reader.ReadUInt16() != 0x8664) return false;
            int sections = reader.ReadUInt16();
            if (sections < 1 || sections > 96) return false;
            file.Position = pe + 20;
            int optional = reader.ReadUInt16();
            if (optional < 152 || (reader.ReadUInt16() & 0x2002) != 2 ||
                reader.ReadUInt16() != 0x20b) return false;
            file.Position = pe + 24 + 144; // PE32+ certificate table file offset
            long certificates = reader.ReadUInt32();
            if (certificates > file.Length) return false;
            long table = pe + 24L + optional;
            for (int i = 0; i < sections; ++i)
            {
                file.Position = table + i * 40;
                if (Encoding.ASCII.GetString(reader.ReadBytes(8)) != ".rdata\0\0") continue;
                file.Position += 8;
                int length = reader.ReadInt32(), offset = reader.ReadInt32();
                file.Position += 12;
                if (reader.ReadUInt32() != 0x40000040 || offset < table + 40 * sections ||
                    length <= 0 || length > 32 * 1024 * 1024 || offset > certificates - length)
                    return false;
                file.Position = offset;
                string data = Encoding.ASCII.GetString(reader.ReadBytes(length));
                return data.Contains("github.com/paradox-interactive/launcher-v2-dowser/") &&
                       data.Contains("launcher-dowser.log") && data.Contains("Paradox Launcher");
            }
        }
        return false;
    }

    internal static bool Trusted(string path, bool launcher)
    {
        try
        {
            string name = launcher ? "dowser.exe" : "hoi4.exe";
            if (String.IsNullOrEmpty(path) || path.Length < 4 || path[1] != ':' ||
                path[2] != '\\' || !String.Equals(path, Path.GetFullPath(path),
                                                  StringComparison.OrdinalIgnoreCase) ||
                !String.Equals(Path.GetFileName(path), name, StringComparison.OrdinalIgnoreCase))
                return false;
            for (string p = path; p != null; p = Path.GetDirectoryName(p))
                if ((File.GetAttributes(p) & FileAttributes.ReparsePoint) != 0) return false;
            using (var file = File.Open(path, FileMode.Open, FileAccess.Read, FileShare.Read))
            {
                if (!VerifiedPublisher(file)) return false;
                if (launcher) return IsDowser(file);
                var version = FileVersionInfo.GetVersionInfo(path);
                return version.ProductName == "HOI4" && version.OriginalFilename == "hoi4.exe" &&
                       version.CompanyName == "Paradox Interactive";
            }
        }
        catch (Exception) { return false; } // No usable proof. Never execute a doubtful file.
    }
}
