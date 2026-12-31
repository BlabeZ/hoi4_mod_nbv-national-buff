"""Local single-player edition. Read the exact installed Workshop item as data.

The verified result supplies the runtime and rules to build_integrated.py.
No installer, process access, Steam call, signature generation, network access
or changes to the game or Workshop tree.
"""
import argparse
from hashlib import sha256
import json
from pathlib import Path
import subprocess

import build_current as base
from check_achievement_rules import verify_rules
import live_image as image
from live_image import require
from release_target import VERSION, REVISION, digest, inventory

WORKSHOP_ID = "3854830857"
FOLDER = f"NBV-Native-{base.RELEASE}-AE-dev"
RULE_MOD = "nbv-vanilla-achievements"
RULE_PATH = "common/achievements.txt"
RULE_FILE = f"mod/{RULE_MOD}/{RULE_PATH}"
DESCRIPTOR = "f5040131698e0cf27d4ec41a512e3ba3f7213768903ae718f100c64fd4baf310"
RULES = "a487f76b6f69bd0692a86635d88d571eb3c1b0ea1b1f5c06909acd55c3182c4c"
ORIGINAL_RULES = "6afec89646db3b4d7811f93d1a8135f4bac62a26e6348abadd80ee798f3eae2f"
PROGRAM = "221b995be2ba5129c3417e2a5256cb6084a1e48fc521bcb95a07dfd02f591940"


def checked_file(path, expected):
    require(not any(p.is_symlink() or p.is_junction() for p in (path, *path.parents)),
            f"Redirected input: {path.name}")
    require(path.is_file(), f"Missing input: {path.name}")
    data = path.read_bytes()
    require(sha256(data).hexdigest() == expected, f"Unexpected input: {path.name}")
    return data


def compose(source):
    # The historical 0.7 input has since been identified as this Workshop EXE.
    # Accept only that complete, pinned file. Never run a Workshop installer.
    require(len(source) == image.ORIGINAL_SIZE and sha256(source).hexdigest() == image.ORIGINAL,
            "Expected the exact Achievement Enabler 1.0 program for this release")
    blocks = image.layout_parts(*base.assemble(), extra_space=base.EXTRA_SPACE)
    program = image.apply_layout(source, blocks)
    require(sha256(program).hexdigest() == PROGRAM, "Unexpected combined build")
    return program


def plan(rules):
    require(sha256(rules).hexdigest() == RULES, "Wrong vanilla achievement file")
    files = base.player_files()
    require(f"mod/{base.MOD}/{RULE_PATH}" not in files, "Statistics must not own vanilla rules")
    descriptor = ('name="国家修正统计 · 原版成就（仅单人）"\n'
                  f'version="{base.RELEASE}"\nsupported_version="{VERSION}"\ntags={{ "Gameplay" }}\n')
    files[f"mod/{RULE_MOD}/descriptor.mod"] = descriptor.encode()
    files[f"mod/{RULE_MOD}.mod"] = (descriptor + f'path="mod/{RULE_MOD}"\n').encode()
    files[RULE_FILE] = rules
    notes = (base.HERE / "AE-INSTALL.md").read_text(encoding="utf8")
    files["README.txt"] = notes.replace("{RELEASE}", base.RELEASE).replace("\n", "\r\n").encode("utf-8-sig")
    return base.file_plan(files, image.ORIGINAL, PROGRAM, edition="single-player-ae",
                          workshop_id=WORKSHOP_ID, rules_sha256=RULES, base_program=base.PROGRAM,
                          verification="external", vanilla_order=[RULE_MOD, base.MOD])


def verify(folder):
    # The Workshop is not needed to re-verify the package. The comparison is
    # against pinned rules and regenerated files, never the package's own claims.
    rules = checked_file(folder / RULE_FILE, RULES)
    return base.verify_tree(folder, plan(rules))


def build(game, workshop_item, root=base.OUTPUT):
    require(workshop_item.name == WORKSHOP_ID, "Use the installed Workshop item directory")
    settings = json.loads((game / "launcher-settings.json").read_bytes())
    require(settings["rawVersion"] == VERSION and (game / "hoi4_rev.txt").read_text().strip() == REVISION,
            "Game release mismatch")
    inventory(game)
    for source in (game, workshop_item):
        require(not root.resolve().is_relative_to(source.resolve()), "Build outside both inputs")
    inputs = {workshop_item / "descriptor.mod": DESCRIPTOR, workshop_item / "hoi4.exe": image.ORIGINAL,
              workshop_item / RULE_PATH: RULES, game / RULE_PATH: ORIGINAL_RULES}
    data = {path: checked_file(path, pin) for path, pin in inputs.items()}
    rules = data[workshop_item / RULE_PATH]
    checks = verify_rules(data[game / RULE_PATH], rules)
    program = compose(data[workshop_item / "hoi4.exe"])

    def check_sources():
        require(all(digest(path) == pin for path, pin in inputs.items()), "Input changed during build")

    report = base.stage_build(root, FOLDER, program, plan(rules), check_sources)
    return dict(report, rules=checks, rules_bytes=len(rules))


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    args = p.add_mutually_exclusive_group(required=True)
    args.add_argument("--build", type=Path, nargs=2, metavar=("GAME", "WORKSHOP_ITEM"))
    args.add_argument("--verify", action="store_true")
    opts = p.parse_args()
    try:
        report = verify(base.OUTPUT / FOLDER) if opts.verify else build(*opts.build)
        print(json.dumps(report, indent=2))
    except (ValueError, KeyError, OSError, subprocess.CalledProcessError) as exc:
        p.error(str(exc))
