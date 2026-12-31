"""Build the local HOI4 country-text extension in memory. No game files included.

Only the exact 1.20.2.1 Windows file audited here is supported. No process
access, remote downloads, external libraries, new imports or startup loaders.
"""
from hashlib import sha256
from pathlib import Path
import struct
import subprocess
import tempfile

ORIGINAL = "5245fe84a08de146b5dfce40814d2b71d0a2d4ed15e30168730e22fb9645a751"
COMPONENT = "d4edaffbc84175a4020bb31322ce79d745095fa6f687946dc39059ef629ab6bd"
DERIVED = "b4bb465d1991f3958219c81b53e7e8349b7487d1a55d1d2f25f2cb3ffb437dca"
ORIGINAL_SIZE = 56600184
CODE_SIZE = 0x278E400
START = 0x38B5000
PE = 0x148
OPT = PE + 24
TABLE = OPT + 240
PDATA = 0x33EB600
EXTENT = 0x19D280
END = 0x35F7E00
# One fallback in country-property resolution and its corresponding renderer.
SITES = ((0x1367F6C, bytes.fromhex("44 89 64 24 3c")),
         (0x1368BEF, bytes.fromhex("e8 ac 27 7c 00")))
# No stack frames for the two precision selectors (leaf functions).
DECIMALS = ((0x5A508D, 0x480), (0x5A510E, 0x4A0), (0x5A513D, 0x4A0))
SIGN_SITE = 0x5A1A61


def country_text_sites():
    """The same retail expectations are used by the builder and read-only review."""
    return (*SITES, *((pc, bytes.fromhex("44 0f 4c 45 6f")) for pc, _ in DECIMALS),
            (SIGN_SITE, bytes.fromhex("c6 44 24 28 00")))


def require(condition, detail):
    if not condition:
        raise ValueError(detail)


def assemble():
    """Developer build with GNU binutils for Windows. The player gets only this data."""
    source = Path(__file__).with_name("live_12021.s")
    with tempfile.TemporaryDirectory(prefix="nbv-as-") as tmp:
        obj = Path(tmp) / "live.o"
        subprocess.run(["as.exe", "--64", "-o", str(obj), str(source)], check=True)
        data = obj.read_bytes()
    parts = read_object(data)
    blob = b"".join(parts)
    verify_component(blob)
    return blob


