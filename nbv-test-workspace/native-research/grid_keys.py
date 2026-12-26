"""Recover vanilla overview slots from a local, build-checked game and its documentation.

From native-research: python -B grid_keys.py <game> --image <verified-original>
The result is an offline UI navigation aid, not a table of active modifier sources.
"""
import argparse
from collections import defaultdict
import hashlib
import json
from pathlib import Path
import re
import struct

from engine import Image, require
from release_target import RETAIL


def _rel(im, displacement):
    """Resolve a signed RIP-relative displacement at an RVA."""
    return displacement + 4 + struct.unpack_from("<i", im.text, displacement - im.code)[0]


def _code(im, fn):
    return im.text[fn - im.code:im.funcs[fn] - im.code]


def _names(im, *, register=0x2551AA0):
    # mov edx,[token] / construct / lea r8,[key] / mov edx,[rax] / register
    fn = 0x839B0
    pattern = (rb"\x8b\x15....\x48\x8b\x8c\x24....\xe8...."
               rb"\x4c\x8d\x05....\x8b\x10\x48\x8d\x0d....\xe8....")
    names = defaultdict(set)
    for m in re.finditer(pattern, _code(im, fn), re.S):
        a = fn + m.start()
        if _rel(im, a + 15) == 0x153A00 and _rel(im, a + 36) == register:
            names[im.u32(_rel(im, a + 2))].add(im.string(_rel(im, a + 22)))
    return names


def _registrations(im, wanted):
    # The modifier registration passes token in ecx, numeric ID in edx and
    # localisation in r8. Match all four emitted variants independently.
    fn = 0x5A7D40
    body = _code(im, fn)
    records = defaultdict(list)
    for m in re.finditer(rb"\xba....\x8b\x08\xe8....", body, re.S):
        site = fn + m.start() + 7
        mid = im.u32(site - 6)
        if mid not in wanted or _rel(im, site + 1) != 0x59FA00:
            continue
        # xor r9d,r9d is three bytes shorter than mov r9d,imm32.
        p = site + (3 if body[m.start()-11:m.start()-8] == b"\x45\x33\xc9" else 0)
        offset = p - fn
        require(body[offset-90:offset-88] == b"\x8b\x15" and
                body[offset-127:offset-124] == b"\x48\x8d\x15" and
                _rel(im, p-75) == 0x153A00, f"unexpected registration at {site:#x}")
        token = im.u32(_rel(im, p - 88))
        loc = im.string(_rel(im, p - 124))
        records[mid].append((token, loc, site))

    names = _names(im, register=0x2551BB0)
    result = {}
    for mid in wanted:
        entries = records[mid]
        pairs = {(token, loc) for token, loc, _ in entries}
        if mid == 352:
            # Two synonymous tokens for one army-group size modifier.
            aliases = {"max_commander_army_group_size", "max_army_group_size"}
            require(len(pairs) == 2 and {next(iter(names[t])) for t, _ in pairs} == aliases and
                    len({loc for _, loc in pairs}) == 1 and
                    all(sum(tok == t for tok, _, _ in entries) == 4 for t, _ in pairs),
                    "Army group alias changed")
            entries = [r for r in entries if names[r[0]] == {"max_commander_army_group_size"}]
            pairs = {(token, loc) for token, loc, _ in entries}
        require(len(entries) == 4 and len(pairs) == 1, f"inconsistent registration of {mid}")
        token, loc = pairs.pop()
        require(len(names[token]) == 1, f"ambiguous script token {token:#x}")
        result[mid] = dict(key=next(iter(names[token])), token=hex(token), loc=loc,
                           registrations=[hex(site) for _, _, site in entries])
    return result


