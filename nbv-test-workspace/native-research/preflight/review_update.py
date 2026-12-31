"""Read-only author review of NBV's country-text dependencies for a hotfix.

Uses the verified local build as a reference. No program is executed, installed,
patched, signed or authorized by this report. By default no Steam files are read.
"""
import argparse
from dataclasses import dataclass, replace
from hashlib import sha256
import json
from pathlib import Path
import re
import struct
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
import build_achievement as ae
import build_current as stats
import build_integrated as package
import check_achievement_rules as rules
import live_image as image
from live_image import require
import release_target as target


CALLS = ("property", "country", "precision-1", "precision-2", "precision-3", "sign")
FUNCTIONS = ("properties", "describe", "value", "format_value", "read_begin", "read_end",
             "nbx_translate", "nbx_lookup", "nbx_copy")
DATA = {"modifiers": 16, "tokens_ready": 1, "token_count": 4, "token_lock": 8, "token_strings": 8}
KNOWN_BUILDS = (stats.PROGRAM, ae.PROGRAM, package.PROGRAM)


def source_references():
    """Read the declarations in the actual assembler. Fail on unreviewed changes."""
    assembly = (HERE.parent / "live_12021.s").read_text(encoding="ascii")
    image_end = re.findall(r"(?m)^\.set\s+image_end,\s*(0x[\da-fA-F]+)\s*$", assembly)
    require(len(image_end) == 1 and int(image_end[0], 16) == image.START,
            "The assembler and program layout disagree")
    pattern = r"nbv_property\s*\+\s*(0x[\da-fA-F]+)\s*-\s*image_end"
    declared = re.findall(r"(?m)^\.set\s+(\w+),\s*" + pattern, assembly)
    bridges = re.findall(r"(?m)^(\w+):\s*\n\s*jmp\s+" + pattern, assembly)
    addresses = {key: int(number, 16) for key, number in declared + bridges}
    require(set(addresses) == set(FUNCTIONS) | DATA.keys() and
            len(addresses) == len(declared + bridges) == len(re.findall(pattern, assembly)),
            "Review the current assembler references")
    require(addresses["token_count"] - addresses["tokens_ready"] == 4 and
            addresses["token_strings"] - addresses["tokens_ready"] == 48,
            "Token layout declarations have changed")
    return addresses


@dataclass(frozen=True)
class Section:
    address: int
    memory_size: int
    file_offset: int
    raw_size: int
    flags: int

    def contains(self, address, width):
        return self.address <= address and address + width <= self.address + self.memory_size


def sections(program):
    """Read section extents. Reject invalid inputs instead of guessing a layout."""
    require(len(program) >= 256 and program[:2] == b"MZ", "Missing Windows image")
    pe = struct.unpack_from("<I", program, 60)[0]
    require(0x40 <= pe <= len(program)-26 and program[pe:pe+4] == b"PE\0\0", "Missing PE header")
    machine, count = struct.unpack_from("<HH", program, pe+4)
    size = struct.unpack_from("<H", program, pe+20)[0]
    table = pe + 24 + size
    require(machine == 0x8664 and 1 <= count <= 96 and size >= 112 and
            table + count*40 <= len(program) and program[pe+24:pe+26] == b"\x0b\x02", "Expected x64 PE")
    result = {}
    last_file, last_mem = table + count*40, 0
    for index in range(count):
        name, length, address, raw, offset, flags = struct.unpack_from("<8sIIII12xI", program, table+index*40)
        name = name.rstrip(b"\0").decode("ascii")
        require(name and name not in result and address >= last_mem and length > 0 and
                (not raw or last_file <= offset <= len(program)-raw), "Invalid section layout")
        result[name] = Section(address, length, offset, raw, flags)
        if raw:
            last_file = offset + raw
        last_mem = address + max(length, raw)
    require({".text", ".data", ".rdata", ".pdata", ".reloc"} <= result.keys(), "Missing sections")
    return result


@dataclass(frozen=True)
class Snapshot:
    digest: str
    sections: dict
    text: bytes
    fingerprints: dict


def snapshot(program):
    digest = sha256(program).hexdigest()
    layout = sections(program)
    code = layout[".text"]
    text = program[code.file_offset:code.file_offset + code.raw_size]
    # Compare the six original country-text locations in the current and
    # archived NBV programs. Never normalize an unrecognized input.
    if digest in KNOWN_BUILDS:
        text = bytearray(text)
        for address, original in image.country_text_sites():
            require(code.contains(address, len(original)), "Unexpected NBV layout")
            start = address - code.address
            text[start:start+len(original)] = original
        text = bytes(text)
    fingerprints = {".text": sha256(text).hexdigest()}
    for name in (".rdata", ".data", ".pdata", ".reloc"):
        part = layout[name]
        # The known NBV extension appends its own unwind records after the
        # original table. Compare all original records, and check those bounds.
        length = part.raw_size
        if name == ".pdata":
            require(length >= image.EXTENT, "Short unwind table")
            length = image.EXTENT
        data = memoryview(program)[part.file_offset:part.file_offset+length]
        fingerprints[name] = sha256(data).hexdigest()
    return Snapshot(digest, layout, text, fingerprints)


