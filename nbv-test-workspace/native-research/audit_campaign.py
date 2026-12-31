"""Read the isolated launcher campaign audit. No launch, Steam calls or writes.

Pass the profile containing mod/nbv-native, mod/nbv-audit and logs/game.log.
The caller verifies the program, active playset, DLC and environment separately.
"""
import argparse
from hashlib import sha256
import json
from pathlib import Path
import re

import build_current
import catalog_labels
import check_live
from live_image import require
from probe import metrics
import probe_current as pc


def completed(log, marker, script, definitions):
    """Bind the one-shot completion to the event and the run's random keys."""
    require(re.fullmatch(r"NBL_DONE_[a-f0-9]{32}", marker), "Invalid completion marker")
    require(re.findall(r"NBL_DONE_\w+", script) == [marker] and
            re.findall(r"NBL_DONE_\w+", log) == [marker], "Stale, missing or repeated campaign")
    stem = definitions.split("_x00", 1)[0]
    require(re.fullmatch(r"nbtest_[a-f0-9]{8}", stem) and
            re.findall(r"(?m)^(\w+) = ", definitions) ==
            [f"{stem}_x{i:02}" for i in range(pc.COUNT)], "Wrong intelligence fixture")
    text, _ = log.split(marker)
    require(set(re.findall(r"\bnbtest_[a-f0-9]{8}(?=_)", script)) == {stem} and
            set(re.findall(r"\bnbtest_[a-f0-9]{8}(?=_)", text)) == {stem},
            "Mixed campaign fixtures")
    return text, stem


def title_ok(key, title):
    visible = check_live.plain(title.replace("§", "\x11").replace("£", "\x13"))
    return (bool(visible) and visible not in ("?", "—", key)
            and not re.search(r"\$[^$]+\$|\[\?[^]]+\]|\bnb(?:[wf]_\w+|v[nvtqrplgs]\d+)\b", visible)
            and not catalog_labels.unsafe_title(title))


def titles(text, items, stem):
    """Check display text in addition to the native getter and slot numbers."""
    labels = dict(re.findall(r"NBX ITEM \d+ \d+ <(\w+)> <([^<>\n]*)> ENDITEM", text))
    stock = {k: v for k, v in labels.items() if not k.startswith(stem + "_")}
    require(len(stock) == pc.BASE_ROWS, "Unexpected number of stock labels")
    additional = (catalog_labels.overhaul_names().keys() | catalog_labels.generated_names().keys()
                  | catalog_labels.plain_names().keys())
    aliases = {name[4:] for name in catalog_labels.messages()} - additional
    missing = sorted(aliases - stock.keys())
    require(not missing, f"Missing stock aliases {missing[:8]}")
    invalid = [k for k, v in stock.items()
               if not title_ok(k, v) or (k in aliases and "_" in check_live.plain(v))]
    require(not invalid, f"Unresolved stock titles {invalid[:8]}")
    for i in range(pc.COUNT):
        require(labels.get(f"{stem}_x{i:02}") == f"NBX-{i:02}", "Unfiltered sample label mismatch")
    for key, title in re.findall(r"NBX ROW \d+ \d+ <(\w+)> <([^<>\n]*)>", text):
        require(labels.get(key) == title, f"Intelligence and unfiltered titles differ for {key}")

    panels = re.findall(r"NBL PANEL (\d+) <(.*?)> <(.*?)> ENDPANEL", text)
    known = dict(items)
    bad = []
    for ident, title, _ in panels:
        label, gap, _ = title.rpartition("    ")
        if ident not in known or not gap or not title_ok(known[ident], label):
            bad.append(ident)
    require(not bad and {k for k, *_ in panels} == known.keys() and len(panels) == len(known),
            f"Missing, duplicate or unresolved fixed titles {bad[:8]}")
    return dict(fixed=len(panels), stock=len(stock), stock_aliases=len(aliases))


def audit_text(text, stem, lang, items, rows):
    require(lang in ("simp_chinese", "english"), "Invalid campaign language")
    result = dict(sample=check_live.check_samples(text, lang, "GER"),
                  custom=check_live.check_external_keys(text),
                  registry=check_live.check_registry(text, items, rows),
                  pages=check_live.check_pages(text), catalogue=pc.check_catalogue(text, stem),
                  inventory=pc.check_inventory(text, stem), titles=titles(text, items, stem))
    require(result["catalogue"]["pages"] == pc.PAGES - 2,
            "Unexpected intelligence catalogue size")
    return result


def inspect(profile: Path, lang: str, *, topbar_source=None):
    player = profile / "mod" / build_current.MOD
    fixture = profile / "mod/nbv-audit"
    marker = (profile.parent / "probe/marker.txt").read_text("utf-8-sig").strip()
    raw = (profile / "logs/game.log").read_bytes()
    text, stem = completed(raw.decode("utf-8-sig").replace("\r\n", "\n"), marker,
                           (fixture / "events/staff.txt").read_text("utf-8-sig"),
                           (fixture / "common/modifier_definitions/nbx.txt").read_text("utf-8-sig"))
    if topbar_source is None:
        rows, files = build_current.make_payload()
        release = build_current.RELEASE
    else:
        import build_integrated
        import build_topbar
        rows, source = build_topbar.make_payload(topbar_source)
        prefix = f"mod/{build_current.MOD}/"
        payload = {prefix + k: v for k, v in source.items()}
        build_integrated.merge(payload, build_integrated.verified_rules(topbar_source))
        files = {k.removeprefix(prefix): v for k, v in payload.items() if k.startswith(prefix)}
        release = build_topbar.RELEASE
    require(files == {p.relative_to(player).as_posix(): p.read_bytes()
                      for p in player.rglob("*") if p.is_file()}, "Unexpected player payload")
    return dict(release=release, marker=marker, language=lang, country="GER",
                hash=sha256(raw).hexdigest(), **audit_text(text, stem, lang, metrics(player), rows))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("profile", type=Path)
    parser.add_argument("--language", choices=("english", "simp_chinese"), required=True)
    parser.add_argument("--topbar-source", type=Path, help="Verify the new base layout from this game root")
    args = parser.parse_args()
    try:
        report = inspect(args.profile, args.language, topbar_source=args.topbar_source)
    except (ValueError, OSError) as exc:
        parser.error(str(exc))
    print(json.dumps(report, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
