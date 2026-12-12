"""只读分析隔离试玩的 error.log 和 text.log，按证据归类，不修改游戏文件。"""
from __future__ import annotations

import argparse
from collections import Counter, defaultdict
from dataclasses import asdict, dataclass
from functools import cached_property
import hashlib
import json
from pathlib import Path
import re
import sys


@dataclass(frozen=True)
class Source:
    kind: str
    name: str
    workshop_id: str = ""


NBV = Source("nbv", "国家修正统计及隔离探针")
GAME = Source("game", "游戏及 DLC")
UNKNOWN = Source("unknown", "无法确定")
PATCH = "mod/nbv_trace_patch.mod"
STAMP = re.compile(r"(?m)^\[\d\d:\d\d:\d\d\]\[[^\n\]]+\]:[ \t]*")
FILE = re.compile(
    r"""(?<![\w./\\:])((?:mod|common|interface|events|history|gfx|map|music|localisation|sound|portraits)/"""
    r"""[^"\n:<>|?*]+?\.(?:mod|txt|gui|gfx|lua|yml|dds|png|tga|fnt|asset|anim|ogg|csv))\b""", re.I)
SYMBOL = re.compile(r"\b(?:nbv(?:_|t(?:_|source|metric|slot|state)|row|high|low|filter)|nbx_)", re.I)
BOM_KEY = re.compile('portability issue with key "\ufeff(\\w+)"')
TRIGGER = re.compile(r"(?:Invalid trigger '|Unknown trigger-type: )(\w+)")
DEFINE = re.compile(r'(?:incorrect lua value: |Variable "|Warning for define "(?:\w+\.))(\w+)')
WINDOW = re.compile(r'(?:Undefined GUI_TYPE: |Failed to create containerWindowType "|Could not find ")(\w+)')
EVENT = re.compile(
    rb"(?m)^(?:country|state|news|unit_leader|operative)_event\s*=\s*\{\s*"
    rb"(?:#[^\n]*\n\s*)?id\s*=\s*([\w.]+)")


def read_json(path):
    return json.loads(path.read_text(encoding="utf-8-sig"))


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def records(path):
    text = path.read_text(encoding="utf-8-sig", errors="replace")
    # Preserve embedded newlines as part of the same engine diagnostic.
    return [" ".join(part.split()) for part in STAMP.split(text) if part.strip()]


def relative(text):
    name = text.replace("\\", "/")
    if ":" in name or any(part in ("", ".", "..") for part in name.split("/")):
        raise ValueError("无效相对路径")
    return name


def file_at(root, rel):
    """Only read ordinary files below a known root. Never follow an escaping link."""
    if not root:
        return None
    candidate = root / relative(rel)
    if candidate.is_file() and root in candidate.resolve().parents:
        return candidate
    return None


def local_root(name):
    if not name or name.startswith(("//", "\\\\")) or not Path(name).is_absolute():
        return None
    root = Path(name).resolve()
    return root if root.is_dir() else None