def _related(im):
    # Two branches in CModifierEntry request the original ID and a second
    # modifier when building the tooltip. Recover both via the switch tables.
    tooltip = dict(im.disasm(0x1DC1120))
    extra = {}
    for first, count, offsets, targets, branch, end in [
        (4, 248, 0x1DC20CC, 0x1DC20A0, 0x1DC16E2, 0x1DC17E5),
        (255, 241, 0x1DC21E8, 0x1DC21C4, 0x1DC1AA4, 0x1DC1BA7),
    ]:
        primary, = [first + i for i in range(count)
                    if im.u32(targets + 4 * im.b[im.offset(offsets+i)]) == branch]
        args, calls = [], []
        for pc, op in tooltip.items():
            if branch <= pc < end:
                if re.fullmatch(r"mov\s+r8d,.+", op):
                    args.append(op.split(",")[1])
                if re.fullmatch(rf"call\s+{im.base + 0x5A2180:#x}", op):
                    require(len(args) == len(calls) + 1, "unexpected description call arguments")
                    calls.append(hex(pc))
        require(len(args) == len(calls) == 2 and args[0] == "DWORD PTR [r15+0x10]",
                "description branch changed")
        extra[primary] = (int(args[1], 16), calls)
    return extra


def grids(im, game):
    """Return one record per primary or secondary modifier, in visible slot order."""
    require(hashlib.sha256(im.b).hexdigest() == RETAIL, "Unsupported build for grid mapping")
    docs = (Path(game) / "documentation/modifiers_documentation.md").read_text(encoding="utf-8-sig")
    documented = set(re.findall(r"^## (\w+)$", docs, re.M))
    builders = {im.owner(site) for site in im.xrefs("modifiers_grid")}
    officer = dict(im.disasm(0x17A1F10))
    related = _related(im)
    rows = []
    for group, site, size, header in [
        ("army", 0x17A220A, 14, "ARMY_ARMY_LABEL"),
        ("navy", 0x17A221D, 10, "ARMY_NAVY_LABEL"),
        ("air", 0x17A2230, 14, "ARMY_AIR_LABEL"),
        ("special", 0x17A2243, 9, None),
    ]:
        fn = _rel(im, site + 1)
        require(fn in builders and re.fullmatch(rf"call\s+{im.base + fn:#x}", officer[site]),
                f"unexpected officer overview builder for {group}")
        if header:
            require(any(im.calls(im.owner(ref), fn) for ref in im.xrefs(header)),
                    f"no matching overview for {group}")
        else:
            require(len(im.xrefs("special_forces_header")) == 1, "special forces header changed")

        pending = None
        index = 0
        for pc, op in im.disasm(fn):
            m = re.fullmatch(r"mov\s+DWORD PTR \[rbp-0x8\],(0x[0-9a-f]+)", op)
            if m:
                require(pending is None, f"unpaired entry argument for {group}")
                pending = int(m[1], 16)
            if re.fullmatch(rf"call\s+{im.base + 0x17A3920:#x}", op):
                require(pending is not None, f"missing entry argument for {group}")
                index += 1
                item = dict(group=group, index=index, builder=hex(fn), entry_call=hex(pc))
                rows.append(dict(item, secondary=False, id=pending))
                if pending in related:
                    second, calls = related[pending]
                    rows.append(dict(item, secondary=True, id=second, parent_id=pending,
                                     description_calls=calls))
                pending = None
        require(index == size and pending is None, f"unexpected grid count for {group}")

    wanted = {row["id"] for row in rows}
    require(len(wanted) == len(rows) == 49, "unexpected or duplicate modifier IDs")
    registry = _registrations(im, wanted)
    for row in rows:
        row.update(registry[row["id"]])
        require(row["key"] in documented, f"undocumented modifier {row['key']}")
    require(len({row["key"] for row in rows}) == len(rows), "duplicate modifier name")
    return rows


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("game", type=Path)
    parser.add_argument("--image", type=Path)
    args = parser.parse_args()
    print(json.dumps(grids(Image(args.image or args.game / "hoi4.exe"), args.game), indent=2))
