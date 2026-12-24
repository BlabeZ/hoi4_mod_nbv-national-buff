"""Read-only, build-specific checks of arrays, trigger variables and script collections.

python -B roster_lookup.py "E:/Steam/steamapps/common/Hearts of Iron IV" --out evidence/roster_lookup.json
"""
import argparse
from collections import Counter, defaultdict
from hashlib import sha256
import json
from pathlib import Path
import re
import struct
import subprocess

from active_lookup import unwind_groups
from engine import BUILD, Image, variables, require
from object_routes import variable_tables, branch_candidates
from routes import pointers, slot


def arrays(im, game, callbacks, groups):
    text = (game / "documentation/dynamic_variables_documentation.md").read_text("utf-8-sig")
    section = text.split("## Dynamic variables for scope country\n")[1].split("\n## ")[0]
    docs = dict(re.findall(r"(?ms)^### (\w+)\n\* description: (.*?)(?=^### [a-z0-9_]+\n\* description:|\Z)", section))
    named = variables(im)
    auto = {k for k, body in docs.items() if "Auto generated using the trigger with same name" in body}
    other = docs.keys() - named.keys() - auto
    prefixes = ("ai_strategy_", "ai_attitude_", "total_constructed_", "total_equipment_produced_")
    families = {p: sum(k.startswith(p) for k in other) for p in prefixes}
    require(len(docs) == len(named) + len(auto) + sum(families.values()) == 265 and len(auto) == 72,
            "review country variable families")
    late = {f"late_{i}": fn for i, (vt, fn) in enumerate(callbacks.items())
            if "DoSecondPathInit@NCountryGameVariableInitialization" in im.typename(vt)}
    entries = {**named, **late}
    require(len(entries) == 112, "unexpected number of country registrations")
    # All these callbacks are in one small code range for this build.
    start, end = min(entries.values()), max(im.funcs[f] for f in entries.values())
    code = defaultdict(dict)
    cmd = ["objdump", "-d", "-M", "intel", "--no-show-raw-insn",
           f"--start-address={im.base+start}", f"--stop-address={im.base+end}", str(im.path)]
    for line in subprocess.check_output(cmd, encoding="utf-8", errors="replace").splitlines():
        match = re.match(r"\s*([0-9a-f]+):\s+(.+)", line)
        if match:
            pc = int(match[1], 16) - im.base
            fn = im.owner(pc)
            code[groups.get(fn, fn)][pc] = " ".join(match[2].split())
    require(all(fn in code[fn] for fn in entries.values()), "missing function start")
    indexed, forwarded = {}, {}
    for key, fn in entries.items():
        # The first R9 use is important. Later instructions can reuse R9 as scratch.
        first = next(((pc, op) for pc, op in code[fn].items() if re.search(r"\br9[bwd]?\b", op)), None)
        if not first or not first[1].endswith("DWORD PTR [r9]"):
            continue
        reg = first[1].split()[1].split(",")[0]
        reg = {"rdi": "edi", "rsi": "esi"}.get(reg, reg)
        compare = [pc for pc, op in code[fn].items() if op == f"cmp {reg},0xffffffff"]
        if not compare:
            forwarded[key] = hex(first[0])
            continue
        indexed[key] = dict(callback=hex(fn), index_read=hex(first[0]), count_branch=hex(compare[0]))
    require(len(indexed) == 20 and set(forwarded) == {"num_equipment"}, "review indexed callbacks")
    require(code[named["num_equipment"]][0x159AD9D] == "call 0x141590610", "forwarded equipment index")
    first_r9 = next((p, op) for p, op in im.disasm(0x1590610) if re.search(r"\br9[bwd]?\b", op))
    require(first_r9 == (0x159064D, "xor    r9d,r9d"), "review equipment callback")
    # Native role keys passed to the shared helper come from literals, not a script parameter.
    fixed = {}
    for key, at in [("political_advisor", 0x1597F76), ("high_command", 0x1598086)]:
        body = code[named[key]]
        require(im.string(int(body[at].split("# ")[1], 16) - im.base) == key, "role key")
        require("call 0x1415972a0" in body.values() and "call 0x14058c970" in body.values(), "role path")
        fixed[key] = hex(at)
    return dict(documented=len(docs), explicit=len(named), trigger_generated=len(auto),
                other_name_families=families, late_callbacks=list(map(hex, late.values())),
                indexed=indexed, index_read_without_count_test=forwarded,
                equipment_helper_first_r9_use=hex(first_r9[0]),
                indexed_without_array_in_description=sorted(k for k in indexed if "array" not in docs[k]),
                fixed_role_key_sites=fixed)


