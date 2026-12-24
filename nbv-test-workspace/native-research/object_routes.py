"""Audit the native idea, country dynamic-modifier and global token-array routes offline."""
import argparse
from functools import lru_cache
import hashlib
import json
from pathlib import Path
import re
import struct

from engine import BUILD, Image, require, variables


def variable_tables(im):
    """Match exact MSVC std::function signatures via TypeDescriptor and self-relative locator."""
    data = im.section(".data")
    data_base = im.sections[".data"][0]
    sig = rb"VCFixedPoint@@AEBVCEventScope@@HPEBVCScopedVariable@@@std@@"
    names = {data_base + m.start() - 16: m[0].decode("ascii")
             for m in re.finditer(rb"\.\?AV\?\$_Func_impl[^\0]+" + sig + rb"(?=\0)", data)}
    ro = im.section(".rdata")
    base = im.sections[".rdata"][0]
    locators = {}
    for m in re.finditer(b"\x01" + b"\0" * 11, ro):
        desc, _, rva = struct.unpack_from("<III", ro, m.start() + 12)
        if desc in names and rva == base + m.start():
            locators[im.base + rva] = names[desc]
    tables = {}
    for i, (ptr,) in enumerate(struct.iter_unpack("<Q", ro[:len(ro) // 8 * 8])):
        if ptr in locators:
            vt = base + (i + 1) * 8
            require(im.typename(vt) == locators[ptr], "type descriptor mismatch")
            tables[vt] = im.ptr(vt + 16)
    require(len(tables) == len(names) == len(locators) == 225, "unexpected callback inventory")
    return tables


def branch_candidates(im, targets, begin=None, end=None):
    """Find rel32 candidates. Every retained match is checked at an instruction boundary."""
    lo = 0 if begin is None else begin - im.code
    hi = len(im.text) if end is None else end - im.code
    for m in re.compile(b"[\xe8\xe9]").finditer(im.text, lo, hi - 4):
        pc = im.code + m.start()
        dst = pc + 5 + struct.unpack_from("<i", im.text, m.start() + 1)[0]
        if dst in targets:
            yield pc, dst


def audit(game):
    im = Image(game / "hoi4.exe")
    digest = hashlib.sha256(im.b).hexdigest()
    require(digest == BUILD, "Unexpected build. Re-establish object and callback routes.")

    @lru_cache(None)
    def code(fn):
        return dict(im.disasm(fn))

    def at(site):
        return code(im.owner(site) or site)[site]

    def match(site, fragment):
        require(fragment in at(site), f"unexpected instruction at {site:#x}")

    def literal(site):
        return im.string(int(at(site).split("# ")[1], 16) - im.base)

    def direct(pc, dst):
        return re.fullmatch(rf"(?:call|jmp)\s+{im.base + dst:#x}", at(pc))

    def edge(pc, dst):
        require(direct(pc, dst), f"missing direct branch {pc:#x} to {dst:#x}")

    def cls(vt, name):
        require(im.typename(vt) == ".?AV" + name + "@@", "unexpected class " + name)

    def grid(init, caller, builder, names, idea_site, dynamic_site, step, small, big, widgets):
        for name in names:
            require(any(im.owner(pc) == init for pc in im.xrefs(name)), "missing " + name)
        edge(caller, builder)
        edge(idea_site, 0x7189b0)
        match(dynamic_site, "+0x20],0x0")
        match(dynamic_site + 14, "+0x18],0x0")
        match(step, "rsi,0x40")
        require(all(im.owner(x) == builder for x in (idea_site, dynamic_site, step, small, big, *widgets)),
                "unexpected builder")
        require(small in im.refs[0x2a5fb08] and big in im.refs[0x2a5fbe0], "unexpected UI types")
        require([literal(x) for x in widgets] == ["spirit_modifier_entry_small", "spirit_modifier_entry"],
                "dynamic widget names")
        create = im.calls(builder, 0x1cde450)
        require(len(create) == 2, "unexpected spirit creation sites")
        return dict(init=hex(init), grids=names, update_call=hex(caller), builder=hex(builder),
                    politics_access=hex(idea_site), spirit_creation=list(map(hex, create)),
                    dynamic_flag_check=hex(dynamic_site), icon_check=hex(dynamic_site + 14),
                    stride_instruction=hex(step), dynamic_small=hex(small), dynamic_large=hex(big))

    cls(0x2a5fb08, "CDynamicModifierSmallItem")
    cls(0x2a5fbe0, "CDynamicModifierBigItem")
    ui = {
        "politics": grid(0x1626740, 0x1628d26, 0x1629f10, ["spirit_grid", "spirit_grid_over_defined"],
                         0x1629f4e, 0x162a310, 0x162a793, 0x162a4b8, 0x162a65b, (0x162a3cc, 0x162a57e)),
        "diplomacy": grid(0x168f380, 0x1691b4a, 0x1695db0,
                          ["national_spirit_ideas_grid", "nat_spirit_ideas_grid_over_defined"],
                          0x1695df7, 0x1696180, 0x16964f3, 0x1696313, 0x16964aa, (0x1696238, 0x16963de)),
    }
    templates = [literal(x) for x in (0x1cde482, 0x1cde489, 0x162a3cc, 0x162a57e)]
    gui = (game / "interface/frontendgamesetupview.gui").read_text(encoding="utf-8-sig")
    require(all(f'name = "{key}"' in gui for key in templates), "missing template names")
    dm = (game / "common/dynamic_modifiers/0_dynamic_modifiers.txt").read_text(encoding="utf-8-sig")
    require("will show up in guis if icon is specified" in dm, "missing icon rule")
    for site, part in [(0x1629f53, "[rax+0x50]"), (0x162a170, "[rax+0x78],0x1"),
                       (0x1695f50, "[rax+0x78],0x1"), (0x162a2dc, "[r15+0xe80]"),
                       (0x162a2e3, "[r15+0xe8c]"), (0x5a02cf, "BYTE PTR [rsi+0x20],al"),
                       (0x5a0305, "BYTE PTR [rsi+0x20],0x1"), (0x5a05c7, "rsi,0x40")]:
        match(site, part)

    def trigger(vt, name, validate, evaluate):
        cls(vt, name)
        require(im.ptr(vt + 8 * 13) == validate and im.ptr(vt + 8 * 22) == evaluate, "trigger slots")
        return dict(vtable=hex(vt), validate=hex(validate), evaluate=hex(evaluate))

    idea = trigger(0x2815bd8, "CHasIdeaTrigger", 0x453f40, 0x3f51f0)
    dynamic = trigger(0x2824520, "CHasDynamicModifierTrigger", 0x453ad0, 0x3f48b0)
    edge(0x454047, 0x3c1fa0)
    require(literal(0x3c200e) == "token:", "missing token prefix")
    match(0x3c21d4, "cl,0x3a")
    match(0x3c21d9, "cl,0x2e")
    edge(0x3c22c2, 0x58f030)
    edge(0x3f54d2, 0x382a90)
    edge(0x3f55d6, 0x7189b0)
    match(0x3f55ed, "[rax+0x50]")
    match(0x3f55f1, "QWORD PTR [rax],rsi")
    match(0x3f55fb, "rax,0x8")
    idea.update(parse="0x3c1fa0", variable_parse_call="0x3c22c2", resolve="0x382a90",
                politics_accessor="0x7189b0", membership_compare="0x3f55f1")
    edge(0x453aec, 0x5a36c0)
    match(0x453af1, "[rbx+0x58],rax")
    match(0x3f48e6, "[rax+0xe58]")
    match(0x3f4a93, "[rbp+0x58]")
    edge(0x3f4a9a, 0x5a7af0)
    match(0x5a7b04, "[rcx+0x28]")
    match(0x5a7b0b, "[rcx+0x34]")
    match(0x5a7b20, "[rbx+0x18],rbp")
    match(0x5a7b58, "rbx,0x40")
    require(not any("[rbx+0x20]" in op for op in code(0x5a7af0).values()), "membership flag read")
    dynamic.update(definition_lookup="0x5a36c0", membership="0x5a7af0",
                   definition_compare="0x5a7b20", direct_enable_flag_test_in_membership=False)

    tables = variable_tables(im)
    funcs = set(tables.values())
    require(funcs - im.funcs.keys() == {0x20c0c0}, "unexpected unbounded callbacks")
    require(tables[0x27ac6c0] == 0x20c0c0 and "AddGlobalTokenArrayVariable@CGameState" in
            im.typename(0x27ac6c0) and 0x1e12ca in im.refs[0x27ac6c0], "global array registration")
    leaf = code(0x20c0c0)
    require(leaf[0x20c109] == "ret" and leaf[0x20c10a] == "int3", "unexpected leaf endpoint")
    require("eax,0xffffffff" in leaf[0x20c0c6] and "[rax+rcx*4]" in leaf[0x20c0ed], "token indexing")
    targets = {0x7189b0, 0x5a7af0, 0x5a2180, 0x5a68b0, 0x1629f10, 0x1695db0}
    callers = {hex(x): [] for x in sorted(targets)}
    for fn in sorted(funcs):
        for pc, dst in branch_candidates(im, targets, fn, im.funcs.get(fn, 0x20c10a)):
            if pc in code(fn) and direct(pc, dst):
                callers[hex(dst)].append(hex(fn))
    vs = variables(im)
    accessing_politics = sorted(k for k, v in vs.items() if hex(v) in callers["0x7189b0"])
    require(len(accessing_politics) == len(callers["0x7189b0"]) == 8, "unexpected politics readers")
    fragments = [literal(x) for x in (0x15962fa, 0x1596758, 0x15967c5, 0x1596bb7)]
    require(fragments == ["ai_strategy_", "ai_", "_weight", "total_constructed_"], "late country names")
    late = [tables[t] for t in tables if "DoSecondPathInit@NCountryGameVariableInitialization" in im.typename(t)]
    require(len(late) == 3, "unexpected late registrations")
    array_paths = {
        "ideology_groups": (0x197f84, 0x197fa4, 0x17e310, 0x17e57f, 0x65b010),
        "operations": (0x19a6e7, 0x19a707, 0x17e690, 0x17e8ff, 0x65b010),
        "technology": (0xb24cb9, 0x19a4aa, 0xb24ae0, 0xb24ce1, 0x1e1260),
    }
    expected = {(0x65b010, 0x1e1260)}
    for key, (name_site, init, builder, call, target) in array_paths.items():
        require(literal(name_site) == key and im.owner(init) == 0x194ab0 and im.owner(call) == builder,
                "global array registration mismatch: " + key)
        expected.update([(init, builder), (call, target)])
    actual = set(branch_candidates(im, {dst for _, dst in expected}))
    require(expected == actual, "new or missing global array branches")
    for site, dst in actual:
        edge(site, dst)
    return dict(executable_sha256=digest, addressing="RVA", ui=ui, templates=templates,
                dynamic_record_bytes=64, dynamic_flag_writes=["0x5a02cf", "0x5a0305"],
                has_idea=idea, has_dynamic_modifier=dynamic,
                global_arrays=dict(registration="0x1e1260", trampoline="0x65b010", callback="0x20c0c0",
                                   initialiser="0x194ab0",
                                   routes={k: dict(zip(("name_site", "init_call", "builder", "registration_call",
                                                        "call_target"), map(hex, route)))
                                           for k, route in array_paths.items()}),
                variable_scan=dict(matching_function_tables=len(tables), distinct_entries=len(funcs),
                                   with_unwind_bounds=len(funcs.intersection(im.funcs)), bounded_leaf="0x20c0c0",
                                   country_late_name_fragments=fragments, country_late_callbacks=list(map(hex, late)),
                                   country_variables_using_politics_accessor=accessing_politics,
                                   direct_branch_callers=callers),
                limits="Static direct calls and near jumps in matched callbacks only. Indirect and transitive paths remain open.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("game", type=Path)
    print(json.dumps(audit(parser.parse_args().game), indent=2))
