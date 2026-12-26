"""Build the external topbar UI from 0.8.7, without touching either game program."""
import argparse
from hashlib import sha256
import json
from pathlib import Path
from tempfile import TemporaryDirectory

import build_current as base
from build_live import GUI, UI, SLOC, once, style
from live_image import require
import overview_art
import release_target as target
import topbar_layout as layout

RELEASE = "0.8.9"
ART = "interface/nbv.gfx"
PROFILES = {"base": None, "kr": layout.KR, "eaw": layout.EAW, "tno": layout.TNO, "cw": layout.CW}
SPRITE = "GFX_nbv_overview"
ENTRY = """name="nbv_entry_window"
orientation=upper_right
position={x=-323 y=44}
size={width=38 height=38}
clipping=no
iconType={
name="nbv_overview_socket"
position={x=-5 y=-4}
spriteType="GFX_nbv_overview_socket"
alwaystransparent=yes
}
buttonType={
name="nbv_open_button"
position={x=0 y=0}
quadTextureSprite="GFX_nbv_overview"
pdx_tooltip="nbv_entry_tooltip"
clicksound=click_close
oversound=ui_menu_over
}
}
"""
STATE = b"""
defined_text={
name=nbv_overview_sprite
text={trigger={has_country_flag=nbv_window_open} localization_key=GFX_nbv_overview_selected}
text={localization_key=GFX_nbv_overview}
}
"""


def _entry(text, tno):
    start = text.index('name="nbv_entry_window"')
    end = text.index('containerWindowType={\nname="nbv_window"', start)
    old = text[start:end]
    require(old.count('name="nbv_open_button"') == old.count('name="nbv_entry_icon"') == 1
            and old.count('buttonType={') == 1, "Unexpected statistics entry")
    replacement = once(ENTRY, "x=-323 y=44", "x=-310 y=37") if tno else ENTRY
    return once(text, old, replacement)


def _sprites(text):
    require(SPRITE not in text and text.rstrip().endswith("}"), "Unexpected sprite registry")
    body = text.rstrip()[:-1]
    for suffix in ("", "_selected"):
        body += f"""    spriteType = {{
        name = "{SPRITE}{suffix}"
        texturefile = "gfx/interface/nbv/overview{suffix}.dds"
        noOfFrames = 1
        effectFile = "gfx/FX/buttonstate.lua"
    }}
"""
    return body + """    spriteType = {
        name = "GFX_nbv_overview_socket"
        texturefile = "gfx/interface/nbv/overview_socket.dds"
    }
}
"""


def core(*, tno=False):
    """Offline UI tests only. A playable layout must also move the native music button."""
    rows, files = base.make_payload()
    require(base.RELEASE == "0.8.7", "Review the input UI release before rebuilding")
    style(files, "descriptor.mod", lambda s: once(s, f'version="{base.RELEASE}"', f'version="{RELEASE}"'))
    style(files, UI, lambda s: _entry(s, tno))
    style(files, GUI, lambda s: once(s, 'window_name="nbv_entry_window"', '''parent_window_name=topbar
window_name="nbv_entry_window"
dirty=nbv_view_revision
properties={nbv_open_button={image="[nbv_overview_sprite]"}}'''))
    files[SLOC] += STATE
    style(files, ART, _sprites)
    files["gfx/interface/nbv/overview_socket.dds"] = overview_art.socket()
    for selected, suffix in ((False, ""), (True, "_selected")):
        files[f"gfx/interface/nbv/overview{suffix}.dds"] = overview_art.texture(selected, tno)
    for lang, title in (("simp_chinese", "国家修正统计"), ("english", "National modifiers")):
        key = f"localisation/{lang}/nbv_totals_l_{lang}.yml"
        old, = (line for line in files[key].decode("utf-8-sig").splitlines()
                if line.startswith(" nbv_entry_tooltip:0 "))
        style(files, key, lambda s: once(s, old, f' nbv_entry_tooltip:0 "{title}"'))
    return rows, files


