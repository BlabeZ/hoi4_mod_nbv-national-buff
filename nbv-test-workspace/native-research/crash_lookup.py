"""Check S4's isolated Windows x64 crash against the tested build and local EaW assets.

Only aggregate counters, module-relative offsets and selected public asset names
are written to the report. Never distribute the dump or a copy of its stack.
"""
import argparse
from hashlib import sha256
import json
from pathlib import Path
import re
import struct

from engine import BUILD, Image, require


BASE = Path(__file__).resolve().parent
ASSET = "gfx/interface/hie_gui/journal/page_turn_2.png"
SPRITE = "GFX_HIE_JRNL_book_turn_2"
UI = "interface/eaw_HIE_Alchemical_Superprojects"


def module_frames(im, trace):
    """The report uses nearest exported symbols, not actual function names."""
    pe = struct.unpack_from("<I", im.b, 60)[0]
    exports = struct.unpack_from("<I", im.b, pe+24+112)[0]
    n, funcs, names, ordinals = struct.unpack_from("<4I", im.b, im.offset(exports+24, 16))
    symbols = {}
    for i in range(n):
        key = im.string(im.u32(names+i*4)).split("@")[0].lstrip("?")
        ordinal = struct.unpack_from("<H", im.b, im.offset(ordinals+i*2, 2))[0]
        symbols[key] = im.u32(funcs+ordinal*4)
    return {int(num): symbols[name]+int(offset) for num, name, offset in
            re.findall(r"(\d+)\s+hoi4\.exe\s+(\w+) \(\+ (\d+)\)", trace)}


def inspect_dump(im, data, trace):
    # Packed Windows SDK minidumpapiset.h structures, x64 CONTEXT and MSVC ThrowInfo.
    require(data.startswith(b"MDMP"), "expected Windows minidump")
    n, directory = struct.unpack_from("<II", data, 8)
    streams = {kind: off for kind, _, off in struct.iter_unpack("<III", data[directory:directory+n*12])}

    def u32(off):
        return struct.unpack_from("<I", data, off)[0]

    def u64(off):
        return struct.unpack_from("<Q", data, off)[0]

    mem = streams[5]
    blocks = list(struct.iter_unpack("<QII", data[mem+4:mem+4+u32(mem)*16]))

    def locate(address, length):
        for base, size, offset in blocks:
            if base <= address and address+length <= base+size:
                return offset+address-base
        raise ValueError("required stack or asset reference not in dump")

    ex = streams[6]
    code = u32(ex+8)
    magic, _, info, module = struct.unpack_from("<4Q", data, ex+40)
    require(code == 0xe06d7363 and f"Unhandled Exception {code:X}" in trace
            and u32(ex+32) == 4 and magic == 0x19930520, "unexpected C++ exception")
    throw = info-module
    catch = im.u32(throw+12)
    require(throw == 0x31068a8 and im.u32(catch) == 2, "unexpected exception record")
    types = [im.string(im.u32(im.u32(catch+4+i*4)+4)+16) for i in range(2)]
    require(types == [".?AVbad_alloc@std@@", ".?AVexception@std@@"], "not std::bad_alloc")

    ctx = u32(ex+164)
    sp = u64(ctx+0x98)
    stack = locate(sp, 0x1600)
    frames = module_frames(im, trace)
    # Crash report return addresses must appear in the faulting thread's stack in order.
    pos = 0
    for i in range(2, 32):
        found = data.find(struct.pack("<Q", module+frames[i]), stack+pos, stack+0x1600)
        require(found >= stack, f"frame {i} inconsistent with exception thread")
        pos = found-stack+8

    def target(frame, pc):
        require(im.owner(pc) == im.owner(frames[frame]-1) and pc < frames[frame], "wrong frame")
        raw = im.offset(pc, 7)
        require(im.b[raw:raw+2] == b"\x48\x8d", "expected RIP-relative LEA")
        return pc+7+struct.unpack_from("<i", im.b, raw+3)[0]

    require(target(3, 0x25ab87a) == throw, "throw type")
    labels = {29: im.string(target(29, 0xe501a0)), 26: im.typename(target(26, 0xbdfc8b)),
              21: im.typename(target(21, 0x23335b7)), 17: im.typename(target(17, 0x2383113)),
              6: im.string(target(6, 0x249b4c0))}
    require(list(labels.values()) == ["LOAD_GFX", ".?AVCScriptedWindow@@", ".?AVCContainerWindow@@",
                                     ".?AVCIcon@@", "Failed to load image '"], "graphics path")
    # MSVC register saves and stack layout here are specific to this executable hash.
    # Frame 7 points RCX at its image header, passes the path in RDX, and calls frame 6.
    # Frame 5 multiplies the dimensions and pixel size. Frame 4 keeps the byte count in RBX.
    require(frames[7] == 0x2494829 and frames[5] == 0x249b1b7 and frames[4] == 0x25aa621
            and frames[3] == 0x25ab88b, "different allocator stack")
    for off in (0x250, 0x400, 0x4d0):
        ptr = locate(u64(stack+off), len(ASSET)+1)
        require(data[ptr:ptr+len(ASSET)+1] == ASSET.encode()+b"\0", "asset path mismatch")
    header = u64(ctx+0xe8)  # R14
    require(header == sp+0x440, "unexpected image header location")
    width, height = struct.unpack_from("<II", data, locate(header, 8))
    stride = u64(ctx+0xe0)  # R13
    size = u64(stack+0x170)  # RBX saved by the exception runtime
    require(stride == 4 and height == u64(ctx+0xd8) and width*height*stride == size
            and size == u64(stack+0x1a0) == u64(stack+0x1b0), "allocation size mismatch")

    system, proc = streams[21], streams[22]
    require(u32(system) == 0x3f0002 and u32(proc) == 0x1f0002, "unexpected memory stream layout")
    pages = struct.unpack_from("<4Q", data, system+116)
    require(pages == struct.unpack_from("<4I", data, system+192), "memory counters disagree")
    available, used, limit, peak = (x*u32(system+8) for x in pages)
    return dict(exception=hex(code), throw_info_rva=hex(throw), types=types,
                stack_frames_checked=[2, 31],
                frame_context=[dict(frame=i, return_rva=hex(frames[i]), reference=s) for i, s in labels.items()],
                texture=ASSET, width=width, height=height, bytes_per_pixel=stride, requested_bytes=size,
                memory_at_dump_bytes=dict(available_physical=available, system_commit=used,
                                          commit_limit=limit, peak_commit=peak, remaining_commit=limit-used,
                                          process_private=u64(proc+88)))


