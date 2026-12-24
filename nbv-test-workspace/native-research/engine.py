"""Offline evidence for HOI4 modding. Reads a local x64 PE and its shipped docs only."""
import argparse
from bisect import bisect_right
from collections import defaultdict
import hashlib
import json
from pathlib import Path
import re
import struct
import subprocess


class Image:
    """Map x64 data references to functions via the Windows unwind directory."""
    def __init__(self, path):
        self.path = path
        b = self.b = path.read_bytes()
        pe = struct.unpack_from("<I", b, 60)[0]
        magic, machine, count, _, _, _, opt, _ = struct.unpack_from("<4sHHIIIHH", b, pe)
        if (magic, machine) != (b"PE\0\0", 0x8664):
            raise ValueError("Expected Windows x86-64 executable")
        self.base = struct.unpack_from("<Q", b, pe + 48)[0]
        self.sections = {}
        for i in range(count):
            name, vsize, start, size, raw = struct.unpack_from("<8sIIII", b, pe + 24 + opt + 40*i)
            self.sections[name.rstrip(b"\0").decode()] = (start, raw, min(size, vsize))
        self.code, raw, size = self.sections[".text"]
        self.text = b[raw:raw + size]
        self.funcs = {start: end for start, end, _ in struct.iter_unpack("<III", self.section(".pdata")) if start}
        self.starts = sorted(self.funcs)
        self.refs = defaultdict(list)
        # x64 RIP-relative LEA. Candidates only. Verify key sites with disassembly.
        for m in re.finditer(rb"[\x48\x4c]\x8d[\x05\x0d\x15\x1d\x25\x2d\x35\x3d]....", self.text, re.S):
            site = self.code + m.start()
            self.refs[site + 7 + struct.unpack_from("<i", self.text, m.start()+3)[0]].append(site)

    def section(self, name):
        _, offset, size = self.sections[name]
        return self.b[offset:offset + size]

    def owner(self, rva):
        i = bisect_right(self.starts, rva) - 1
        if i >= 0 and rva < self.funcs[self.starts[i]]:
            return self.starts[i]
        return None

    def strings(self, key):
        for name in (".rdata", ".data"):
            start, raw, size = self.sections[name]
            needle = b"\0" + key.encode() + b"\0"
            here = raw - 1
            while (here := self.b.find(needle, here, raw+size)) >= 0:
                here += 1
                yield here - raw + start

    def xrefs(self, key):
        return sorted(site for addr in self.strings(key) for site in self.refs.get(addr, ()))

    def disasm(self, rva, before=0, after=0):
        start = self.owner(rva) or rva
        end = self.funcs.get(start, rva+128)
        if after:
            end = min(end, rva+after)
        cmd = ["objdump", "-d", "-M", "intel", "--no-show-raw-insn",
               f"--start-address={self.base+start}", f"--stop-address={self.base+end}", str(self.path)]
        for line in subprocess.check_output(cmd, encoding="utf8", errors="replace").splitlines():
            m = re.match(r"\s*([0-9a-f]+):\s+(.+)", line)
            if m and (addr := int(m[1], 16) - self.base) >= rva-before:
                yield addr, m[2]

    def offset(self, rva, size=1):
        for start, raw, length in self.sections.values():
            if start <= rva and rva + size <= start + length:
                return raw + rva - start
        raise ValueError(f"Unmapped data: {rva:#x}")

    def ptr(self, rva):
        return struct.unpack_from("<Q", self.b, self.offset(rva, 8))[0] - self.base

    def u32(self, rva):
        return struct.unpack_from("<I", self.b, self.offset(rva, 4))[0]

    def string(self, rva):
        pos = self.offset(rva)
        return self.b[pos:self.b.index(b"\0", pos, pos+1024)].decode("ascii")

    def typename(self, table):
        locator = self.ptr(table-8)
        if self.u32(locator+20) != locator:
            raise ValueError("Invalid MSVC object locator")
        return self.string(self.u32(locator+12)+16)

    def calls(self, func, target):
        return [pc for pc, op in self.disasm(func)
                if re.fullmatch(rf"call\s+{self.base+target:#x}", op)]


BUILD = "7c0be4eabf7dff4b9f0196850587325668f383180ae27a6d50623ce307683ecf"


def require(condition, why):
    if not condition:
        raise ValueError(why)


def variables(im):
    """Associate each literal with its inlined or out-of-line std::function constructor."""
    anchor, = im.xrefs("a modifier stored in country scope")
    start = im.owner(anchor)
    require(start in im.funcs, "unresolved country variable builder")
    result = {}
    candidates = []
    for _, op in im.disasm(start):
        target = None
        if "# 0x" in op:
            target = int(op.split("# ")[1], 16) - im.base
            try:
                if im.b[im.offset(target)-1] == 0 and re.fullmatch(r"[a-z_0-9]{2,80}", im.string(target)):
                    candidates.append(im.string(target))
            except ValueError:
                pass
        elif op.startswith("movabs rax,0x"):
            key = int(op.split(",")[1], 16).to_bytes(8, "little")
            if re.fullmatch(rb"[a-z_]{8}", key):
                candidates.append(key.decode())
        elif op.startswith("call   0x"):
            dest = int(op.split()[1], 16) - im.base
            pos = im.offset(dest, 7)
            if im.b[pos:pos+3] == b"\x48\x8d\x05":
                target = dest+7+struct.unpack_from("<i", im.b, pos+3)[0]
        if target is None:
            continue
        try:
            name = im.typename(target)
        except ValueError:
            continue
        match = re.search(r"lambda_(\d+)>@\?1\?\?Create@NCountryGameVariableInitialization@@", name)
        if not match:
            continue
        require(len(candidates) == 1 and int(match[1]) == len(result)+1, f"Ambiguous binding: {candidates}")
        require("VCFixedPoint@@AEBVCEventScope@@HPEBVCScopedVariable@@" in name, "wrong signature")
        result[candidates.pop()] = im.ptr(target+16)
    require(len(result) == 109, "incomplete country variable scan")
    return result