def trigger_variables(im, callbacks, game):
    # Find the three country wrappers via their typed runtime declarations.
    types = {vt: fn for vt, fn in callbacks.items() if "AddTriggerDynamicVariable@CCountry" in im.typename(vt)}
    register = {im.owner(pc): vt for vt in types for pc in im.refs[vt] if im.owner(pc)}
    links = list(branch_candidates(im, register))
    require(len(types) == len(register) == len(links) == 3, "changed registration paths")
    callers = {}
    for pc, dst in links:
        fn = im.owner(pc)
        code = {p: " ".join(op.split()) for p, op in im.disasm(fn)}
        require(code[pc] == f"call {im.base+dst:#x}" and code[fn+0x1A] == "call QWORD PTR [rax+0x70]"
                and code[fn+0x1D] == "test al,0x4", "country scope mask")
        vt = register[dst]
        kind = re.search(r"PEBV(\w+Trigger)@@", im.typename(vt))[1]
        callers[fn] = dict(kind=kind, registration_call=hex(pc), registration=hex(dst), callback=hex(types[vt]))
    for fn, hits in pointers(im, callers).items():
        require(all(slot(im, site).get("slot") == 18 for site in hits), "moved trigger registration slot")
        callers[fn]["tables_before_scope_filter"] = len(hits)
    require(sum(x["tables_before_scope_filter"] for x in callers.values()) == 126, "trigger table inventory")
    empty = {}
    for vt in (0x281C3E0, 0x2815BD8, 0x2816310, 0x2824520, 0x2829888, 0x2829960):
        require(im.ptr(vt+18*8) == 0x1542E0, "new trigger variable route")
        empty[im.typename(vt)] = hex(vt)
    require(dict(im.disasm(0x1542E0, after=3))[0x1542E0].startswith("ret"), "not an empty function")
    require(im.ptr(0x2816310+22*8) == 0x3F5620 and im.ptr(0x27F8A30+7*8) == 0x3A2F40,
            "trait trigger and preview")
    trait = dict(im.disasm(0x3F5620))
    points = {0x3F5649: "0x1407690c0", 0x3F577B: "0x1402ea9e0", 0x3F57D7: "0x1407189b0",
              0x3F57DC: "[rax+0x50]", 0x3F57E0: "[rax+0x5c]", 0x3F5804: "[rax+0xb00]",
              0x3F5810: "[rax],rbx", 0x3F5838: "al,0x1", 0x3F574C: "al,al"}
    require(all(part in trait[p] for p, part in points.items()), "trait test no longer boolean")
    preview = dict(im.disasm(0x3A2F40))
    texts = [im.string(int(preview[p].split("# ")[1], 16) - im.base) for p in (0x3A3028, 0x3A30AA, 0x3A3111)]
    require(texts == ["COUNTRY", "TRAIT", "EFFECT_REMOVE_IDEAS_WITH_TRAIT"], "new preview fields")
    english = (game / "localisation/english/effects_l_english.yml").read_text("utf-8-sig")
    value, = re.findall(r'^\s*EFFECT_REMOVE_IDEAS_WITH_TRAIT:\d*\s*"([^"]*)"', english, re.M)
    require(set(re.findall(r"\$(\w+)\$", value)) == set(texts[:2]), "new localization fields")
    return dict(country_variable_registration={hex(fn): row for fn, row in callers.items()},
                registration_slot=18, empty_handler="0x1542e0", without_registration=empty,
                trait_match={hex(p): " ".join(trait[p].split()) for p in points},
                remove_ideas_with_trait_preview=texts)


