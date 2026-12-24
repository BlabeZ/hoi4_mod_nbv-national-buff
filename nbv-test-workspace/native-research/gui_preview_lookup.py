"""Check scripted_gui [!name] substitution and effect preview on the pinned build.

Read only, using the local game image and objdump. No process or profile access.
"""
import argparse
from functools import cache
from hashlib import sha256
import json
from pathlib import Path

from engine import BUILD, Image, require
from grid_keys import _names
from routes import branches


def inspect(game):
    im = Image(game / "hoi4.exe")
    require(sha256(im.b).hexdigest() == BUILD, "unsupported build")

    @cache
    def code(fn):
        return {pc: " ".join(op.split()) for pc, op in im.disasm(fn)}

    def at(site):
        # Two leaf getters lack unwind metadata on this build.
        fn = im.owner(site) or {0x2365108: 0x23650f0, 0x2365138: 0x2365120}.get(site)
        require(fn, f"unresolved owner at {site:#x}")
        return code(fn)[site]

    def match(site, expected):
        if isinstance(expected, int):
            expected = f"call {im.base + expected:#x}"
        require(at(site) == expected, f"check {site:#x} {at(site)}")

    tokens = _names(im)
    names = {0x16c: "pdx_tooltip", 0x16d: "pdx_tooltip_delayed",
             0x3484: "dirty", 0x3a6c: "triggers", 0x3a6f: "effects",
             0x20c: "index", 0x308: "value"}
    require(all(tokens[i] == {name} for i, name in names.items()), "changed parser tokens")
    for tid, target in [(0x3a6f, 0x1643590), (0x3a6c, 0x1643740)]:
        i = im.b[im.offset(0x1644390 + tid - 0x3a6c)]
        require(im.u32(0x1644350 + 4*i) == target, "check template parser")

    # Both immediate and delayed localized strings pass through the same
    # expansion function during an updater pass. Cross-check both call sites.
    expand = 0xbe0100
    refs = branches(im, {expand})
    require(refs == {0xbe13b0: [(0xbe1c22, expand), (0xbe1c49, expand)]},
            "check direct expansion callers")
    for pc in (0xbe1c22, 0xbe1c49):
        match(pc, expand)

    # The CEffect ctor writes its vtable. The same slot is reached from
    # expansion and the event path checked separately by meta_preview.py.
    slots = {}
    for table, tag in [(0x285e230, "CEffect"), (0x2800c00, "CMetaEffect"),
                       (0x2a3ee48, "CEffectTooltipEffect")]:
        require(im.typename(table) == ".?AV" + tag + "@@", tag)
        slots[tag] = hex(im.ptr(table + 8 * 8))
    require(slots == {"CEffect": "0x587ae0", "CMetaEffect": "0x385300",
                      "CEffectTooltipEffect": "0x587ae0"}, "check effect tables")
    require(at(0x585a3c).endswith("# 0x14285e230"), "not an effect")
    require(im.typename(0x29d7950) == ".?AVCScriptedWindowGUIUpdater@@" and
            im.ptr(0x29d7950) == 0xbdeb90, "check tooltip getter")
    require(at(0xbdbb60).endswith("# 0x1429d7950"), "wrong updater")
    for site, op in {
        0x2365502: "sub ecx,0xa5", 0x236550a: "sub ecx,0xc7",
        0x2365510: "je 0x14236553c", 0x2365512: "cmp ecx,0x1",
        0x2365558: "mov QWORD PTR [rdi+0x90],rax", 0x2365533: "mov QWORD PTR [rdi+0x98],rax",
        0xbddc96: 0x23650f0, 0xbddca4: 0x2365120, 0xbddd2d: "mov dl,0x5b",
        0xbddd40: "mov dl,0x5b", 0xbddfd1: "lea rcx,[rbx+0xad0]", 0xbddfdc: 0xbda640,
        0x1643638: 0x585a20, 0x1643657: "lea rcx,[r13+0xe8]", 0x1643667: 0x16418a0,
        0x1643682: "mov QWORD PTR [rdi+0x30],rbx", 0x1643807: "lea rcx,[r13+0x128]",
        0x1643817: 0x16418a0, 0xbe013c: "mov eax,0x215b", 0xbe0162: "mov WORD PTR [rsp+0x30],ax",
        0xbe01f6: "cmp BYTE PTR [rax],0x5d", 0xbe0205: "lea r8d,[rbx+0x2]",
        0xbe023e: "mov r15,QWORD PTR [rdi+0x20]", 0xbe0308: "cmp rbx,QWORD PTR [r15+0xf0]",
        0xbe0311: "mov rcx,QWORD PTR [rbx+0x30]", 0xbe031c: "je 0x140be03c1",
        0xbe0330: "call QWORD PTR [rax+0x40]", 0xbe0478: "cmp rbx,QWORD PTR [r15+0x130]",
        0xbe04ac: "call QWORD PTR [rax+0x60]", 0xbe07f3: "jmp 0x140be0139",
        0x15dcbbb: "call QWORD PTR [rax+0x40]", 0x587cf6: "call QWORD PTR [rax+0x40]",
        0x385353: 0x14c4340, 0x38539f: 0x587ae0,
        0xbe1c7c: "add rbx,0x48", 0xbe1d58: "add rbx,0x68",
        0xbdebe6: "lea rdx,[rcx+0x48]", 0xbdec1f: "add rdx,0x68",
        0x16432f0: "cmp r8d,0x3484", 0x16432fd: "add rcx,0x530", 0xbdf5f1: "add rcx,0x530",
        0xbdf615: 0x58d7a0, 0xbdf702: 0xbe13b0, 0xbdf715: 0xbe13b0, 0xbe3528: 0xbe13b0,
        0xbe3443: 0x3d7cb0, 0xbe34c2: 0x3d7cb0,
    }.items():
        match(site, op)
    paths = {
        "field_registration": [0x2365502, 0x236550a, 0x2365510, 0x2365512, 0x2365515,
                               0x236552e, 0x2365533, 0x2365553, 0x2365558, 0x2365108, 0x2365138],
        "updater": [0xbdbb60, 0xbdbb8b, 0xbdbd33, 0xbdbd41, 0xbdbd45, 0xbe09c4, 0xbe0a05,
                    0xbe0a46, 0xbddc96, 0xbddca4, 0xbddd2d, 0xbddd34, 0xbddd40, 0xbddd47,
                    0xbddd4e, 0xbddfd1, 0xbddfdc, 0xbddfeb],
        "effects_and_triggers": [0x1643562, 0x164357b, 0x1643583, 0x1643638, 0x585a3c, 0x1643654,
                                 0x1643657, 0x1643667, 0x1643682, 0x16437e8, 0x1643807, 0x1643817],
        "expand_token": [0xbe013c, 0xbe0162, 0xbe0177, 0xbe01f6, 0xbe0205, 0xbe0213, 0xbe023e,
                         0xbe02db, 0xbe0308, 0xbe0311, 0xbe031c, 0xbe0328, 0xbe0330, 0xbe0478,
                         0xbe04ac, 0xbe0517, 0xbe0596, 0xbe05de, 0xbe062c, 0xbe07f3],
        "same_preview": [0x15dcbbb, 0x587cf6, 0x385353, 0x38539f],
        "cache_write": [0xbe13c9, 0xbe1bb4, 0xbe1bc3, 0xbe1bfe, 0xbe1c05, 0xbe1c17, 0xbe1c22,
                        0xbe1c2e, 0xbe1c3f, 0xbe1c49, 0xbe1c6d, 0xbe1c7c, 0xbe1d49, 0xbe1d58,
                        0xbe1ebc, 0xbe1eca],
        "cache_getter": [0xbdeb9a, 0xbdebae, 0xbdebc0, 0xbdebcb, 0xbdebe6, 0xbdebef, 0xbdec0f,
                         0xbdec14, 0xbdec1f, 0xbdec3e, 0xbdec48],
        "dirty": [0x16432f0, 0x16432fd, 0xbdf5f1, 0xbdf615, 0xbdf698, 0xbdf69f, 0xbdf6a1,
                  0xbdf6a6, 0xbdf6b3, 0xbdf6c1, 0xbdf6d2, 0xbdf6db, 0xbdf702, 0xbdf709,
                  0xbdf70c, 0xbdf715],
        "row_update": [0xbe237f, 0xbe2ed4, 0xbe2ef3, 0xbe31ea, 0xbe3416, 0xbe3422, 0xbe3443,
                       0xbe3494, 0xbe34c2, 0xbe3528],
    }
    return {
        "sha256": BUILD, "addressing": "Keys and slots use RVA. Operands use image base.",
        "fields": {hex(i): name for i, name in names.items()},
        "effect_preview_slots": slots, "gui_updater_getter": "0xbdeb90",
        "paths": {name: {hex(site): at(site) for site in sites} for name, sites in paths.items()},
        "interpretation": [
            "The updater copies immediate and delayed localized tooltip strings containing '['."
            " It expands [!name] before final localization, looking up the exact name in the"
            " scripted GUI's effects dictionary first, then triggers if absent.",
            "The effect path dispatches slot 8, the same preview slot used by event options."
            " The updater writes output to +0x48 and +0x68 of each 0x88-byte record."
            " The hover handler copies the strings from these same fields.",
            "Rendering occurs during GUI update. A visible, already open window can skip this"
            " update on unchanged dirty value. Initial display and forced updates can bypass it."
            " Dynamic-list children reach the same updater after two variable assignments.",
        ],
        "limits": [
            "Static review only. Does not measure row cost, establish a complete refresh schedule,"
            " or verify specific localization keys, variable values or resulting text in a game.",
            "Use non-recursive marker names. The expansion loop searches the substituted result"
            " again. Do not assume unexpected third-party text containing [!...] is inert.",
        ],
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("game", type=Path)
    parser.add_argument("--out", type=Path)
    args = parser.parse_args()
    result = json.dumps(inspect(args.game), indent=2) + "\n"
    if args.out:
        args.out.write_text(result, encoding="utf-8", newline="\n")
    else:
        print(result, end="")
