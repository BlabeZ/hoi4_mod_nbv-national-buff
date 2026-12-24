"""Replay the isolated S2 project-owner counterexample. No game or live mod required."""
import argparse
from decimal import Decimal
from hashlib import sha256
import json
from pathlib import Path
import re
from zipfile import ZipFile


RUN = Path(__file__).resolve().parent / "runs/probe-s2"
PREFIX = re.compile(r"^(?:\[\d\d:\d\d:\d\d\]\[[^\]\n]+\]:[ \t]*)+", re.M)


def require(ok, message):
    if not ok:
        raise ValueError(message)


def replay(lines, refs, marker):
    """Use exact fixed-point IDs. Do not use the localized owner string to filter."""
    require(re.fullmatch(r"NBR_DONE_[0-9a-f]{32}", marker) and lines[-1] == marker, "completion marker")
    require(lines[0] == "NBS_START GER" and len(refs) == 3, "expected GER control")
    keys = [*refs, "sp_air_radar"]

    def scope(payload):
        number, label = payload.split(" ", 1)
        name, text_tag = label.rsplit(" ", 1)
        require(re.fullmatch(r"\d+\.\d{5}", number) and name and text_tag == "GER", "scope format")
        return int(Decimal(number) * 100000) - 0x10000000, name

    names = {}
    for row in lines:
        if row.startswith("NBS_REF "):
            _, key, payload = row.split(" ", 2)
            require(key not in names, "duplicate reference")
            names[key] = scope(payload)
    require(list(names) == keys, "missing reference")
    first, bonus, skipped, radar = names.values()
    require([x[0] for x in names.values()] == [1, 19, 52, 45], "S2 reference IDs")
    home = [first, bonus, radar]
    hits, accepted, rows, counts = [], [], [], []
    for i, row in enumerate(lines[1:-1], 1):
        kind, key, *rest = row.split(" ", 2)
        if kind == "NBS_HIT":
            obj = scope(rest[0])
            require(obj[0] == first[0] + int(key), "ID arithmetic")
            hits.append(obj)
        elif kind == "NBS_HOME":
            require(not rest and lines[i-1].startswith(f"NBS_HIT {key} "), "unpaired owner check")
            accepted.append(hits[-1])
        elif kind == "NBS_PROJECT":
            require(int(key) == len(rows), "list order")
            rows.append(scope(rest[0]))
        elif kind == "NBS_STATE":
            _, _, snapshot, records, _, _ = rest[0].split()
            counts.append((key, int(snapshot), int(records)))
        else:
            require(kind == "NBS_REF", "unexpected marker")
    require(hits == [*home, (97, radar[1])] and skipped not in hits, "completed project controls")
    require(accepted == home == rows, "owner filter or completion list lost GER rows or included FRA")
    expected = [("base", 0, 0)]
    for step in range(4):
        n = min(step + 1, 3)
        expected.extend([(f"lag{step}", step, n), (f"fresh{step}", n, n)])
    require(counts == expected, "completion records vs refreshed list")
    return dict(hit_offsets=[x[0]-first[0] for x in hits], owner_pass_offsets=[x[0]-first[0] for x in accepted],
                uncompleted_offset=skipped[0]-first[0], hook_list_ids=[x[0] for x in rows])


