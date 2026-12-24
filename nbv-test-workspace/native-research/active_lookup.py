"""Compare the political-page tooltip, applied values and the script effect preview.

Reads an isolated copy of the supported game and the prior container inventory.
Run: python -B active_lookup.py runs/game --out evidence/active_lookup.json
"""
import argparse
from collections import defaultdict
from functools import lru_cache
from hashlib import sha256
import json
from pathlib import Path
import struct

from engine import BUILD, Image, require, variables
from object_routes import branch_candidates, variable_tables
from routes import pointers, slot


BASE = Path(__file__).resolve().parent
LEAVES = {0x7189B0: 0x7189B8, 0x1FC3790: 0x1FC379F, 0x20C0C0: 0x20C10A}


def unwind_groups(im):
    """Join compiler-split blocks using x64 UNW_FLAG_CHAININFO."""
    parent = {}
    for begin, _, unwind in struct.iter_unpack("<III", im.section(".pdata")):
        if not begin:
            continue
        header = im.u32(unwind)
        if header & 0x20:
            count = (header >> 16) & 0xFF
            parent[begin] = im.u32(unwind + 4 + 2*((count+1) & ~1))
    roots = {}
    for part, fn in parent.items():
        visited = {part}
        while fn in parent:
            require(fn not in visited, "cyclic unwind chain")
            visited.add(fn)
            fn = parent[fn]
        require(fn in im.funcs, "unresolved primary block")
        roots[part] = fn
    return roots


def scan(im, tooltip_slots):
    """Over-approximate near branches and known function-address references.

    This is a candidate search. Verify any positive result by instruction and
    by meaning before interpreting it as a script-accessible path.
    """
    saved = (BASE/"evidence/container_paths.json").read_bytes()
    previous = json.loads(saved)
    require(previous["executable_sha256"] == BUILD, "container inventory for wrong version")
    ideas = {int(s, 16) for s in previous["inventory"]["idea_field_candidates"]}
    groups = unwind_groups(im)
    known = set(im.funcs) | set(LEAVES)
    callbacks = variable_tables(im)
    entries = set(callbacks.values())
    require(entries <= known and not entries.intersection(groups), "unmapped callback")
    callers = defaultdict(set)

    def root(pc):
        return groups.get(pc, pc)

    def include(site, target):
        source = im.owner(site) or next((a for a, b in LEAVES.items() if a <= site < b), None)
        if source and root(source) != root(target):
            callers[root(target)].add(root(source))

    for pc, dest in branch_candidates(im, known):
        include(pc, dest)
    for dest in known:
        for pc in im.refs.get(dest, ()):
            include(pc, dest)
    # Include construction references to these specific slot-zero handlers.
    # That makes the search broader than explicit calls to the handler.
    for base, handler in tooltip_slots.items():
        for pc in im.refs.get(base, ()):
            include(pc, handler)

    def ancestors(seeds):
        require(seeds <= known, "unresolved reader")
        level = {root(pc) for pc in seeds}
        seen = level.copy()
        layers = []
        while level:
            layers.append(len(level))
            level = {src for dest in level for src in callers.get(dest, ())} - seen
            seen.update(level)
        return dict(seeds=sorted(map(hex, seeds)), candidate_nodes_including_seeds=len(seen),
                    nodes_by_depth=layers, callback_hits=sorted(map(hex, seen & entries)))

    named = variables(im)
    require(named["modifier"] == 0x15995D0 and named["stability"] == 0x15995A0 and
            {named["modifier"], 0x741B00} <= callers[0x5A68B0] and
            named["stability"] in callers[0x741B00], "lost aggregate controls")
    political = sorted(k for k, fn in named.items() if fn in callers[0x7189B0])
    require(len(political) == 8, "check politics control")
    return dict(container_inventory_sha256=sha256(saved).hexdigest(), callback_tables=len(callbacks),
                callback_entries=len(entries), unwind_blocks=len(im.funcs), merged_fragments=len(groups),
                extra_leaf_ends={hex(k): hex(v) for k, v in LEAVES.items()},
                politics_accessor_positive_controls=political,
                idea_candidates=ancestors(ideas | {0x408FE0, 0xC07650}),
                dynamic_lookup_membership_update=ancestors({0x5A36C0, 0x5A7AF0, 0x5A0120}),
                grid_and_tooltip=ancestors({0x1629F10, 0x1695DB0, 0x1CDE450, 0x1CE35A0,
                    0x1CE39C0, 0x5A1D40, 0x5A5BC0, 0x5A2B60, 0x1CDF7B0, 0x1CDF820, 0x1CDCA60}))