class Inventory:
    """Use the *isolated* registrations. Untracked data is checked against current files only."""

    def __init__(self, run):
        profile = run / "profile"
        self.warnings = set()
        self._owners = {}
        self.roots, self.regs, self.replacements = {}, {}, {}
        self.game = self.patch = None
        self.entries, self.generated = {}, {}
        receipt = next((read_json(run / f) for f in ("preview.json", "prepared.json")
                        if (run / f).is_file()), {})
        enabled = read_json(profile / "dlc_load.json")["enabled_mods"]
        registrations = {}
        for rel in enabled:
            rel = relative(rel)
            if not re.fullmatch(r"mod/[^/]+\.mod", rel, re.I):
                raise ValueError("登记必须是隔离目录的 mod/*.mod 文件")
            reg = file_at(profile, rel)
            expected = receipt.get("profile_files", {}).get(rel)
            if not reg or (expected and digest(reg) != expected):
                self.warnings.add(f"登记丢失或有变动，跳过 {rel}")
                continue
            data = reg.read_text(encoding="utf-8-sig", errors="replace")
            fields = dict(re.findall(r'(?m)^\s*(path|name|remote_file_id)\s*=\s*"([^"\r\n]*)"', data))
            root = local_root(fields.get("path"))
            if not root:
                self.warnings.add(f"登记目录当前不可用，跳过 {rel}")
                continue
            regs = re.findall(r'(?m)^\s*replace_path\s*=\s*"([^"\r\n]*)"', data)
            registrations[rel.lower()] = (root, fields, regs)
        self.patch = registrations.get(PATCH, (None,))[0]
        manifest = file_at(self.patch, "nbv-trace-manifest.json")
        if manifest and receipt.get("manifest_sha256") and digest(manifest) != receipt["manifest_sha256"]:
            raise ValueError("补丁清单与试玩记录不符，无法可靠核对来源。")
        report = read_json(manifest) if manifest else {}
        if not report:
            self.warnings.add("未找到已登记的补丁清单，仅核对现有登记和模组文件。")
        inputs = report.get("inputs", {})
        self.game = local_root(inputs.get("game_root"))
        self.entries = inputs.get("effective_files", {})
        self.generated = {k.lower(): (k, h) for k, h in report.get("files", {}).items()}
        originals = {m["registration"].lower(): m for m in inputs.get("mods", [])}
        if originals.keys() - registrations.keys():
            self.warnings.add("清单中的部分模组不在当前有效登记内，无法确认未记录文件的覆盖顺序。")
        self.layers = {0: self.game}
        if self.game:
            self.roots[self.game] = GAME
        for rel, (root, fields, replacements) in registrations.items():
            entry = originals.get(rel)
            wid = fields.get("remote_file_id", "")
            if entry:
                wid = wid or entry.get("workshop_id") or ""
                if (root != local_root(entry["path"])
                        or (entry.get("workshop_id") and wid != entry["workshop_id"])):
                    self.warnings.add(f"登记与清单的来源不同，跳过 {rel}")
                    continue
                self.layers[entry["layer"]] = root
                replacements = entry.get("replace_path", [])
            owner = Source("mod", fields.get("name") or rel, wid)
            if (rel in (PATCH, "mod/nbv_trace_overhaul.mod", "mod/nbx_sample.mod")
                    or wid == "3826858105" or (run in root.parents and owner.name.startswith("NBV "))):
                owner = NBV
            self.roots[root] = self.regs[rel] = owner
            self.replacements[root] = tuple(r.lower().rstrip("/") + "/" for r in replacements)
        self.incomplete = len(self.regs) != len(enabled) or bool(originals.keys() - self.regs.keys())

    def owner(self, rel):
        if rel not in self._owners:
            self._owners[rel] = self._resolve(rel)
        return self._owners[rel]

    def _resolve(self, rel):
        key = rel.lower()
        if key in self.regs:
            return self.regs[key]
        if key in self.generated:
            target, expected = self.generated[key]
            path = file_at(self.patch, target)
            if not path or digest(path) != expected:
                self.warnings.add(f"补丁文件缺失或有变动，跳过 {rel}")
                return UNKNOWN
            # Whole-file overrides contain upstream code and generated insertions.
            # A path alone cannot distinguish a problem with either one.
            if key in self.entries or any(file_at(root, rel) for root in self.roots if root != self.patch):
                return UNKNOWN
            return NBV
        if key in self.entries:
            record = self.entries[key]
            root = self.layers.get(record["layer"])
            path = file_at(root, record["relative"])
            if record.get("ambiguous_layer") or not path or digest(path) != record["sha256"]:
                self.warnings.add(f"清单来源冲突、缺失或已变动，跳过 {rel}")
                return UNKNOWN
            return self.roots[root]
        if self.incomplete:
            return UNKNOWN
        matches = [root for root in self.roots if root != self.game and file_at(root, rel)]
        masks = [root for root, dirs in self.replacements.items() if key.startswith(dirs)]
        if len(matches) > 1 or any(root not in matches for root in masks):
            return UNKNOWN
        if matches:
            return self.roots[matches[0]]
        return GAME if file_at(self.game, rel) else UNKNOWN

    def active_files(self, folder, glob, *, mods_only=False):
        for root, source in self.roots.items():
            if mods_only and source == GAME:
                continue
            for path in (root / folder).glob(glob):
                rel = path.relative_to(root).as_posix()
                if root in path.resolve().parents and self.owner(rel) == source:
                    yield source, rel, path

    @cached_property
    def events(self):
        index = defaultdict(set)
        for owner, rel, path in self.active_files("events", "*.txt"):
            for token in EVENT.findall(path.read_bytes()):
                index[token.decode("ascii")].add((owner, rel))
        return index

    @cached_property
    def textures(self):
        index = defaultdict(set)
        for owner, rel, path in self.active_files("interface", "*.gfx"):
            for name in re.findall(rb'(?im)^\s*texturefile\s*=\s*"([^"]+)"', path.read_bytes()):
                index[name.decode("utf8", "replace").lower().replace("\\", "/")].add((owner, rel))
        return index

    @cached_property
    def missing(self):
        """Find named controls and assignments absent from a replacement of a vanilla file."""
        index = defaultdict(set)
        for folder, glob, pattern in (
            ("interface", "*.gui", re.compile(rb'(?m)^\s*name\s*=\s*"(\w+)"')),
            ("common/defines", "*.lua", re.compile(rb"(?m)^\s*(\w+)\s*=")),
        ):
            for owner, rel, path in self.active_files(folder, glob, mods_only=True):
                base = file_at(self.game, rel)
                if base:
                    absent = set(pattern.findall(base.read_bytes())) - set(pattern.findall(path.read_bytes()))
                    for key in absent:
                        index[key.decode("ascii")].add((owner, rel))
        return index


