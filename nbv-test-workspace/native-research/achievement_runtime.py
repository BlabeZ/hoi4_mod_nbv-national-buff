"""Pinned, local-only achievement resource selector. No running process access."""
from hashlib import sha256
from pathlib import Path
import re
import struct
import subprocess
import tempfile

import build_achievement as ae
import live_image as image
from live_image import require

HERE = Path(__file__).resolve().parent
PROGRAM = "7d0cde9bb7bfc1fcedc8f94012ea0392fa61ebc3a1b606164e9d098f2ad59c20"
COMPONENT = "68646411f595f566b7fe1e1a26bfb104df2b342508d6555b5cef54b0a3ec679b"
RULE_BYTES = 191971
START = image.START + 4096
# Only the copy into an allocated string, after the engine's own existence
# test. The original stock string and its consumers remain untouched.
COPY = 0x668D28
ORIGINAL = bytes.fromhex("0f1005c1f81f02 0f1100 8b0dc8f81f02 894810 0fb70dc2f81f02 "
                         "66894814 0fb605b9f81f02 884216 c6421700")


def assemble():
    with tempfile.TemporaryDirectory(prefix="nbv-decision-") as tmp:
        subprocess.run(["gcc.exe", "-std=c11", "-Oz", "-Wall", "-Wextra", "-Werror",
                        "-m64", "-masm=intel", "-ffreestanding", "-fno-ident", "-fno-jump-tables",
                        "-fno-tree-switch-conversion", "-fno-strict-aliasing", "-fno-stack-protector",
                        f"-DNBV_RULE_BYTES={RULE_BYTES}", "-S", "-o", "decision.s",
                        str(HERE / "achievement_select.c")], cwd=tmp, check=True)
        # Assemble literals beside the code so every reference remains relative.
        p = Path(tmp) / "decision.s"
        p.write_text(re.sub(r'(?m)^\s*\.section\s+\.rdata,"dr"$', '\n.text',
                            p.read_text("ascii")), "ascii")
        subprocess.run(["as.exe", "--64", "-o", "decision.o", str(HERE / "achievement_select.s")],
                       cwd=tmp, check=True)
        return image.read_object((Path(tmp) / "decision.o").read_bytes())


def compose(previous):
    require(sha256(previous).hexdigest() == ae.PROGRAM, "Wrong previous integrated program")
    code, unwind, records = assemble()
    require(sha256(code + unwind + records).hexdigest() == COMPONENT, "Review selector build")
    size = len(code) + len(unwind)
    span = (size + 511) & ~511
    require(0 < span <= 4096 and records and len(records) % 12 == 0, "Invalid selector size")
    result = bytearray(previous)
    require(len(result) == image.END + 4096 and not any(result[image.TABLE+280:image.TABLE+320]),
            "Wrong section boundaries")

    def put(at, fmt, *values):
        struct.pack_into("<" + fmt, result, at, *values)

    def redirect(file, pc, expected, target):
        require(result[file:file+len(expected)] == expected, "Unexpected instruction sequence")
        result[file:file+len(expected)] = struct.pack("<Bi", 0xe8, target-pc-5).ljust(len(expected), b"\x90")

    redirect(COPY-0xc00, COPY, ORIGINAL, START)
    redirect(image.END+0x47, image.START+0x47, bytes.fromhex("e87a060000"), START+0x30)
    redirect(image.END+0x229, image.START+0x229, bytes.fromhex("e85b050000"), START+0x50)
    put(image.PE+6, "H", 8)
    put(image.OPT+4, "I", image.CODE_SIZE+4096+span)
    put(image.OPT+12, "I", 4)
    put(image.OPT+56, "I", START+8192)
    put(image.TABLE+240+8, "III", 4096+size, image.START, 4096+span)
    put(image.TABLE+280, "8s8I", b".nbvmode", 4, START+4096, 0, 0, 0, 0, 0, 0xc0000080)
    existing = image.EXTENT+96
    end = existing+len(records)
    require(end <= (image.EXTENT+511) & ~511 and not any(result[image.PDATA+existing:image.PDATA+end]),
            "Insufficient unwind padding")
    for field in (image.TABLE+3*40+8, image.OPT+112+28):
        require(struct.unpack_from("<I", previous, field)[0] == existing, "Unwind table changed")
        put(field, "I", end)
    last = 0
    for i, (begin, finish, offset) in enumerate(struct.iter_unpack("<III", records)):
        require(last <= begin < finish <= len(code) and offset+4 <= len(unwind)
                and unwind[offset] == 1 and offset+4+2*unwind[offset+2] <= len(unwind),
                "Invalid selector metadata")
        put(image.PDATA+existing+12*i, "III", START+begin, START+finish, START+len(code)+offset)
        last = finish
    result.extend((code+unwind).ljust(span, b"\0"))
    require(sha256(result).hexdigest() == PROGRAM, "Unverified selector program")
    return bytes(result)
