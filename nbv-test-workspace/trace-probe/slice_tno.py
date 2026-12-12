"""Local fallback only. Test two TNO definitions in vanilla, never the full TNO mod."""
import argparse
import hashlib
import json
from pathlib import Path
import re
import sys
import uuid

sys.dont_write_bytecode = True
import overhaul as probe
import build_trace_patch as patcher
from trace_playset import _descriptor
from validate_mod import TOKEN, parse_script


OUT = Path(__file__).resolve().parent / "runs/tno-slice"
SCOPE = "Vanilla plus two extracted TNO definitions only. Full TNO is NOT loaded."
CUSTOM = {
    "economic": ("annual_gdp_growth_factor", "poverty_monthly_rate",
                 "consumer_goods_production_factor", "consumer_goods_use_modifier"),
    "socdev": ("admin_efficiency_monthly_rate", "industrial_expertise_monthly_rate",
               "agriculture_monthly_rate"),
}


def extract(root):
    evidence = {}

    def take(relative, name, label=False):
        raw = (root / relative).read_bytes()
        text = raw.decode("utf-8-sig")
        pattern = r"(?m)^[ \t]*" + re.escape(name)
        pattern += r':\d*[ \t]*"[^"$\\\[\]\r\n]*"' if label else r"[ \t]*=[ \t]*(?=\{)"
        found = list(re.finditer(pattern, text))
        if len(found) != 1:
            raise ValueError(f"Expected one static entry {name} in {relative}")
        start, end = found[0].span()
        if not label:
            depth = 0
            for t in TOKEN.finditer(text, end):
                if t.lastgroup == "brace":
                    depth += 1 if t.group() == "{" else -1
                    if not depth:
                        end = t.end()
                        break
            if depth:
                raise ValueError(f"Unclosed {name} block")
        chunk = text[start:end]
        if not label:
            entry, = parse_script(chunk, relative)
            if entry.key != name or not isinstance(entry.value, list):
                raise ValueError(f"Invalid {name} block")
        evidence[("label:" if label else "block:") + name] = dict(
            file=relative, line=1 + text.count("\n", 0, start),
            file_sha256=hashlib.sha256(raw).hexdigest(),
            excerpt_sha256=hashlib.sha256(chunk.encode()).hexdigest())
        return chunk

    idea = take("common/ideas/TNO_Belize.txt", probe.IDEA)
    trade = take("common/dynamic_modifiers/TNO_laws_dynamic_modifiers.txt", probe.TRADE)
    keys = [k for group in CUSTOM.values() for k in group]
    definitions = [take(f"common/modifier_definitions/TNO_{group}_modifiers_definition.txt", key)
                   for group, names in CUSTOM.items() for key in names]
    labels = [take(f"localisation/english/TNO_{file}_l_english.yml", key, True)
              for file, key in [("Belize", probe.IDEA), ("SG_Politics", probe.TRADE)]
              + [("Modifiers", k) for k in keys]]
    inputs = [n.value for n in parse_script(trade)[0].value if isinstance(n.value, str)
              and re.fullmatch("tno_trade_laws_[a-z_]+", n.value)]
    if probe.DRIVER not in inputs:
        raise ValueError("Unexpected trade driver")
    return {
        "common/ideas/nbv_slice.txt": "ideas = {\n country = {\n" + idea + "\n }\n}\n",
        "common/dynamic_modifiers/nbv_slice.txt": trade + "\n",
        "common/modifier_definitions/nbv_slice.txt": "\n".join(definitions) + "\n",
        "common/synchronized_dynamic_tokens/nbv_slice.txt": "\n".join(keys) + "\n",
        "localisation/english/nbv_slice_l_english.yml": "\ufeffl_english:\n" + "\n".join(labels) + "\n",
    }, evidence, inputs


