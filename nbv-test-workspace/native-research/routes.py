"""Read-only inventory of references to the native HOI4 modifier description routine."""
import argparse
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
import hashlib
import json
from pathlib import Path
import re
import struct

from engine import BUILD, Image, require
from object_routes import variable_tables

DESCRIBE = 0x5A2180
WRAPPERS = (0x5A2E60, 0x5A2F90)
TARGETS = (DESCRIBE,) + WRAPPERS


def branches(im, targets):
    """Candidate rel32 calls, tail jumps and conditional branches, plus short jumps."""
    hits = defaultdict(list)
    for m in re.finditer(rb"[\xe8\xe9]|\x0f[\x80-\x8f]", im.text):
        if m.end()+4 > len(im.text):
            continue
        start = m.start()
        site = im.code + start
        dest = im.code + m.end() + 4 + struct.unpack_from("<i", im.text, m.end())[0]
        if dest in targets:
            hits[im.owner(site)].append((site, dest))
    for dest in targets:
        for site in range(dest-129, dest+127):
            off = site-im.code
            if im.text[off] in (0xeb, *range(0x70, 0x80)) and site+2+struct.unpack_from("<b",im.text,off+1)[0] == dest:
                hits[im.owner(site)].append((site, dest))
    return hits


def pointers(im, targets):
    hits = defaultdict(list)
    for name, (start, raw, length) in im.sections.items():
        # Search for high dwords first so unaligned pointers are considered too.
        high = struct.pack("<I", im.base >> 32)
        for m in re.finditer(re.escape(high), im.b[raw:raw+length]):
            if m.start() < 4:
                continue
            fn = struct.unpack_from("<Q",im.b,raw+m.start()-4)[0]-im.base
            if fn in targets:
                hits[fn].append(start+m.start()-4)
    return hits


def slot(im, at):
    for n in range(256):
        base = at - 8*n
        try:
            t = im.typename(base)
            if t.startswith(".?A"):
                return {"type":t, "slot":n, "table":hex(base)}
        except (ValueError,struct.error):
            pass
        if not im.code <= im.ptr(base-8) < im.code+len(im.text):
            break
    return {"pointer":hex(at)}


def literals(im, code):
    for pc,op in code:
        if not op.startswith("lea ") or "# 0x" not in op:
            continue
        rva = int(op.split("# ")[1],16)-im.base
        try:
            s = im.string(rva)
            if re.fullmatch(r"[A-Za-z0-9_./:$| \-]{3,105}",s):
                yield pc,s
        except ValueError:
            pass


def describe_fn(im, fn, sites):
    code = list(im.disasm(fn))
    possible = dict(sites)
    found = []
    for i,(pc,op) in enumerate(code):
        if pc not in possible:
            continue
        target = possible[pc]
        if not re.fullmatch(rf"(call|j\w+)\s+{target+im.base:#x}",op):
            continue
        reg = "r8" if target==DESCRIBE else "r9"
        arg = "?"
        for prev, ins in reversed(code[max(i-40,0):i]):
            if ins.startswith(("call ","jmp ","ret")):
                break
            if re.match(rf"(mov\w*|lea|xor|and|or|add|sub)\s+{reg}d?,",ins):
                arg = ins.split(",",1)[1] if ins.startswith("mov ") else " ".join(ins.split())
                break
        found.append({"pc":hex(pc), "to":hex(target), "op":op.split()[0], "id_operand":arg})
    return dict(fn=hex(fn), calls=found, strings=list(dict.fromkeys(s for pc,s in literals(im,code))))


