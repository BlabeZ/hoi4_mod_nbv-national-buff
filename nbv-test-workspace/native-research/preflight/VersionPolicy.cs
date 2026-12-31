// The approved target must match exactly. No version component implies compatibility.
#if LAB || CANDIDATE
using System;
using System.IO;
using System.Text.RegularExpressions;

internal static class VersionPolicy
{
    internal static Version Parse(string text)
    {
        Version v;
        if (text == null || !Regex.IsMatch(text, @"\A[0-9]{1,4}(\.[0-9]{1,4}){3}\z") ||
            !Version.TryParse(text, out v) || v.ToString(4) != text || v.Major == 0)
            throw new InvalidDataException("invalid-game-version");
        return v;
    }

    internal static void MatchInstallation(string installed, string packageGame)
    {
        Version actual = Parse(installed);
        Version target = Parse(packageGame);
        if (actual < target) throw new InvalidDataException("waiting-for-game");
        if (actual > target) throw new InvalidDataException("waiting-for-patch");
    }

    internal static void CheckProgress(string previous, string next)
    {
        Entry.Need(Parse(next) >= Parse(previous), "game-downgrade");
    }

#if CANDIDATE
    internal static Version Component(string text)
    {
        Version result;
        if (text == null || !Regex.IsMatch(text, @"\A[0-9]{1,5}(\.[0-9]{1,5}){2}\z") ||
            !Version.TryParse(text, out result) || result.ToString(3) != text)
            throw new InvalidDataException("invalid-component-version");
        return result;
    }

    internal static void CheckComponents(Lab.Release previous, Lab.Release next)
    {
        Version before = Component(previous.release), after = Component(next.release);
        Entry.Need(after >= before && Component(next.runtime) >= Component(previous.runtime),
                   "component-downgrade");
        // A reissue of exactly the same payload may change the publishing
        // sequence. A different payload needs its own visible mod version.
        Entry.Need(after > before || next.manifest == previous.manifest, "release-conflict");
    }
#endif
}
#endif
