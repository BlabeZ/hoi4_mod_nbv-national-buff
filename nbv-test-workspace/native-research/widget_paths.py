"""Offline checks for HOI4 native modifier widgets and GUI script bindings.

From native-research: python -B widget_paths.py runs/game > evidence/widget_paths.json
Reports build-specific, directly verifiable paths. No process or profile access.
"""
import argparse
from collections import defaultdict
from functools import lru_cache
import hashlib
import json
from pathlib import Path
import re

from engine import BUILD, Image, require
from grid_keys import _names
from routes import branches, pointers, slot


def parsers(im, expect):
    """Decode switch tables, and verify the sparse cases against their comparisons."""
    tokens = _names(im)

    def names(ids):
        result = []
        for tid in sorted(ids):
            name, = tokens[tid]
            result.append(name)
        return result

    def cases(first, last, byte_table, jumps, other):
        out = {}
        for tid in range(first, last + 1):
            index = im.b[im.offset(byte_table + tid - first)]
            target = im.u32(jumps + index * 4)
            if target != other:
                out[tid] = target
        return out

    def linear(fn, pcs, start=0):
        # The compiler also tests adjacent cases via sub/sub/cmp chains.
        out = []
        total = start
        for pc in pcs:
            ins = expect(fn, pc, r"(?:cmp|sub) (?:r8d|ecx),0x[0-9a-f]+")
            total += int(ins.split(",")[1], 16)
            out.append(total)
        return out

    tables = {
        "CScriptedWindowTemplate": (0x2A61BE8, 0x1643290),
        "SPropertyInfo@CScriptedWindowTemplate": (0x2A61B48, 0xB0FB60),
        "SDynamicListInfo@CScriptedWindowTemplate": (0x2A61B98, 0xB0F450),
        "CButtonType": (0x2BC30A8, 0x22CA0D0),
        "CGridBoxType": (0x2BD5A70, 0x23F23A0),
        "CContainerWindowType": (0x2BD0EF0, 0x2398C70),
    }
    for name, (table, entry) in tables.items():
        require(im.typename(table)[4:] == name + "@@" and im.ptr(table+32) == entry, name)
    for fn, pc in [(0x22CA0D0, 0x22CA77B), (0x23F23A0, 0x23F28E3), (0x2398C70, 0x239B1A1)]:
        expect(fn, pc, "call 0x142365470")

    script = cases(0x3A6C, 0x3ACA, 0x1644390, 0x1644350, 0x16442D2)
    for pc in [0x16432C7, 0x16432DA, 0x16432E7, 0x16432F0, 0x164354F, 0x16442C0, 0x16442C9]:
        script[linear(0x1643290, [pc])[0]] = pc
    props = linear(0xB0FB60, [0xB0FB7F, 0xB0FB89, 0xB0FB93, 0xB0FBA0])
    lists = linear(0xB0F450, [0xB0FAC7, 0xB0FAD0, 0xB0FAD6])
    for pc in [0xB0F486, 0xB0F499, 0xB0F4A6, 0xB0F4B3, 0xB0F4C0]:
        lists.extend(linear(0xB0F450, [pc]))
    expect(0xB0FB60, 0xB0FBAC, "call 0x14254ef60")
    expect(0xB0F450, 0xB0FADF, "call 0x14254ef60")
    grid = linear(0x23F23A0, [0x23F23D8, 0x23F23E1, 0x23F23EA, 0x23F23F3, 0x23F23FC])
    grid += linear(0x23F23A0, [0x23F23C2])
    grid += linear(0x23F23A0, [0x23F28C4, 0x23F28CC, 0x23F28D1, 0x23F28D6, 0x23F28DB])
    buttons = cases(0x1E, 0x11C, 0x22CA800, 0x22CA7B0, 0x22CA775)
    buttons.update(cases(0x242, 0x323, 0x22CA930, 0x22CA900, 0x22CA775))
    buttons.update({0x121: 0x22CA400, 0x14F: 0x22CA4AF, 0x156: 0x22CA49B, 0x1D6: 0x22CA4C6})
    containers = cases(0x2F, 0x120, 0x239B210, 0x239B1C4, 0x239B19B)
    containers.update(cases(0x264, 0x321, 0x239B380, 0x239B304, 0x239B19B))
    containers.update({0x14E: 0x2399D20, 0x1FB: 0x2399FDB})
    middle = linear(0x2398C70, [0x2399F42, 0x2399F4A, 0x2399F4F, 0x2399F54, 0x2399F59])
    common = cases(0x2A7, 0x31C, 0x23658EC, 0x23658D0, 0x23654C6)
    common.update({0x1B: 0x23654EE, 0x92: 0x236553C, 0x93: 0x236553C, 0x94: 0x2365517,
                   0xA5: 0x23654D1, 0x16C: 0x236553C, 0x16D: 0x2365517, 0x1CA: 0x2365564})
    return dict(parser_rvas={name: hex(e) for name, (_, e) in tables.items()},
                scripted_gui=names(script), properties=names(props), dynamic_lists=names(lists),
                gridBoxType=names(grid), buttonType=names(buttons),
                containerWindowType=names(list(containers)+middle), common_gui_fields=names(common))