def formatters(im, game):
    """Recover formatter registrations using both registration routines and the key copies."""
    doc = (game/"documentation/loc_formatter_documentation.md").read_text(encoding="utf-8-sig")
    keys = set(re.findall(r"^## (\w+)$",doc,re.M))
    registration = {0x577170,0x24337c0}
    result = {}
    for fn, pairs in branches(im,registration).items():
        code = dict(im.disasm(fn))
        require({dst for pc,dst in pairs if re.fullmatch(rf"call\s+{im.base+dst:#x}",code[pc])}
                == registration,"changed formatter registration")
        refs = [int(op.split("# ")[1],16)-im.base for op in code.values() if "# 0x" in op]
        callbacks = [p for p in refs if im.code <= p < im.code+len(im.text)]
        names = []
        for p in refs:
            try:
                if im.string(p) in keys:
                    names.append(im.string(p))
            except ValueError:
                pass
        require(len(set(names))==1 and len(callbacks)==3 and names[0] not in result,
                "unexpected formatter key or callbacks")
        result[names[0]] = dict(registration=hex(fn),callbacks=list(map(hex,callbacks)))
    require(set(result)==keys, "formatters differ from the shipped documentation")
    return result


def guards(im):
    """The optional output passed by these script number readers is null."""
    routes = {}
    for key, source, clear, call, target, save, reg, test, jump, skip in (
        ("stability",0x15995a0,0x15995b2,0x15995bb,0x741b00,0x741b21,"rdi",0x742333,0x742336,0x7424c2),
        ("decryption_speed",0x159b990,0x159b9b7,0x159b9c4,0x149c2b0,0x149c2cc,"rbx",0x149c348,0x149c34b,0x149c953),
    ):
        a,b = dict(im.disasm(source)),dict(im.disasm(target))
        require(a[clear].split()==["xor","r8d,r8d"] and a[call].split()==["call",hex(im.base+target)]
                and b[save].split()==["mov",reg+",r8"] and b[test].split()==["test",reg+","+reg]
                and b[jump].split()==["je",hex(im.base+skip)],"optional output guard changed")
        sites = im.calls(target,DESCRIBE)
        require(sites and all(jump<pc<skip for pc in sites), "unexpected call outside guard")
        routes[key] = dict(callback=hex(source),zero_argument=hex(clear),shared_function=hex(target),
                           null_check=hex(test),skip_to=hex(skip),skipped_calls=list(map(hex,sites)))
    # Win64: the caller's [rsp+0x20] becomes [entry_rsp+0x28] after CALL.
    # The callee sets rbp=entry_rsp-0xe48, so this is [rbp+0xe70].
    tech = dict(im.disasm(0x57b4c0))
    body = dict(im.disasm(0xf5ce60))
    cost = dict(im.disasm(0xf60e10))
    require(tech[0x57b5b4].split()==["mov","BYTE","PTR","[rsp+0x20],0x0"] and
            tech[0x57b5cc].split()==["call","0x140f5ce60"] and
            body[0xf5ce60].split()==["mov","rax,rsp"] and
            body[0xf5ce7b].split()==["lea","rbp,[rax-0xe48]"] and
            body[0xf5d402].split()==["cmp","BYTE","PTR","[rbp+0xe70],0x0"] and
            body[0xf5d409].split()==["je","0x140f5d924"] and
            body[0xf5d442].split()==["call","0x140f60e10"] and
            cost[0xf613b1].split()==["call","0x1405a2180"], "technology cost path changed")
    routes["tech_effect"] = dict(formatter_call="0x57b122", disabled_option="0x57b5b4",
                                 option_check="0xf5d402", skip_to="0xf5d924",
                                 skipped_cost_call="0xf5d442", nested_description_call="0xf613b1")
    return routes


def hq(im):
    """Check who feeds the variable-ID template renderer."""
    result = {}
    for f,t in [(0x175c440,0x17f92e0),(0x1805760,0x17f92e0),(0x17f92e0,0x1546d00),(0x1546d00,DESCRIBE)]:
        call, = im.calls(f,t)
        result[hex(f)] = dict(to=hex(t), site=hex(call))
        if t==0x17f92e0:
            require("hq_modifiers_list" in [s for pc,s in literals(im, im.disasm(f))],"different UI owner")
    return result


