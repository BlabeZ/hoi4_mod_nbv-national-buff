"""Build the seven-tab country text queries on the pinned integrated input."""
from hashlib import sha256
from pathlib import Path
import re
import struct
import subprocess
import tempfile

import achievement_runtime as previous
import build_current as base
import catalog_ui
import live_image as image
from live_image import require

HERE = Path(__file__).resolve().parent
START = image.START + 0x3000
PROGRAM = "7ec3f92f417057ae01b5d15f563115bf6dbc303b12805b772364d8c991024c21"
STOCK = "e2ac8343962e2718c08a33a9c3c485ffe2c9c7ff085fc049d5713f85d1647b49"
TOPICS = {1: "politics political autonomy government stability ideology", **catalog_ui.HINT_WORDS}


def excluded():
    stock = (HERE / "stock_extra_keys.txt").read_text("ascii")
    require(sha256(stock.encode()).hexdigest() == STOCK, "Check the full-DLC stock catalogue")
    fixed = {r["key"] for r in base.make_payload()[0]}
    keys = fixed | set(stock.splitlines())
    require(len(fixed) == 528 and len(keys) == 1063 and
            all(re.fullmatch("[A-Za-z0-9_]+", s) for s in keys), "Review exclusion keys")
    return sorted(keys)


def tables():
    lines = ['.Ltags:', '.ascii "NameCodeCalcLivePageStatBookNext"']
    seen = set()
    for group, words in TOPICS.items():
        for word in words.split():
            require(re.fullmatch("[a-z]{1,31}", word) and word not in seen and
                    1 <= group <= 6, "Invalid domain keyword")
            seen.add(word)
            lines.extend((f'.byte {len(word)*8+group}', f'.ascii "{word}"'))
    keys = excluded()
    require(sum(len(k)+3 for k in keys)+2 < 65536, "Key offsets too large")
    lines.extend((".byte 0", ".balign 2", ".Lkeys:", f".short {len(keys)}"))
    lines.extend(f".short .Lkey{i}-.Lkeys" for i in range(len(keys)))
    lines.extend(f'.Lkey{i}: .asciz "{k}"' for i, k in enumerate(keys))
    return "\n".join(lines)+"\n"


def assemble():
    with tempfile.TemporaryDirectory(prefix="nbv-tabs-") as tmp:
        subprocess.run(["gcc.exe", "-std=c11", "-Oz", "-Wall", "-Wextra", "-Werror",
                        "-m64", "-masm=intel", "-ffreestanding", "-fno-ident", "-fno-jump-tables",
                        "-fno-tree-switch-conversion", "-fno-strict-aliasing", "-fno-stack-protector",
                        "-DNBX_SEVEN", "-S", "-o", "seven_impl.s", str(HERE / "nbx_catalog.c")],
                       cwd=tmp, check=True)
        p = Path(tmp) / "seven_impl.s"
        p.write_text(re.sub(r'(?m)^\s*\.section\s+\.rdata,"dr"$', '\n.text',
                            p.read_text("ascii")), "ascii")
        (Path(tmp)/"seven_tables.s").write_text(tables(), "ascii")
        subprocess.run(["as.exe", "--64", "-o", "seven.o", str(HERE/"seven.s")], cwd=tmp, check=True)
        return image.read_object((Path(tmp)/"seven.o").read_bytes())


def _derive(source):
    require(sha256(source).hexdigest() == previous.PROGRAM, "Wrong base for tab queries")
    code, unwind, records = assemble()
    size = len(code)+len(unwind)
    span = (size+511) & ~511
    result = bytearray(source)
    require(len(result) == image.END+5632 and not any(result[image.TABLE+320:image.TABLE+360])
            and records and len(records) % 12 == 0, "Unexpected section layout")

    def put(at, fmt, *values):
        struct.pack_into("<"+fmt, result, at, *values)

    # Only the two call sites inside the existing local statistics component.
    for offset, old, new in ((0x47, 0x30, 0), (0x229, 0x50, 0x10)):
        site = image.END+offset
        pc = image.START+offset+5
        require(result[site:site+5] == struct.pack("<Bi", 0xe8, previous.START+old-pc),
                "Review statistics query routing")
        put(site, "Bi", 0xe8, START+new-pc)
    put(image.PE+6, "H", 9)
    put(image.OPT+4, "I", image.CODE_SIZE+len(source)-image.END+span)
    put(image.OPT+56, "I", START+((size+4095) & ~4095))
    put(image.TABLE+320, "8s8I", b".nbvui", size, START, span, len(source), 0, 0, 0, 0x60000020)
    existing = image.EXTENT+144
    end = existing+len(records)
    require(end <= (image.EXTENT+511) & ~511 and not any(result[image.PDATA+existing:image.PDATA+end]),
            "Insufficient unwind padding")
    for field in (image.TABLE+3*40+8, image.OPT+112+28):
        require(struct.unpack_from("<I", source, field)[0] == existing, "Unwind table changed")
        put(field, "I", end)
    last = 0
    for i, (begin, finish, offset) in enumerate(struct.iter_unpack("<III", records)):
        require(last <= begin < finish <= len(code) and offset+4 <= len(unwind)
                and unwind[offset] == 1 and offset+4+2*unwind[offset+2] <= len(unwind),
                "Invalid query metadata")
        put(image.PDATA+existing+i*12, "III", START+begin, START+finish, START+len(code)+offset)
        last = finish
    result.extend((code+unwind).ljust(span, b"\0"))
    return bytes(result)


def compose(source):
    result = _derive(source)
    require(sha256(result).hexdigest() == PROGRAM, "Review seven-tab program")
    return result
