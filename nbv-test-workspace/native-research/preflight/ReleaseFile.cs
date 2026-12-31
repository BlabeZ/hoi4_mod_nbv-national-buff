// Local package integrity only. The player chooses the source on installation.
// No publisher keys, command lines, download URLs or executable paths in this record.
using System;
using System.IO;
using System.Security.Cryptography;
using System.Text;
using System.Text.RegularExpressions;

internal static class ReleaseFile
{
    private const string Prefix = "NBV5 ";
    private const int Header = 5 + 64 + 1;
    internal const int Maximum = 262144;

    // A separate, explicitly reviewed first-install source. A Workshop packet
    // cannot grant a new input permission or redefine this file as retail.
    internal static bool KnownAchievement(string sha256, string game, int build,
                                          string revision, string retail)
    {
#if STEAM_OPTIONS_FIXTURE
        using (var data = new MemoryStream(Encoding.ASCII.GetBytes("fixture achievement")))
            if (sha256 == Digest(data) && build == 27391996 && game == "1.20.2.1") return true;
#endif
        return game == "1.20.2.1" && build == 27391996 &&
               revision == "0f3f565d9b77fba95875fef3912123864121fd50" &&
               retail == "d4584fdaf6593ca08696715c8fb773a87bde28727c92b6b7f796c9b01aab16fe" &&
               sha256 == "5245fe84a08de146b5dfce40814d2b71d0a2d4ed15e30168730e22fb9645a751";
    }

    internal static string Digest(Stream data)
    {
        using (var sha = new SHA256CryptoServiceProvider())
            return BitConverter.ToString(sha.ComputeHash(data)).Replace("-", "").ToLowerInvariant();
    }

    internal static byte[] Body(byte[] record)
    {
        if (record.Length <= Header || record.Length > Maximum)
            throw new InvalidDataException("short-package");
        byte[] body = new byte[record.Length - Header];
        Buffer.BlockCopy(record, Header, body, 0, body.Length);
        using (var bytes = new MemoryStream(body, false))
            if (Encoding.ASCII.GetString(record, 0, Header) != Prefix + Digest(bytes) + "\n")
                throw new InvalidDataException("package-fingerprint-mismatch");
        return body;
    }

    internal static string Child(string root, string name)
    {
        foreach (string part in name.Split('/'))
            if (part.Length == 0 || part.TrimEnd(' ', '.') != part ||
                part.IndexOfAny(Path.GetInvalidFileNameChars()) >= 0 ||
                Regex.IsMatch(part, @"(?i)^(CON|PRN|AUX|NUL|COM\d|LPT\d)(\.|$)"))
                throw new InvalidDataException("bad-bundle-path");
        return Path.Combine(root, name.Replace('/', '\\'));
    }

    internal static string Field(string acf, string key)
    {
        var matches = Regex.Matches(acf,
            "(?mi)^[ \\t]*\"" + Regex.Escape(key) + "\"[ \\t]+\"([^\"]+)\"[ \\t]*\\r?$");
        if (matches.Count != 1) throw new InvalidDataException("ambiguous-app-manifest");
        return matches[0].Groups[1].Value;
    }
}
