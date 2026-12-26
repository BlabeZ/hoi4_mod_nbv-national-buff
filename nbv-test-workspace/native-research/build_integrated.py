"""Combine the current local topbar and a verified, unchanged private program.

No installation, downloads, executable edits, or calls to the Steam interface.
The original application and GUI sources are read-only. Verification and
rebuilding from a separate, fully checked release need no intermediate builds.
"""
import argparse
from hashlib import sha256
import json
from pathlib import Path

import build_achievement as ae
import build_current as base
import build_topbar as ui
from live_image import require
import release_target as target

RELEASE = ui.RELEASE
FOLDER = f"NBV-Native-{RELEASE}-dev"
AE_FOLDER = f"NBV-Native-{RELEASE}-AE-dev"
FOLDERS = {"stats": FOLDER, "ae": AE_FOLDER}
SOURCES = {"stats": base, "ae": ae}
EXE = "game/hoi4.exe"
# Only use the two stock GUI files reviewed for this build of the game.
STOCK_GUI = {
    "interface/topbar.gui": "f0ea699d8645f1e9c4c6a1f644d4c845b82ad7e1206a65445253a736b1476378",
    "interface/alerts.gui": "46b268d4633a56e1492ffc3c8ec743b6a5b85f941bd7467b7ee94ca20f49ce82",
}


def _readme(edition):
    label = "原版成就整合版" if edition == "ae" else "纯统计版"
    playset = (
        f"原版单人依次启用「国家修正统计 · 原版成就（仅单人）」和「国家修正统计 · 实时来源（本地测试）」。"
        f"原版成就规则保留 {base.RELEASE} 版本号。不要叠加工坊成就模组或再次替换程序。"
        "局内显示可获得成就时，仍须满足各项达成条件，账号是否解锁另行核实。"
        if edition == "ae" else "原版单人只启用「国家修正统计 · 实时来源（本地测试）」。本版不含成就改动。"
    )
    text = f"""国家修正统计 {RELEASE} · {label}
界面 {RELEASE}，程序沿用 {base.RELEASE}。程序未签名，含本机游戏文件，仅限本机单人隔离测试，请勿上传或分发。
只适配 Windows 版《钢铁雄心 IV》正式版 {target.VERSION}（构建 {target.BUILD}）和全部已发布 DLC。更新后重新核对。

安装与调试
1. 先退出游戏和启动器。按项目 AGENTS.md 保存日常程序、配置、播放集和登记，记录原资料路径和 dlc_load.json 校验值。使用隔离副本、全新资料目录和专用播放集。
2. 将本包 mod 内的文件夹和 .mod 登记成套放进隔离资料目录的 mod 文件夹。先移出旧版，避免混装。{playset}
3. 用本包 game/hoi4.exe 替换隔离游戏副本的同名文件一次。已经使用同版对应的 {base.RELEASE} 程序且校验值相同时，只需更新外置模组。
4. 从 Steam 库进入 Paradox 启动器，核对播放集和 DLC 全开后点「开始游戏」。不直接运行 EXE，不单独调用 Steam 接口。先在主菜单用本次新日志逐项核对正式版、模组及顺序和全部 {len(target.APPIDS)} 个独立 DLC，另查并入本体的资源。缺项、重复、清单不符或日志过期就退出。加载齐全但有归属或校验警告时可继续功能调试，须记录警告，不能据此认定归属或无警告验收通过。
5. 新开单人局，点击右上角音乐键与陆军之间的柱状图打开或关闭统计，点击词条看来源。要看完整成就列表，先关掉右侧来源明细。重启读档只用本轮隔离存档，每次核对新日志。
6. 如果重启时提示已自动添加模组，先检查这个隔离播放集中的已启用项目。只启用上面所列的项目并核对顺序，再点「开始游戏」。无需重新复制程序。不要改动日常播放集。

大型模组
停用原版成就规则层，保留大型模组自带的成就系统。若要完全去除程序内的成就改动，请换回纯统计版程序。
原版与 Equestria at War 共用本包布局。Kaiserreich、TNO、Collapsing World 分别用 NBV-Topbar-{RELEASE}-kr、-tno、-cw 的对应整套布局。切换时完整更换 {base.MOD} 文件夹和同名登记，勿叠加。统计排在大型模组本体及其汉化之后。

收尾
结束、失败或中断时退出本轮进程，复核日志，恢复日常程序、配置、资料路径、播放集和登记。逐字节核对后清理本轮的临时副本、存档与备份。保留并报告外部并发改动。
"""
    return text.replace("\n", "\r\n").encode("utf-8-sig")


