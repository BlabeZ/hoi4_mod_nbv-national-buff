"""Build a private, integrated Windows bundle on a developer machine. Never deploy it."""
import argparse
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import shutil
import tempfile

if __package__:
    from . import build_guard
else:
    import build_guard
target, require = build_guard.target, build_guard.require
import build_integrated as integrated
from build_achievement import ORIGINAL_RULES


def delivery_files(source, expected):
    """Keep the archive byte-exact. Bind current instructions into the installable output."""
    raw = (source / "manifest.json").read_bytes()
    require(sha256(raw).hexdigest() == expected, "Changed source manifest")
    manifest = json.loads(raw)
    guide = f"""国家修正统计 {integrated.RELEASE} · 原版成就整合版 · Windows 单人隔离测试
只适用于正式版 {target.VERSION}（Steam 构建 {target.BUILD}）和全部已发布 DLC。含本机游戏文件，勿上传或分发。
只用可信的原始下载目录。nbv-release.json 记录目标、发布序号和文件指纹，必须与 update.nbv 正文一致。
本工具不使用作者密钥。它能检查错版、漏文件和混装，不能证明发布者身份。

首次安装任选一种，不要混用。仅在隔离环境操作，先退出游戏和启动器。
一、自动维护。完全退出 Steam，双击 NBVSetup.exe，核对目标目录并确认。保留本包位置。
可从同构建的官方版或已核实的第三方成就版安装。首次备份和官方备份分开保存。
独立恢复工具可还原安装前版本。第三方成就版不等于官方原件，恢复前须匹配同一构建。
二、手动维护。自行备份同版官方程序。核对原件、成品和清单后，将 game/hoi4.exe 复制到游戏目录，
本地包把 mod 里的 nbv-native 及 nbv-native.mod 一起放入资料目录的 mod 文件夹。
工坊包已有自己的登记。只把 mod/nbv-native 内的 common、events、gfx、interface 和 localisation 放到订阅项根目录。
不要重复登记。手动维护遇到游戏更新时先关模组，等匹配的工坊版本到位再更新。

从 Steam 打开游戏，在播放集只启用一个「国家修正统计」。不要再叠加工坊成就模组。
右上角音乐键和陆军键之间的柱状图打开统计。本包调整原版顶栏和通知位置，请勿与改写这两处布局的模组叠加。
模组新增的国家修正按领域排在原六页末尾，无法唯一归类的放在「其他」页。
打开面板或点击「刷新」更新列表。切换「仅看非零」会隐藏合计为零的词条和空的扩展栏目。
游戏检测到其他模组自带成就或覆盖成就规则时保留对方规则，无需手选。
只增加科技或地区不会停用整套成就。具体成就仍受原有日期、国策等条件影响。
自动维护在打开启动器前静默检查。发布包与游戏完全匹配才更新，不按版本号的变化幅度推断兼容性。
匹配失败时保留已验证的新版原件，撤下本工具管理的界面与规则。关闭模组或暂停自动更新都不会还原游戏程序。
需要还原、撤回 Steam 入口或卸载时，在游戏资料目录的 NBV 子目录打开 NBVRecovery.exe。
若程序来源不明或无法自动恢复，请先撤回入口，再用 Steam 验证游戏文件。切勿用旧备份覆盖新游戏。
自动检查结果见 NBV/last-launch.json。如显示 interface-still-active，请在启动器关闭「国家修正统计」。
"""
    notes = guide.replace("\n", "\r\n").encode("utf-8-sig")
    manifest["sha256"]["README.txt"] = sha256(notes).hexdigest()
    descriptor = (source / "mod" / integrated.base.MOD / "descriptor.mod").read_bytes()
    manifest["sha256"]["descriptor.mod"] = sha256(descriptor).hexdigest()
    return {"README.txt":notes, "descriptor.mod":descriptor, "manifest.json":(json.dumps(manifest,indent=2)+"\n").encode("ascii")}


