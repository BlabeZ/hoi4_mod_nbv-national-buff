"""Generate a private, playset-specific HOI4 overlay. Never install or edit input mods."""
from __future__ import annotations

import argparse
from collections import Counter
import hashlib
import json
from pathlib import Path
import re
import sys
from tempfile import TemporaryDirectory

sys.dont_write_bytecode = True
from trace_instrument import plan_file, render_plan
from trace_playset import scan_playset
from trace_repairs import repair_overlay
from trace_selection import allocate, choose_metrics, read_rules
from trace_technology import collect_technologies
from display_layout import load_display_records
from trace_view import render_view, viewer_layout
from validate_mod import parse_script, ParseError

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "tools/data"
MANIFEST = "nbv-trace-manifest.json"
SCHEMA = 9  # Rebuild cached patches for range contributions and new metric selection.
DEFAULT_LIMIT = 80000  # Verified with capacity.py, not an engine hard limit.
SOURCE_DIRS = ("common/bop/", "common/ideas/", "common/country_leader/", "common/decisions/",
               "common/dynamic_modifiers/", "common/modifiers/", "common/buildings/", "common/factions/goals/")
TOKEN_NAME = re.compile(r"[A-Za-z_][A-Za-z_0-9]*")
ZERO_LITERAL = re.compile(r"[+-]?(?:0+(?:\.0*)?|\.0+)(?:[eE][+-]?\d+)?")
LANGS = ("simp_chinese", "english")


def read_json(path):
    return json.loads(path.read_text(encoding="utf-8-sig"))


def digest(data):
    return hashlib.sha256(data).hexdigest()


def catalog(files, diagnostics, owners=None):
    """Read country metrics and discover extra numeric tokens from the actual playset."""
    formats = {r["key"]: r["format_code"] for r in read_json(DATA / "modifier-format-bindings.json")["records"]}
    builtin = {r["key"]: dict(key=r["key"], name=r["name"], fmt=formats[r["key"]], custom=False,
                              id=r["id"], category=r["category"])
               for r in read_json(DATA / "metric-index.json")["records"]}
    # Additional country token verified in the enhanced viewer only.
    key = "unit_artillery_brigade_design_cost_factor"
    builtin[key] = dict(key=key, name="炮兵单位编成花费", fmt="-=%2", custom=False,
                        id=max(item["id"] for item in builtin.values()) + 1, category="陆军")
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
            extra[key.lower()] = dict(key=key, name=key, fmt=color+scale+fields.get("precision", "2"),
                                      custom=True, categories=sorted(cats))
    for item in extra.values():
        builtin[item["key"]] = item
    return builtin


_LABEL_DEPTH = 8
_LABEL_START = re.compile(
    rb'(?m)^(?:\xef\xbb\xbf)?[ \t]*(?:l_([a-z_]+):[ \t]*(?:#[^\n]*)?\r?$|([a-zA-Z_0-9.-]+):\d*[ \t]*")')
_LABEL_END = re.compile(rb'([^"\r\n]*)"[ \t]*(?:#[^\n]*)?\r?\n?\Z')
_LABEL_ALIAS = re.compile(rb'\$([a-zA-Z_0-9.-]+)\$\Z')


# Audited 1.20.2.0 text functions in AAT_Nordics_scripted_loc and GOE_IRQ_scripted_loc.
_NATIVE_LABEL_SHA = "c9ef16dd03673e5cc4178d80c0ef2c4340fd10fbe85e9fabe8e4f5f193a65c3e"
_NATIVE_TITLE = re.compile(r"\[(?:NORDIC_get_(?:adjective|alliance_name)|IRQ_navy_modifier_key)\][ A-Za-z\u3400-\u9fff]{0,30}")


