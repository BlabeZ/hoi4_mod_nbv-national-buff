"""Build or check the local, Windows-only preview ZIP. Never read the player's installation."""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import re
from zipfile import BadZipFile, ZIP_DEFLATED, ZipFile, ZipInfo


ROOT = Path(__file__).resolve().parents[2]
MOD = "nbv-national-buff"
PROBE = "nbv-test-workspace/trace-probe"
CATALOG = "hoi4-modding-guide/vanilla-modifier-catalog/data/catalog.json"
DATA = MOD + "/tools/data/"
NAME = "NBV-Playset-Preview-Windows.zip"
# Include import-time dependencies but no test harnesses or Workshop publishing tools.
TOOLS = (
    "preview_trace", "build_trace_patch", "trace_playset", "trace_launcher", "trace_repairs",
    "trace_graphics", "trace_selection", "trace_instrument", "trace_technology", "trace_view",
    "build_backend", "build_mod", "build_dynamic_source_bindings", "build_source_bindings",
    "display_layout", "display_names", "validate_mod", "mod_metadata", "source_snapshot",
    "major_mod_profiles",
)
FIXED = (
    f"{MOD}/steam-playset.ps1", f"{MOD}/preview-playset-sources.ps1",
    f"{PROBE}/run.ps1", f"{PROBE}/diagnose_log.py",
    f"{MOD}/interface/nbv.gui", f"{MOD}/interface/nbv.gfx", f"{MOD}/interface/nbv_modifier_icons.gfx",
    f"{MOD}/common/scripted_localisation/nbv_scripted_localisation.txt",
    DATA + "trace-selection.json", DATA + "display-order.md",
)
ENTRY = r"""[CmdletBinding()]
param([ValidateSet('Option','CheckOnly','Launch')][string]$Mode = 'Option')
$ErrorActionPreference = 'Stop'
$entry = Join-Path $PSScriptRoot 'nbv-national-buff\steam-playset.ps1'
if ($Mode -eq 'Option') {
    [Console]::OutputEncoding = [Text.UTF8Encoding]::new($false)
    Write-Output ('powershell.exe -NoProfile -ExecutionPolicy Bypass -File "{0}" %command%' -f $entry)
    return
}
$key = 'HKLM:\SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall\Steam App 394360'
$game = Get-ItemPropertyValue -LiteralPath $key -Name InstallLocation
$launcher = Join-Path $game 'dowser.exe'
if ($Mode -eq 'CheckOnly') {
    & $entry -CheckOnly $launcher
} else {
    & $entry $launcher
}
if (-not $?) { throw 'NBV preview failed.' }
"""


def sha(data):
    return hashlib.sha256(data).hexdigest()


def encode(value):
    return (json.dumps(value, ensure_ascii=False, separators=(",", ":")) + "\n").encode("utf-8")


def select(record, *fields):
    return {key: record[key] for key in fields}


