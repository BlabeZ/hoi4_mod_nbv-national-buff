"""Offline, version-locked cross-checks for owned ideas and dynamic modifier instances."""
import argparse
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
import hashlib
import json
from pathlib import Path
import re
import struct

from engine import BUILD, Image, require, variables
from object_routes import branch_candidates


def tokens(im):
    """Read the lexer registrations, pairing each token number with its literal."""
    pattern = rb"\x8b\x15....\x48\x8b\x8c\x24....\xe8....\x4c\x8d\x05....\x8b\x10"
    start = 0x839b0
    names = {}
    for m in re.compile(pattern, re.S).finditer(im.text, start - im.code, im.funcs[start] - im.code):
        pc = im.code + m.start()
        token = im.u32(pc + 6 + struct.unpack_from("<i", m[0], 2)[0])
        rva = pc + 26 + struct.unpack_from("<i", m[0], 22)[0]
        names[token] = im.string(rva)
    return names


def fields(code, index, outreg):
    # Local alias candidates, without full control-flow analysis. Stop at return, overwrite or loss of aliases.
    aliases = {outreg}
    for pc, op in code[index + 1:index + 97]:
        if op.startswith(("ret", "int3", "jmp")):
            break
        if op.startswith("call"):
            aliases.difference_update(("rcx","rdx","rax","r8","r9","r10","r11"))
        for base, offset in re.findall(r"\[(r\w+)\+0x(50|5c)\]", op):
            if base in aliases:
                yield pc, offset, op.split()[0]
        write = re.match(r"(?:mov\w*|lea|add|sub|xor|and|or|pop|shr|shl)\s+([re]\w+),?(.*)", op)
        if write:
            dst = write[1]
            if dst[0] == 'e':
                dst = 'r' + dst[1:]
            if dst[-1] == 'd' and dst[1:2].isdigit():
                dst = dst[:-1]
            copy = op.startswith("mov ") and write[2] in aliases
            aliases.discard(dst)
            if copy:
                aliases.add(dst)
        if not aliases:
            break


def candidates(im):
    # .pdata blocks containing a country field, or calling the politics accessor.
    # Treat bytes only as a filter. Work on decoded instructions for the actual reads.
    raw = set()
    for offset in (0xe58, 0xe80, 0xe8c, 0xf90):
        pattern = rb"[\x8b\x8d\x63][\x80-\xbf]" + re.escape(struct.pack("<I", offset))
        raw.update(im.owner(im.code + m.start()) for m in re.finditer(pattern, im.text))
    raw.update(im.owner(pc) for pc, dst in branch_candidates(im, {0x7189b0}))
    return sorted(raw - {None})


def inventory(im):
    def scan(fn):
        code = list(im.disasm(fn))
        leads, reads, politics = [], [], []
        for i, (pc, op) in enumerate(code):
            if re.fullmatch(r"lea\s+r\w+,\[r(?!sp|bp)\w+\+0xe58\]", op):
                leads.append(pc)
            field = re.fullmatch(r"mov(?:sxd)?\s+r\w+,(?:QWORD|DWORD) PTR \[(r\w+)\+0x(e80|e8c)\]", op)
            if field and field[1] not in ("rsp", "rbp"):
                reads.append((pc, field[1], field[2]))
            inline = re.fullmatch(r"mov\s+(r\w+),QWORD PTR \[r(?!sp|bp)\w+\+0xf90\]", op)
            if inline or re.fullmatch(rf"call\s+{im.base + 0x7189b0:#x}", op):
                sites = list(fields(code, i, inline[1] if inline else "rax"))
                politics.append((pc, "inline" if inline else "accessor", sites))
        return fn, leads, reads, politics

    count = Counter()
    pairs, lists, vectors = {}, {}, {}
    blocks = candidates(im)
    with ThreadPoolExecutor(max_workers=4) as pool:
        for fn, leads, reads, politics in pool.map(scan, blocks):
            if leads:
                vectors[hex(fn)] = list(map(hex, leads))
            for base in sorted({reg for _, reg, _ in reads}):
                row = [(pc, field) for pc, reg, field in reads if reg == base]
                if {field for _, field in row} == {"e80", "e8c"}:
                    pairs.setdefault(hex(fn), []).extend(hex(pc) for pc, _ in row)
            for pc, kind, sites in politics:
                count[kind] += 1
                if sites:
                    lists.setdefault(hex(fn), []).append(dict(
                        source=hex(pc), kind=kind, fields={hex(site): "0x" + x for site, x, op in sites}))
    require(set(pairs) == {"0x1629f10", "0x1695db0"}, "check new dynamic-instance pairs")
    require("0x3f5620" in lists and "0x1f20000" in lists, "lost known idea readers")
    return dict(candidate_blocks=len(blocks), dynamic_data_count_pairs=pairs,
                container_address_candidates=vectors, politics_reads=dict(count),
                idea_field_candidates=lists)