def game_files(game):
    """Pin all descriptors, payload sizes, integrated content and stock UI dependencies."""
    target.inventory(game)
    names = [*integrated.STOCK_GUI, "common/achievements.txt", *target.battleship_files()]
    require(target.digest(game / "common/achievements.txt") == ORIGINAL_RULES, "Changed retail rules")
    for directory in target.INTEGRATED:
        root = game / "integrated_dlc" / directory
        sample = min(p for p in root.rglob("*") if p.is_file() and p.suffix != ".dlc" and p.stat().st_size)
        names.append(sample.relative_to(game).as_posix())
    sizes = {}
    for desc in sorted((game / "dlc").rglob("*.dlc")):
        if desc.stem == "dlc004":
            continue
        names.append(desc.relative_to(game).as_posix())
        folder, = re.findall(r'(?m)^\s*(?:path|archive)\s*=\s*"?([^"\r\n#]+?)"?\s*(?:#.*)?$',
                             desc.read_text("utf-8-sig"))
        item = game / folder
        if item.is_dir():
            item = min(p for p in item.rglob("*") if p.is_file() and p.suffix != ".dlc" and p.stat().st_size)
        require(item.resolve().is_relative_to(game.resolve()), "Redirected payload")
        sizes[item.relative_to(game).as_posix()] = f"size:{item.stat().st_size}"
    return dict(sorted({**{name: target.digest(game/name) for name in names}, **sizes}.items()))


def plan(game, source, sequence):
    require(source.name == integrated.AE_FOLDER, "Select the integrated archive")
    require(type(sequence) is int and 0 < sequence <= 2147483647,
            "Invalid release identity")
    settings = json.loads((game / "launcher-settings.json").read_bytes())
    acf = (game.parents[1] / "appmanifest_394360.acf").read_text("utf-8-sig")
    for key, value in dict(appid=394360, buildid=target.BUILD, StateFlags=4, TargetBuildID=0).items():
        require(re.findall(r'(?mi)^\s*"' + key + r'"\s+"([0-9]+)"', acf) == [str(value)], "Wrong Steam build")
    require(settings["gameId"] == "hoi4" and settings["rawVersion"] == target.VERSION and
            (game / "hoi4_rev.txt").read_text().strip() == target.REVISION, "Wrong reference")
    result = integrated.build(game,"ae",root=source.parent,verify_only=True)
    manifest = delivery_files(source, result["manifest"])["manifest.json"]
    return dict(format=5, app=394360, edition="single-player-ae", sequence=sequence, rollout="auto",
                game=target.VERSION, build=target.BUILD, revision=target.REVISION,
                release=integrated.RELEASE, runtime=integrated.RELEASE,
                input=target.RETAIL, output=integrated.PROGRAM, length=(source / integrated.EXE).stat().st_size,
                manifest=sha256(manifest).hexdigest(), rules=json.loads(manifest)["rules_sha256"], required=game_files(game))


def stage(game, source, dest, release, *, test_steam=False, launcher=build_guard.LAUNCHER):
    require(not dest.exists() and dest.parent.is_dir() and dest.parent.resolve() == dest.parent
            and not dest.is_relative_to(source) and not dest.is_relative_to(game)
            and not dest.is_relative_to(game.parents[1] / "workshop"), "Use a new private output")
    require(release == plan(game,source,release["sequence"]), "Changed release inputs")
    packet = build_guard.packet_for(release)
    body = build_guard.body_for(packet)
    with tempfile.TemporaryDirectory(prefix="nbv-publish-",dir=dest.parent) as tmp:
        out = Path(tmp) / source.name
        shutil.copytree(source,out,symlinks=True)
        require(release == plan(game,out,release["sequence"]), "Mixed staged copy")
        docs = delivery_files(out,target.digest(out / "manifest.json"))
        require(sha256(docs["manifest.json"]).hexdigest() == release["manifest"], "Changed delivery manifest")
        for name, content in docs.items():
            path = out / name
            require(path.resolve() == path and (not path.exists() if name == "descriptor.mod" else path.is_file()),
                    "Unexpected staged file")
            path.write_bytes(content)
        for name, pin in json.loads(docs["manifest.json"])["sha256"].items():
            require(target.digest(out / name) == pin, "Mixed final bundle")
        (out / "nbv-release.json").write_bytes(body)
        (out / "update.nbv").write_bytes(packet)
        build_guard.setup(out,test_steam=test_steam,launcher=launcher)
        require(not dest.exists(), "Concurrent output")
        out.rename(dest)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("game","source","destination"):
        parser.add_argument(name,type=Path)
    parser.add_argument("--sequence",required=True,type=int)
    args = parser.parse_args()
    # Collapse relative '..' components without following junctions. The
    # staging checks must still see and reject redirected output directories.
    game, source, dest = (Path(os.path.abspath(getattr(args, k)))
                          for k in ("game", "source", "destination"))
    release = plan(game,source,args.sequence)
    stage(game,source,dest,release)
    print("Verified local build:",dest.name,release["release"],release["output"])
