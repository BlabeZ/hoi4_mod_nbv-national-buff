"""Generate a private, playset-specific HOI4 overlay. Never install or edit input mods."""
from __future__ import annotations

import argparse
from collections import Counter, defaultdict
import hashlib
import json
from pathlib import Path
import re
import sys
from tempfile import TemporaryDirectory

sys.dont_write_bytecode = True
from trace_instrument import instrument_file
from trace_playset import scan_playset
from trace_view import render_view
from validate_mod import parse_script, ParseError

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "tools/data"
MANIFEST = "nbv-trace-manifest.json"
SOURCE_DIRS = ("common/ideas/", "common/country_leader/", "common/decisions/", "common/dynamic_modifiers/")
TOKEN_NAME = re.compile(r"[A-Za-z_][A-Za-z_0-9]*")
LANG = re.compile(r"(?m)^\s*l_(english|simp_chinese)\s*:")
LABEL = re.compile(r'(?m)^[ \t]*([a-zA-Z_0-9.-]+):\d*[ \t]*"([^"\r\n]*)"')
LANGS = ("simp_chinese", "english")


def read_json(path):
    return json.loads(path.read_text(encoding="utf-8-sig"))


def digest(data):
    return hashlib.sha256(data).hexdigest()


def catalog(files, diagnostics, owners=None):
    """Read country metrics and discover extra numeric tokens from the actual playset."""
    formats = {r["key"]: r["format_code"] for r in read_json(DATA / "modifier-format-bindings.json")["records"]}
    builtin = {r["key"]: dict(key=r["key"], name=r["name"], fmt=formats[r["key"]], custom=False)
               for r in read_json(DATA / "metric-index.json")["records"]}
    extra = {}
    seen = set()
    known = {key.lower() for key in builtin}
    for rel, path in files.items():
        if not rel.startswith("common/modifier_definitions/"):
            continue
        if owners and owners[rel].get("ambiguous_layer"):
            diagnostics.append(dict(file=rel, reason="ambiguous_definition_file"))
            continue
        try:
            tree = parse_script(path.read_text(encoding="utf-8-sig"), rel)
        except (ParseError, UnicodeError, RecursionError) as exc:
            diagnostics.append(dict(file=rel, reason="definition_parse", detail=str(exc)))
            continue
        for n in tree:
            if not n.key or not isinstance(n.value, list):
                continue
            key = n.key
            if key.lower().startswith("nbv_trace_"):
                raise ValueError(f"已存在同名统计修正前缀，请检查重复的补丁 {rel}")
            if key.lower() in seen:
                extra.pop(key.lower(), None)
                diagnostics.append(dict(file=rel, key=key, reason="ambiguous_definition"))
                continue
            seen.add(key.lower())
            if key.lower() in known:
                continue
            fields = {e.key: e.value for e in n.value if isinstance(e.value, str)}
            cats = {e.value for e in n.value if e.key == 'category' and isinstance(e.value, str)}
            kind = fields.get("value_type", "number")
            scale = {"number": "", "percentage": "%", "percentage_in_hundred": "%%"}.get(kind)
            if (not TOKEN_NAME.fullmatch(key) or scale is None or
                    cats and cats.issubset({"unit_leader", "state", "none"}) or
                    not re.fullmatch(r"[0-5]", fields.get("precision", "2"))):
                diagnostics.append(dict(file=rel, key=key, reason="unsupported_definition"))
                continue
            color = {"good": "+=", "bad": "-="}.get(fields.get("color_type", "bad"), "Y=")
            extra[key.lower()] = dict(key=key, name=key, fmt=color+scale+fields.get("precision", "2"), custom=True)
    for item in extra.values():
        builtin[item["key"]] = item
    return builtin


def labels_for(files, owners, wanted):
    # Text from another mod is data. Never inject dynamic commands into our view.
    labels = {lang: {} for lang in LANGS}
    by_layer = {}
    for rel, path in files.items():
        if not rel.startswith("localisation/"):
            continue
        data = path.read_text(encoding="utf-8-sig", errors="replace")
        header = LANG.search(data)
        if not header:
            continue
        lang = header[1]
        rank = owners[rel]["layer"], "/replace/" in rel
        for token, text in LABEL.findall(data):
            if token not in wanted:
                continue
            old = by_layer.get((lang, token), (-1, False))
            if rank < old:
                continue
            text = re.sub("§.", "", text).strip()
            if any(mark in text for mark in ("[", "]", "$", "\\", "£", "\ufffd")):
                text = ""
            if old == rank and labels[lang].get(token) != text:
                text = ""
            labels[lang][token] = text
            by_layer[lang, token] = rank
    return labels


