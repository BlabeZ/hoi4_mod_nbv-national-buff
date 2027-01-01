"""Build the local single-player achievement package with the current topbar.

No installation, downloads, process access or calls to the Steam interface.
The original application and GUI sources are read-only. Verification and
rebuilding from a checked AE archive need no other package. The historical
statistics-only archive is available for read-only comparison.
"""
import argparse
from hashlib import sha256
import json
from pathlib import Path

import achievement_gate as gate
import achievement_runtime as runtime
import build_achievement as ae
import build_current as base
import build_topbar as ui
from live_image import require
import overview_art
import release_target as target
import seven_panel
import seven_runtime

RELEASE = "0.9.5"
PROGRAM = seven_runtime.PROGRAM
TITLE = "国家修正统计"
RULE_FILE = f"mod/{base.MOD}/{gate.RULE_PATH}"
FOLDER = f"NBV-Native-{ui.RELEASE}-dev"
LEGACY_AE = f"NBV-Native-{ui.RELEASE}-AE-dev"
AE_FOLDER = f"NBV-Native-{RELEASE}-AE-dev"
# These two archived inputs are read-only. Their manifests are not release authorities.
ARCHIVE = {"stats": (FOLDER, "9253c0075865fb86bc8e0d3c8173885d5dd1a3668220308849e8e8570024c6eb"),
           "ae": (LEGACY_AE, "a233269997e5bbbc62d1c7152770a7ff948931311564d4a4818026c150898cc5")}
FOLDERS = {"stats": FOLDER, "ae": AE_FOLDER}
SOURCES = {"stats": base, "ae": ae}
EXE = "game/hoi4.exe"
# Only use the two stock GUI files reviewed for this build of the game.
STOCK_GUI = {
    "interface/topbar.gui": "f0ea699d8645f1e9c4c6a1f644d4c845b82ad7e1206a65445253a736b1476378",
    "interface/alerts.gui": "46b268d4633a56e1492ffc3c8ec743b6a5b85f941bd7467b7ee94ca20f49ce82",
}


def verify_archive(root, edition):
    name, expected = ARCHIVE[edition]
    raw = ae.checked_file(root / name / "manifest.json", expected)
    hashes = json.loads(raw)["sha256"]
    require(hashes[EXE] == SOURCES[edition].PROGRAM, "Changed historical program")
    return base.verify_tree(root / name, ({}, raw, hashes))


def _readme():
    text = f"""国家修正统计 {RELEASE} · Windows 原版成就整合版
只适配游戏 {target.VERSION}，构建 {target.BUILD}，全 DLC。统计入口位于右上角音乐键和陆军键之间，面板打开时柱状图和书页一起变绿。
包含本机游戏文件，仅限隔离测试。游戏程序未签名，勿上传和分发。

手动安装
1. 退出游戏和启动器，按 AGENTS.md 备份同版官方游戏程序和设置。不要与自动安装混用。
2. 核对 manifest.json，只把 mod 内的 {base.MOD} 和 {base.MOD}.mod 成套放入隔离资料目录的 mod 文件夹。
   先移出旧版登记及旧内容，避免重叠。把 game/hoi4.exe 复制到同版隔离游戏目录一次。
3. 从 Steam 库打开 Paradox 启动器，只启用一个「{TITLE}」。原版单人统计和成就规则共用这一个开关。
4. 先到主菜单查看本次日志。逐包核对 {len(target.APPIDS)} 个 DLC 和模组顺序。加载齐全仍有校验或归属警告时请记录。
5. 进入单人局，点击右上角的柱状图查看统计和明细。开关只控制外置内容，不会还原程序。

统计面板
原六页保留常用和其他修正。模组新增的国家修正按领域排在页末，无法唯一归类的放入「其他」页。
打开面板或点击「刷新」时更新列表。「仅看非零」按合计筛选，空的扩展栏目自动隐藏。
悬停查看来源，点击打开明细。模组明确标注的领域优先，缺少标注时按内部名称的完整关键词判断。

大型模组
游戏读取本次实际加载的文件。其他模组自带成就、覆盖原版成就文件或替换成就目录时，保留对方规则和统计。
本包调整原版顶栏和通知位置。请勿与改写这两处布局的模组叠加，以免遮住专用按钮。
游戏日志中的 NBV_ACHIEVEMENTS 可核对成就规则的选用结果。
单独增加科技、地区等内容不再关闭整套成就。原版各项成就自身的日期、国策等要求仍在。

游戏更新后应先停用。只使用核对过的同版备份，切勿拿旧程序覆盖新版本。
"""
    return text.replace("\n", "\r\n").encode("utf-8-sig")


def merge(files, rules):
    """Merge the two approved inputs into one launcher identity."""
    prefix = f"mod/{base.MOD}/"
    key = prefix + "descriptor.mod"
    desc = files[key].decode("utf-8-sig")
    require(desc.count('name="') == 1 and desc.count(f'version="{ui.RELEASE}"') == 1
            and desc.startswith('name="') and sha256(rules).hexdigest() == ae.RULES,
            "Review the descriptor and rules")
    desc = f'name="{TITLE}"\n' + desc.split("\n",1)[1]
    desc = desc.replace(f'version="{ui.RELEASE}"',f'version="{RELEASE}"')
    require('remote_file_id' not in desc and 'path=' not in desc, "Unexpected registration")
    files[key] = desc.encode()
    files[f"mod/{base.MOD}.mod"] = (desc + f'path="mod/{base.MOD}"\n').encode()
    # Apply the new finish here so the standalone topbar remains reproducible.
    art = prefix + "gfx/interface/nbv/overview"
    files[art + ".dds"] = overview_art.service_texture()
    files[art + "_selected.dds"] = overview_art.service_texture(selected=True)
    files[art + "_socket.dds"] = overview_art.socket(service=True)
    files[RULE_FILE] = gate.guard(rules)
    files[prefix + gate.TRIGGER_PATH] = gate.TRIGGER
    files[prefix + gate.LOG_PATH] = gate.LOG
    # Music, the expanded player and notifications must move with the entry.
    ui.layout.check_overview(files, prefix, ui.UI, ui.GUI)
    seven_panel.apply(files, prefix)


