"""Open an isolated HOI4 Workshop publisher for this mod on Windows."""
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile


MOD = Path(__file__).resolve().parents[1]
GAME = Path(r"E:\Steam\steamapps\common\Hearts of Iron IV")
APP_ID = "394360"
WORKSHOP_ID = "3826858105"


def launcher_executable():
    root = Path(os.environ["LOCALAPPDATA"]) / "Programs/Paradox Interactive/launcher"
    versions = {}
    for path in root.glob("launcher-v2.*/Paradox Launcher.exe"):
        version = re.fullmatch(r"launcher-v2\.(\d+(?:\.\d+)+)", path.parent.name)
        if version:
            versions[tuple(map(int, version[1].split(".")))] = path
    if not versions:
        raise RuntimeError("找不到已安装的 Paradox 启动器，请先从 Steam 打开一次钢铁雄心 IV。")
    return versions[max(versions)]


def prepare(session):
    descriptor = (MOD / "descriptor.mod").read_text(encoding="utf-8-sig")
    if re.findall(r'^\s*remote_file_id\s*=\s*"([0-9]+)"\s*$', descriptor, re.M) != [WORKSHOP_ID]:
        raise ValueError("源码的工坊编号与国家BUFF统计 UI 的原条目不一致。")
    if (GAME / "steam_appid.txt").read_text().strip() != APP_ID:
        raise ValueError("游戏目录的 Steam 编号与钢铁雄心 IV 不一致。")

    game = session / "game"
    game.mkdir()
    profile = session / "profile"
    content = profile / "mod/nbv_workshop_upload"
    content.mkdir(parents=True)
    for name in ("common", "gfx", "interface", "localisation"):
        shutil.copytree(MOD / name, content / name)
    for name in ("descriptor.mod", "thumbnail.png"):
        shutil.copy2(MOD / name, content / name)
    registration = content.parent / "nbv_workshop_upload.mod"
    registration.write_text(descriptor.rstrip() + f'\npath="{content.as_posix()}"\n', encoding="utf-8")

    config = json.loads((GAME / "launcher-settings.json").read_text(encoding="utf-8-sig"))
    config.update(gameDataPath=profile.as_posix(), alternativeExecutables=[], exePath="./upload-only.exe")
    (game / "launcher-settings.json").write_text(json.dumps(config, ensure_ascii=False), encoding="utf-8")
    for name in ("steam_appid.txt", "settings-layout.json"):
        shutil.copy2(GAME / name, game / name)
    shutil.copytree(GAME / "assets", game / "assets")
    return game


def main():
    launcher = launcher_executable()
    processes = subprocess.check_output(["tasklist", "/FO", "CSV", "/NH"]).lower()
    if b'"paradox launcher.exe"' in processes:
        raise RuntimeError("请先关闭已打开的 Paradox 启动器窗口，再打开上传入口。")
    if b'"steam.exe"' not in processes:
        raise RuntimeError("请先打开 Steam 并登录原工坊条目的作者账号。")

    with tempfile.TemporaryDirectory(prefix="nbv-workshop-upload-") as temporary:
        session = Path(temporary).resolve(strict=True)
        if session.parent != Path(tempfile.gettempdir()).resolve() or not session.name.startswith("nbv-workshop-upload-"):
            raise RuntimeError("无法确认上传临时目录。")
        game = prepare(session)
        print(f"上传目录：{session / 'profile/mod/nbv_workshop_upload'}", flush=True)
        print(f"选择 Steam 创意工坊，核对原条目 {WORKSHOP_ID}。上传完成后关闭启动器即可。", flush=True)
        env = {**os.environ, "SteamAppId": APP_ID, "SteamGameId": APP_ID}
        subprocess.run([str(launcher), "--pdxlGameDir", str(game)], cwd=GAME, env=env, check=True)


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, RuntimeError, subprocess.SubprocessError) as exc:
        print(exc, file=sys.stderr)
        sys.exit(1)