def audit(game):
    im = Image(game / "hoi4.exe")
    digest = hashlib.sha256(im.b).hexdigest()
    require(digest == BUILD, "Re-evaluate paths for this executable.")
    names = tokens(im)
    cache = {}

    def op(pc):
        block = im.owner(pc) or pc
        if block not in cache:
            cache[block] = dict(im.disasm(block))
        return " ".join(cache[block][pc].split())

    def check(pc, part):
        require(part in op(pc), f"unexpected instruction at {pc:#x}: {op(pc)}")

    def slot(vt, name, index, fn):
        require(im.typename(vt) == ".?A" + name + "@@" and im.ptr(vt + index * 8) == fn,
                "unrecognized method " + name)

    def field(pc, key):
        token = int(op(pc).split("edx,")[1], 16)
        require(names[token] == key, "unknown serialized field " + key)
        return dict(site=hex(pc), token=hex(token), key=key)

    slot(0x2870270, "VCCountry", 2, 0x762910)
    slot(0x2870270, "VCCountry", 4, 0x74f4b0)
    slot(0x285fa68, "VCDynamicModifierContainer", 2, 0x65ab30)
    slot(0x285fa68, "VCDynamicModifierContainer", 4, 0x6589b0)
    slot(0x285fa18, "USDynamicModifierEntry@CDynamicModifierContainer", 2, 0x65ad10)
    slot(0x29d9138, "VCPoliticalStatus", 2, 0xc07650)
    for pc, fragment in (
        (0x7189b0, "rax,QWORD PTR [rcx+0xf90]"), (0x76311b, "[r14+0xf90]"),
        (0xc076ed, "[rbp+0x5c]"), (0xc07710, "[rbp+0x50]"),
        (0xc07718, "ebx,DWORD PTR [rbx+0x8]"), (0xc07768, "edx,ebx"),
        (0x762a95, "[r14+0xe58]"), (0x762aa4, "call 0x14254fd30"),
        (0x7535a5, "[rcx+0xe58]"), (0x6589b9, "cmp r8d,0x2965"),
        (0x6589d9, "[rcx+0x28]"), (0x59ae49, "0x14285fa18"),
        (0x65ab3f, "[rcx+0x28]"), (0x65ab46, "[rcx+0x34]"),
        (0x65ab6b, "call 0x14254fd30"), (0x65ab70, "add rbx,0x40"),
        (0x65ad16, "[rcx+0x18]"), (0x65ad22, "add r8,0x28"), (0x65ad39, "[rsi+0xc]"),
        (0x65ad53, "[rsi+0x8]"), (0x65ad71, "[rsi+0x34]"), (0x65ada0, "[rsi+0x28]"),
        (0x65adaa, "[rdx+rax*8]"), (0x65adae, "call 0x142550810"),
        (0x65adf4, "[rsi+0x20]"), (0x65ae06, "[rsi+0x10]"),
        (0x5a0496, "[rsi+0x28]"), (0x5a049a, "[rcx+rbx*8],rax"),
        (0x5a04ab, "[r15+0x1b8]"), (0x5a04b2, "[rdi+rax*1]"),
    ):
        check(pc, fragment)
    output = dict(
        country_writer="0x762910", politics_writer="0xc07650", container_writer="0x65ab30",
        instance_writer="0x65ad10", evaluation_value_store="0x5a049a",
        country_fields=[field(0x763122, "politics"), field(0x762a9c, "dynamic_modifier")],
        politics_fields=[field(0xc076d0, "ideas"), field(0xc07807, "timed_idea")],
        dynamic_container_field=field(0x65ab63, "modifier"),
        dynamic_entry_fields=[field(0x65ad2f, "modifier"), field(0x65ad42, "state"), field(0x65ad64, "tag"),
                              field(0x65ad77, "value"), field(0x65adf9, "enabled"), field(0x65ae14, "days")],
        note="Serialization code only. Value entries are positional. Matching keys need the loaded definition.")

    slot(0x2a2d500, "VCEventWindow", 0, 0x12cd520)
    slot(0x28078e0, "V?$CAddRemoveDynamicModifierEffect@$00", 13, 0x35d820)
    slot(0x28079b0, "V?$CAddRemoveDynamicModifierEffect@$0A@", 13, 0x35db30)
    slot(0x2816310, "VCHasIdeaWithTraitTrigger", 22, 0x3f5620)
    slot(0x281c3e0, "VCAmountTakenIdeasTrigger", 23, 0x408fe0)
    for pc, fragment in (
        (0x35da12, "call 0x14059fbe0"), (0x35da2a, "call 0x14065aa70"),
        (0x35dd12, "call 0x140659cf0"), (0x3f4a9a, "call 0x1405a7af0"),
        (0x71349c, "call 0x14059e880"), (0x59e88a, "0x14285fa68"),
        (0x71571d, "call 0x14059efb0"), (0x59efd8, "[rbx],rax"),
        (0x72c23f, "call 0x1405a0950"), (0x5a097e, "add rdi,0x40"),
        (0x5a098d, "[rbx+0x34],esi"), (0x731174, "call 0x1405a0f40"),
        (0x731310, "call 0x1405a7880"),
        (0x725f1f, "call 0x1405a0120"), (0x65aae8, "[rbx+0x10],r14d"),
        (0x3f57dc, "[rax+0x50]"), (0x3f57e0, "[rax+0x5c]"),
        (0x3f57f8, "[rax+0xb0c]"), (0x3f5804, "[rax+0xb00]"),
        (0x3f5810, "cmp QWORD PTR [rax],rbx"), (0x3f5838, "mov al,0x1"),
        (0x40900c, "call 0x1407189b0"), (0x409014, "r13,rax"),
        (0x409231, "[r13+0x5c]"), (0x409250, "[r13+0x50]"),
        (0x40925b, "call 0x141059b70"), (0x409260, "[rax+0x78],0x1"),
        (0x409264, "je 0x1404092f4"), (0x40926e, "jne 0x1404092f4"),
        (0x40927f, "jne 0x1404092f4"), (0x4092f2, "inc ebp"), (0x409305, "eax,ebp"),
        (0x162a16b, "call 0x141059b70"), (0x162a170, "[rax+0x78],0x1"),
        (0x162a174, "jne 0x14162a2c7"), (0x1f20086, "call 0x141059b70"),
        (0x1f2008b, "[rax+0x78],0x1"), (0x1f2008f, "je 0x141f2012e"),
        (0x1f2012e, "add r15,0x8"), (0x1f7c7e4, "[rax+0x50]"),
        (0x1f7c7ee, "call 0x141f7bee0"), (0x1f7bf05, "[rcx+0xc]"),
        (0x1f7c80c, "call 0x141f7bac0"), (0x1f831e3, "call 0x141f7c6c0"),
        (0xfd90, "0x14027d7d0"), (0x27d92b, "[rax+0x50]"), (0x27d92f, "[rax+0x5c]"),
    ):
        check(pc, fragment)
    require(0xfd46 in im.xrefs("list_ideas") and im.owner(0xfd46) == im.owner(0xfd90),
            "console command moved")
    require(0x1f83080 in {im.owner(site) for site in im.xrefs("design_team_icon")}, "design team")
    require(im.typename(0x2b10690) == ".?AVCIntelLedgerIdeaEntry@@" and
            0x1f1bded in im.refs[0x2b10690], "ledger entry")
    panels = {}
    for fn in (0x1f2ec00, 0x1f3b720, 0x1f450d0, 0x1f4f4b0):
        sites = im.calls(fn, 0x1f20000)
        require(len(sites) == 1 and im.calls(fn, 0x1f1bd40), "ledger panel mismatch")
        panels[hex(fn)] = hex(sites[0])

    for label, fn in (("country.calc_modifier", 0x723f00), ("country.daily", 0x7307f0)):
        require(fn in {im.owner(site) for site in im.xrefs(label)}, "country routine label changed")
    scan = inventory(im)
    variable_names = variables(im)
    touched = sorted(key for key, fn in variable_names.items() if hex(fn) in scan["idea_field_candidates"])
    return dict(executable_sha256=digest, addressing="RVA", serialization=output,
                recognized_country_paths={
                    "0x35d820": "add dynamic modifier or update duration",
                    "0x35db30": "remove dynamic modifier",
                    "0x3f48b0": "has_dynamic_modifier",
                    "0x712de0": "construct container",
                    "0x714ce0": "release storage",
                    "0x723f00": "country.calc_modifier",
                    "0x72bf60": "clear instances",
                    "0x7307f0": "country.daily",
                    "0x74f4b0": "country reader",
                    "0x762910": "country writer"},
                excluded_container_match={"0x12cd520": "CEventWindow destructor"},
                additional_idea_readers={
                    "has_idea_with_trait": {"fn": "0x3f5620", "trait_match": "0x3f5810", "returns": "boolean"},
                    "amount_taken_ideas": {"fn": "0x408fe0", "skip_spirits": "0x409264", "returns": "count"},
                    "intel_ledger": {"fn": "0x1f20000", "skip_spirits": "0x1f2008f", "panels": panels},
                    "design_team_icon": {"fn": "0x1f83080", "selection": "0x1f7bee0"},
                    "list_ideas": {"fn": "0x27d7d0", "registration": "0xfd90", "context": "console"}},
                explicit_country_callbacks_with_idea_field_candidates=touched, inventory=scan,
                limits=("Version-specific static evidence. The inventory checks unindexed displacement loads "
                        "inside unwind blocks. Idea aliases are candidates within 96 subsequent instructions. "
                        "Branches, stack spills, inlining and indirect access can hide or mimic reads. "
                        "Serialization is not a script API."))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("game", type=Path)
    print(json.dumps(audit(parser.parse_args().game), indent=2))