def verified_rules(game):
    return gate.from_game(ae.checked_file(game / ae.RULE_PATH, ae.ORIGINAL_RULES), ae.RULES)


def plan(game, edition="ae", *, rule_source=None):
    """Recompute the single playable mod from source and pinned rule bytes."""
    require(edition == "ae", "Only integrated releases are writable")
    require((base.RELEASE, ui.RELEASE) == ("0.8.7", "0.8.9"), "Review package versions")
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
    program = PROGRAM
    rules = verified_rules(game)
    if rule_source is not None and rule_source.name in (ae.FOLDER, LEGACY_AE):
        require(ae.checked_file(rule_source / ae.RULE_FILE, ae.RULES) == rules, "Wrong source rules")
    merge(files, rules)
    require(len(files[RULE_FILE]) == runtime.RULE_BYTES, "Incompatible selector rules")
    rule_hash = sha256(files[RULE_FILE]).hexdigest()
    if rule_source is not None and rule_source.name == AE_FOLDER:
        ae.checked_file(rule_source / RULE_FILE, rule_hash)
    metadata = dict(release=RELEASE, runtime=RELEASE, layout="shared", status="development",
                    game_version=target.VERSION, steam_build=target.BUILD, ui=ui.RELEASE,
                    edition="single-player-ae", source_sha256=program, rules_source_workshop_id=ae.WORKSHOP_ID,
                    rules_release=RELEASE, rules_sha256=rule_hash, rules_source_sha256=ae.RULES,
                    trigger_sha256=sha256(gate.TRIGGER).hexdigest(), mod=base.MOD,
                    vanilla_order=[base.MOD], ui_manifest_sha256=sha256(ui_manifest).hexdigest(),
                    verification="external")
    files["README.txt"] = _readme()
    hashes = {k: sha256(v).hexdigest() for k, v in sorted(files.items())}
    hashes[EXE] = program
    manifest = (json.dumps(dict(**metadata, sha256=hashes), indent=2) + "\n").encode("ascii")
    return files, manifest, hashes


def build(game, edition="ae", *, root=base.OUTPUT, verify_only=False, from_packages=None):
    """Build only AE. Keep the old verification API for isolated replay tools."""
    require(edition in FOLDERS, "Unknown edition")
    require(edition == "ae" or verify_only, "The historical stats package is read-only")
    require(not (verify_only and from_packages is not None), "Select verification or a source, not both")
    dest = root / FOLDERS[edition]
    require(not root.resolve().is_relative_to(game.resolve()), "Build outside the game directory")
    for name in (base.FOLDER, ae.FOLDER, LEGACY_AE, *FOLDERS.values()):
        require(not root.resolve().is_relative_to((base.OUTPUT / name).resolve()),
                "Build outside the source packages")
    if edition == "stats":
        return verify_archive(root, "stats")
    if verify_only:
        return base.verify_tree(dest, plan(game, edition, rule_source=dest))
    if from_packages is None:
        folder = base.OUTPUT / ae.FOLDER
        if not folder.is_dir():
            folder = base.OUTPUT / LEGACY_AE
        require(folder.is_dir(), f"Missing {folder.name}. Use --verify or supply --from-packages.")
    else:
        folder = from_packages / dest.name
        if not folder.is_dir() and (from_packages / LEGACY_AE).is_dir():
            folder = from_packages / LEGACY_AE
        for name in (*FOLDERS.values(), LEGACY_AE):
            require(not root.resolve().is_relative_to((from_packages / name).resolve()),
                    "Build outside the source packages")
        require(folder.is_dir(), f"Missing source package: {folder.name}")

    def inspect_source():
        if folder.name == LEGACY_AE:
            verify_archive(folder.parent, "ae")
        elif from_packages is None:
            ae.verify(folder)
        # The existing package's manifest is never trusted. Recompute its
        # UI, descriptors, notes and manifest, and pin the program and rules.
        expected = plan(game, rule_source=folder)
        if from_packages is not None and folder.name != LEGACY_AE:
            base.verify_tree(folder, expected)
        return expected

    expected = inspect_source()
    program = (ae.checked_file(folder / EXE, PROGRAM) if folder.name == AE_FOLDER else
               seven_runtime.compose(runtime.compose(ae.checked_file(folder / EXE, ae.PROGRAM))))

    def check_sources():
        require(inspect_source() == expected, "Input changed during build")

    return base.stage_build(root, dest.name, program, expected, check_sources)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("game", type=Path, help="Read-only HOI4 game directory")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--verify", action="store_true", help="Check the existing AE package only")
    mode.add_argument("--verify-stats", action="store_true", help="Check the historical stats archive only")
    mode.add_argument("--from-packages", type=Path, metavar="DIR",
                      help=f"Use the verified {RELEASE} AE folder in DIR instead of the {base.RELEASE} AE input")
    args = parser.parse_args(argv)
    try:
        edition = "stats" if args.verify_stats else "ae"
        result = build(args.game, edition, verify_only=args.verify or args.verify_stats,
                       from_packages=args.from_packages)
        print(json.dumps({edition: result}, indent=2))
    except (OSError, ValueError, KeyError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