def _native_labels(game, inputs):
    """Pin the entire native script and translation set, including potential overrides."""
    if inputs["mods"] or inputs["game_version"] != "1.20.2.0":
        return False
    stamps = {rel: item["sha256"] for rel, item in inputs["effective_files"].items()
              if rel.startswith("localisation/")}
    stamps.update({f.relative_to(game).as_posix(): digest(f.read_bytes())
                   for f in (game / "common/scripted_localisation").rglob("*.txt")})
    return digest(json.dumps(stamps, sort_keys=True).encode()) == _NATIVE_LABEL_SHA


def _compound(value):
    # Distinct whole keys with consistent spacing only. No mixed text or nested joins.
    if not (value.startswith(b"$") and value.endswith(b"$") and 4 <= value.count(b"$") <= 8):
        return ()
    parts = value[1:-1].split(b"$ $" if b" " in value else b"$$")
    if len(set(parts)) != len(parts) or not all(re.fullmatch(rb"[a-zA-Z_0-9.-]+", part) for part in parts):
        return ()
    return parts


def _label_index(files, owners):
    """Index byte offsets in one pass. Do not retain the text of every description."""
    sites = {lang: {} for lang in LANGS}
    duplicates = {lang: {} for lang in LANGS}
    # Store a single integer per key as if all files were concatenated. The
    # separate file-start table is small even for very large playsets.
    starts, documents = [], []
    base, rank = 0, None
    priorities = {rel: (owners[rel]["layer"], "/replace/" in rel)
                  for rel in files if rel.startswith("localisation/")}
    for rel in sorted(priorities, key=priorities.get, reverse=True):
        if priorities[rel] != rank:
            rank, rank_start = priorities[rel], base
        starts.append(base)
        documents.append((files[rel], owners[rel].get("ambiguous_layer", False)))
        data = files[rel].read_bytes()
        index = None
        for match in _LABEL_START.finditer(data):
            if match[1]:
                lang = match[1].decode('ascii')
                index, ties = sites.get(lang), duplicates.get(lang)
                continue
            if index is None:
                continue
            token = match[2]
            old = index.get(token)
            if old is None:
                index[token] = base + match.end()
            elif old >= rank_start:  # same layer and same replace priority
                ties.setdefault(token, []).append(base + match.end())
        base += len(data) + 1
    return sites, duplicates, starts, documents


def _label_values(index, ties, starts, documents, wanted):
    """Batch sparse reads by file, following only whole-key references."""
    from bisect import bisect_right

    pending, values = set(wanted), {}
    for _ in range(_LABEL_DEPTH + 1):
        batches = {}
        for key in pending:
            if key in values or key not in index:
                continue
            for position in (index[key], *ties.get(key, ())):
                file_id = bisect_right(starts, position) - 1
                path, ambiguous = documents[file_id]
                if ambiguous:
                    values[key] = b''
                else:
                    batches.setdefault(path, []).append((position - starts[file_id], key))
        if not batches:
            break
        pending = set()
        for path, entries in batches.items():
            with path.open("rb") as stream:
                for offset, key in sorted(entries):
                    stream.seek(offset)
                    match = _LABEL_END.fullmatch(stream.readline())
                    value = match[1].strip() if match else b''
                    if key in values and values[key] != value:
                        value = b''  # conflicting definitions at equal precedence
                    values[key] = value
                    alias = _LABEL_ALIAS.fullmatch(value)
                    if alias:
                        pending.add(alias[1])
                    else:
                        pending.update(_compound(value))
    return values


