"""Build an isolated nine-step probe without launching HOI4 or editing any player files.

Use a fresh absolute --out path every time. --baseline runs the same sample and
events without a trace patch. Additional enabled mods are referenced in place.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import re
import subprocess
import sys
import uuid

TOOLS = Path(__file__).resolve().parents[2] / "nbv-national-buff/tools"
sys.dont_write_bytecode = True
sys.path.insert(0, str(TOOLS))
from trace_playset import _descriptor
from validate_mod import parse_script


GAME = Path("E:/Steam/steamapps/common/Hearts of Iron IV")
PATCH = "mod/nbv_trace_patch.mod"
SAMPLE = "mod/nbx_sample.mod"
METRICS = ("stability_factor", "nbx_prosperity")
EXPECTED = (
    ("nbx_green_law", METRICS[0]),
    ("nbx_green_law", METRICS[1]),
    ("nbx_counsellor_trait", METRICS[0]),
    ("nbx_policy_adjustment", METRICS[0]),
    ("nbx_policy_adjustment", METRICS[1]),
)
NAMES = {
    "nbx_green_law": "Trace law", "nbx_counsellor_trait": "Trace trait",
    "nbx_policy_adjustment": "Trace policy", "nbx_post_holder": "Trace minister",
    "nbx_custom_minister": "Test office", "nbx_custom_law": "Test legislation",
    "nbx_council": "Test council", "nbx_prosperity": "Test prosperity",
}
FILES = {
    "idea_tags": """idea_categories = {
    nbx_council = {
        slot = nbx_custom_law
        slot = nbx_custom_minister
        ledger = civilian
        cost = 0
    }
}
""",
    "ideas": """ideas = {
    nbx_custom_law = {
        law = yes
        nbx_green_law = {
            allowed = { always = no }
            modifier = { stability_factor = 0.17 nbx_prosperity = 0.123 }
        }
    }
    nbx_custom_minister = {
        nbx_post_holder = {
            allowed = { always = no }
            traits = { nbx_counsellor_trait }
        }
    }
}
""",
    "country_leader": """leader_traits = {
    nbx_counsellor_trait = {
        random = no
        stability_factor = 0.03
    }
}
""",
    "dynamic_modifiers": """nbx_policy_adjustment = {
    enable = { always = yes }
    stability_factor = nbx_policy_input
    nbx_prosperity = nbx_policy_input
}
""",
    "modifier_definitions": """nbx_prosperity = {
    color_type = good
    value_type = percentage
    precision = 2
    category = country
}
""",
    "synchronized_dynamic_tokens": "nbx_prosperity\n",
}

# These artificial state changes and forced cache updates belong ONLY in the
# test addon. The pending step deliberately leaves the engine cache untouched.
STEPS = (
    ("base", "set_variable = { nbx_policy_input = 0 }"),
    ("law", "add_ideas = nbx_green_law"),
    ("minister", "add_ideas = nbx_post_holder"),
    ("both", "set_variable = { nbx_policy_input = 0.07 } "
             "add_dynamic_modifier = { modifier = nbx_policy_adjustment } force_update_dynamic_modifier = yes"),
    ("equal", "remove_ideas = nbx_green_law set_variable = { nbx_policy_input = 0.24 } "
              "force_update_dynamic_modifier = yes"),
    ("pending", "set_variable = { nbx_policy_input = 0.31 }"),
    ("applied", "force_update_dynamic_modifier = yes"),
    ("dismiss", "remove_ideas = nbx_post_holder"),
    ("end", "remove_dynamic_modifier = { modifier = nbx_policy_adjustment } force_update_dynamic_modifier = yes"),
)


def put(path, text, bom=False):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(text.encode("utf-8-sig" if bom else "utf-8"))


def json_text(data):
    return json.dumps(data, indent=2, ensure_ascii=False) + "\n"


def original_playset(user_dir, playset):
    if not user_dir:
        if playset:
            raise ValueError("--playset requires --user-dir")
        return [], {}
    user_dir = user_dir.resolve()
    config = json.loads((playset or user_dir / "dlc_load.json").read_text(encoding="utf-8-sig"))
    disabled = config.get("disabled_dlcs", [])
    if not isinstance(config.get("enabled_mods"), list) or not isinstance(disabled, list):
        raise ValueError("Expected enabled_mods and disabled_dlcs arrays")
    registrations = {}
    seen = {SAMPLE.casefold(), PATCH.casefold()}
    for name in config["enabled_mods"]:
        name = name.replace("\\", "/")
        if (not re.fullmatch(r"mod/[^/:]+\.mod", name, re.I) or name.casefold() in seen):
            raise ValueError(f"Invalid, reserved or duplicate mod registration {name}")
        source = (user_dir / name).resolve(strict=True)
        if user_dir not in source.parents:
            raise ValueError(f"Registration outside requested profile {name}")
        info = _descriptor(source)
        root = Path(info.get("path", ""))
        if not root.is_absolute() or not root.is_dir() or (root / "nbv-trace-manifest.json").exists():
            raise ValueError(f"Expected an existing absolute path without an old trace patch in {name}")
        seen.add(name.casefold())
        registrations[name] = source.read_bytes()
    return disabled, registrations


def select_rows(patch):
    manifest = json.loads((patch / "nbv-trace-manifest.json").read_text(encoding="utf-8-sig"))
    rows = []
    for source_id, key in EXPECTED:
        row, = [r for r in manifest["rows"] if r["source_id"] == source_id and r["key"] == key]
        if not re.fullmatch(r"nbv_trace_[a-z0-9_]+", row["mirror"]):
            raise ValueError(f"Invalid mirror for {source_id}")
        rows.append(row)
    tips = {m["key"]: m["tip"] for m in manifest["metrics"] if m["key"] in METRICS}
    functions = [r["function"] for r in rows] + list(tips.values())
    if (len({r["mirror"] for r in rows}) != len(rows) or set(tips) != set(METRICS)
            or any(not re.fullmatch(r"[A-Za-z0-9_]+", fn) for fn in functions)):
        raise ValueError("Missing or ambiguous sample bindings")
    return rows, tips


def write_events(addon, run_id, rows, tips):
    lines = ["nbx_experiment = {"]
    for phase, effect in STEPS:
        lines.append("    " + effect)
        fields = ["input=[?nbx_policy_input|3]"] + [k + "=[?modifier@" + k + "|3]" for k in METRICS]
        fields.extend(f"m{i}=[?modifier@{row['mirror']}|3]" for i, row in enumerate(rows))
        lines.append(f'    log = "NBV_TRACE_VALUES {phase} {" ".join(fields)} END_VALUES"')
        for i, row in enumerate(rows):
            lines.append(f'    log = "NBV_TRACE_LINE {phase} m{i} [{row["function"]}] END_LINE"')
        for key, fn in tips.items():
            lines.append(f'    log = "NBV_TRACE_TIP {phase} {key} [{fn}] END_TIP"')
    lines += [f'    log = "NBV_TRACE_PROBE_DONE run={run_id}"', "}", ""]
    files = {
        "common/scripted_effects/nbx_experiment.txt": "\n".join(lines),
        "common/on_actions/zz_nbx.txt":
            "on_actions = { on_startup = { effect = { GER = { country_event = { id = nbx_probe.1 } } } } }\n",
        "events/nbx.txt": "add_namespace = nbx_probe\ncountry_event = { id = nbx_probe.1 hidden = yes "
                          "is_triggered_only = yes immediate = { nbx_experiment = yes } }\n",
    }
    for path, text in files.items():
        parse_script(text, path)
        put(addon / path, text)


def prepare(out, game, user_dir=None, playset=None, baseline=False, showcase=False):
    if not out.is_absolute() or out.exists():
        raise ValueError("--out must be a new absolute directory")
    out, game = out.resolve(), game.resolve()
    if not (game / "common").is_dir() or '"' in str(out):
        raise ValueError("Check --game-root and --out paths")
    if game in out.parents or (user_dir and user_dir.resolve() in out.parents):
        raise ValueError("Keep the isolated workspace outside game and player data")
    disabled, registrations = original_playset(user_dir, playset)
    out.mkdir(parents=True, exist_ok=False)
    profile, addon, patch = out / "profile", out / "sample", out / "patch"
    (profile / "mod").mkdir(parents=True)
    for name, data in registrations.items():
        (profile / name).write_bytes(data)
    for folder, text in FILES.items():
        put(addon / "common" / folder / "nbx_sample.txt", text)
    for lang in ("english", "simp_chinese"):
        put(addon / "localisation" / lang / f"nbx_l_{lang}.yml",
            f"l_{lang}:\n" + "".join(f' {key}:0 "{value}"\n' for key, value in NAMES.items()), bom=True)
    descriptor = 'name="NBV trace sample"\nsupported_version="1.20.2.*"\n'
    put(addon / "descriptor.mod", descriptor)
    put(profile / SAMPLE, descriptor + f'path="{addon.as_posix()}"\n')
    config = dict(disabled_dlcs=disabled, enabled_mods=[*registrations, SAMPLE])
    put(profile / "dlc_load.json", json_text(config))
    rows, tips = [], {}
    if not baseline:
        selection = ["--limit", "256"] if showcase else ["--keys", ",".join(METRICS), "--limit", "160"]
        subprocess.run([sys.executable, "-B", "-X", "utf8", str(TOOLS / "build_trace_patch.py"),
                        "--game-root", str(game), "--user-dir", str(profile), "--output", str(patch),
                        *selection, "--focus", "nbx_"], check=True)
        rows, tips = select_rows(patch)
        desc = (patch / "descriptor.mod").read_text(encoding="utf-8-sig").rstrip()
        if "path" in _descriptor(patch / "descriptor.mod"):
            raise ValueError("Unexpected path in generated descriptor")
        put(profile / PATCH, desc + f'\npath="{patch.as_posix()}"\n')
        config["enabled_mods"].append(PATCH)
        put(profile / "dlc_load.json", json_text(config))
    run_id = uuid.uuid4().hex
    write_events(addon, run_id, rows, tips)
    language = "simp_chinese" if showcase else "english"
    put(profile / "settings.txt", f'language="l_{language}"\n' + 'graphics={ size={ x=1280 y=720 } '
        'min_gui={ x=1280 y=720 } gui_scale=1.000000 fullScreen=no borderless=no shadows=no '
        'multi_sampling=0 maxanisotropy=4 gamma=50.000000 vsync=yes }\nmaster_volume=0.000000\n'
        'autosave="NEVER"\nautosave_tocloud=no\nsave_career_to_cloud=no\nhints=no\n')
    meta = dict(run_id=run_id, profile=str(profile), baseline=baseline, showcase=showcase,
                sample_rows=rows, tips=tips, enabled_mods=config["enabled_mods"], disabled_dlcs=disabled)
    put(out / "prepared.json", json_text(meta))
    print(json_text(dict(profile=str(profile), baseline=baseline, mods=len(config["enabled_mods"]),
                         marker="NBV_TRACE_PROBE_DONE", run_id=run_id)))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", required=True, type=Path)
    parser.add_argument("--game-root", dest="game", type=Path, default=GAME)
    parser.add_argument("--user-dir", type=Path)
    parser.add_argument("--playset", type=Path)
    parser.add_argument("--baseline", action="store_true")
    parser.add_argument("--showcase", action="store_true", help="Use the Chinese UI and default discovery, prioritising sample rows")
    prepare(**vars(parser.parse_args()))