def prepare():
    registration = _descriptor(probe.DAILY / f'mod/ugc_{probe.IDS["tno"]}.mod')
    root = Path(registration["path"]).resolve(strict=True)
    if root.name != probe.IDS["tno"] or registration.get("remote_file_id") != root.name:
        raise ValueError("Expected the local TNO Workshop registration")
    files, evidence, inputs = extract(root)
    sample, addon, profile, patch = (OUT / name for name in ("sample", "addon", "profile", "patch"))
    OUT.mkdir(parents=True, exist_ok=False)
    for rel, text in files.items():
        probe.write(sample / rel, text)
    enabled = ["mod/nbv_tno_slice.mod", "mod/nbv_trace_overhaul.mod"]
    for folder, title, entry in [(sample, "TNO two-definition excerpt only", enabled[0]),
                                 (addon, "NBV isolated excerpt event", enabled[1])]:
        desc = f'name="{title}"\nsupported_version="1.20.*"\n'
        probe.write(folder / "descriptor.mod", desc)
        probe.write(profile / entry, desc + f'path="{folder.as_posix()}"\n')
    playset = profile / "dlc_load.json"
    config = dict(enabled_mods=enabled, disabled_dlcs=[])
    probe.write(playset, json.dumps(config))
    keys = [k for values in probe.SAMPLES["tno"].values() for k in values]
    manifest = patcher.build(probe.GAME, profile, playset, patch, keys, 3, (probe.IDEA, probe.TRADE))
    rows = probe.select_rows(manifest, "tno")
    run = uuid.uuid4().hex
    events = probe.event_text("tno", rows, run)
    init = "\n".join("    set_variable = { " + var + " = 0 }" for var in inputs)
    on_start = ("on_actions = { on_startup = { effect = { GER = {\n" + init +
                "\n    country_event = { id = nbv_trace_overhaul.1 }\n} } } }\n")
    for rel, text in [("events/nbv_trace_overhaul.txt", events),
                      ("common/on_actions/zzz_nbv_trace_overhaul.txt", on_start)]:
        parse_script(text, rel)
        probe.write(addon / rel, text)
    enabled.insert(1, "mod/nbv_trace_patch.mod")
    desc = (patch / "descriptor.mod").read_text(encoding="utf-8-sig")
    probe.write(profile / enabled[1], desc.rstrip() + f'\npath="{patch.as_posix()}"\n')
    playset.write_text(json.dumps(config), encoding="utf-8")
    probe.write(profile / "settings.txt", 'language="l_english"\ngraphics={ size={ x=1366 y=768 } '
                'fullScreen=no borderless=no shadows=no vsync=yes }\nmaster_volume=0.000000\n'
                'autosave="NEVER"\nautosave_tocloud=no\nsave_career_to_cloud=no\nhints=no\n')
    patcher.verify(probe.GAME, profile, playset, patch)
    meta = dict(scope=SCOPE, full_tno=False, run=run, mod="tno", profile=str(profile), marker=probe.DONE,
                tag="GER", enabled=enabled, extracted_from=root.name, excerpts=evidence, initialized_zero=inputs,
                rows=rows, registration_sha256=probe.digest(profile / enabled[0]),
                manifest_sha256=probe.digest(patch / patcher.MANIFEST))
    probe.write(OUT / "prepared.json", json.dumps(meta, indent=2))
    return dict(scope=SCOPE, profile=str(profile), marker=probe.DONE, run=run, rows=len(rows))


def check():
    if probe.load(OUT / "prepared.json").get("full_tno") is not False:
        raise ValueError("Unexpected sample metadata")
    data = dict(probe.check(OUT, "tno"), scope=SCOPE, full_tno=False, mod="tno-excerpt-only")
    if not (OUT / "checks.json").exists():
        probe.write(OUT / "checks.json", json.dumps(data, indent=2, ensure_ascii=False))
    return data


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true")
    parser.add_argument("--name", default=OUT.name, help="New local run directory starting with tno-slice")
    args = parser.parse_args()
    if not re.fullmatch(r"tno-slice[a-zA-Z0-9_-]*", args.name):
        parser.error("Use tno-slice followed by letters, digits, underscores or dashes")
    OUT = OUT.with_name(args.name)
    if OUT.resolve() != OUT:
        raise ValueError("Output must stay inside the local ignored runs directory.")
    result = check() if args.check else prepare()
    print(json.dumps(result, indent=2))
    if args.check and not result["passed"]:
        raise SystemExit(1)