def _static_label(values, key, *, native=False, depth=_LABEL_DEPTH, join=True):
    seen = set()
    for step in range(depth + 1):
        if key in seen:
            return ""
        seen.add(key)
        value = values.get(key, b'')
        alias = _LABEL_ALIAS.fullmatch(value)
        if alias:
            key = alias[1]
            continue
        parts = join and _compound(value)
        if parts:
            items = [_static_label(values, part, depth=depth-step-1, join=False) for part in parts]
            label = (" " if b" " in value else "").join(items)
            return label if all(items) and len(label) <= 100 else ""
        # Reject interpolation before stripping colour, so formatting cannot
        # transform mixed or dynamic text into an accepted alias.
        text = value.decode("utf-8", errors="replace")
        if native and step == 0 and _NATIVE_TITLE.fullmatch(text):
            return text
        # A rank on the second line is part of the title. Never append descriptions.
        if re.fullmatch(r"[^\\\r\n]{1,70}\\n(?:（(?:专家|奇才|大师)）|\((?:Expert|Specialist|Genius)\))", text):
            text = text.replace(r"\n", "" if "（" in text else " ")
        if re.search(r'[\[\]$\\@\x00-\x1f\ufffd]', text):
            return ""
        # A static icon can end in an explicit £ or at a word boundary.
        # Do not consume unbounded text, icon-only labels or scripted frames.
        if '£' in text:
            text = re.sub(r'£[A-Za-z_][A-Za-z_0-9]*(?:\|[0-9]+)?(?:£|(?=\s|$))', ' ', text)
            text = re.sub(r' +', ' ', text)
        text = re.sub(r'§[A-Za-z0-9!]', '', text)
        return "" if '£' in text or '§' in text else text.strip()
    return ""


def labels_for(files, owners, wanted, *, native=False):
    sites, duplicates, starts, documents = _label_index(files, owners)
    keys = {name.encode("utf-8"): name for name in wanted}
    labels = {}
    for lang in LANGS:
        values = _label_values(sites[lang], duplicates[lang], starts, documents, keys)
        labels[lang] = {name: _static_label(values, token, native=native and token not in duplicates[lang])
                        for token, name in keys.items() if token in values}
    return labels


def _country_references(files, owners):
    # Match identifiers (including unprefixed ideas) as priority hints only.
    # History may include several bookmarks, conditional or foreign effects.
    names = set()
    for rel, path in files.items():
        if rel.startswith('history/countries/') and not owners[rel]['ambiguous_layer']:
            raw = path.read_text('utf-8-sig', errors='replace')
            names.update(re.findall(r'\b[a-z_][a-z_0-9]*\b', re.sub(r'#[^\n]*|"[^"\n]*"', '', raw.lower())))
    return names


def collect(files, owners, keys, limit, focus, diagnostics, *, registry, base, rules, requested, all_metrics, country=""):
    def checked_source(rel):
        raw = files[rel].read_bytes()
        if digest(raw) != owners[rel]["sha256"]:
            raise ValueError(f"源文件在扫描过程中变动 {rel}")
        return raw.decode("utf-8")

    candidates, copies, definitions = [], {}, []
    for rel in files:
        if not rel.startswith(SOURCE_DIRS):
            continue
        info = owners[rel]
        try:
            original = checked_source(rel)
        except UnicodeError:
            diagnostics.append(dict(file=rel, reason="unsupported_encoding"))
            continue
        plan, rows, issues = plan_file(info["relative"], original, keys, definitions=definitions)
        diagnostics.extend(issues)
        if info.get("ambiguous_layer"):
            diagnostics.append(dict(file=rel, reason="ambiguous_source_file"))
            continue
        if rows:
            copies[rel] = (plan, [r["mirror"] for r in rows])
        for row in rows:
            if ZERO_LITERAL.fullmatch(row["value"]):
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
        if (counts[identity(row)] != 1 or
                (row.get("power_balance_id") and
                 counts["power_balance_container", row["power_balance_id"].lower()] != 1)):
            diagnostics.append(dict(row, reason="duplicate_definition"))
        elif mirrors[row["mirror"]] > 1:
            diagnostics.append(dict(row, reason="duplicate_mirror"))
        else:
            safe.append(row)
    safe.extend(collect_technologies(files, owners, keys, diagnostics))
    policy = choose_metrics(base, registry, safe, rules, requested, focus, all_metrics)
    eligible = [r for r in safe if r["key"] in policy["included"]]
    # A technology check uses the engine's existing research data. It does
    # not allocate a modifier or require an override of the technology file.
    techs = [r for r in eligible if r["source_type"] == "technology"]
    passive = [r for r in eligible if r["source_type"] != "technology"]
    hints = _country_references(files, owners) if country and len(passive) > limit else ()
    selected = allocate(passive, limit, focus, policy["included"], country=country, starting=hints)
    policy.update(passive_keys=len(selected), technology_checks=len(techs))
    selected.extend(techs)
    selected.sort(key=lambda r: (r["key"], -r["layer"], r["file"], r["line"]))
    policy.update(raw_candidates=len(safe), eligible_candidates=len(eligible),
                  over_budget=len(eligible) - len(selected))
    if not selected and requested:
        raise ValueError("未找到可安全统计的直接来源。请检查播放集、修正键及定义。")
    selected_ids = {r["mirror"] for r in selected}
    patched = {}
    for rel, (plan, mirrors) in copies.items():
        keep = selected_ids.intersection(mirrors)
        if not keep:
            continue
        if sum(m in keep for m in mirrors) != len(keep):
            raise ValueError(f"统计项生成不一致 {rel}")
        modified = render_plan(checked_source(rel), plan, keep)
        parse_script(modified.removeprefix("\ufeff"), rel)
        patched[owners[rel]["relative"]] = modified.encode("utf-8")
    return selected, patched, Counter(r["key"] for r in safe), policy


