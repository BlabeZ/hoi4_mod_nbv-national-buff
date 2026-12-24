"""Build the totals-only NBV control mod. No game, playset or source tables required."""
from collections import Counter
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
import sys
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo

HERE = Path(__file__).resolve().parent
TOOLS = HERE.parents[2] / "nbv-national-buff/tools"
OUTPUT = HERE / "out"
MOD = "nbv-totals"
EFFECTS = "common/scripted_effects/nbv_effects.txt"
TOKENS = "common/synchronized_dynamic_tokens/nbv_totals.txt"

sys.path.insert(0, str(TOOLS))
import build_backend
from build_mod import viewer_strings
from mod_metadata import SUPPORTED_GAME_VERSION
import trace_view


def make_payload():
    rows = build_backend.load_records()
    bindings = json.loads((TOOLS / "data/modifier-format-bindings.json").read_text(encoding="utf-8"))
    formats = {r["key"]: r["format_code"] for r in bindings["records"]}
    for row in rows:
        row["fmt"] = formats[row["key"]]

    # window() only imports the UI, icons and generic row dispatch. With zero
    # sources the scanner backend still allocates its reserved array slot.
    files = trace_view.window(rows)
    effects = files[EFFECTS].decode("utf-8")
    empty_array = ("    clear_array = nbvt_values\n"
                   "    resize_array = { array = nbvt_values size = 1 value = 0 }\n")
    effects = effects.replace(empty_array, "").replace("nbvt_capture", "nbv_capture_totals")
    effects = effects.replace("nbvt_filter_initialized", "nbv_light_filter_initialized")
    if "nbvt_" in effects or effects.count("ROOT.modifier@") != len(rows):
        raise ValueError("Check totals-only capture after backend changes")
    files[EFFECTS] = effects.encode("utf-8")
    files[TOKENS] = "".join(key + "\n" for key in sorted(r["key"] for r in rows)).encode("ascii")
    files["descriptor.mod"] = (
        'name="国家修正统计 · 仅合计（实验）"\nversion="0.1.0"\n'
        f'supported_version="{SUPPORTED_GAME_VERSION}"\ntags={{ "Utilities" }}\n'
    ).encode("utf-8")

    zh, en = viewer_strings()
    zh.update(nbv_window_title="[ROOT.GetName] · 国家修正合计", nbv_filter_active="仅看非零",
              nbv_empty_state="本页没有非零合计。点击「仅看非零」可查看全部词条。",
              nbv_totals_note="打开面板或点击「刷新」时更新合计。此版不列来源。"
                              "\\n合计为零时，正负修正可能相互抵消。")
    en.update(nbv_window_title="[ROOT.GetName] · National Modifier Totals", nbv_filter_active="Nonzero only",
              nbv_empty_state="No nonzero totals on this page. Click Nonzero only to see all entries.",
              nbv_totals_note="Totals update on open or Refresh. No source breakdown."
                              "\\nPositive and negative modifiers can cancel out.")
    locale = {"simp_chinese": zh, "english": en}
    trace_view.row_labels(locale, rows, {lang: {} for lang in locale})
    for lang, strings in locale.items():
        for row in rows:
            ident = row["id"]
            name = strings[f"nbv_row_name_{ident}"]
            value = strings[f"nbv_row_value_{ident}"]
            strings[f"nbv_row_tooltip_{ident}"] = f"§Y{name}§!  {value}\\n§g$nbv_totals_note$§!"
        lines = [f"l_{lang}:"] + [f' {key}:0 "' + text.replace('"', '\\"') + '"' for key, text in strings.items()]
        files[f"localisation/{lang}/nbv_totals_l_{lang}.yml"] = ("\n".join(lines) + "\n").encode("utf-8-sig")
    return rows, files


def archive(files):
    stream = BytesIO()
    with ZipFile(stream, "w") as package:
        for name, data in sorted(files.items()):
            entry = ZipInfo(name)  # Fixed date. Do not embed checkout timestamps.
            entry.create_system = 0
            package.writestr(entry, data, compress_type=ZIP_DEFLATED, compresslevel=9)
    return stream.getvalue()


def write_output(rows, files, output, mod=MOD, mode="totals_only"):
    root = output / mod
    stale = {p.relative_to(root).as_posix() for p in root.rglob("*") if p.is_file()} - files.keys()
    if stale:
        raise ValueError(f"Unexpected files in {root}. Preserve these outside the generated mod: {sorted(stale)}")
    for name, data in files.items():
        path = root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
    package = archive(files)
    (output / (mod + ".zip")).write_bytes(package)
    report = dict(mode=mode, metrics=len(rows), pages=Counter(r["category"] for r in rows),
                  files=len(files), unpacked_bytes=sum(map(len, files.values())), zip_bytes=len(package),
                  zip_sha256=sha256(package).hexdigest())
    (output / "build.json").write_bytes((json.dumps(report, ensure_ascii=False, indent=2) + "\n").encode("utf-8"))
    return report


if __name__ == "__main__":
    print(json.dumps(write_output(*make_payload(), OUTPUT), ensure_ascii=False, indent=2))