def plan(game, edition, *, rule_source=None):
    """Recreate the exact expected tree, including both version identities."""
    require(edition in SOURCES, "Unknown edition")
    require((base.RELEASE, RELEASE) == ("0.8.7", "0.8.9"), "Review package versions")
    for path, expected in STOCK_GUI.items():
        ae.checked_file(game / path, expected)
    target.inventory(game)
    files = ui.plan(game, "base", None)
    ui_manifest = files.pop("manifest.json")
    files.pop("README.txt")
    prefix = f"mod/{base.MOD}/"
    require(all(key == f"mod/{base.MOD}.mod" or key.startswith(prefix) for key in files)
            and not any(key.endswith((".exe", ".dll")) for key in files)
            and prefix + ae.RULE_PATH not in files, "Unexpected topbar payload")
    program = SOURCES[edition].PROGRAM
    metadata = dict(release=RELEASE, runtime=base.RELEASE, layout="base", status="development",
                    game_version=target.VERSION, steam_build=target.BUILD,
                    edition="single-player-ae" if edition == "ae" else "stats",
                    source_sha256=program, ui_manifest_sha256=sha256(ui_manifest).hexdigest(),
                    vanilla_order=[base.MOD], verification="external")
    if edition == "ae":
        source = rule_source if rule_source is not None else base.OUTPUT / ae.FOLDER
        rules = ae.checked_file(source / ae.RULE_FILE, ae.RULES)
        original = ae.plan(rules)[0]
        for key in (ae.RULE_FILE, f"mod/{ae.RULE_MOD}/descriptor.mod", f"mod/{ae.RULE_MOD}.mod"):
            files[key] = ae.checked_file(source / key, sha256(original[key]).hexdigest())
        metadata.update(workshop_id=ae.WORKSHOP_ID, rules_release=base.RELEASE,
                        rules_sha256=ae.RULES, vanilla_order=[ae.RULE_MOD, base.MOD])
    files["README.txt"] = _readme(edition)
    hashes = {k: sha256(v).hexdigest() for k, v in sorted(files.items())}
    hashes[EXE] = program
    manifest = (json.dumps(dict(**metadata, sha256=hashes), indent=2) + "\n").encode("ascii")
    return files, manifest, hashes


def build(game, edition, *, root=base.OUTPUT, verify_only=False, from_packages=None):
    """Validate all sources before publishing. Never modify an existing package."""
    require(edition in FOLDERS, "Unknown edition")
    require(not (verify_only and from_packages is not None), "Select verification or a source, not both")
    dest = root / FOLDERS[edition]
    require(not root.resolve().is_relative_to(game.resolve()), "Build outside the game directory")
    for src in SOURCES.values():
        require(not root.resolve().is_relative_to((base.OUTPUT / src.FOLDER).resolve()),
                "Build outside the source packages")
    if verify_only:
        return base.verify_tree(dest, plan(game, edition, rule_source=dest))
    source = SOURCES[edition]
    if from_packages is None:
        folder = base.OUTPUT / source.FOLDER
        require(folder.is_dir(), f"Missing {folder.name}. Use --verify or supply --from-packages.")
    else:
        folder = from_packages / dest.name
        for name in FOLDERS.values():
            require(not root.resolve().is_relative_to((from_packages / name).resolve()),
                    "Build outside the source packages")
        require(folder.is_dir(), f"Missing source package: {folder.name}")

    def inspect_source():
        if from_packages is None:
            source.verify(folder)
        # The existing package's manifest is never trusted. Recompute its
        # UI, descriptors, notes and manifest, and pin the program and rules.
        expected = plan(game, edition, rule_source=folder)
        if from_packages is not None:
            base.verify_tree(folder, expected)
        return expected

    expected = inspect_source()
    program = ae.checked_file(folder / EXE, source.PROGRAM)

    def check_sources():
        require(inspect_source() == expected, "Input changed during build")

    return base.stage_build(root, dest.name, program, expected, check_sources)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("game", type=Path, help="Read-only HOI4 game directory")
    parser.add_argument("--edition", choices=(*FOLDERS, "both"), default="both")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--verify", action="store_true", help="Read-only verification")
    mode.add_argument("--from-packages", type=Path, metavar="DIR",
                      help=f"Use fully verified {RELEASE} package folders in DIR instead of {base.RELEASE} inputs")
    args = parser.parse_args()
    try:
        chosen = FOLDERS if args.edition == "both" else [args.edition]
        print(json.dumps({e: build(args.game, e, verify_only=args.verify, from_packages=args.from_packages)
                          for e in chosen}, indent=2))
    except (OSError, ValueError, KeyError) as exc:
        parser.error(str(exc))
