"""Companion to grid_extension.py. Check operation visibility, preview and zero handling."""
import argparse
from functools import lru_cache
from hashlib import sha256
import json
from pathlib import Path
import re

from engine import BUILD, Image, require
from grid_keys import _names


def audit(game):
    im = Image(game/"hoi4.exe")
    require(sha256(im.b).hexdigest() == BUILD, "unsupported build")
    names = _names(im)
    for tid, name in [(0x4a41, "network_strength"), (0x2d2a, "visible"),
                      (0x2fe8, "available"), (0x3b3e, "requirements")]:
        require(names[tid] == {name}, name)
    case = im.b[im.offset(0xad4b64+0x4a41-0x4a3a)]
    require(im.u32(0xad4b3c+4*case) == 0xad46aa, "network_strength switch")

    @lru_cache(None)
    def code(fn):
        return {pc: " ".join(op.split()) for pc, op in im.disasm(fn)}

    def verify(pairs):
        out = {}
        for pc, expected in pairs.items():
            op = code(im.owner(pc))[pc]
            if isinstance(expected, int):
                expected = f"call {im.base+expected:#x}"
            if expected.startswith("@"):
                op = im.string(int(op.split("# ")[1], 16)-im.base)
                require(op == expected[1:], f"literal {pc:#x}")
            else:
                require(expected in op, f"{pc:#x}: {op}")
            out[hex(pc)] = op
        return out

    checks = {
        "visible_then_available": verify({
            0xfb4b41: 0xad39f0, 0xad4443: "r8d,0x2d2a", 0xad448e: "rcx,0x410",
            0xad3a27: "[rcx+0x424],esi", 0xad3a2d: "jne 0x140ad3dbe", 0xad3a52: 0x128f430,
            0xad3df7: "[rbx+0x410]", 0xfb4b5a: 0xad3690, 0xad3721: 0x1233550,
            0xfb4b73: "xor r9d,r9d", 0xfb4b7f: 0xad2a30, 0xfb4b84: "r13d,al",
            0xfb4c1d: "test r13b,r13b", 0xfb4c20: "[rsp+0xa0]", 0xfb4c28: "jne 0x140fb4c32",
            0xfb4c2a: "[rsp+0xa8]", 0xfb4c32: 0xfaba40}),
        "network_object_missing": verify({
            0xad46aa: "[rbx+0x178]", 0xad2a5f: "rbx,r8", 0xad2a68: "[rbp+0x3a8]",
            0xad2f6e: 0x742c70, 0xad2f7c: "rdx,rbx", 0xad2f82: 0x128f430,
            0x128f444: "[rcx+0x10]", 0x128f44b: "[rcx+0x1c]", 0x128f456: "je 0x14128f4ea",
            0x128f4ca: "je 0x14128f501", 0x128f4e4: "jne 0x14128f463",
            0x128f4ea: "xor eax,eax", 0x128f501: "rax,QWORD PTR [rbx]",
            0xad2f8a: "test rax,rax", 0xad2f8d: "jne 0x140ad315e",
            0xad2f93: "test rsi,rsi", 0xad2f96: "je 0x140ad2c70", 0xad2fa4: "[rdi+0x178]",
            0xad304d: "@OPERATION_VIEW_ERROR_INSUFFICIENT_NETWORK_STRENGTH", 0xad3159: "jmp 0x140ad2c70",
            0xad2c70: "xor r14b,r14b", 0xad2c8e: "eax,r14b"}),
        "network_present": verify({
            0xad3166: 0x1268bc0, 0xad316b: "[rdi+0x178]", 0xad3172: "rax,rax,0x186a0",
            0xad3179: "[rsp+0x40],rax", 0xad317e: "setge cl", 0xad31bb: "test cl,cl",
            0xad31bd: "jne 0x140ad346b", 0xad31e8: "@OPERATION_VIEW_ERROR_NO_OPERATIVE_ON_NETWORK",
            0xad330c: "@OPERATION_VIEW_ERROR_INSUFFICIENT_NETWORK_STRENGTH",
            0xad3468: "xor r14b,r14b", 0xad346b: "[rdi+0xec]", 0xad34b0: "[rdi+0xd8]",
            0xad34c4: "[rax+0x18]", 0xad34cf: "cmovne edx,ecx", 0xad34d2: "r14d,dl",
            0xad4586: "r8d,0x3b3e", 0xad458d: "je 0x140ad45f0", 0xad45f0: "rcx,0x358",
            0x1ac52aa: "[rbx+0x358]", 0x1ac52d3: "@OPERATION_VIEW_ERROR_INSUFFICIENT_REQUIREMENTS"}),
        "row_controls": verify({
            0xfb8d75: "[rsp+0x38],0x1", 0xfb8e52: "[r15+0x3f9c]", 0xfb8eb5: "[rsp+0x68],0x0",
            0xfb922a: "edx,BYTE PTR [r14+0x8]", 0xfb9232: 0x1ab7730,
            0x1ab77f8: "@operation_bg", 0x1ab7879: "[rdi+0xb40],rax",
            0x1ab789c: "@operation_icon", 0x1ab78db: "[rdi+0xb58],rax",
            0x1ab7bb7: "@btn_select_button", 0x1ab7c40: "[rdi+0xb30],rax",
            0x1ab7739: "[rcx+0xb40]", 0x1ab7745: "je 0x141ab7773",
            0x1ab774d: "[rbx+0xb30]", 0x1ab7757: "[rax+0x298]", 0x1ab775d: "[rbx+0xb58]",
            0x1ab7779: "[rbx+0xb30]", 0x1ab7783: "[rax+0x2a0]", 0x1ab7789: "[rbx+0xb58]"}),
        "map_template_icons": verify({
            0xfb2194: "[r9+0x78]", 0xfb2198: "[r9+0x60]", 0xfb21ac: "[rsp+0x28],rdx",
            0xfb21b1: "[rsp+0x20],r8", 0xfb21c0: 0xfb4b00,
            0x172ce58: 0xfb3c70, 0x172cec1: "[rdi+0x60]", 0x172cec5: "[rdi+0x6c]",
            0x172cf49: 0x197a250, 0x197a39f: 0x1f08e10, 0x1f08e16: "[rcx+0x58],rdx",
            0x1f08da2: "[rcx+0x58]", 0x1f08db6: 0xbc0680, 0xbc07f1: 0x1233550,
            0xbc0859: 0x18c4e90}),
        "tooltip_zero_values": verify({
            0x18c4160: "[rdx+0x518]", 0x18c4172: "je 0x1418c42f3", 0x18c4336: 0x5a2180,
            0x18c43b9: 0x5a2180, 0x18c46bd: "[rdx+0x510]", 0x18c46c7: "je 0x1418c4993",
            0x18c49d6: 0x5a2180, 0x18c4a98: 0x5a2180,
            0x59fd93: "[rdx+0x34],0x0", 0x59fd97: "jne 0x14059fda3",
            0x5a21bf: "r12d,DWORD PTR", 0x5a21ed: "[rsi+0x68],r14d", 0x5a2201: "[rsi+0x68],eax",
            0x5a2240: "[r13+0x24],0x0", 0x5a2245: "je 0x1405a2250",
            0x5a224a: "jne 0x1405a2365", 0x5a225a: 0x5a68b0, 0x5a225f: "[rax],0x0",
            0x5a2263: "je 0x1405a235c", 0x5a23cb: 0x5a2180}),
    }
    # Confirm which loops can branch or call before each array element reaches the formatter.
    tooltip = code(0x18c3c30)
    for start, end, expected in [(0x18c4359, 0x18c43b9, 0x18c4375), (0x18c4a39, 0x18c4a98, 0x18c4a55)]:
        gates = [pc for pc, op in tooltip.items() if start <= pc < end and re.match(r"(?:j\w+|call) ", op)]
        require(gates == [expected], "unexpected guard before source formatter")
    require(dict(im.disasm(0xfb3c70, after=8))[0xfb3c70].endswith("# 0x1433fbb50"), "operation cache")
    return dict(sha256=BUILD, checks=checks, limits=[
        "模板非空 visible 可以显示条目。原版仍先查目标情报网对象，缺失时即使 network_strength 为 0 也不能通过可用性检查。已有对象后才比较数值。地图上的未开始行动图标也取自可用列表。",
        "两处基础概率为零只跳过基础行。已注册词条的列表没有先按合计为零跳过。编号和掩码检查仍可阻止显示，递归在叶子或深度耗尽时跳过零值，抵消组是否如预期展示仍要实测。",
        "只核对这一版本的静态路径。没有证明其它入口都不存在，也未改变任何原版条件。",
    ])


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("game", type=Path)
    parser.add_argument("--out", type=Path)
    args = parser.parse_args()
    data = json.dumps(audit(args.game), indent=2, ensure_ascii=False) + "\n"
    if args.out:
        args.out.write_text(data, encoding="utf-8", newline="\n")
    else:
        print(data, end="")