def collections(im, groups):
    def target(pc):
        return pc + 7 + struct.unpack_from("<i", im.b, im.offset(pc+3))[0]

    inventory = {}
    for operation, count in (("GetSize", 13), ("[Parallel]ForEach", 195)):
        # Each failure path passes the concrete object type as the second format argument.
        sites = im.xrefs(f"Collection operator %s doesn't support {operation} for objects of type %s")
        functions = defaultdict(set)
        for pc in sites:
            start, = [p for p in (pc-7, pc-10) if im.b[im.offset(p):im.offset(p)+3] == b"\x4c\x8d\x0d"]
            fn = im.owner(pc)
            functions[im.string(target(start))].add(groups.get(fn, fn))
        require(len(functions) == 13 and len(set.union(*functions.values())) == count, "collection scope sites")
        inventory[operation] = dict(error_sites=len(sites), functions_by_type={k: len(v) for k, v in functions.items()})
    require(inventory["GetSize"]["functions_by_type"].keys() ==
            inventory["[Parallel]ForEach"]["functions_by_type"].keys(), "scope mismatch")
    # Match the token ids in the compiled operator descriptions to the parser's token initializer.
    names = ("faction_members", "owned_states", "controlled_states", "country_and_all_subjects",
             "limit", "is_core_of", "is_not_core_of")
    def token_id(key):
        pc, = [p for p in im.xrefs(key) if im.owner(p) == 0x839B0]
        require(im.b[im.offset(pc-19):im.offset(pc-17)] == b"\x8b\x15", "token initializer")
        return im.u32(pc-13 + struct.unpack_from("<i", im.b, im.offset(pc-17))[0])

    def tokens(fn):
        return [im.u32(int(s.split("# ")[1], 16)-im.base) for _, s in im.disasm(fn)
                if s.startswith("mov    ecx,DWORD PTR [rip")]

    descriptions = {}
    builder = 0x12405B0
    require(len(im.calls(builder, 0x2552D60)) == len(im.calls(0x1240AC0, 0x2552D60)) == 7,
            "collection description counts")
    for key, helper in (("all_countries", 0x123F9A0), ("all_possible_countries", 0x123FDA0),
                        ("all_states", 0x123FFA0), ("scope", 0x12401A0), ("all_majors", 0x123FBA0)):
        require(im.calls(builder, helper) and tokens(helper) == [token_id(key), token_id("game")],
                "unexpected game collection input")
        descriptions["game:" + key] = hex(helper)
    require(tokens(builder) == [token_id("collection"), token_id("constant")], "named collection inputs")
    descriptions.update({"collection:NAME": hex(builder), "constant:NAME": hex(builder)})
    ids = {key: token_id(key) for key in names}
    ordered = tokens(0x1240AC0)
    ordered[5:5] = tokens(0x12403A0)
    require(ordered == list(ids.values()), "collection token mapping")
    code = {pc: " ".join(op.split()) for pc, op in im.disasm(0xA646E0)}
    require(code[0xA64741] == "cmp eax,0x6" and "0xa65230" in code[0xA64751]
            and code[0xA6475B] == "jmp rax", "country operator switch")
    cases = [im.u32(0xA65230 + i*4) for i in range(7)]
    checks = ((0xA64770, "+0x64]"), (0xA6478A, "+0x484]"), (0xA6479B, "+0x46c]"),
              (0xA647B3, "+0x17c]"), (0xA64882, "call QWORD PTR [rax+0x18]"),
              (0xA648CB, "call 0x1403e68f0"), (0xA6495F, "call 0x1403e69b0"))
    require(all(start <= pc < end and part in code[pc] for start, end, (pc, part)
                in zip(cases, cases[1:] + [0xA649D7], checks)), "country operator cases")
    require(tokens(0x3E68F0) == ordered[5:6] and tokens(0x3E69B0) == ordered[6:], "core filters")
    return dict(input_description_builders=descriptions, scope_diagnostics=inventory, country_size_cases={
        k: dict(token=hex(ids[k]), entry=hex(addr), control=code[pc])
        for k, addr, (pc, _) in zip(names, cases, checks)})


def audit(game):
    im = Image(game / "hoi4.exe")
    require(sha256(im.b).hexdigest() == BUILD, "unsupported build")
    callbacks, groups = variable_tables(im), unwind_groups(im)
    return dict(executable_sha256=BUILD, addressing="RVA, objdump operands include image base",
                country_variables=arrays(im, game, callbacks, groups),
                triggers=trigger_variables(im, callbacks, game),
                collections=collections(im, groups),
                limits="Offline only. Array pattern tests a first index load followed by comparison with -1. "
                       "Other index encodings, indirect calls, alternate scope systems and bespoke mod scripts "
                       "are not excluded. Scope names come from native operator diagnostics. "
                       "No item-list output established by the checked trigger and preview paths.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("game", type=Path)
    parser.add_argument("--out", type=Path)
    args = parser.parse_args()
    output = json.dumps(audit(args.game), indent=2) + "\n"
    if args.out:
        args.out.write_text(output, encoding="utf-8", newline="\n")
    else:
        print(output, end="")