def cited_file(message):
    match = FILE.search(message.replace("\\", "/"))
    if not match:
        return ""
    try:
        return relative(match[1])
    except ValueError:
        return ""


def references(entries):
    sources = {s for s, _ in entries}
    return (next(iter(sources)) if len(sources) == 1 else UNKNOWN,
            sorted({f"{s.name} · {rel}" for s, rel in entries}))


def classify(message, inv, bad_keys):
    """Return provider, category, deduplication identity and supporting evidence."""
    rel = cited_file(message)
    names = [rel] if rel else []
    if SYMBOL.search(message):
        return NBV, "统计标识或文件", message, names
    if "incorrect checksum for DLC" in message:
        return GAME, "DLC 校验提示", message, names
    if match := re.search(r"Reverse id lookup: id \d+ = ([\w.]+)", message):
        links = inv.events[match[1]]
        source, files = references(links)
        return source if len(links) > 1 else UNKNOWN, "重复事件编号", match[1], files
    if match := DEFINE.search(message):
        source, files = references(inv.missing[match[1]])
        return source, "图形或脚本定义", match[1], files
    if not rel and (match := WINDOW.search(message)):
        source, files = references(inv.missing[match[1]])
        return source, "缺少界面控件", match[1], files
    if match := BOM_KEY.search(message) or TRIGGER.search(message):
        if match[1] in bad_keys:
            source, files = references(bad_keys[match[1]])
            return source, "触发器首字符异常", match[1], files
        return inv.owner(rel) if rel else UNKNOWN, "触发器", (rel, match[1]), names
    if "texture" in message.lower() and rel.lower().startswith("gfx/"):
        source, files = references(inv.textures[rel.lower()])
        return source, "贴图引用", rel.lower(), names + files
    owner = inv.owner(rel) if rel else UNKNOWN
    if rel.lower().startswith("mod/"):
        category = "模组登记"
    elif "utf8 bom" in message.lower() or "utf-8-bom" in message.lower():
        return owner, "翻译文件编码", rel.lower(), names
    elif "localisation/" in rel.lower() or "loc key collisions" in message:
        category = "翻译"
    elif "duplicate ORDERED division name" in message:
        category = "重复编制名称"
    elif "equipment variant" in message:
        category = "装备型号"
    elif "division" in message.lower() or rel.lower().startswith("history/"):
        category = "开局历史与编制"
    elif "portrait" in message or "gfx/leaders/" in rel.lower():
        category = "头像"
    elif "font" in message:
        category = "字体"
    elif "entity" in message or "shader" in message or "texture" in message.lower():
        category = "图形资源"
    elif ".gui" in rel.lower():
        category = "界面"
    elif rel or "database object" in message:
        category = "脚本与数据"
    else:
        category = "其他"
    return owner, category, message, names