def country_properties(im):
    """Locate the contiguous pointer/ordinal table containing the two known BoP properties."""
    addr, = im.strings("GetPowerBalanceModDesc")
    data, raw, size = im.sections[".data"]
    pos, = [m.start() for m in re.finditer(re.escape(struct.pack("<Q", im.base+addr)), im.b[raw:raw+size])]
    start = data + pos - im.u32(data + pos + 8) * 16
    keys = []
    while im.u32(start + len(keys)*16 + 8) == len(keys):
        keys.append(im.string(im.ptr(start + len(keys)*16)))
    require(keys[0] == "GetName" and "GetActiveRangeModDesc" in keys, "unexpected loc property table")
    return keys


def audit(game):
    im = Image(game / "hoi4.exe")
    digest = hashlib.sha256(im.b).hexdigest()
    require(digest == BUILD, "Unsupported executable. Recheck the call graph for this build.")
    vs = variables(im)
    props = country_properties(im)
    docs = game / "documentation"

    def read(stem):
        return (docs / (stem + ".md")).read_text(encoding="utf-8-sig")

    def entries(stem):
        return re.findall(r"^## (.+)$", read(stem), re.M)[1:]

    country = read("dynamic_variables_documentation").split("\n## Dynamic variables for scope country\n")[1].split("\n## ")[0]
    names = set(re.findall(r"^### ([a-z_0-9]+)\n\* description:", country, re.M))
    loc = read("loc_objects_documentation").split("\n## Country\n")[1].split("\n## ")[0]
    documented = set(re.findall(r"^\*\*(Get\w+)\*\*", loc, re.M))
    require(set(vs) <= names and set(props) == documented, "unexpected documentation gap")
    lookup, describe, ctor = 0x5a68b0, 0x5a2180, 0x1dc0ef0
    table = 0x2af11e0
    require(im.typename(table) == ".?AVCModifierEntry@@" and ctor in
            [im.owner(site) for site in im.refs[table]], "unexpected modifier UI class")
    ui = im.ptr(table)
    draw, = {im.owner(site) for site in im.xrefs("modifier_value")}
    grids = {}
    for site in im.xrefs("modifiers_grid"):
        fn = im.owner(site)
        calls = im.calls(fn, 0x17a38a0)
        if not calls:
            continue
        ids = [int(m[1], 16) for _, op in im.disasm(fn)
               if (m := re.fullmatch(r"mov\s+DWORD PTR \[rbp-0x8\],(0x\w+)", op))]
        require(len(calls) == len(ids), "grid entry mismatch")
        grids[hex(fn)] = ids
    require(len(grids) == 4, "unexpected grid builders")
    links = {}
    update, compare, evaluate = 0x5a0120, 0x5a7880, 0x58d7a0
    for caller, target in [(vs["modifier"], lookup), (0x17a38a0, ctor), (ctor, draw),
                           (draw, lookup), (ui, describe), (describe, describe),
                           (describe, lookup), (describe, 0x5a1800),
                           (update, evaluate), (compare, evaluate), (update, 0x59fe70)]:
        sites = im.calls(caller, target)
        require(sites, f"missing call {caller:#x} -> {target:#x}")
        links[f"{caller:#x} -> {target:#x}"] = [hex(pc) for pc in sites]
    # Match the data flow as well as the calls. Addresses are local to this exact build.
    writes = dict(im.disasm(update))
    require("QWORD PTR [rcx+rbx*8],rax" in writes[0x5a049a] and
            "QWORD PTR [rax+rcx*8],r12" in writes[0x5a02f4], "cache writes changed")
    desc = dict(im.disasm(describe))
    require("[r13+0x24]" in desc[0x5a2365] and "[rax+r12*8]" in desc[0x5a2394] and
            "0x1405a2390" in desc[0x5a25a8], "description traversal changed")
    # Only claim coverage of functions with explicit unwind bounds.
    callbacks = set(vs.values())
    bounded = callbacks.intersection(im.funcs)
    direct = set()
    for fn in bounded:
        for pos in range(fn-im.code, im.funcs[fn]-im.code-4):
            if im.text[pos] == 0xe8 and pos + im.code + 5 + struct.unpack_from("<i", im.text, pos+1)[0] == describe:
                if im.calls(fn, describe):
                    direct.add(fn)
    return dict(executable_sha256=digest, version=json.loads((game / "launcher-settings.json").read_bytes())["version"],
                explicit_country_callbacks=len(vs), documented_country_variables=len(names),
                callback_names_absent_from_docs=sorted(set(vs)-names), country_loc_properties=len(props),
                country_loc_modifier_methods=[p for p in props if "Mod" in p],
                collection_inputs=entries("script_collection_input"),
                collection_operators=entries("script_collection_operator"),
                loc_formatters=entries("loc_formatter_documentation"),
                unique_callbacks=len(callbacks), callbacks_with_unwind_bounds=len(bounded),
                dynamic_cache_store="0x5a049a", dynamic_cache_clear="0x5a02f4",
                bounded_callbacks_calling_description_directly=sorted(hex(pc) for pc in direct),
                selected_callbacks={k: hex(vs[k]) for k in ("modifier", "political_advisor",
                    "high_command", "researched_techs", "country_leader")},
                gui_class=im.typename(table), gui_fixed_key_groups=grids, call_sites=links)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("game", type=Path)
    print(json.dumps(audit(parser.parse_args().game), indent=2))