def audit(game):
    im = Image(game/"hoi4.exe")
    require(sha256(im.b).hexdigest() == BUILD, "unsupported build")

    @lru_cache(None)
    def code(fn):
        return {pc: " ".join(op.split()) for pc, op in im.disasm(fn)}

    def verify(points):
        rows = {}
        for pc, part in points.items():
            fn = im.owner(pc) or next(a for a, b in LEAVES.items() if a <= pc < b)
            text = code(fn)[pc]
            require(part in text, f"check {pc:#x}: {text}")
            rows[hex(pc)] = text
        return rows

    # Distinguish the item handler from its separate grid-item vtable.
    handlers = (0x1CDF820, 0x1CDF7B0, 0x17E95F0, 0x1FC3790)
    refs = pointers(im, handlers)
    slots = {address: fn for fn in handlers for address in refs[fn]}
    require(len(slots) == 8 and all(slot(im, a)["slot"] == 0 for a in slots), "handler slots")
    classes = {hex(a): dict(type=im.typename(a), handler=hex(fn),
                           table_references=list(map(hex, im.refs[a]))) for a, fn in slots.items()}
    require(slots[0x2A5FBA8] == slots[0x2A5FC80] == 0x1CDF7B0 and
            slots[0x2A5F8E0] == slots[0x2A5F998] == 0x1CDF820, "unexpected spirit callbacks")
    require(im.ptr(0x28078E0+7*8) == 0x386950 and im.ptr(0x28079B0+7*8) == 0x387460,
            "effect description callbacks")
    route = {}
    route["spirit_item_and_description"] = verify({
        0x162A1EE: "call 0x141cde450", 0x162A1F3: "0x142a5f8e0", 0x162A27E: "call 0x141cde450",
        0x162A283: "0x142a5f998", 0x1CDE46F: "rdi,r8", 0x1CDE4C4: "r9,rdi",
        0x1CDE4CE: "[rsi+0x8]", 0x1CDE4D2: "call 0x141cdb9d0", 0x1CDB9DA: "rdi,r9",
        0x1CDB9EC: "[rbx+0x18],rdi", 0x1CDE6EA: "rdx,rsi", 0x1CDE6ED: "[rax+0x238]",
        0x1CDFAA0: "[r15+0x8]", 0x1CDFAC1: "jmp 0x141cdca60", 0x1CDCA98: "[rcx+0x18]",
        0x1CDCABB: "call 0x14105c780", 0x1CDCE98: "call 0x14105ba70",
        0x1FC379A: "jmp 0x141cdca60"})
    route["dynamic_enabled_icon_and_value_copy"] = verify({
        0x162A310: "[rsi+0x20],0x0", 0x162A314: "je 0x14162a793",
        0x162A31A: "[rsi+0x18]", 0x162A31E: "[rax+0x18],0x0", 0x162A323: "je 0x14162a793",
        0x162A45C: "call 0x141ce39c0", 0x162A461: "rdx,rsi", 0x162A467: "call 0x141ce35a0",
        0x162A4C2: "0x142a5fba8", 0x162A4C9: "[rdi+0x18],rax",
        0x162A665: "0x142a5fc80", 0x162A66C: "[rdi+0x18],rax",
        0x1CE3A0B: "[rdi+0x18]", 0x1CE3A1C: "[r8+0x238]", 0x1CE3A6F: "[r8+0x238]",
        0x1CE35BE: "[rdx+0x18]", 0x1CE35C2: "[rcx+0x38],rax", 0x1CE35C6: "[rdx+0x20]",
        0x1CE35D7: "[rcx+0x40],al", 0x1CE35CA: "rdx,0x28", 0x1CE35D3: "[rcx+0x48]",
        0x1CE35F1: "r12,QWORD PTR [rdx]", 0x1CE3675: "rdx,r12", 0x1CE3678: "r8,0x3",
        0x1CE367C: "call 0x142611de0"})
    route["dynamic_tooltip_instance_values"] = verify({
        0x1CDF7E7: "[rbx+0x8]", 0x1CDF7EB: "call 0x1405a5bc0", 0x1CDF7FD: "call 0x1405a1d40",
        0x17E9CFE: "call 0x1405a5bc0", 0x17E9D0F: "call 0x1405a1d40",
        0x5A5BEB: "r15,rcx", 0x5A63CC: "[r15+0x18]", 0x5A63D0: "rax,0x1b8",
        0x5A6400: "[r15+0x28]", 0x5A6404: "[rax+rbx*8]", 0x5A640B: "je 0x1405a643b",
        0x5A6411: "[r12+rax*1]", 0x5A6436: "call 0x14059fe70", 0x5A643E: "r12,0xd8",
        0x5A64AB: "call 0x1405a30e0"})
    route["add_remove_preview_definition_values"] = verify({
        0x3BF50C: "call 0x1405a36c0", 0x3BF511: "[rbx+0x58],rax",
        0x386D27: "[r14+0x58]", 0x386D2B: "call 0x1405a2b60", 0x3870D3: "call 0x1405a2b60",
        0x387147: "[r14+0x58]", 0x38714B: "call 0x1405a2b60", 0x38784B: "call 0x1405a2b60",
        0x387BF9: "call 0x1405a2b60", 0x387C6C: "[r14+0x58]", 0x387C70: "call 0x1405a2b60",
        0x5A2B83: "rsi,rcx", 0x5A2BC6: "call 0x1405a35b0", 0x5A2C50: "[rsi+0x1b8]",
        0x5A2C57: "[rsi+0x1c4]", 0x5A2C90: "ebp,DWORD PTR [rdi]", 0x5A2C92: "[rdi+0x8]",
        0x5A2CA9: "call 0x14058d7a0", 0x5A2D28: "call 0x1405a4760", 0x5A2D2D: "rdi,0xd8"})
    route["aggregate_controls"] = verify({
        0x15996D4: "call 0x1405a68b0", 0x15995BB: "call 0x140741b00", 0x741CFB: "call 0x1405a68b0"})
    return dict(executable_sha256=BUILD, addressing="RVA keys, raw operands include image base",
                tooltip_slot_zero=classes, paths=route, candidate_reachability=scan(im, slots),
                comparison="Political tooltip pairs definition keys with copied instance values. "
                           "The add/remove effect description evaluates definition expressions in scope. "
                           "That preview alone cannot establish ownership or that enable passed.",
                limits="Offline only. Rel32 call/jump byte candidates, RIP-relative LEA references to known "
                       "function entries, and references to eight selected handler tables. Counts are "
                       "search nodes, not confirmed call edges. Unrecognized leaves, inlining, dispatch "
                       "through other pointers or callbacks and other ways to obtain objects may be missed.")


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("game", type=Path)
    p.add_argument("--out", type=Path)
    args = p.parse_args()
    result = json.dumps(audit(args.game), indent=2) + "\n"
    if args.out:
        args.out.write_text(result, encoding="utf-8", newline="\n")
    else:
        print(result, end="")