def select_rows(candidates, limit, focus, discover):
    """Prioritise explicit requests, then common laws, then rotate across source kinds."""
    buckets = defaultdict(list)
    for row in candidates:
        focused = bool(focus and row["source_id"].lower().startswith(focus))
        # Common laws usually apply to many countries. A localisation mod may
        # replace hundreds of vanilla decision files without adding new buffs.
        # Don't spend the entire default budget on those files.
        if focused:
            priority = 0
        elif discover and row.get("law"):
            priority = 1
        else:
            priority = 2
        layer = 0 if row["layer"] and row["new_file"] else 1 if row["layer"] else 2
        buckets[priority, row["source_type"], layer, row["key"]].append(row)
    ranked = [(p, kind, layer, i, k, r) for (p, kind, layer, k), group in buckets.items()
              for i, r in enumerate(sorted(group, key=lambda r: (-r["layer"], r["file"], r["line"], r["mirror"])))]
    # Avoid spending the entire limit on a single large law or decision pack.
    # Reserve up to a quarter for the other types when law slots are numerous.
    positions = Counter()
    ordered = []
    for p, kind, layer, i, key, row in sorted(ranked, key=lambda t: t[:-1]):
        pos = positions[p, kind]
        positions[p, kind] += 1
        if p == 1 and pos >= max(1, limit * 3 // 4):
            p = 3
        ordered.append((p, pos, layer, kind, row))
    picked = [item[-1] for item in sorted(ordered, key=lambda t: t[:-1])[:limit]]
    return sorted(picked, key=lambda r: (r["key"], -r["layer"], r["file"], r["line"]))


def collect(files, owners, keys, limit, focus, diagnostics, discover):
    candidates, copies, definitions = [], {}, []
    for rel, path in files.items():
        if not rel.startswith(SOURCE_DIRS):
            continue
        info = owners[rel]
        try:
            original = path.read_bytes().decode("utf-8")
        except UnicodeError:
            diagnostics.append(dict(file=rel, reason="unsupported_encoding"))
            continue
        modified, rows, issues = instrument_file(info["relative"], original, keys, definitions=definitions)
        diagnostics.extend(issues)
        if info.get("ambiguous_layer"):
            diagnostics.append(dict(file=rel, reason="ambiguous_source_file"))
            continue
        if rows:
            copies[rel] = (modified, {r["mirror"] for r in rows})
        for row in rows:
            if re.fullmatch(r"[+-]?0+(?:\.0+)?", row["value"]):
                continue
            row.update(layer=info["layer"], owner=info["name"], workshop_id=info["workshop_id"],
                       new_file=not info["vanilla_relative"])
            candidates.append(row)
    def identity(row):
        return row["source_type"], row["source_id"].lower()

    counts = Counter(map(identity, definitions))
    mirrors = Counter(r["mirror"] for r in candidates)
    safe = []
    for row in candidates:
        if counts[identity(row)] != 1:
            diagnostics.append(dict(row, reason="duplicate_definition"))
        elif mirrors[row["mirror"]] > 1:
            diagnostics.append(dict(row, reason="duplicate_mirror"))
        else:
            safe.append(row)
    selected = select_rows(safe, limit, focus, discover)
    if not selected:
        raise ValueError("未找到可安全统计的直接来源。请检查播放集、修正键及定义。")
    selected_ids = {r["mirror"] for r in selected}
    patched = {}
    for rel, (modified, mirrors) in copies.items():
        keep = selected_ids.intersection(mirrors)
        if not keep:
            continue
        raw = files[rel].read_bytes()
        if digest(raw) != owners[rel]["sha256"]:
            raise ValueError(f"源文件在扫描过程中变动 {rel}")
        # Re-render from clean input after cross-file duplicate and budget filtering.
        if keep != mirrors:
            modified, rows, _ = instrument_file(owners[rel]["relative"], raw.decode("utf-8"), keys,
                                                exclude_mirrors=mirrors-keep)
            if {r["mirror"] for r in rows} != keep or len(rows) != len(keep):
                raise ValueError(f"统计项生成不一致 {rel}")
        parse_script(modified.removeprefix("\ufeff"), rel)
        patched[owners[rel]["relative"]] = modified.encode("utf-8")
    return selected, patched, Counter(r["key"] for r in safe)


def guard_destination(output, game, user, receipt):
    roots = [ROOT, game, user, *(Path(r["path"]) for r in receipt["mods"] + receipt["excluded"] if r.get("path"))]
    if game.parent.name.lower() == "common":
        roots.append(game.parent.parent / "workshop")
    for root in roots:
        root = root.resolve()
        if output == root or root in output.parents or output in root.parents:
            raise ValueError(f"请把生成目录放到游戏、用户资料、模组和源码之外 {root}")
    if output.exists():
        raise FileExistsError(f"保留旧结果，请选择新目录 {output}")


def fingerprint(folder):
    return {p.relative_to(folder).as_posix(): digest(p.read_bytes())
            for p in sorted(folder.rglob("*")) if p.is_file() and p != folder / MANIFEST}


def verify(game, user, playset, output):
    manifest = read_json(output / MANIFEST)
    _, _, actual = scan_playset(game, user, playset)
    if manifest["inputs"]["sha256"] != actual["sha256"]:
        raise ValueError("播放集顺序、游戏版本、来源或翻译已变动，补丁需要重建。")
    if manifest["files"] != fingerprint(output):
        raise ValueError("补丁文件已变更，请重新生成。")
    return manifest


def build(game, user, playset, output, keys=(), limit=256, focus=()):
    if limit <= 0:
        raise ValueError("来源数量上限必须大于零。")
    output = output.resolve()
    files, owners, inputs = scan_playset(game, user, playset)
    guard_destination(output, game, user, inputs)
    diagnostics = []
    registry = catalog(files, diagnostics, owners)
    selected = set(keys or registry)
    unknown = selected.difference(registry)
    if unknown:
        raise ValueError("未登记或不支持的国家修正 " + ", ".join(sorted(unknown)))
    rows, payload, available = collect(files, owners, selected, limit, tuple(v.lower() for v in focus), diagnostics,
                                       discover=not keys)
    by_key = Counter(r["key"] for r in rows)
    metrics = [dict(registry[key], candidates=available[key]) for key in sorted(by_key, key=lambda k: (-by_key[k], k))]
    wanted = {r["name_loc_key"] for r in rows} | {m["key"] for m in metrics}
    labels = labels_for(files, owners, wanted)
    overrides = len(payload)
    payload.update(render_view(rows, metrics, labels))
    version = inputs.get("game_version") or "1.20.2.0"
    if not re.fullmatch(r"[0-9]+(?:\.[0-9]+){1,3}", version):
        raise ValueError("游戏版本格式无法识别。")
    # A dependency is essential when another mod defines the same relative path.
    # The launcher order alone does not express that an overlay must win.
    layers = {r["layer"] for r in rows}
    names = [mod["name"] for mod in inputs["mods"] if mod["layer"] in layers or mod["replace_path"]]
    if len(set(names)) != len(names) or any(re.search(r'["\\\r\n]', n) for n in names):
        raise ValueError("来源模组的显示名重复或含不支持的字符，无法确定补丁依赖。")
    descriptor = ('name="NBV Playset Sources (local)"\nsupported_version="' +
                  ".".join(version.split(".")[:3]) + '.*"\n')
    if names:
        descriptor += 'dependencies={\n' + ''.join(f'    "{n}"\n' for n in names) + '}\n'
    payload["descriptor.mod"] = descriptor.encode("utf8")
    for rel in payload:
        if not (output / rel).resolve().is_relative_to(output):
            raise ValueError("补丁路径越界")
    manifest = dict(schema=1, inputs=inputs, keys=sorted(keys), limit=limit, focus=list(focus),
                    rows=rows, metrics=metrics, candidate_counts=dict(available), overrides=overrides,
                    diagnostics=diagnostics, skipped=dict(Counter(d["reason"] for d in diagnostics)),
                    coverage="partial", files={rel: digest(data) for rel, data in payload.items()})
    if scan_playset(game, user, playset)[2]["sha256"] != inputs["sha256"]:
        raise ValueError("生成过程中输入变动，已停止。请用最新播放集重试。")
    output.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=output.parent, prefix=".nbv-stage-") as stage:
        folder = Path(stage) / "patch"
        for rel, data in payload.items():
            target = folder / rel
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(data)
        (folder / MANIFEST).write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf8")
        if fingerprint(folder) != manifest["files"]:
            raise ValueError("补丁写入校验失败")
        folder.rename(output)
    return manifest


