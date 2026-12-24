"""Reproduce native overview button bindings with Python and objdump, offline.

python -B topbar_paths.py runs/game --out evidence/topbar_paths.json
All addresses below are RVAs for the build checked by engine.py.
"""
import argparse
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
from functools import lru_cache
import hashlib
import json
from pathlib import Path
import re

from engine import BUILD, Image, require
from routes import branches, pointers


SWITCH, ENSURE = 0xBC4F20, 0xBC0F50
SETUP, INIT, GLUE = 0x1934990, 0x1925490, 0x1924DD0
# Button name -> (observer field use in Setup, handler, optional service selector)
BUTTONS = {
    "army_button": (0x193548D, 0x1936E10, 0x17ADBB0),
    "navy_button": (0x19354F5, 0x1937190, 0x17ADCF0),
    "air_button": (0x193555D, 0x1936D90, 0x17ADB50),
    "officer_corp_button": (0x1935421, 0x1937210, None),
}


def inspect_topbar(im, game):
    require(hashlib.sha256(im.b).hexdigest() == BUILD, "Unrecognized executable")

    @lru_cache(None)
    def code(fn):
        return {pc: " ".join(op.split()) for pc, op in im.disasm(fn)}

    def expect(fn, pc, op):
        require(code(fn).get(pc) == op, f"Unexpected instruction at {pc:#x}")

    def leaf(pc):
        # The x64 unwind table skips these tiny functions. One follows a ret
        # directly instead of being separated by int3 padding.
        if pc == 0x17B900C:
            return 0x17B9000
        pad = im.text[pc-im.code-40:pc-im.code].rfind(b"\xcc")
        require(pad >= 0, f"Unknown leaf near {pc:#x}")
        return pc-40+pad+1

    def decode(item):
        owner, pairs = item
        rows = []
        for pc, dst in pairs:
            start = owner or leaf(pc)
            ops = code(start)
            op = ops.get(pc, "")
            require(re.fullmatch(rf"(call|j\w+) {im.base+dst:#x}", op), f"Unverified branch {pc:#x}")
            arg = None
            if dst in (SWITCH, ENSURE):
                # Last local write to the Windows x64 second argument. Report
                # register and memory sources verbatim, never guess their IDs.
                pcs = list(ops)
                i = pcs.index(pc)
                for pos in reversed(pcs[max(0, i-14):i]):
                    inst = ops[pos]
                    require(not inst.startswith(("call ", "jmp ", "ret")), f"Ambiguous EDX {pc:#x}")
                    if re.match(r"(mov|xor) edx,", inst):
                        arg = (pos, inst)
                        break
                require(arg, f"No local argument at {pc:#x}")
            rows.append((dst, (start, pc, op.split()[0], arg)))
        return rows

    targets = {x for _, h, sel in BUTTONS.values() for x in (h, sel) if x}
    refs = pointers(im, targets)
    direct = defaultdict(list)
    with ThreadPoolExecutor(4) as pool:
        scans = pool.map(decode, branches(im, targets | {SWITCH, ENSURE}).items())
        for group in scans:
            for dst, branch in group:
                direct[dst].append(branch)

    def sites(dest):
        return {hex(pc): [hex(start), op, *([hex(arg[0]), arg[1]] if arg else [])]
                for start, pc, op, arg in sorted(direct[dest])}

    require(im.typename(0x2A98070) == ".?AVCTopBar@@" and 0x1925517 in im.refs[0x2A98070], "CTopBar")
    require("CLegacyButtonObserverGlue@VCTopBar" in im.typename(0x2A97F90)
            and 0x1924EE3 in im.refs[0x2A97F90], "Observer class changed")
    gui = (game / "interface/topbar.gui").read_text(encoding="utf-8-sig")
    bindings = {}
    for button, (bind, handler, selector) in BUTTONS.items():
        match, = re.finditer(rf'name\s*=\s*"{button}"(?:(?!buttonType).)*?shortcut\s*=\s*"([^"]+)"', gui, re.S)
        lookup, = [pc for pc in im.xrefs(button) if im.owner(pc) == SETUP]
        require(lookup < bind < lookup+100, button)
        field = re.fullmatch(r"lea rdx,\[rdi\+(0x[0-9a-f]+)\]", code(SETUP)[bind])[1]
        load, = [pc for pc, op in code(INIT).items() if op == f"lea rcx,[rsi+{field}]"]
        addr, = im.refs[handler]
        require(not direct[handler] and not refs[handler] and load < addr < load+0x159, button)
        require(code(INIT)[addr].endswith(f"# {im.base+handler:#x}"), button)
        expect(INIT, addr+7, "mov QWORD PTR [rbp+0x0],rax")
        expect(INIT, load+0x152, "lea r8,[rbp+0x0]")
        expect(INIT, load+0x159, f"call {im.base+GLUE:#x}")
        hits = [(pc, arg[1]) for start, pc, _, arg in direct[SWITCH] if start == handler]
        require([op for _, op in hits] == (["mov edx,0x12"]*2 if selector else ["mov edx,0x13"]), button)
        if selector:
            require(any(fn == handler for fn, *_ in direct[selector]), button)
        bindings[button] = dict(shortcut=match[1], gui_line=gui.count("\n", 0, match.start())+1,
            lookup=hex(lookup), bind=hex(bind), observer_offset=field, init=hex(load),
            handler_lea=hex(addr), glue_call=hex(load+0x159), handler=hex(handler),
            handler_direct_branches=[], handler_absolute_pointers=[],
            window_id="0x12" if selector else "0x13", switch_sites=[hex(pc) for pc, _ in hits],
            selector=hex(selector) if selector else None, all_selector_sites=sites(selector) if selector else {})

    expect(ENSURE, 0xBC0F6F, "mov edi,edx")
    expect(ENSURE, 0xBC0FE3, "mov edx,edi")
    counts = Counter(arg[1] for t in (SWITCH, ENSURE) for *_, arg in direct[t])
    opcodes = Counter(op for t in (SWITCH, ENSURE) for _, _, op, _ in direct[t])
    require((len(direct[SWITCH]), len(direct[ENSURE]), counts["mov edx,0x12"],
             counts["mov edx,0x13"]) == (37, 82, 8, 6), "Switch inventory changed")
    docs = game / "documentation"
    console = (docs / "console_commands_documentation.md").read_text(encoding="utf-8-sig")
    effects = (docs / "effects_documentation.md").read_text(encoding="utf-8-sig")
    tokens = r"window|\bwnd\b|click_button|open_gui|console_command"
    matches = sorted(set(re.findall(tokens, effects, re.I)))
    require("## window\n* Aliases: wnd" in console and 0x6F31 in im.xrefs("window")
            and 0x6F4F in im.xrefs("wnd") and im.refs[0x2B0F40] == [0x6F7B], "Console binding")
    require(not any(fn == 0x2B0F40 for rows in direct.values() for fn, *_ in rows), "Console dispatch")
    return dict(executable_sha256=BUILD, address_format="RVA", topbar_setup=hex(SETUP),
        topbar_constructor=hex(INIT), observer_constructor=hex(GLUE), bindings=bindings,
        console=dict(command="window", alias="wnd", handler="0x2b0f40",
                     documentation_line=console[:console.index("## window\n")].count("\n")+1,
                     direct_calls_to_traced_targets=[], effects_doc_pattern=tokens, effects_doc_matches=matches),
        scope="Direct branches only. Local EDX writes do not resolve indirect calls or prove script access.",
        site_format="branch RVA -> [unwind block or leaf, opcode, optional EDX write RVA and instruction]",
        sites_total=sum(counts.values()), branch_opcodes=dict(opcodes), edx_writes=dict(sorted(counts.items())),
        switch=dict(rva=hex(SWITCH), count=len(direct[SWITCH]), sites=sites(SWITCH)),
        ensure=dict(rva=hex(ENSURE), count=len(direct[ENSURE]), sites=sites(ENSURE)))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("game", type=Path)
    parser.add_argument("--out", type=Path)
    args = parser.parse_args()
    evidence = json.dumps(inspect_topbar(Image(args.game / "hoi4.exe"), args.game), indent=2)
    if args.out:
        args.out.write_text(evidence+"\n", encoding="utf-8", newline="\n")
    else:
        print(evidence)