def native_paths(im, code):
    """Separate genuine direct references from non-instruction byte matches."""
    labels = {
        0x17A38A0: "entry_pool", 0x1DC0EF0: "new_entry",
        0x1DC2700: "reuse_entry", 0x1DC2720: "draw_entry",
        0x2358F70: "set_button_callback", 0xB8E9A0: "button_callback",
        0x20F6B10: "alias_button_constructor",
    }
    direct = {target: defaultdict(list) for target in labels}
    rejected = []
    for fn, hits in branches(im, labels).items():
        for pc, target in hits:
            # These two leaf functions have no x64 unwind entry.
            start = fn or {0xB8F4D9: 0xB8F4D0, 0x1DC270D: 0x1DC2700}.get(pc)
            require(start, f"unresolved branch candidate {pc:#x}")
            op = code(start).get(pc, "")
            if re.fullmatch(rf"(call|j\w+) {target+im.base:#x}", op):
                direct[target][start].append(hex(pc))
            else:
                rejected.append(hex(pc))

    require({k: len(v) for k, v in direct[0x17A38A0].items()} ==
            {0x17AF6E0: 14, 0x17B06D0: 10, 0x17AEBE0: 14, 0x17B1740: 9}, "new grid route")
    for target in (0x1DC0EF0, 0x1DC2700):
        require(list(direct[target]) == [0x17A38A0], "unexpected constructor or reuse access")
    require(direct[0x2358F70] == {0xB8F4D0: ["0xb8f4d9"]}, "callback registration changed")
    refs = pointers(im, labels)
    return {
        name: dict(rva=hex(t), direct_callers={hex(f): sites for f, sites in direct[t].items()},
                   absolute_references=list(map(hex, refs[t])), lea_references=list(map(hex, im.refs[t])))
        for t, name in labels.items()
    }, rejected


def template_factory(im, expect, trace):
    """The template creates a fresh container in both scripted and native paths."""
    for table, cls in [(0x29D3B90, "CGameGui"), (0x2BC2D48, "CGui")]:
        require(im.typename(table) == ".?AV" + cls + "@@" and im.ptr(table+0x60) == 0x22C3EA0,
                f"{cls} container factory changed")
    callers = {"script_root": (0xBDCCD0, 0xBDD10C), "script_child": (0x233B2D0, 0x233B2F7),
               "native_grid_item": (0x234D3A0, 0x234D3CF)}
    for fn, pc in callers.values():
        expect(fn, pc, r"call QWORD PTR \[rax\+0x60\]")
    require(im.typename(0x2BC9960) == ".?AVCStandardGridBoxItem@@" and
            im.typename(0x2BC8D80) == ".?AVCContainerWindow@@" and
            0x23335AC in im.refs[0x2BC8D80], "unexpected GUI constructor")
    expect(0x22C3EA0, 0x22C3EFD, r"cmp DWORD PTR \[rax\+0x8\],0x264")
    expect(0x22C3EA0, 0x22C3F16, "call 0x142398c00")
    expect(0x2398C00, 0x2398C25, "call 0x1425aa5ec")
    expect(0x2398C00, 0x2398C4A, "call 0x142333560")
    return dict(vtable_offset="0x60", factory="0x22c3ea0",
                calls={name: hex(pc) for name, (_, pc) in callers.items()},
                template_type=trace(0x22C3EA0, (0x22C3EF3, 0x22C3EFD, 0x22C3F16)),
                allocation=trace(0x2398C00, (0x2398C20, 0x2398C25, 0x2398C4A)),
                container=trace(0x2333560, (0x23335AC, 0x23335B7)))