def _system_documents():
    """Match the launcher's MyDocuments folder, including Windows redirection."""
    if sys.platform != "win32":
        return Path.home() / "Documents"
    import ctypes
    folder = ctypes.create_unicode_buffer(260)
    # CSIDL_PERSONAL | CSIDL_FLAG_DONT_VERIFY. Query only, never create the folder.
    result = ctypes.windll.shell32.SHGetFolderPathW(None, 0x0005 | 0x4000, None, 0, folder)
    if result != 0 or not Path(folder.value).is_absolute():
        raise ValueError("无法确认 Windows 文档目录，已停止生成以保护日常资料。")
    return Path(folder.value)


def guard_destination(output, game, user, receipt):
    # A custom --user-dir selects an input playset, never a new safety boundary.
    daily = Path("Paradox Interactive/Hearts of Iron IV")
    roots = [ROOT, game, user, _system_documents() / daily, Path.home() / "Documents" / daily,
             *(Path(r["path"]) for r in receipt["mods"] + receipt["excluded"] if r.get("path"))]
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
    if manifest.get("schema") != SCHEMA:
        raise ValueError("旧版试玩目录需要重建，重新生成后使用六页统计面板。")
    _, _, actual = scan_playset(game, user, playset, country=manifest["country"])
    if (manifest["inputs"]["sha256"] != actual["sha256"]
            or manifest.get("native_labels", False) != _native_labels(game, actual)):
        raise ValueError("播放集顺序、游戏版本、来源或翻译已变动，补丁需要重建。")
    if manifest["files"] != fingerprint(output):
        raise ValueError("补丁文件已变更，请重新生成。")
    return manifest