def check(root=RUN):
    hashes = {}

    def read(path):
        data = (root / path).read_bytes()
        hashes[path] = sha256(data).hexdigest()
        return data.decode("utf-8-sig").replace("\r\n", "\n")

    meta = json.loads(read("prepared.json"))
    result = json.loads(read("profile/result.json"))
    launch = json.loads(read("profile/launch.json"))
    require(meta["case"] == "local" and meta["diagnostic"] and meta["tag"] == result["tag"] == "GER"
            and meta["profile"] == result["profile"] and not result["dry_run"] and not result["failure"]
            and all(result[k] is True for k in ("completed", "process_stopped", "restored_before_exit",
                                               "launcher_restored", "user_playset_unchanged"))
            and all(launch[k] == result[k] for k in ("profile", "pid", "started", "process_start", "version",
                                                      "original_hash", "changed_hash", "playset_hash")), "run metadata")
    marker, refs = meta["marker"], meta["refs"]
    event = read("fixture/events/nbr.txt")
    require(event.count(marker) == 1 and "GER = { country_event = { id = nbr.1 } }" in
            read("fixture/common/on_actions/nbr.txt"), "control event")
    controls = [s for s in event.splitlines() if "complete_special_project" in s]
    require(controls == ["FRA = { complete_special_project = sp:sp_air_radar }",
                         f"complete_special_project = sp:{refs[0]}", f"complete_special_project = sp:{refs[1]}",
                         "complete_special_project = sp:sp_air_radar"], "country controls")
    start = f"set_temp_variable = {{ nbs_x = sp:{refs[0]} }}"
    scan = event[event.index(start):event.index("nbc_list = yes")].strip()
    require(all(s in scan for s in ("start = 0 end = 100 value = nbs_id",
            "is_special_project_completed = var:nbs_x", "[?nbs_x.Owner.GetTag]",
            'var:nbs_x = { owner = { tag = ROOT } } } log = "NBS_HOME',
            "add_to_temp_variable = { nbs_x = 0.00001 }")) and "nbc_records" not in scan, "scan changed")

    archive = root/"early.zip"
    hashes["early.zip"] = sha256(archive.read_bytes()).hexdigest()
    with ZipFile(archive) as z:
        require(len(z.namelist()) == len(meta["files"]) and
                {f: sha256(z.read(f)).hexdigest() for f in z.namelist()} == meta["files"], "early archive")
        hook = z.read("common/on_actions/nbc_projects.txt").decode().strip()
        effects = z.read("common/scripted_effects/nbv_effects.txt").decode()
        require("on_project_completion" in hook and "add_to_array = { nbc_records = FROM }" in hook
                and "array = nbc_records value = nbc_project" in effects
                and "is_special_project_completed = var:nbc_project" in effects
                and "add_to_array = { nbc_projects = nbc_project }" in effects
                and "array = nbc_projects value = nbn_item" in effects and "nbs_x" not in effects, "hook path")
        require(all(b"idea_desc|nbr_static" not in z.read(f) for f in z.namelist()
                    if f.endswith((".txt", ".yml"))), "fixture token in payload")

    logs = {k: PREFIX.sub("", read(f"profile/logs/{k}.log")) for k in ("game", "error", "text", "system")}
    require("v"+result["version"] in logs["system"] and "Active Mod: NBV engine readout probe" in logs["system"]
            and "Active Mod: 国家修正统计" in logs["system"], "wrong game or mod")
    errors = logs["error"].splitlines() + logs["text"].splitlines()
    require(errors == ["incorrect checksum for DLC", "Invalid token for idea_desc"]
            and "idea_desc|nbr_static" in read("fixture/common/scripted_localisation/nbr.txt")
            and "nbr_static" not in read("fixture/common/ideas/nbr.txt"), "S2 diagnostics changed")
    lines = [s for s in logs["game"].splitlines() if s.startswith(("NBS_", "NBR_DONE_"))
             and not s.startswith("NBS_TECH ")]
    return dict(run="probe-s2", version=result["version"], marker=marker, refs=refs,
                summary=replay(lines, refs, marker), markers=lines, controls=controls, diagnostic_scan=scan,
                tested_on_action=hook, errors=errors, sha256=hashes, notes=[
                    "偏移从德国项目甲开始。未完成的项目丙没有命中。命中 96 的第二个雷达未通过 owner 条件，Owner.GetTag 却同样显示 GER。按法国完成雷达的对照脚本推定其归属，日志未直接打印 FRA。",
                    "early.zip 在项目完成时用 FROM 记下引用，刷新时按记录检查完成状态并去重。编号扫描只在测试事件中运行，起点用了已知项目名。两份结果相同，不能证明已补齐旧存档或所有国家的项目。",
                    "S2 保留了 DLC 校验报错和脚本本地化报错。测试文件仍引用 idea_desc|nbr_static，但 nbr_static 已移除。压缩包脚本未包含该表达式。本记录只核查早期诊断版。",
                ])


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--out", type=Path)
    group.add_argument("--replay", type=Path, help="Recheck retained markers only, without the source logs")
    args = parser.parse_args()
    if args.replay:
        record = json.loads(args.replay.read_bytes())
        summary = replay(record["markers"], record["refs"], record["marker"])
        require(summary == record["summary"], "recorded summary differs from the markers")
        print(json.dumps(summary))
    else:
        encoded = json.dumps(check(), indent=2, ensure_ascii=False) + "\n"
        if args.out:
            args.out.write_text(encoded, encoding="utf-8", newline="\n")
        else:
            print(encoded, end="")