def inspect_widgets(im, game):
    require(hashlib.sha256(im.b).hexdigest() == BUILD, "Unsupported build for widget analysis")

    @lru_cache(None)
    def code(fn):
        return {pc: " ".join(op.split()) for pc, op in im.disasm(fn)}

    def expect(fn, pc, pattern):
        op = code(fn)[pc]
        require(re.fullmatch(pattern, op), f"unexpected operation at {pc:#x}: {op}")
        return op

    def trace(fn, pcs):
        return {hex(pc): code(fn)[pc] for pc in pcs}

    fields = parsers(im, expect)
    paths, ignored = native_paths(im, code)
    require(im.typename(0x2AF11E0) == ".?AVCModifierEntry@@" and
            im.ptr(0x2AF11E0) == 0x1DC1050, "wrong tooltip vtable")
    require(im.string(0x2AF1248) == "modifier_entry", "template name changed")
    expect(0x1DC0EF0, 0x1DC0FC4, r"mov DWORD PTR \[rbx\+0x28\],eax")
    expect(0x1DC2700, 0x1DC270A, r"mov DWORD PTR \[rcx\+0x28\],eax")
    expect(0xBDCCD0, 0xBDCECB, "call 0x1422c50d0")
    expect(0xBDCCD0, 0xBDD0B1, "call 0x14233b2d0")
    expect(0xBDCCD0, 0xBDD159, "jmp 0x140be0970")
    expect(0xBE0970, 0xBE0AB2, "call 0x140be0970")
    require(im.string(0x29D6A90) == "_instance", "renamed child")
    require(im.refs[0xB8E9A0] == [0xB8F4D0] and 0xB8E9E3 in im.xrefs("web_link"),
            "unrecognized callback")
    expect(0xB8E9A0, 0xB8E9D9, r"cmp r8,0x8")
    expect(0xB8E9A0, 0xB8E9DD, r"jne 0x140b8f183")
    expect(0xB8E9A0, 0xB8E9F9, r"je 0x140b8f183")
    require(slot(im, 0x2BCAEC8 + 113*8)["type"] == ".?AVCCallbackButtonStandard@@" and
            im.ptr(0x2BCAEC8 + 113*8) == 0x2358750, "button dispatch changed")
    require(any(im.owner(r) == 0x20F6B10 for r in im.xrefs("tweaker_button")), "alias button")
    topbar = (Path(game)/"interface/topbar.gui").read_text(encoding="utf-8-sig")
    bindings = {}
    for button, hook in [("officer_corp_button", 0x1935421), ("army_button", 0x193548D),
                         ("navy_button", 0x19354F5), ("air_button", 0x193555D)]:
        ref, = [pc for pc in im.xrefs(button) if im.owner(pc) == 0x1934990]
        require(ref < hook < ref+100, "top bar binding order")
        handler = expect(0x1934990, hook, r"lea rdx,\[rdi\+0x[0-9a-f]+\]")
        block, = re.findall(rf'name\s*=\s*"{button}"(.+?)shortcut\s*=\s*"([^"]+)"', topbar, re.S)
        bindings[button] = dict(shortcut=block[1], lookup=hex(ref), bind=hex(hook), observer=handler)

    return dict(executable_sha256=BUILD, fields=fields, references=paths,
                template_factory=template_factory(im, expect, trace),
                rejected_non_instruction_matches=ignored, top_bar=bindings,
                native_entry=dict(template="modifier_entry",
                    new=trace(0x1DC0EF0, (0x1DC0F1B, 0x1DC0F49, 0x1DC0F96, 0x1DC0FB4, 0x1DC0FBA,
                                         0x1DC0FBD, 0x1DC0FC1, 0x1DC0FC4, 0x1DC0FCA)),
                    reuse=trace(0x1DC2700, (0x1DC2700, 0x1DC2703, 0x1DC2707, 0x1DC270A, 0x1DC270D)),
                    description_calls=list(map(hex, im.calls(0x1DC1050, 0x5A2180)))),
                parenting=dict(
                    button_parent=trace(0x22C8AF0, (0x22C8B4A, 0x22C8B67, 0x22C8B80, 0x22C8BAB)),
                    script_child=trace(0xBDCCD0, (0xBDCD00, 0xBDCDB6, 0xBDCEA1, 0xBDCEB2, 0xBDCECB,
                                0xBDCEEB, 0xBDCEF0, 0xBDCF43, 0xBDCFA0, 0xBDD0B1, 0xBDD0B6,
                                0xBDD10C, 0xBDD131, 0xBDD138, 0xBDD159)),
                    descend=trace(0xBE0970, (0xBE098B, 0xBE0991, 0xBE09B9, 0xBE09C4, 0xBE0AA3, 0xBE0AB2))),
                tooltip_fields=trace(0x2365470, (0x236550A, 0x2365510, 0x236552E, 0x2365533,
                    0x2365553, 0x2365558, 0x2365610, 0x2365617, 0x2365681, 0x2365688, 0x236568D)),
                button_callback=dict(
                    parsed_fields=trace(0x22CA0D0, (0x22CA1F0, 0x22CA4AF, 0x22CA531, 0x22CA663,
                                                     0x22CA67A, 0x22CA687, 0x22CA693)),
                    registration=trace(0xB8F4D0, (0xB8F4D0, 0xB8F4D7, 0xB8F4D9)),
                    setter=trace(0x2358F70, (0x2358F70, 0x2358F77)),
                    dispatch=trace(0x23587F0, (0x23587F0, 0x2358803, 0x235880A, 0x2358811, 0x235881D)),
                    guard_literal="web_link",
                    guard=trace(0xB8E9A0, (0xB8E9D9, 0xB8E9DD, 0xB8E9E3, 0xB8E9ED, 0xB8E9F2,
                                           0xB8E9F4, 0xB8E9F7, 0xB8E9F9, 0xB8F183, 0xB8F19F))))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("game", type=Path)
    args = parser.parse_args()
    print(json.dumps(inspect_widgets(Image(args.game / "hoi4.exe"), args.game), indent=2))