def diagnose(run: Path):
    """Return JSON-safe diagnostics without writing a report or opening the game."""
    run = run.resolve()
    logs = run / "profile/logs"
    log = logs / "error.log"
    if not log.is_file():
        raise ValueError(f"未找到隔离试玩日志 {log}")
    inv = Inventory(run)
    messages = records(log)
    bad_keys = defaultdict(set)
    for message in messages:
        if match := BOM_KEY.search(message):
            rel = cited_file(message)
            if rel:
                owner = inv.owner(rel)
                for root, source in inv.roots.items():
                    if source == owner and (path := file_at(root, rel)):
                        if path.read_bytes().startswith(b"\xef\xbb\xbf" + match[1].encode()):
                            bad_keys[match[1]].add((owner, rel))

    groups = {}
    seen = {}

    def add(source, category, identity, sample, linked):
        group = groups.setdefault((source, category), dict(
            **asdict(source), category=category, count=0, records=0, details=[], files=set()))
        group["records"] += 1
        group["files"].update(linked)
        marker = source, category, identity
        if marker not in seen:
            detail = dict(example=re.sub(r"[\x00-\x1f]", "", sample)[:220], records=0, files=linked)
            seen[marker] = detail
            group["details"].append(detail)
            group["count"] += 1
        seen[marker]["records"] += 1

    duplicates = defaultdict(set)
    text_log = logs / "text.log"
    if text_log.is_file():
        for message in records(text_log):
            match = re.search(r"(\w+): Duplicate localization found, key: ([^,]+), file: ", message)
            if match and (rel := cited_file(message)):
                duplicates[match.groups()].add((inv.owner(rel), rel))
    for (language, key), entries in duplicates.items():
        source, files = references(entries)
        add(source, "翻译键冲突", (language, key), key, files)

    index = ignored = 0
    while index < len(messages):
        message = messages[index]
        index += 1
        if (re.fullmatch(r"(?:=+|\d+ errors?\.)", message)
                or (duplicates and "The game has loc key collisions" in message)):
            ignored += 1
            continue
        failure = re.match(r"Failed to create id (\d+)\b", message)
        if failure and index < len(messages) and messages[index].startswith(
                f"Reverse id lookup: id {failure[1]} = "):
            message += " " + messages[index]
            index += 1
            ignored += 1
        source, category, identity, files = classify(message, inv, bad_keys)
        add(source, category, identity, message, files)

    results = sorted(groups.values(), key=lambda g: (-g["count"], g["name"], g["category"]))
    counts = Counter()
    for group in results:
        group["files"] = sorted(group["files"])
        counts[group["kind"]] += group["count"]
    return dict(run=run.name, error_records=len(messages), context_records=ignored,
                translation_keys=len(duplicates), unique=len(seen),
                origins={key: counts[key] for key in ("nbv", "game", "mod", "unknown")},
                groups=results, warnings=sorted(inv.warnings))


def summary(report):
    counts = report["origins"]
    lines = [
        f"试玩日志核对  {report['run']}",
        f"error.log 共 {report['error_records']} 条记录，含 {report['context_records']} 条说明或汇总。"
        f"text.log 另有 {report['translation_keys']} 个冲突键。",
        f"合并重复内容后共 {report['unique']} 条线索，"
        f"本模组 {counts['nbv']}，游戏及 DLC {counts['game']}，其他模组 {counts['mod']}，"
        f"无法确定 {counts['unknown']}。",
        "归类依据是日志引用、登记和现有文件，不能据此认定责任或独立故障数。"
        "清单外的文件仅能核对当前版本。",
    ]
    lines.extend("注意  " + warning for warning in report["warnings"][:5])
    grouped = defaultdict(list)
    for item in report["groups"]:
        grouped[item["name"], item["workshop_id"]].append(item)
    for (name, wid), items in grouped.items():
        title = f"{name}（{wid}）" if wid else name
        lines.append(f"\n{title}  " + "，".join(f"{i['category']} {i['count']}" for i in items))
        for group in items:
            example = group["details"][0]
            files = "，".join(example["files"][:2])
            lines.append("  " + group["category"] + "  " + (files or example["example"])[:185])
    return "\n".join(lines)


def save_summary(run, report):
    """Leave the console report with this trial, without replacing any existing file."""
    path = run / "diagnostics.txt"
    with path.open("x", encoding="utf-8-sig") as output:
        output.write(summary(report) + "\n")
    return path


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", required=True, type=Path, help="已有隔离试玩目录，包含 profile 和 patch")
    parser.add_argument("--json", action="store_true", help="向终端输出结构化结果")
    parser.add_argument("--save", action="store_true", help="在试玩目录新建 diagnostics.txt")
    args = parser.parse_args()
    try:
        report = diagnose(args.out)
        if args.save:
            save_summary(args.out, report)
    except (OSError, KeyError, ValueError, TypeError) as exc:
        parser.error(f"无法读取试玩资料或保存报告。{exc}")
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(errors="replace")
    print(json.dumps(report, ensure_ascii=False, indent=2) if args.json else summary(report))


if __name__ == "__main__":
    main()