def code_status(before, after, address, size, margin=32):
    """Diagnose a change without guessing new offsets or applying any output."""
    index = address - before.sections[".text"].address
    width = margin*2 + size
    sample = before.text[index-margin:index+size+margin]
    require(len(sample) == width, "Insufficient code context")
    candidate = address - after.sections[".text"].address
    first = after.text.find(sample)
    if first < 0:
        return "changed"
    if (after.text.find(sample, first+1) >= 0 or
            before.text.find(sample) != index-margin or before.text.find(sample, index-margin+1) >= 0):
        return "ambiguous"
    return "same" if first == candidate-margin else "moved"


def compare(before, after):
    refs = source_references()
    sites = {name: code_status(before, after, pc, len(original))
             for name, (pc, original) in zip(CALLS, image.country_text_sites(), strict=True)}
    functions = {name: code_status(before, after, refs[name], 64) for name in FUNCTIONS}
    variables = {}
    for name, width in DATA.items():
        part = after.sections[".data"]
        # These variables are zero-initialized at runtime, not backed by file
        # bytes. Matching section limits cannot prove a live object's type.
        same = (part == before.sections[".data"] and part.contains(refs[name], width)
                and refs[name] >= part.address + part.raw_size)
        variables[name] = "layout-only" if same else "review"
    changed = [name for name, value in before.fingerprints.items()
               if after.fingerprints.get(name) != value]
    layout_changes = []
    for name in before.fingerprints:
        a, b = before.sections[name], after.sections[name]
        if name == ".pdata" and after.digest in (target.RETAIL, image.ORIGINAL):
            a = replace(a, memory_size=image.EXTENT)
        if a != b:
            layout_changes.append(name)
    if (layout_changes or "review" in variables.values() or
            any(s != "same" for s in (*sites.values(), *functions.values()))):
        status = "review-interfaces"
    elif changed:
        status = "review-other-changes"
    elif after.digest not in (target.RETAIL, image.ORIGINAL, *KNOWN_BUILDS):
        status = "review-unknown-file"
    else:
        status = "known-static-match"
    return dict(status=status, calls=sites, functions=functions, data=variables,
                changed_sections=changed, changed_layout=layout_changes,
                install_authorized=False, runtime_verified=False)


def packaged(edition):
    if edition == "legacy-ae":
        path = stats.OUTPUT / package.LEGACY_AE / package.EXE
        return snapshot(ae.checked_file(path, ae.PROGRAM))
    path = stats.OUTPUT / package.FOLDERS[edition] / package.EXE
    return snapshot(ae.checked_file(path, package.PROGRAM if edition == "ae" else stats.PROGRAM))


def rule_evidence():
    """Read historical evidence only from the exact, archived two-mod build."""
    folder = stats.OUTPUT / package.LEGACY_AE
    text = ae.checked_file(folder / ae.RULE_FILE, ae.RULES).decode("utf-8-sig")
    rows = rules.parse_script(text, "packaged")
    require(len(rows) == 298, "New achievements need review")
    count = sum(entry.key == "is_ironman" for entry in rules.walk(rows))
    require(count == 0, "Ironman requirement found")
    history = json.loads((HERE.parent / "evidence" / f"achievement-{package.ui.RELEASE}.json").read_bytes())
    records = history["session"]["reports"]
    require(len(records) == 2 and "single player, ironman off" in history["scenario"]
            and all(rec["exe"] == ae.PROGRAM and rec["dlc"] == len(target.APPIDS)
                    and rec["ui"] == package.ui.RELEASE and rec["version"].find(target.VERSION) >= 0
                    and rec["mods"] == ["国家修正统计 · 原版成就（仅单人）", "国家修正统计 · 实时来源（本地测试）"]
                    for rec in records), "Review prior game evidence")
    return dict(rules=len(rows), ironman_checks=count, historical_sessions=len(records),
                historical_warnings=any(rec.get("warning") for rec in records),
                steam_unlock_verified=False, multiplayer_verified=False)