def csv(value):
    return tuple(s.strip() for s in value.split(",") if s.strip())


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--game-root", type=Path, default=Path("E:/Steam/steamapps/common/Hearts of Iron IV"))
    parser.add_argument("--user-dir", type=Path, required=True)
    parser.add_argument("--playset", type=Path, help="Defaults to <user-dir>/dlc_load.json")
    parser.add_argument("--keys", type=csv, default=(), help="Comma-separated modifier tokens, default: discover")
    parser.add_argument("--focus", type=csv, default=(), help="Prioritise these source ID prefixes")
    parser.add_argument("--limit", type=int, default=256, help="Maximum number of passive keys")
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--output", type=Path)
    mode.add_argument("--verify", type=Path)
    args = parser.parse_args()
    src = args.game_root, args.user_dir, args.playset or args.user_dir / "dlc_load.json"
    if args.verify:
        manifest = verify(*src, args.verify)
        print("来源和补丁文件校验通过。实际生效情况仍需进游戏核对。")
    else:
        manifest = build(*src, args.output, args.keys, args.limit, args.focus)
        print("本地补丁已生成，未安装。", args.output)
    print(f"发现 {sum(manifest['candidate_counts'].values())} 项候选，已接入 {len(manifest['rows'])} 项，"
          f"覆盖 {len(manifest['metrics'])} 个修正，涉及 {manifest['overrides']} 个来源文件。")
    print("跳过项", manifest["skipped"])


if __name__ == "__main__":
    try:
        main()
    except (ValueError, OSError, KeyError) as exc:
        sys.exit(str(exc))