def build(game, user, playset, output, keys=(), limit=DEFAULT_LIMIT, focus=(), *, all_metrics=False, country=""):
    if limit <= 0:
        raise ValueError("来源数量上限必须大于零。")
    output = output.resolve()
    country = country.upper()
    files, owners, inputs = scan_playset(game, user, playset, country=country)
    guard_destination(output, game, user, inputs)
    diagnostics = []
    registry = catalog(files, diagnostics, owners)
    base_layout = load_display_records()
    # The user's layout deliberately excludes some registry duplicates. Allow
    # explicit requests for those keys without spending the default budget on them.
    rules = read_rules()
    selected = (set(keys) if keys else
                {r["key"] for r in base_layout} | {k for k, v in registry.items() if v["custom"]}
                | {"unit_artillery_brigade_design_cost_factor", "naval_morale_factor", "experience_gain_air"}
                | (registry.keys() & rules["always_include"]))
    unknown = selected.difference(registry)
    if unknown:
        raise ValueError("未登记或不支持的国家修正 " + ", ".join(sorted(unknown)))
    rows, payload, available, selection = collect(
        files, owners, selected, limit, tuple(v.lower() for v in focus), diagnostics,
        registry=registry, base=base_layout, rules=rules, requested=keys, all_metrics=all_metrics, country=country)
    kept = selection["included"]
    base_layout = [r for r in base_layout if r["key"] in kept]
    by_key = Counter(r["key"] for r in rows)
    selection["fully_traced"] = sum(by_key[k] == available[k] for k in by_key)
    metrics = [dict(registry[key], candidates=available[key]) for key in sorted(by_key, key=lambda k: (-by_key[k], k))]
    wanted = {r["name_loc_key"] for r in rows} | set(kept)
    native_labels = _native_labels(game, inputs)
    labels = labels_for(files, owners, wanted, native=native_labels)
    overrides = len(payload)
    repairs = repair_overlay(game, files, owners, payload)
    layout = viewer_layout(base_layout, registry, [registry[k] for k in kept])
    payload.update(render_view(rows, metrics, labels, layout, show_all=all_metrics))
    version = inputs.get("game_version") or "1.20.2.0"
    if not re.fullmatch(r"[0-9]+(?:\.[0-9]+){1,3}", version):
        raise ValueError("游戏版本格式无法识别。")
    # A dependency is essential when another mod defines the same relative path.
    # The launcher order alone does not express that an overlay must win.
    layers = {r["layer"] for r in rows if r["source_type"] != "technology"}
    layers.update(item["layer"] for item in repairs)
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
    manifest = dict(schema=SCHEMA, native_labels=native_labels, refresh="open_or_manual", repairs=repairs,
                    inputs=inputs, keys=sorted(keys), limit=limit, focus=list(focus), country=country,
                    layout=layout, all_metrics=all_metrics, selection=selection,
                    rows=rows, metrics=metrics, candidate_counts=dict(available), overrides=overrides,
                    diagnostics=diagnostics, skipped=dict(Counter(d["reason"] for d in diagnostics)),
                    coverage="partial", files={rel: digest(data) for rel, data in payload.items()})
    current = scan_playset(game, user, playset, country=country)[2]
    if current["sha256"] != inputs["sha256"] or _native_labels(game, current) != native_labels:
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
    parser.add_argument("--country", default="", help="Prioritise this country tag when slots run short")
    parser.add_argument("--limit", type=int, default=DEFAULT_LIMIT, help="Maximum number of passive keys")
    parser.add_argument("--all-metrics", action="store_true", help="Include rare entries and start unfiltered")
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--output", type=Path)
    mode.add_argument("--verify", type=Path)
    args = parser.parse_args()
    src = args.game_root, args.user_dir, args.playset or args.user_dir / "dlc_load.json"
    if args.verify:
        if args.country:
            parser.error("复核时沿用原国家优先设置。")
        manifest = verify(*src, args.verify)
        print("来源和补丁文件校验通过。实际生效情况仍需进游戏核对。")
    else:
        manifest = build(*src, args.output, args.keys, args.limit, args.focus,
                         all_metrics=args.all_metrics, country=args.country)
        print("本地补丁已生成，未安装。", args.output)
    print(f"精选后保留 {len(manifest['layout'])} 个显示项，"
          f"接入 {len(manifest['rows'])} / {manifest['selection']['eligible_candidates']} 条可追踪来源，"
          f"覆盖 {len(manifest['metrics'])} 个修正，涉及 {manifest['overrides']} 个来源文件。")
    print("跳过项", manifest["skipped"])


if __name__ == "__main__":
    try:
        main()
    except (ValueError, OSError, KeyError) as exc:
        sys.exit(str(exc))