def check(game, workshop=None):
    im = Image(game/"hoi4.exe")
    hashes = {"hoi4.exe": sha256(im.b).hexdigest()}
    require(hashes["hoi4.exe"] == BUILD, "unsupported game version")
    root = BASE/"runs/probe-s4"
    crash, = (root/"profile/crashes").glob("hoi4_*")

    def read(folder, name):
        data = (folder/name).read_bytes()
        hashes[name] = sha256(data).hexdigest()
        return data

    meta = json.loads(read(root, "prepared.json"))
    result = json.loads(read(root, "profile/result.json"))
    require(meta["case"] == "eaw" and meta["workshop_id"] == "1826643372" and not result["completed"]
            and result["process_stopped"] and result["launcher_restored"] and result["user_playset_unchanged"],
            "unexpected test metadata")
    log = read(root, "profile/logs/game.log").decode("utf-8-sig")
    require("Start RestoreDeviceObjects" in log and "NBS_START" not in log and meta["marker"] not in log,
            "test marker state changed")
    trace = read(crash, "exception.txt").decode("utf-8-sig")
    details = inspect_dump(im, read(crash, "minidump.dmp"), trace)
    source = read(root, "profile/mod/00_content.mod").decode("utf-8-sig")
    if workshop is None:
        path, = re.findall(r'^path="([^"]+)"', source, re.M)
        workshop = Path(path)
    require(workshop.name == meta["workshop_id"] and
            sha256(read(workshop, "descriptor.mod")).hexdigest() == meta["content_sha256"], "EaW build")
    png = read(workshop, ASSET)
    require(png[:8] == b"\x89PNG\r\n\x1a\n" and png[12:16] == b"IHDR" and
            struct.unpack_from(">II", png, 16) == (details["width"], details["height"]), "image dimensions")
    gui = read(workshop, UI+".gui").decode("utf-8-sig").splitlines()
    gfx = read(workshop, UI+".gfx").decode("utf-8-sig").splitlines()
    require(all(SPRITE in gui[i-1] for i in (351, 357)) and SPRITE in gfx[374] and ASSET in gfx[375]
            and ASSET not in meta["files"], "texture mapping")
    return dict(run="probe-s4", version=result["version"], workshop_id=meta["workshop_id"],
                sprite=SPRITE, gui_lines=[351, 357], gfx_line=376, details=details, sha256=hashes, limits=[
                    "S4 在加载 EaW 翻页图片时发生 std::bad_alloc。栈中的 PHYSFS 名称是相邻导出符号，不能据此判定文件系统出错。",
                    "转储时系统内存提交额度接近上限。数据反映转储时刻，无法据此确定分配失败的全部原因或各模组的内存占用。",
                    "日志已进入图形资源加载，未见 NBS_START 或完成标记。出错栈没有直接指向统计面板、科技脚本或测试事件。此次运行不能用作适配通过的证据。",
                ])


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--game", type=Path, default=BASE/"runs/game")
    parser.add_argument("--eaw", type=Path, help="Root of the recorded workshop item")
    parser.add_argument("--out", type=Path)
    args = parser.parse_args()
    encoded = json.dumps(check(args.game, args.eaw), indent=2, ensure_ascii=False) + "\n"
    if args.out:
        args.out.write_text(encoded, encoding="utf-8", newline="\n")
    else:
        print(encoded, end="")