def payload(root=ROOT):
    """Use an explicit allowlist, never a recursive copy of any project directory."""
    root = root.resolve()

    def read(rel):
        path = root / rel
        if path.resolve(strict=True) != path or not path.is_file():
            raise ValueError(f"来源路径不是普通文件 {rel}")
        return path.read_bytes()

    def load(rel):
        return json.loads(read(rel).decode("utf-8-sig"))

    files = {rel: read(rel) for rel in FIXED}
    for name in TOOLS:
        rel = f"{MOD}/tools/{name}.py"
        files[rel] = read(rel)
    files["README.md"] = read(f"{PROBE}/PORTABLE.md")
    files["NBV.ps1"] = ENTRY.encode("utf-8-sig")
    for filename, mode in (("show-steam-option", "Option"), ("check-steam", "CheckOnly"),
                           ("preview-playset-sources", "Launch")):
        cmd = ("@echo off\r\nsetlocal\r\n"
               f'powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%~dp0NBV.ps1" -Mode {mode}\r\n'
               'if errorlevel 1 (\r\n    pause\r\n    exit /b 1\r\n)\r\n')
        if mode != "Launch":
            cmd += "pause\r\n"
        files[filename + ".cmd"] = cmd.encode("ascii")

    # Development manifests contain absolute machine paths and source evidence.
    # Keep only the fields read by the viewer, and bind the layout to the reduced registry.
    raw = read(DATA + "metric-index.json")
    layout = load(DATA + "display-layout.json")
    if (layout["source_markdown"] != "display-order.md" or layout["registry_sha256"] != sha(raw)
            or layout["source_sha256"] != sha(files[DATA + "display-order.md"])
            or layout["display_names_sha256"] != sha(files[f"{MOD}/tools/display_names.py"])):
        raise ValueError("界面布局与源文件不匹配，请先复核项目源码。")
    registry = [select(r, "id", "key", "name", "category", "runtime_read_validated")
                for r in json.loads(raw.decode("utf-8-sig"))["records"]]
    keys = {r["key"] for r in registry}
    files[DATA + "metric-index.json"] = encode(dict(records=registry))
    slim = select(layout, "record_count", "source_markdown", "source_sha256", "display_names_sha256")
    slim["registry_sha256"] = sha(files[DATA + "metric-index.json"])
    slim["records"] = [select(r, "id", "key", "name", "category", "display_priority_band", "grid_columns")
                       for r in layout["records"]]
    files[DATA + "display-layout.json"] = encode(slim)
    files[CATALOG] = encode(dict(records=[select(r, "key", "name_en") for r in load(CATALOG)["records"]
                                          if r["key"] in keys]))
    for kind, field in (("format", "format_code"), ("icon", "icon_token")):
        rel = DATA + f"modifier-{kind}-bindings.json"
        table = load(rel)
        records = [select(r, "key", field) for r in table["records"]]
        if {r["key"] for r in records} != keys or len(records) != len(keys):
            raise ValueError(f"界面绑定不完整 {rel}")
        files[rel] = encode(dict(records=records))
        if kind == "icon":
            add_icons(table, files, read)
    for rel, data in files.items():
        if not rel.endswith(".dds") and re.search(rb"(?i)[a-z]:[\\/]+(?:users|projects)[\\/]", data):
            raise ValueError(f"包内文件含本机路径 {rel}")
    return files


def add_icons(table, files, read):
    """Only credited icons already used by NBV. Vanilla sprites are resolved by HOI4."""
    refs = set(re.findall(r'texturefile\s*=\s*"(gfx/nbv_modifier_icons/[^"]+)"',
                          files[f"{MOD}/interface/nbv_modifier_icons.gfx"].decode("utf-8-sig")))
    included = set()
    for item in table["resources"]:
        rel = item["texture_file"]
        if item["source"]["origin"] == "vanilla_game":
            continue
        if (item["source"]["origin"] != "workshop_mod" or rel not in refs
                or not re.fullmatch(r"gfx/nbv_modifier_icons/[\w.-]+\.dds", rel, re.ASCII)):
            raise ValueError(f"未核准的图标来源 {rel}")
        path = f"{MOD}/{rel}"
        icon = read(path)
        if sha(icon) != item["sha256"]:
            raise ValueError(f"图标与清单不符 {rel}")
        included.add(rel)
        files[path] = icon
    if not included or refs != included:
        raise ValueError("界面引用的图标未全部收录。")


def verify(path, expected=None):
    if expected is None:
        expected = payload()
    with ZipFile(path) as archive:
        entries = archive.infolist()
        if len(entries) != len(expected) or set(archive.namelist()) != set(expected):
            raise ValueError("压缩包里有未经批准、重复或缺少的文件。")
        for entry in entries:
            data = expected[entry.filename]
            if (entry.file_size != len(data) or entry.external_attr >> 28 == 10
                    or archive.read(entry) != data):
                raise ValueError(f"压缩包内容与项目不符 {entry.filename}")
    return dict(files=len(expected), bytes=path.stat().st_size, sha256=sha(path.read_bytes()))


def build(path):
    if path.suffix.lower() != ".zip":
        raise ValueError("请指定一个新的 .zip 文件。")
    files = payload()
    path.parent.mkdir(parents=True, exist_ok=True)
    with ZipFile(path, "x", compression=ZIP_DEFLATED) as archive:
        for name in sorted(files):
            archive.writestr(ZipInfo(name), files[name], compress_type=ZIP_DEFLATED, compresslevel=9)
    return verify(path, files)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--output", type=Path, help=f"新建并复核，例如 {NAME}")
    mode.add_argument("--verify", type=Path, help="只读核对压缩包与当前项目")
    args = parser.parse_args()
    try:
        report = verify(args.verify) if args.verify else build(args.output)
    except (OSError, BadZipFile, KeyError, ValueError) as exc:
        parser.error(str(exc))
    print(f"校验通过  {args.output or args.verify}  {report['files']} 个文件  {report['bytes']} 字节")
    print(f"SHA-256  {report['sha256']}")


if __name__ == "__main__":
    main()
