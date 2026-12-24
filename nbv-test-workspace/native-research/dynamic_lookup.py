"""Trace definition names, trigger binding and enable checks offline on one HOI4 build.

python -B dynamic_lookup.py runs/game --out evidence/dynamic_lookup.json
"""
import argparse
from functools import lru_cache
import hashlib
import json
from pathlib import Path
import re

from engine import BUILD, Image, require
from grid_keys import _names
from object_routes import branch_candidates, variable_tables


def audit(game):
    im = Image(game / "hoi4.exe")
    digest = hashlib.sha256(im.b).hexdigest()
    require(digest == BUILD, "Unexpected build. Re-establish the definition routes.")
    names = _names(im)

    @lru_cache(None)
    def code(fn):
        return dict(im.disasm(fn))

    def verify(checks):
        """Keep checked RVAs, call targets and field operands in the report."""
        evidence = {}
        for pc, expected in checks.items():
            op = code(im.owner(pc) or pc)[pc]
            if isinstance(expected, int):
                require(re.fullmatch(rf"(?:call|jmp|je)\s+{im.base + expected:#x}", op),
                        f"branch at {pc:#x}")
                evidence[hex(pc)] = op.split()[0] + " " + hex(expected)
            else:
                require(expected in op, f"field at {pc:#x}")
                evidence[hex(pc)] = expected
        return evidence

    def vtable(vt, name, slots):
        require(im.typename(vt) == ".?AV" + name + "@@", name)
        require(all(im.ptr(vt + 8 * i) == fn for i, fn in slots.items()), name + " slots")
        return dict(address=hex(vt), slots={str(i): hex(fn) for i, fn in slots.items()})

    anchors = {
        0x19900b: "common/buildings", 0x19a79d: "common/ideas", 0x19b32f: "common/dynamic_modifiers",
        0x17f3cb: "common/synchronized_dynamic_tokens", 0x58f1ab: "token:",
        0x2548396: "Trying to add dynamic token before lexer is synchronized initialized",
        0x25484c1: "Trying to add empty dynamic token.",
        0x2548e81: "Tried to get dynamic token that does not exist: %s",
        0x254da1b: "Unreadable String", 0x453b44: "Invalid dynamic modifier ",
    }
    for pc, key in anchors.items():
        require(pc in im.xrefs(key), "missing anchor " + key)
    fields = {0x2965: "modifier", 0x2965 + 0x31: "scope", 0x2888: "enable"}
    for number, field in fields.items():
        require(names[number] == {field}, "unexpected field " + field)

    classes = {
        "CIdea": vtable(0x2a0a398, "CIdea", {}),
        "CDynamicModifier": vtable(0x285f9c8, "CDynamicModifier", {3: 0x254b570, 4: 0x658630}),
        "CHasDynamicModifierTrigger": vtable(0x2824520, "CHasDynamicModifierTrigger",
                                             {5: 0x455000, 6: 0x458a10, 13: 0x453ad0, 22: 0x3f48b0}),
    }
    for address, name in [(0x28078e0, "?$CAddRemoveDynamicModifierEffect@$00"),
                          (0x28079b0, "?$CAddRemoveDynamicModifierEffect@$0A@")]:
        classes[name] = vtable(address, name, {23: 0x3bf4f0})
    routes = {
        "token_lookup": verify({0x58f3db: 0x2548e30, 0x2548e4d: 0x246f60}),
        "idea_registration": verify({
            0x19a7bd: 0x1918e0, 0x191997: 0xa94800, 0xa9491a: 0xa95300, 0xa95525: 0x1060680,
            0x1060819: 0x1057620, 0x1060830: 0x1057620, 0x1057642: "rsi,rdx",
            0x1057674: "# 0x142a0a398", 0x10578c1: "rcx,rsi", 0x10578ce: "[rsi+0x10]",
            0x10578da: "rdx,[rbp-0x29]", 0x10578e2: 0x2548340, 0x10578ea: "[rbx+0x8],eax",
            0x25483c0: 0x25483e0}),
        "other_registrations_in_idea_loader": verify({
            0xa9586b: 0x1057c50, 0x1057cf2: 0x2548340, 0xa95c97: 0x1057b20, 0x1057bab: 0x2548340}),
        "building_loader_definition_lookup": verify({
            0x198f9c: "# 0x1433edbe8", 0x198fa3: 0x169ff0, 0x169ffb: "# 0x1433edbe8",
            0x19bc1e: 0x169ff0, 0x19bc26: 0x6cc640, 0x6cc663: 0x155d990,
            0x155d9ee: 0x5a36a0, 0x155d9fb: 0x5a36c0}),
        "dynamic_name_hash_insert": verify({
            0x19b327: 0x59f8e0, 0x19b34f: 0x655580, 0x65570b: 0x655b60, 0x655bc4: 0x254e440,
            0x655c03: 0x11f280, 0x655c28: 0x59e630, 0x59e64c: "# 0x14285f9c8",
            0x59e66d: "rcx,0x28", 0x59e671: 0x11f9c0, 0x655c35: "[r14+0x28]", 0x655c39: 0x2558ff0,
            0x655c40: "div    DWORD PTR [rbp+0x4]", 0x655c77: "[rax+rbx*8],r8",
            0x655d0e: "call   QWORD PTR [rax+0x18]", 0x254b942: "call   QWORD PTR [rax+0x20]"}),
        "trigger_parse_name_and_scope": verify({
            0x45503a: "rcx,0x60", 0x45503e: 0x12b670, 0x458a13: "r8d,0x2965", 0x458a1a: 0x458a35,
            0x458a1c: "r8d,0x31", 0x458a20: 0x458a2a, 0x458a2a: "rcx,0xffffffffffffff80",
            0x458a35: "[rcx+0x60]", 0x458a3f: 0x254d9b0}),
        "trigger_lookup_and_cache_definition": verify({
            0x453ae0: 0x5a36a0, 0x453ae5: "[rbx+0x60]", 0x453aec: 0x5a36c0,
            0x5a36e3: 0x2558ff0, 0x5a36ea: "div    DWORD PTR [rbx+0x4]", 0x5a3716: "[rsi+0x28]",
            0x5a3731: "r8,r14", 0x5a373b: 0x2611ce0, 0x453af1: "[rbx+0x58],rax"}),
        "trigger_resolve_scope_and_check_attachment": verify({
            0x3f4a5d: "[rbp+0x80]", 0x3f4a77: 0x58d7a0, 0x3f4a89: 0x58cf30,
            0x3f4a93: "rdx,QWORD PTR [rbp+0x58]", 0x3f4a9a: 0x5a7af0,
            0x5a7b20: "[rbx+0x18],rbp", 0x5a7b2d: "[rbx+0x8]", 0x5a7b53: "[rbx+0xc]",
            0x5a7b58: "rbx,0x40"}),
        "enable_parse_and_record_update": verify({
            0x65869b: "ecx,0x2888", 0x6586a1: 0x658974, 0x658974: "[rdi+0xa0]",
            0x658984: "call   QWORD PTR [rax+0x28]", 0x5a02b0: "[rsi+0x18]", 0x5a02b4: "rcx,0xa0",
            0x5a02c8: "call   QWORD PTR [rax+0x18]", 0x5a02cf: "BYTE PTR [rsi+0x20],al",
            0x5a0305: "BYTE PTR [rsi+0x20],0x1", 0x5a05c7: "rsi,0x40"}),
    }
    require(not any("[rbx+0x20]" in op for op in code(0x5a7af0).values()), "attachment flag read")
    callers = dict(branch_candidates(im, {0x5a36c0, 0x5a7af0}))
    require(callers == {0x3bf50c: 0x5a36c0, 0x453aec: 0x5a36c0, 0x155d9fb: 0x5a36c0,
                        0x3f4a9a: 0x5a7af0}, "unexpected direct caller")
    routes["all_definition_and_membership_direct_call_sites"] = verify(callers)

    def scan(functions, targets):
        hits = {}
        for fn in sorted(functions):
            end = im.funcs.get(fn)
            if end is None:
                require(fn == 0x20c0c0 and code(fn)[0x20c109] == "ret", "unbounded leaf")
                end = 0x20c10a
            for pc, dst in branch_candidates(im, targets, fn, end):
                if pc in code(fn):
                    hits.update(verify({pc: dst}))
        return dict(entries=len(functions), targets=sorted(map(hex, targets)), direct_hits=hits)

    loaders = [0x59f8e0, 0x655580, 0x655b60, 0x254e440, 0x59e630, 0x254b570, 0x658630]
    tables = variable_tables(im)
    return dict(executable_sha256=digest, addressing="RVA except for absolute operands after #",
                anchors={hex(k): v for k, v in anchors.items()}, fields={hex(k): v for k, v in fields.items()},
                classes=classes, routes=routes, attachment_direct_enable_flag_read=False,
                dynamic_loaders=list(map(hex, loaders)), token_registration=scan(loaders, {0x2548340, 0x25483e0}),
                callback_tables=len(tables), callback_scan=scan(set(tables.values()),
                    {0x5a36a0, 0x5a36c0, 0x5a7af0, 0x5a0120, 0x155d990}),
                limits="Static direct calls and near jumps only. Other registration, indirect, inlined "
                       "or transitive paths are possible. No claim about live game results.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("game", type=Path)
    parser.add_argument("--out", type=Path)
    args = parser.parse_args()
    report = json.dumps(audit(args.game), indent=2)
    if args.out:
        args.out.write_text(report + "\n", encoding="utf-8", newline="\n")
    else:
        print(report)