def read_object(data):
    """Read compiler output only when all code is self-contained and position independent."""
    require(struct.unpack_from("<HH", data) == (0x8664, 5), "Expected x64 COFF from MinGW")
    symbols = struct.unpack_from("<I", data, 8)[0]
    sections = {}
    for i in range(5):
        name, _, _, size, offset, reloc_offset, _, relocs = struct.unpack_from("<8s6IH", data, 20 + 40*i)
        name = name.rstrip(b"\0")
        require(name not in sections and offset + size <= len(data), "Invalid COFF section")
        if name == b".pdata":
            require(size % 12 == 0 and relocs == size // 4, "Invalid unwind table")
            for n in range(relocs):
                pos, symbol, kind = struct.unpack_from("<IIH", data, reloc_offset + 10*n)
                label = data[symbols+18*symbol:symbols+18*symbol+8].rstrip(b"\0")
                expected = b".xdata" if n % 3 == 2 else b".text"
                require((pos, kind, label) == (4*n, 3, expected), "Unsupported unwind relocation")
        else:
            require(not relocs, "Unexpected code/data relocation")
        sections[name] = data[offset:offset+size]
    require(set(sections) == {b".text", b".xdata", b".pdata", b".data", b".bss"} and
            not sections[b".data"] and not sections[b".bss"], "Unexpected data in object")
    return tuple(sections[k] for k in (b".text", b".xdata", b".pdata"))


def verify_component(blob):
    require(sha256(blob).hexdigest() == COMPONENT, "Unexpected NBV component")
    return blob[:-44], blob[-44:-24], blob[-24:]


def layout(component):
    """All bytes written to an already identified build. No game input needed."""
    return layout_parts(*verify_component(component))


def layout_parts(code, unwind, pdata, *, extra_space=0):
    require(len(pdata) >= 24 and len(pdata) % 12 == 0, "Incomplete function metadata")
    require(EXTENT + len(pdata) <= ((EXTENT + 511) & ~511), "Function metadata exceeds padding")
    size = len(code) + len(unwind)
    span = (size + 511) & ~511
    require(0 < span <= 4096, "Invalid code size")
    # The certificate belongs to the original only. This local build is unsigned.
    blocks = [
        (PE+6, struct.pack("<H", 7)),
        (OPT+4, struct.pack("<I", CODE_SIZE + span)),
        (OPT+56, struct.pack("<I", START + 4096)),
        (OPT+64, bytes(4)),
        (OPT+112+32, bytes(8)),
        (TABLE+240, struct.pack("<8s8I", b".nbv", size, START, span, END, 0, 0, 0, 0x60000020)),
        (END, (code + unwind).ljust(span, b"\0")),
    ]
    for field in (TABLE+3*40+8, OPT+112+28):
        blocks.append((field, struct.pack("<I", EXTENT + len(pdata))))

    def redirect(site, begin):
        blocks.append((site - 0xC00, struct.pack("<Bi", 0xE8, START+begin-site-5)))

    previous = 0
    for i, (begin, end, info) in enumerate(struct.iter_unpack("<III", pdata)):
        require(previous <= begin < end <= len(code) and info + 4 <= len(unwind)
                and unwind[info] == 1 and info + 4 + 2 * unwind[info+2] <= len(unwind),
                "Invalid NBV function")
        previous = end
        record = struct.pack("<III", START+begin, START+end, START+len(code)+info)
        blocks.append((PDATA+EXTENT+12*i, record))
        if i < len(SITES):
            redirect(SITES[i][0], begin)
    for site, begin in DECIMALS:
        begin += extra_space
        require(code[begin:begin+5] == bytes.fromhex("44 0f 4c 45 6f"), "Unexpected precision helper")
        redirect(site, begin)
    sign = 0x4E0 + extra_space
    require(code[sign:sign+7] == bytes.fromhex("81 7d 5f 05 56 42 4e"), "Unexpected sign helper")
    redirect(SIGN_SITE, sign)
    blocks.sort()
    end = 0
    for offset, data in blocks:
        require(offset >= end and data, "Overlapping NBV data")
        end = offset + len(data)
    require(end == END + span < ORIGINAL_SIZE, "Unexpected output size")
    return blocks


def derive(original, component):
    """Legacy 0.7 replay only. Its historical input was not the official EXE."""
    require(sha256(original).hexdigest() == ORIGINAL, "Unsupported hoi4.exe (expected audited 1.20.2.1)")
    result = apply_layout(original, layout(component))
    require(sha256(result).hexdigest() == DERIVED, "Unexpected derived file")
    return result


def apply_layout(original, blocks):
    """Shared structural checks after the caller has identified the whole input."""
    require(len(original) == ORIGINAL_SIZE, "Unexpected file size")
    require(struct.unpack_from("<II", original, OPT+112+32) == (END, len(original)-END),
            "Unexpected original certificate location")
    require(struct.unpack_from("<II", original, OPT+32) == (4096, 512), "Unexpected file alignment")
    require(struct.unpack_from("<I", original, OPT+56)[0] == START, "Unexpected image size")
    require(struct.unpack_from("<I", original, OPT+4)[0] == CODE_SIZE, "Unexpected code size")
    require(not any(original[TABLE+240:TABLE+280]), "No section header space")
    require(struct.unpack_from("<II", original, OPT+112+24) == (0x36A7000, EXTENT),
            "Unexpected exception directory")
    require(not any(original[PDATA+EXTENT:PDATA+((EXTENT+511) & ~511)]), "Exception directory is full")
    for pc, old in country_text_sites():
        require(original[pc-0xC00:pc-0xC00+5] == old, "Unexpected localization code")
    result = bytearray(original[:END])
    for offset, data in blocks:
        result[offset:offset+len(data)] = data
    return bytes(result)