def current_rules():
    """Verify the private rules against the reviewed source, without the game or Steam."""
    source = ae.checked_file(stats.OUTPUT / package.LEGACY_AE / ae.RULE_FILE, ae.RULES)
    folder = stats.OUTPUT / package.AE_FOLDER
    mod = folder / "mod" / stats.MOD
    old = mod / ae.RULE_PATH
    require(not old.exists() and not old.is_symlink(), "Mixed vanilla achievement override")
    expected = package.gate.guard(source)
    digest = sha256(expected).hexdigest()
    checked = ae.checked_file(folder / package.RULE_FILE, digest)
    require(len(checked) == package.runtime.RULE_BYTES, "Unexpected selector rule length")
    ae.checked_file(mod / package.gate.TRIGGER_PATH, sha256(package.gate.TRIGGER).hexdigest())
    return dict(release=package.RELEASE, path=package.RULE_FILE, sha256=digest,
                rules=package.gate.verify_guard(source, checked), runtime_verified=False)


def current_install(game, profile):
    """Only review the current full-DLC release after the project target is set."""
    settings = json.loads((game / "launcher-settings.json").read_bytes())
    acf = (game.parents[1] / "appmanifest_394360.acf").read_text(encoding="utf-8-sig")
    require(settings["rawVersion"] == target.VERSION and settings["gameDataPath"] == target.DAILY_PATH
            and (game / "hoi4_rev.txt").read_text().strip() == target.REVISION
            and re.findall(r'(?mi)^\s*"buildid"\s+"(\d+)"', acf) == [str(target.BUILD)]
            and re.findall(r'(?mi)^\s*"appid"\s+"(\d+)"', acf) == ["394360"]
            and json.loads((profile / "dlc_load.json").read_bytes())["disabled_dlcs"] == [],
            "Check the current target, profile and DLC first")
    inventory = target.inventory(game)
    original = ae.checked_file(game / ae.RULE_PATH, ae.ORIGINAL_RULES)
    enabled = package.verified_rules(game)
    package.build(game, verify_only=True)
    guarded = (stats.OUTPUT / package.AE_FOLDER / package.RULE_FILE).read_bytes()
    package.gate.verify_guard(enabled, guarded)
    path = game / "hoi4.exe"
    require(path.stat().st_size <= 128*1024*1024 and path.resolve() == path, "Invalid game input")
    observed = snapshot(path.read_bytes())
    edition = "ae" if observed.digest in (ae.PROGRAM, image.ORIGINAL, package.PROGRAM) else "stats"
    return dict(edition=edition, review=compare(packaged(edition), observed),
                retail_runtime=target.digest(game / "steam_api64.dll") == target.STEAM_API,
                installed_dlc=len(inventory.keys() & target.APPIDS.keys()),
                rules=rules.verify_rules(original, enabled))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--local", nargs=2, type=Path, metavar=("GAME", "PROFILE"))
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args()
    reference, combined = packaged("stats"), packaged("ae")
    report = dict(version=target.VERSION, build=target.BUILD, rules=rule_evidence(), current_rules=current_rules(),
                  editions=compare(reference, combined))
    if args.local:
        report["installed"] = current_install(*(p.absolute() for p in args.local))
    if args.json:
        print(json.dumps(report, ensure_ascii=False, indent=2))
        return
    labels = {"known-static-match": "已知文件，静态检查相符",
              "review-interfaces": "程序接口或数据范围变化，需复核",
              "review-other-changes": "接入点相同，其他区域有差异",
              "review-unknown-file": "文件指纹未知，需复核"}
    print(f"只读检查  {target.VERSION} / {target.BUILD}")
    for title, result in [("历史统计样本与当前整合版", report["editions"])] + (
            [("本机与对应成品", report["installed"]["review"])] if args.local else []):
        print(title, labels[result["status"]])
        for label, key, expected in (("接入点", "calls", "same"), ("函数", "functions", "same"),
                                     ("运行时数据范围", "data", "layout-only")):
            bad = [k for k,v in result[key].items() if v != expected]
            print(f"  {label}  {len(result[key])-len(bad)}/{len(result[key])}", *bad)
        changed = sorted(set(result["changed_sections"] + result["changed_layout"]))
        print("  需复核的区域", ", ".join(changed) or "无")
    if args.local:
        live = report["installed"]
        print("  磁盘独立 DLC 包数", live["installed_dlc"],
              "运行库原版指纹", "相符" if live["retail_runtime"] else "不符")
    current = report["current_rules"]
    print("当前整合版", current["release"], "成就规则", current["rules"], "项，文件", current["path"])
    print("历史样本成就规则", report["rules"]["rules"], "项，非铁人单人历史记录",
          report["rules"]["historical_sessions"], "次。账号解锁和联机未验证。")
    print("这里只核对程序文件和历史记录。运行时数据含义仍须实测，检查不会批准安装。")


if __name__ == "__main__":
    main()