def upstream(im, records, format_table):
    """Reverse edges one more level, then follow direct candidates towards script callbacks.

    Decoding every upstream byte as an opcode would give false positives, so verify
    the second level and over-approximate only the deeper negative reachability test.
    """
    seen = {DESCRIBE}
    frontier = {int(r["fn"],16) for r in records} - seen
    callbacks = set(variable_tables(im).values())
    format_callbacks = {int(s,16) for row in format_table.values() for s in row["callbacks"]}
    paths = {int(r["fn"],16):[(int(r["calls"][0]["pc"],16),int(r["calls"][0]["to"],16))]
             for r in records}
    summary = []
    incoming = defaultdict(list)
    for depth in range(2, 6):
        seen.update(frontier)
        hits = branches(im, frontier)
        uncovered = hits.pop(None, [])
        for f in sorted(set(hits)-seen):
            pc,t = hits[f][0]
            paths[f] = [(pc,t)]+paths[t]
        if depth == 2:
            def decode(fn):
                code = dict(im.disasm(fn))
                return [(site,t) for site,t in hits[fn] if
                        re.fullmatch(rf"(call|j\w+)\s+{im.base+t:#x}",code.get(site,""))]
            with ThreadPoolExecutor(max_workers=4) as pool:
                for f, pairs in zip(sorted(hits),pool.map(decode,sorted(hits))):
                    for site,t in pairs:
                        incoming[t].append(dict(fn=hex(f),pc=hex(site)))
        frontier = set(hits)-seen
        summary.append(dict(depth=depth, new_candidate_functions=len(frontier),
                            unmatched_ownership=len(uncovered),
                            formatter_callback_candidates=sorted(map(hex,frontier & format_callbacks)),
                            callback_candidates=sorted(map(hex,frontier & callbacks))))
    checked = {}
    for f in sorted((callbacks|format_callbacks)&seen):
        chain = []
        for pc,t in paths[f]:
            op = dict(im.disasm(im.owner(pc)))[pc]
            require(re.fullmatch(rf"(call|j\w+)\s+{im.base+t:#x}",op), "unconfirmed candidate chain")
            chain.append([hex(pc), hex(t)])
        checked[hex(f)] = chain
    for row in records:
        row["direct_parents"] = incoming.get(int(row["fn"],16),[])
    return dict(levels=summary, matched_callback_entries=len(callbacks), callback_examples=checked,
                formatter_callback_count=len(format_callbacks),
                first_level_formatter_candidates=sorted(map(hex,{int(r["fn"],16) for r in records}&format_callbacks)),
                first_level_callback_candidates=sorted(map(hex,{int(r["fn"],16) for r in records}&callbacks)),
                note="Depth 2 incoming edges decoded. Levels count over-approximated candidate functions. "
                     "Only static branches to function starts with known owners, no indirect calls.")


def trace(im):
    require(hashlib.sha256(im.b).hexdigest()==BUILD, "Unsupported executable")
    x = branches(im,set(TARGETS))
    require(None not in x,"reference outside known function bounds")
    ptrs = pointers(im,set(TARGETS)|set(x))
    with ThreadPoolExecutor(max_workers=4) as pool:
        records=list(pool.map(lambda f: describe_fn(im,f,x[f]),sorted(x)))
    for rec in records:
        fn=int(rec["fn"],16)
        rec["slots"]=[slot(im,v) for v in ptrs.get(fn,[])]
        rec["address_refs"]=[hex(v) for v in im.refs.get(fn,[])]
    calls = [s for row in records for s in row["calls"]]
    format_table = formatters(im,im.path.parent)
    path = upstream(im,records,format_table)
    return dict(sha256=BUILD, candidates=sum(len(items) for items in x.values()),
                confirmed=len(calls), by_target=Counter(s['to'] for s in calls),
                by_op=Counter(s['op'] for s in calls),
                references={hex(fn):dict(pointers=list(map(hex,ptrs.get(fn,()))),
                                           lea=list(map(hex,im.refs.get(fn,())))) for fn in TARGETS},
                upstream=path, skipped_branches=guards(im), formatters=format_table, template_path=hq(im),
                callers=[r for r in records if r["calls"]])


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("game", type=Path)
    args = parser.parse_args()
    print(json.dumps(trace(Image(args.game/"hoi4.exe")),indent=2))
