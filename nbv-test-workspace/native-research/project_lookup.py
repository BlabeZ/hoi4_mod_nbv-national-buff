"""Read-only project scope audit for the verified HOI4 build. No launch or payload generation."""
import argparse
from collections import Counter
from functools import lru_cache
from hashlib import sha256
import json
from pathlib import Path
import re
import sys

from engine import BUILD, Image, require
from object_routes import branch_candidates, variable_tables


def content(game):
    """Count literal output paths. No source names are stored as player data."""
    sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "nbv-national-buff/tools"))
    try:
        from validate_mod import children, parse_script, walk
    finally:
        sys.path.pop(0)
    common = game / "common"
    docs = game / "documentation"

    def read(path):
        return path.read_text(encoding="utf-8-sig")

    def section(filename, title):
        return read(docs / (filename + "_documentation.md")).split("\n## " + title + "\n", 1)[1].split("\n## ", 1)[0]

    def names(scope):
        return re.findall(r"^### (\w+)$", section("dynamic_variables", "Dynamic variables for scope " + scope), re.M)

    scope = names("special_project")
    require(scope == ["facility_province_id", "facility_state", "scientist"], "project variables changed")
    loc = section("loc_objects", "SpecialProject")
    require("**Owner**" in loc and "**GetName**" in loc, "project localization")
    condition = section("triggers", "is_special_project_completed")
    effect = section("effects", "complete_special_project")
    for cmd, body in (("is_special_project_completed", condition), ("complete_special_project", effect)):
        require(all(cmd + " = " + s in body for s in ("sp:my_project", "var:my_project_var", "PREV")),
                "project scope syntax " + cmd)
    require("facility state and scientist effects are NOT applied" in effect, "project completion caveat")
    on_action = read(common / "on_actions/12_wuw_on_actions.txt")
    require("on_project_completion =" in on_action and "ROOT Tag FROM Project" in on_action, "on-action")
    folder = common / "special_projects/projects"
    require("FROM.owner =" in read(folder / "documentation.md"), "owner scope example")
    tally, output_keys, by_file = Counter(), Counter(), {}
    for file in sorted(folder.glob("*.txt")):
        projects = parse_script(read(file), file.name)
        by_file[file.name] = len(projects)
        for entry in projects:
            require(entry.key.startswith("sp_") and isinstance(entry.value, list), file.name)
            output, = children(entry.value, "project_output")
            output_keys.update({s.key for s in output.value})
            assignments = [s for s in walk(output.value) if s.key == "set_technology"]
            tally["definitions"] += 1
            tally["explicit_set_technology_in_output"] += bool(assignments)
            tally["no_explicit_set_technology_in_output"] += not assignments
    dynamic = {s: sorted(n for n in names(s) if re.search(r"(?:^|_)projects?(?:_|$)", n)
                         or n in {"technology", "researched_techs"})
               for s in ("country", "global")}
    return dict(documented_project_variables=scope, documented_country_global_matches=dynamic,
                promotions=["Owner"], properties=["GetName"],
                on_action="on_project_completion", on_action_scopes={"ROOT": "country", "FROM": "project"},
                by_file=by_file, totals=dict(tally), projects_by_output_block=dict(sorted(output_keys.items())),
                limits="Loose vanilla files, including conditional branches, excluding prototype rewards "
                       "and indirect scripted effects. Direct completions without facilities do not "
                       "reproduce facility state and scientist effects.")


