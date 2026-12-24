"""Check definition-driven native HOI4 tooltips without running or modifying the game.

python -B grid_extension.py GAME_ROOT --out evidence/grid_extension.json
"""
import argparse
from functools import lru_cache
from hashlib import sha256
import json
from pathlib import Path

from engine import BUILD, Image, require
from grid_keys import _names


def audit(game):
    im = Image(game/"hoi4.exe")
    require(sha256(im.b).hexdigest() == BUILD, "unsupported game build")
    files = {}

    def vanilla(path, snippets):
        data = (game/path).read_bytes()
        lines = data.decode("utf-8-sig").splitlines()
        sites = {}
        for snippet in snippets:
            hit = [i for i, s in enumerate(lines, 1) if snippet in s]
            require(hit, "missing vanilla example: " + snippet)
            sites[snippet] = hit
        files[path] = dict(sha256=sha256(data).hexdigest(), lines=sites)

    vanilla("common/modifier_definitions/modifier_definitions.txt", ["modifier@modifier_token", "category = army"])
    vanilla("common/modifiers/00_static_modifiers.txt", ["applied from certain game-features"])
    vanilla("interface/countryoccupationview.gui", ['"select_law_entry_container"', '"modifier_resistance_target"'])
    vanilla("interface/operationoverview.gui", ['"operation_outlook_text"'])
    vanilla("interface/countryintelligenceagencyview.gui", ['"show_unavailable_operations"', '"operation_view_entry"'])
    vanilla("common/operations/_documentation.md", ["outcome_modifiers =", "operation_target is defined"])
    vanilla("common/operations/LaR_FRA_operations.txt",
            ["risk_modifiers = { operation_risk }", "outcome_modifiers = { operation_outcome }"])

    @lru_cache(None)
    def code(fn):
        return {pc: " ".join(op.split()) for pc, op in im.disasm(fn)}

    def instruction(pc):
        return code(im.owner(pc))[pc]

    def verify(checks):
        result = {}
        for pc, operand in checks.items():
            op = instruction(pc)
            if isinstance(operand, int):
                operand = f"call {im.base+operand:#x}"
            require(operand in op, f"{pc:#x} expected {operand}, got {op}")
            result[hex(pc)] = op
        return result

    def literal(pc):
        return im.string(int(instruction(pc).split("# ")[1], 16)-im.base)

    require(im.typename(0x29c9258) == ".?AVCOperation@@" and im.ptr(0x29c9258+32) == 0xad4340,
            "operation template")
    require(im.typename(0x2a8ff90) == ".?AVCOperationOverviewWindow@@" and im.ptr(0x2a8ff90) == 0x18c3c30
            and im.u32(im.ptr(0x2a8ff90-8)+4) == 0x28, "operation tooltip receiver")
    names = _names(im)
    routes = {}
    for token, key, branch, field, title, read_pc, id_pc, call in [
        (0x4be4, "risk_modifiers", 0xad4a84, 0x568, 0x18c40c4, 0x18c4360, 0x18c43aa, 0x18c43b9),
        (0x4be7, "outcome_modifiers", 0xad4a67, 0x550, 0x18c448e, 0x18c4a40, 0x18c4a8a, 0x18c4a98),
    ]:
        idx = im.b[im.offset(0xad4c30+token-0x4b96)]
        require(names[token] == {key} and im.u32(0xad4c00+4*idx) == branch, "operation token")
        header = literal(title)
        require(header == "OPERATION_"+key.split("_")[0].upper()+"_HEADER", "tooltip heading")
        routes[key] = dict(token=hex(token), handler=hex(branch), header=header, field=hex(field),
                           instructions=verify({
                               branch+7: f"rdx,[rbx+{field:#x}]", branch+24: "jmp 0x140ad3f30",
                               read_pc: f"rbx,QWORD PTR [rax+{field:#x}]",
                               read_pc+7: f"rax,DWORD PTR [rax+{field+12:#x}]",
                               id_pc: "r8d,DWORD PTR [rbx]", call-7: "rcx,[rbp+0x110]", call: 0x5a2180}))
    require(literal(0x18c7481) == "operation_outlook_text" and
            literal(0x18c4b06) == "OPERATION_OUTLOOK_DESC", "outlook control")
    checks = {
        # For an already registered nonzero ID the operation parser skips the
        # fallback definition path. Both allocation branches append a 32-bit ID.
        "registered_id": verify({
            0xad463c: "r8d,0x4b66", 0xad4643: "jg 0x140ad4905", 0xad4918: "[r8-0x4b96]",
            0xad4931: "0xad4c30", 0xad4939: "0xad4c00", 0xad4943: "jmp rcx",
            0xad4058: "# 0x14310ebd0", 0xad4062: "# 0x14310ebb8", 0xad406e: "# 0x14310eba8",
            0xad40a5: "ebx,DWORD PTR [rax+0x14]", 0xad40a8: "test ebx,ebx", 0xad40aa: "jne 0x140ad41f9",
            0xad4203: "jne 0x140ad4286", 0xad423c: "[rdi+rax*4],ebx", 0xad428c: "[rax+rcx*4],ebx",
            0x1599656: "# 0x14310eba8", 0x1599668: "# 0x14310ebd0", 0x1599673: "# 0x14310ebb8",
            0x15996b7: "edi,DWORD PTR [rcx+0x14]", 0x15996c2: 0xc0b990, 0x15996cd: "[rax+0x5b8]",
            0x15996d4: 0x5a68b0}),
        # COperationOverviewWindow uses a secondary interface at +0x28.
        # The hover compares +0x1788 there to the control stored at +0x17b0.
        "hover": verify({
            0x18c74cb: "[rsi+0x17b0],rax", 0x18c3c8c: "[rsi-0x28]", 0x18c4086: "[rsi+0x1788],r15",
            0x18c408d: "jne 0x1418c4b86", 0x18c4093: "rdx,[rbp+0x100]", 0x18c409a: 0x18c32c0,
            0x18c40a0: "[rbp+0x100]", 0x18c40b5: 0xad1250, 0x18c4438: 0xad11b0,
            0x18c4394: "[rsp+0x28],0xffffffff", 0x18c43d3: 0x12b5e0, 0x18c4416: "add rbx,0x4",
            0x18c441d: "jne 0x1418c4380", 0x18c4a74: "[rsp+0x28],0xffffffff",
            0x18c4ab2: 0x12b5e0, 0x18c4af3: "add rbx,0x4", 0x18c4afa: "jne 0x1418c4a60"}),
        # A nested CModifier starts with 16 bytes before its modifier group.
        "country_and_assigned_operatives": verify({
            0x18c33e8: 0xc0b990, 0x18c33fb: "rcx,[rdi+0x10]", 0x18c33ff: 0x59e430,
            0x18c341e: "rdx,[rbx+0x5a8]", 0x18c343a: "rcx,[rdi+0x10]", 0x18c343e: 0x59fd70,
            0x18c3443: "[r14+0x18c0]", 0x18c345c: "je 0x1418c34a6", 0x18c346e: 0x228e760,
            0x18c347c: "rdx,[rax+0x288]", 0x18c3498: 0x59fd70, 0x18c34a4: "jne 0x1418c3460",
            0x5a223c: "r14d,DWORD PTR [rbp+0x5f]", 0x5a2247: "test r14d,r14d",
            0x5a237b: "[r14-0x1]", 0x5a2398: "add rcx,0x10", 0x5a23b5: "[rsp+0x28],edx",
            0x5a23cb: 0x5a2180}),
        "list_visibility_and_preview": verify({
            0xfb2177: "edi,0x1", 0xfb21c0: 0xfb4b00, 0xfb2240: 0xfb4b00,
            0xfb4b41: 0xad39f0, 0xfb4b48: "je 0x140fb4c41", 0xad4443: "r8d,0x2d2a",
            0xad444a: "je 0x140ad448e", 0xad448e: "rcx,0x410", 0xad3a27: "[rcx+0x424],esi",
            0xad3a2d: "jne 0x140ad3dbe", 0xad3a52: 0x128f430, 0xad3df7: "[rbx+0x410]",
            0xfb4b5a: 0xad3690, 0xad36b6: 0xad4c90, 0xad4d4b: 0xc87130, 0xc8714b: "[r8],0x0",
            0xc8714f: "jle 0x140c87292", 0xad3721: 0x1233550, 0xfb4b7f: 0xad2a30,
            0xad44ea: "ecx,0x2fe8", 0xad4552: "[rbx+0xd8]", 0xad34b0: "[rdi+0xd8]",
            0xfb4c1d: "test r13b,r13b", 0xfb4c28: "jne 0x140fb4c32", 0xfb4c32: 0xfaba40,
            0xfb8e52: "[r15+0x3f9c]", 0xfb8e5a: "je 0x140fb8f92", 0x1ab4d56: "# 0x141ab6010",
            0x1ab60b3: 0x1233550, 0x1ab60ba: "je 0x141ab61b7", 0x1ab616e: 0x18c4e90}),
        "occupation_law_only": verify({
            0x160c6bd: "r15,[r13+0xb68]", 0x160c808: "# 0x1429cf038", 0x160c833: "r8d,0x9",
            0x160c933: "[rax+0x14]", 0x160c998: "[rbx+0x20],r12d", 0x1610bba: "[rbx+0xb68]",
            0x1610bd9: "[r14+0x140]", 0x1610bec: 0x5a68b0, 0x1610c4c: "rcx,0x140",
            0x1610c5b: 0x5a68b0, 0x1610c65: "sub rdx,QWORD PTR [rbp-0x40]", 0x1610cff: 0x2351cb0}),
    }
    require(names[0x2d2a] == {"visible"} and names[0x2fe8] == {"available"}, "visibility tokens")
    require(literal(0x160c6d3) == "select_law_entry_container" and literal(0x160c808) == "modifier_"
            and not im.calls(0x1610530, 0x5a2180), "law control")
    return dict(executable_sha256=BUILD, vanilla=files, routes=routes, checks=checks, limits=[
        "仅核对指定版本的静态调用路径。是否能在游戏内看到预期来源要单独实测。",
        "行动模板可将已注册修正编号传给原版行动展望提示。编号来自定义文件，未发现任意运行时参数，明细文本没有回传给脚本。",
        "行动展望合并发起国和已派特工的修正。风险和额外结果还含行动基础值及专属修正，不能直接当作国家合计。新增行动可能影响玩法或与其他模组冲突。",
        "非空 visible 脚本跳过此处的默认显示判断。仍有有效目标、行动阶段和机构相关条件，可见、可预览和可启动须分开验证。",
        "占领法条目可按 modifier_ 前缀解析编号，但已追到的两个读取点只取法律修正值或差值。未证实能借此展开任意国家来源。",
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