def make_payload(game, mod=None):
    settings = json.loads((game / "launcher-settings.json").read_bytes())
    require(settings["rawVersion"] == target.VERSION and
            (game / "hoi4_rev.txt").read_text().strip() == target.REVISION, "Game release mismatch")
    overlay = layout.overlays(game, mod)
    rows, files = core(tno=mod is not None and mod.name == layout.TNO)
    require(files.keys().isdisjoint(overlay), "Conflicting UI inputs")
    files.update(overlay)
    return rows, files


def plan(game, profile, workshop):
    item = PROFILES[profile]
    require(not item or workshop is not None, "Supply the local 394360 Workshop directory")
    _, payload = make_payload(game, workshop / item if item else None)
    player = {f"mod/{base.MOD}/{name}": data for name, data in payload.items()}
    player[f"mod/{base.MOD}.mod"] = payload["descriptor.mod"] + f'path="mod/{base.MOD}"\n'.encode()
    manifest = dict(release=RELEASE, game_version=target.VERSION, layout=profile,
                    runtime=base.RELEASE, workshop=item,
                    sha256={k: sha256(v).hexdigest() for k, v in sorted(player.items())})
    player["manifest.json"] = (json.dumps(manifest, indent=2) + "\n").encode()
    label = base.OVERHAULS[int(item)] if item else "原版和 Equestria at War"
    player["README.txt"] = (
        f"国家修正统计 {RELEASE} · {label}\n\n"
        f"本机界面版，配合 {base.RELEASE} 纯统计版或整合版的既有程序使用。仅用于独立测试目录。\n"
        "用本包 mod 内的 nbv-native 文件夹及同名登记整套替换隔离目录里的旧统计模组，避免叠加。\n"
        "如有大型模组，统计放在本体和汉化之后。切换顶栏布局时请换对应版本。\n"
        "右上角音乐键和陆军之间的柱状图打开或关闭国家修正统计。悬停词条看来源，点击看明细。\n"
        "还原时换回原来的整套外置统计模组和登记。包内含本机界面定义，请勿转发。\n"
    ).encode("utf-8-sig")
    return player


def verify(folder, files):
    require(folder.is_dir() and not folder.is_symlink() and not folder.is_junction(),
            f"Missing or redirected UI output: {folder}")
    actual = set()
    for file in folder.rglob("*"):
        require(not file.is_symlink() and not file.is_junction(), "Redirected UI entry")
        if file.is_file():
            key = file.relative_to(folder).as_posix()
            require(key in files and file.read_bytes() == files[key], f"Changed UI output: {key}")
            actual.add(key)
    require(actual == files.keys(), "Incomplete external UI build")
    return dict(folder=str(folder), files=len(actual), bytes=sum(map(len, files.values())))


def build(game, profile="base", workshop=None, *, root=base.OUTPUT, verify_only=False):
    files = plan(game, profile, workshop)
    folder = root / f"NBV-Topbar-{RELEASE}-{profile}"
    require(not any(p.is_symlink() or p.is_junction() for p in (folder, *folder.parents)),
            "Redirected output path")
    for source in (game, workshop):
        require(not source or not root.resolve().is_relative_to(source.resolve()), "Output inside game data")
    if verify_only or folder.exists():
        return verify(folder, files)
    root.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=root, prefix=".topbar-") as tmp:
        stage = Path(tmp) / folder.name
        for key, data in files.items():
            out = stage / key
            require(out.resolve().is_relative_to(stage.resolve()), "Bad UI output name")
            out.parent.mkdir(parents=True, exist_ok=True)
            with out.open("xb") as stream:
                stream.write(data)
        verify(stage, files)
        require(not folder.exists(), "A competing build appeared")
        stage.rename(folder)
    return verify(folder, files)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("game", type=Path, help="Read-only HOI4 install, for GUI definitions")
    parser.add_argument("--profile", choices=PROFILES, default="base")
    parser.add_argument("--workshop", type=Path, help="Read-only Workshop content/394360")
    parser.add_argument("--verify", action="store_true")
    args = parser.parse_args()
    try:
        print(json.dumps(build(args.game, args.profile, args.workshop, verify_only=args.verify), indent=2))
    except (OSError, ValueError, KeyError) as exc:
        parser.error(str(exc))