def audit(game):
    im = Image(game / "hoi4.exe")
    require(sha256(im.b).hexdigest() == BUILD, "Rebuild the project routes for this executable")
    report = dict(executable_sha256=BUILD, content=content(game),
                  addressing="RVAs, with preferred absolute addresses in objdump operands")

    @lru_cache(None)
    def code(fn):
        return dict(im.disasm(fn))

    def instruction(pc):
        return code(im.owner(pc) or pc)[pc]

    def verify(entries):
        result = {}
        for pc, fragment in entries.items():
            op = instruction(pc)
            if isinstance(fragment, int):
                require(re.fullmatch(rf"(?:call|jmp|je|jne)\s+{im.base + fragment:#x}", op), hex(pc))
            else:
                require(fragment in op, hex(pc) + " " + op)
            result[hex(pc)] = " ".join(op.split())
        return result

    def literal(pc):
        return im.string(int(instruction(pc).split("# ")[1], 16) - im.base)

    def table(vt, prefix, slots):
        cls = im.typename(vt)
        require(cls.startswith(".?AV" + prefix) and cls.endswith("@NProject@@"), cls)
        require(all(im.ptr(vt+8*i) == fn for i, fn in slots.items()), cls + " slots")
        return dict(type=cls, slots={str(i): hex(fn) for i, fn in slots.items()})

    report["tables"] = {
        "0x284c6f0": table(0x284c6f0, "CIsProjectCompletedTrigger@", {22: 0x4c09d0}),
        "0x2848478": table(0x2848478, "CCompleteProjectEffect@", {7: 0x4b4970, 13: 0x4b23e0}),
        "0x2a0bcf0": table(0x2a0bcf0, "CProject@", {8: 0x106eef0}),
        "0x2a4df48": table(0x2a4df48, "CProjectPool@", {4: 0x15262b0, 8: 0x1526040}),
    }
    literals = {0x58f7df: "sp:", 0x4b4b5a: "EFFECT_COMPLETE_SPECIAL_PROJECT",
                0x1ad58c5: "on_project_completion_", 0x1ad59c6: "on_project_completion",
                0x1ad3cfb: "facility_state", 0x1ad3e7d: "facility_province_id", 0x1ad3fe3: "scientist"}
    require(all(literal(p) == s for p, s in literals.items()), "project literals")
    report["literals"] = {hex(p): s for p, s in literals.items()}
    report["routes"] = {
        "country_pool_new_instance": verify({
            0x1526b8c: "# 0x1433ee030", 0x1526b93: "[rsi+0x8]", 0x1526b96: 0x4b5880,
            0x1526b9b: "[rax+0x50]", 0x1526b9f: "[rax+0x5c]", 0x1526bba: "[rdi+0x770]",
            0x1526bd0: 0x1524d80, 0x1524d85: "[rsp+0x20],r9", 0x1524da6: "edi,edx",
            0x1524e21: "[rax+0x18]", 0x1524e26: 0x1525048, 0x1524f00: "[r8+0x18],eax",
            0x1524f04: 0x1524fec, 0x1524ff2: 0x1070a70, 0x1525003: "r8d,edi",
            0x1525009: 0x106bb00, 0x106bb47: "# 0x142a0bcf0", 0x106bb51: "[rcx+0x1c],r8d",
            0x1525026: "[rbp+0x58]", 0x152502a: "[rbx+0x8]", 0x152502d: "inc    eax",
            0x152502f: "[rbx+0x8],eax", 0x1525032: "0x56", 0x1525039: "[rbp-0x3c],eax",
            0x1525043: 0x228db50, 0x1525054: 0x1524e10}),
        "additional_instance_registration": verify({
            0x1526049: 0x1526070, 0x152622a: "[rax+0x18]", 0x152623c: 0x1524460,
            0x1526241: "[r15+0x778]", 0x1526248: "inc    ecx", 0x152624a: "[r15+0x778],ecx",
            0x1526251: "0x56", 0x1526271: 0x228db50}),
        "sp_name_to_current_country_object": verify({
            0x58f847: 0x246f60, 0x58f84e: "[rdi+0x38],eax", 0x58d9c1: "[rdi+0x38],0x4c17",
            0x58d9ce: 0xc0b990, 0x58d9d3: "[rax+0xfa8]", 0x58d9da: "[rdi+0x38]",
            0x58d9dd: "[rcx+0x18]", 0x58d9e1: 0x15259b0, 0x1525a43: "0x1c0",
            0x1525a4a: "[r9+0x10]", 0x58d9eb: "[rax+0xc]", 0x58d9ef: "r14,0x1c"}),
        "scope_to_reference": verify({0x58cc30: "[rax+0xc]", 0x58cc33: "rax,0x1c"}),
        "reference_to_project": verify({
            0x58cf59: "0xfffffffff0000000", 0x58cf79: "rax,0x10000000", 0x58cf85: 0x58d250,
            0x58d250: "0x56", 0x58d259: "eax,0xfffffff", 0x58d265: 0x228e760, 0x58d27c: 0x583f40}),
        "owner_promotion": verify({
            0x1521eee: 0x57e200, 0x1521eff: 0x57e200, 0x1521f04: "[rax+0x1c]",
            0x1521f14: 0x1522f48, 0x1522f4e: 0x583010}),
        "is_special_project_completed": verify({
            0x4c09db: 0x58d6c0, 0x58d6dc: 0x58d7a0, 0x58d6f9: 0x58cf30, 0x58d703: 0x57e200,
            0x4c09e0: "test   rax,rax", 0x4c09e9: "ret", 0x4c09f1: 0x106f350,
            0x106f350: "[rcx+0x28]", 0x106f354: 0x1ad23d0, 0x1ad23d4: "[rcx+0x10]",
            0x1ad23da: "[rcx+0xe8]", 0x1ad23e1: "[rcx+0x8],rax"}),
        "preview": verify({
            0x4b49ac: 0x58d6c0, 0x4b49c0: 0x106eb30, 0x4b4be4: "[rsi+0x2c8]",
            0x4b4beb: 0x4b4d29, 0x4b4bf4: 0x4b4d29, 0x4b4c68: 0x1501060}),
        "execution_and_guarded_completion_dispatch": verify({
            0x4b2417: 0x58d6c0, 0x4b24ed: 0x106f350, 0x4b29e4: 0x106e400, 0x4b2b57: 0x106e400,
            0x106e41c: 0x1ad0b10, 0x106e439: 0x106fa20, 0x106fa3f: 0x106fe93,
            0x106fe05: "[rbp+0x1c]", 0x106fe0b: 0x1ad5680, 0x1ad583d: "[rax+0xa39]",
            0x1ad5844: 0x1ad5a60, 0x1ad587b: 0x1ad4f60, 0x1ad4f73: 0x583f40,
            0x1ad4f78: "[rbx+0x1c]", 0x1ad4f91: 0x583010, 0x1ad5983: 0xacecf0, 0x1ad5a01: 0xacecf0})
    }
    callbacks = variable_tables(im)
    targets = {0x58d6c0, 0x57e200, 0x106f350, 0x1ad23d0, 0x15259b0, 0x4b5880, 0x106eb30}
    direct = {}
    for v, fn in sorted(callbacks.items()):
        end = im.funcs.get(fn)
        if end is None:
            require(fn == 0x20c0c0 and instruction(0x20c109) == "ret", "review callback boundary")
            end = 0x20c10a
        for pc, dst in branch_candidates(im, targets, fn, end):
            if not re.fullmatch(rf"(?:call|jmp)\s+{im.base+dst:#x}", code(fn).get(pc, "")):
                continue
            require("CreateDynamicVariables@NProject" in im.typename(v), "additional project callback")
            direct[hex(pc)] = hex(dst)
    require(len(direct) == 3, "missing or new project callbacks")
    report["variable_calls"] = dict(tables=len(callbacks), unique_entries=len(set(callbacks.values())),
                                    targets=sorted(map(hex, targets)), direct=direct)
    report["fixed_point_observations"] = verify({
        0x1ad44ec: 0x57e200, 0x1ad450f: "0x186a0", 0x1ad4519: "[rbx],rcx"})
    report["limits"] = [
        "The compiled scope selects a country pool for sp:name, while typed references resolve individual "
        "project instances. The completed predicate tests that object's state. Verify owner separately.",
        "New instances receive incrementing identifiers. Existing or later restored objects can have gaps. "
        "Neither a country interval nor a stable ordering of projects is guaranteed.",
        "This is a version-specific static check of selected routes, direct calls and near jumps. "
        "It does not cover all indirect or inlined paths, runtime availability, save migration, or multiplayer."
    ]
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("game", type=Path)
    parser.add_argument("--out", type=Path)
    args = parser.parse_args()
    encoded = json.dumps(audit(args.game), indent=2, ensure_ascii=False) + "\n"
    if args.out:
        args.out.write_text(encoded, encoding="utf-8", newline="\n")
    else:
        print(encoded, end="")
