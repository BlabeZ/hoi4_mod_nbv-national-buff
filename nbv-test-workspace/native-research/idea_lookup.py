"""Offline, build-locked evidence for script-facing CIdea lookups. No game launch."""
import argparse
from functools import cache
import hashlib
import json
from pathlib import Path
import re

from engine import BUILD, Image, require
from routes import branches, pointers

RESOLVE = 0x382A90
TARGETS = {RESOLVE: "db_ref", 0x343E90: "variable", 0xA93D40: "by_name", 0xA93E80: "by_token"}


def inspect_ideas(game):
    im = Image(game / "hoi4.exe")
    require(hashlib.sha256(im.b).hexdigest() == BUILD, "unsupported build")
    docs = game / "documentation"
    triggers = (docs / "triggers_documentation.md").read_text("utf-8-sig")
    effects = (docs / "effects_documentation.md").read_text("utf-8-sig")
    names = re.findall(r"^## (\w+)$", triggers, re.M)
    keys = sorted(k for k in names if "idea" in k or "token" in k)
    require("has_idea" in keys and "Shows just tooltip of effects" in effects, "check script docs")
    require("Excludes national_spirit, hidden, law = yes" in triggers, "recheck amount_taken_ideas")
    literals = set(re.findall(rb"(?<=\0)[a-z_]+(?=\0)", im.section(".rdata") + im.section(".data")))
    candidates = sorted(s.decode() for s in literals if re.fullmatch(
        rb"(?:is_|has_|can_|check_|valid_|any_|every_|for_each_)\w*(?:idea|token)\w*", s))

    @cache
    def code(fn):
        return {pc: " ".join(op.split()) for pc, op in im.disasm(fn)}

    def at(pc):
        return code(im.owner(pc))[pc]

    def literal(pc):
        return im.string(int(at(pc).split("# ")[1], 16) - im.base)

    # Keep the caller inventory separate from the interpretation. Only accept actual
    # instruction boundaries, and check for alternative address references.
    direct = {label: {} for label in TARGETS.values()}
    flags = {}
    for fn, hits in branches(im, TARGETS).items():
        if fn is None:
            continue
        instructions = list(code(fn).items())
        for pc, dest in sorted(hits):
            if not re.fullmatch(rf"(call|j\w+) {im.base+dest:#x}", code(fn).get(pc, "")):
                continue
            direct[TARGETS[dest]][hex(pc)] = hex(fn)
            if dest != RESOLVE:
                continue
            i = instructions.index((pc, at(pc)))
            prev = instructions[max(0, i-18):i]
            flag_pc, flag = next((p, op) for p, op in reversed(prev)
                                 if re.match(r"\w+ r9[bd]?,", op))
            require(flag in ("mov r9b,0x1", "xor r9d,r9d"), f"unknown logging flag at {pc:#x}")
            table = next(int(op.split("# ")[1], 16)-im.base for _, op in reversed(prev)
                         if op.startswith("lea ") and "# " in op)
            callback = im.typename(table).split("??", 1)[1].split("@@", 1)[0]
            enabled = flag == "mov r9b,0x1"
            require(enabled != callback.startswith("GetForTooltip@"), f"review callback at {pc:#x}")
            flags[hex(pc)] = f"{flag_pc:#x} {flag}  {callback}"
    require(len(flags) == 15 and sum("xor " in op for op in flags.values()) == 7, "check callers")
    require(not pointers(im, TARGETS) and not any(im.refs[t] for t in TARGETS),
            "review absolute pointer or RIP-relative LEA references")

    tables = {}
    for table, slots in [(0x2815BD8, (13, 21, 22)), (0x2829888, (13,)), (0x2829960, (13,)),
                         (0x27F04C8, (7, 13)), (0x27F1148, (7, 13)), (0x27F0620, (7, 13))]:
        tables[hex(table)] = {"type": im.typename(table),
                              "slots": {str(n): hex(im.ptr(table+8*n)) for n in slots}}

    # The fourth argument is copied to [rsp+0x68] in a context starting at rsp+0x20.
    # The variable reader skips its diagnostic if context+0x48 is zero or the idea is valid.
    paths = {
        "separate_stored_key_and_db_ref": [0x453FAE, 0x453FB5, 0x45404D, 0x454072,
                                           0x3F53C9, 0x3F53D3, 0x3F53DA, 0x3F54A6],
        "validation": [0x4540DD, 0x3BF6C5, 0x3BF6C8, 0x3BF7B5, 0x3BF7BD, 0x3BF89D],
        "variable_error_gate": [0x382AAA, 0x382AD9, 0x382B00, 0x382B05, 0x343EE5, 0x343F0A,
                                0x343F86, 0x343F8E, 0x343F92, 0x343F98, 0x343F9C, 0x344120],
        "has_idea": [0x3F5219, 0x3F54C7, 0x3F54D2, 0x3F54DA, 0x3F54DD, 0x3F55D6,
                     0x3F55DB, 0x3F55ED, 0x3F55F1, 0x3F560C, 0x42CE79],
        "trait_filter": [0x452F81, 0x452F86, 0x452F8A],
        "single_idea_tooltip": [0x38D68F, 0x3A2D64, 0x3832C2, 0x3832E0, 0x3832F1,
                                0x3832FE, 0x383302, 0x383312, 0x38D747, 0x38D753],
        "multi_idea_tooltip": [0x383832, 0x383840, 0x383844, 0x383851],
        "show_ideas_tooltip": [0x3AE5B6, 0x3AE7C5, 0x57AD7C, 0x57AD81, 0x57AD85, 0x57AD90],
        "idea_desc": [0x57AA5F, 0x57AA6A, 0x57A484, 0x57A498, 0x57AF85],
        "idea_name": [0x57AC3F, 0x57AC4A, 0x57A734, 0x57A749, 0x57B015],
    }
    require(at(0x343F92) == "je 0x140344120" and at(0x343F9C) == "jne 0x140344120",
            "review logging branch")
    require(at(0x383312) == at(0x57AD90) == at(0x57A498) == "call 0x141059d60",
            "review full idea renderer")
    require(at(0x383302) == "je 0x1403833a0", "review invalid reference path")
    messages = [0x3BF7D7, 0x343FC8, 0x3F5541, 0x453134, 0x38D747, 0x57ADC2, 0x57ADEB,
                0x57AFB8, 0x57B048]
    return {
        "sha256": BUILD, "scope": "Offline only. RVAs as keys, objdump operands use image base.",
        "documented_triggers": keys, "candidate_literals": candidates,
        "vtable_slots": tables, "direct_callsite_to_owner": direct,
        "absolute_pointer_or_rip_lea_hits": 0,
        "diagnostic_flag_by_db_ref_callsite": flags,
        "paths": {k: {hex(p): at(p) for p in sites} for k, sites in paths.items()},
        "literals_by_site": {hex(p): literal(p) for p in messages},
        "limits": [
            "No silent idea-type predicate found among these triggers or direct DB-ref callers.",
            "The earlier has_idea branch tests the stored key at +0xa0 before the database"
            " variable at +0xc8 is resolved. It does not filter evaluated numeric candidates.",
            "GetForTooltip skips the variable diagnostic. The single-item effect description skips"
            " the inner renderer on invalid objects. An outer EFFECT_ADD_IDEA label may remain.",
            "Rendering a definition does not test current ownership. Inlined paths and indirect"
            " dispatch beyond the checked references are not excluded.",
        ],
        "tooltip_only_probe": "effect_tooltip = { add_ideas = var:nbx_candidate }",
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("game", type=Path)
    parser.add_argument("--out", type=Path)
    args = parser.parse_args()
    report = json.dumps(inspect_ideas(args.game), ensure_ascii=False, indent=2) + "\n"
    if args.out:
        args.out.write_text(report, encoding="utf-8", newline="\n")
    else:
        print(report, end="")
