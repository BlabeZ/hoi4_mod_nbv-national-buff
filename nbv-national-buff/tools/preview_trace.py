"""Prepare or verify a local HOI4 play profile. This entry point never starts the game."""
from __future__ import annotations

import argparse
from datetime import datetime
import json
from pathlib import Path
import re
import sys
from tempfile import TemporaryDirectory

import build_trace_patch as patcher
from trace_playset import _descriptor


RUNS = Path(__file__).resolve().parents[2] / 'nbv-test-workspace/trace-probe/runs'
DEFAULT_GAME = Path('E:/Steam/steamapps/common/Hearts of Iron IV')
DEFAULT_USER = Path.home() / 'Documents/Paradox Interactive/Hearts of Iron IV'
PATCH = 'mod/nbv_trace_patch.mod'
TEST_MODS = {'mod/nbx_sample.mod', 'mod/nbv_trace_overhaul.mod'}
SETTINGS = b'''language="l_simp_chinese"
graphics={
 size={ x=1280 y=720 }
 min_gui={ x=1280 y=720 }
 gui_scale=1.000000
 fullScreen=no
 borderless=no
 vsync=yes
}
autosave="NEVER"
autosave_tocloud=no
save_career_to_cloud=no
hints=no
'''


def new_run():
    return RUNS / datetime.now().strftime('play-%Y%m%d-%H%M%S-%f')


def _json(data):
    return (json.dumps(data, ensure_ascii=False, indent=2) + '\n').encode('utf-8')


def _quoted_path(path):
    value = path.as_posix()
    if not path.is_absolute() or any(c in value for c in '"\r\n'):
        raise ValueError(f'无法在登记文件中使用该路径 {value}')
    return f'path="{value}"'


def _registrations(user):
    """Keep Workshop descriptors intact. Rebase a simple relative path only in the copy."""
    config = patcher.read_json(user / 'dlc_load.json')
    if not isinstance(config, dict) or not isinstance(config.get('enabled_mods'), list):
        raise ValueError('dlc_load.json 缺少 enabled_mods 数组。')
    files, roots, seen = {}, [], set()
    for entry in config['enabled_mods']:
        name = entry.replace('\\', '/') if isinstance(entry, str) else ''
        if not re.fullmatch(r'mod/[^/:*?"<>|\r\n]+\.mod', name, re.I) or name.casefold() in seen:
            raise ValueError(f'播放集登记无效或重复 {entry}')
        seen.add(name.casefold())
        if name.casefold() in TEST_MODS:
            raise ValueError(f'请使用日常播放集，当前组合含测试事件 {name}')
        source = (user / name).resolve(strict=True)
        if user not in source.parents:
            raise ValueError(f'登记路径超出用户目录 {name}')
        meta = _descriptor(source)
        if not meta.get('path') or 'archive' in meta:
            raise ValueError(f'需要指向现有目录的模组登记 {name}')
        registered = Path(meta['path'].replace('\\', '/'))
        root = (user / registered).resolve(strict=True)
        if not root.is_dir():
            raise ValueError(f'模组路径不是目录 {root}')
        if any((root / rel).is_file() for rel in ('common/on_actions/zz_nbx.txt',
                                                  'events/nbv_trace_overhaul.txt')):
            raise ValueError(f'当前组合含隔离测试脚本，不能用于试玩 {name}')
        roots.append(dict(path=str(root)))
        if name.casefold() == PATCH or (root / patcher.MANIFEST).is_file():
            continue
        raw = source.read_bytes()
        if not registered.is_absolute():
            if '..' in registered.parts or user not in root.parents:
                raise ValueError(f'模组相对路径超出用户目录 {name}')
            text = raw.decode('utf-8-sig')
            text, count = re.subn(r'(?m)^[ \t]*path[ \t]*=[ \t]*(?:"[^"\r\n]+"|[^\s#"]+)(?=[ \t]*(?:#|[\r\n]|$))',
                                  lambda _: _quoted_path(root), text)
            if count != 1:
                raise ValueError(f'无法安全转换为绝对路径 {name}')
            raw = text.encode('utf-8')
        files[name] = raw
    files['dlc_load.json'] = _json(dict(enabled_mods=[*files, PATCH], disabled_dlcs=config.get('disabled_dlcs', [])))
    files['settings.txt'] = SETTINGS
    return files, roots


def _add_patch(files, patch, final_path):
    descriptor = patch / 'descriptor.mod'
    if {'path', 'archive', 'remote_file_id'} & _descriptor(descriptor).keys():
        raise ValueError('补丁描述不应包含安装路径、压缩包或工坊编号。')
    text = descriptor.read_text(encoding='utf-8-sig').rstrip()
    files[PATCH] = (text + '\n' + _quoted_path(final_path) + '\n').encode('utf-8')


def _receipt(patch, files):
    return dict(manifest_sha256=patcher.digest((patch / patcher.MANIFEST).read_bytes()),
                profile_files={rel: patcher.digest(raw) for rel, raw in files.items()})


def prepare(game, user, output, keys=(), limit=256, focus=()):
    game, user, output = game.resolve(), user.resolve(), output.resolve()
    files, roots = _registrations(user)
    patcher.guard_destination(output, game, user, dict(mods=roots, excluded=[]))
    _quoted_path(output / 'patch')
    output.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=output.parent, prefix='.nbv-preview-') as temp:
        stage = Path(temp) / 'run'
        patch = stage / 'patch'
        report = patcher.build(game, user, user / 'dlc_load.json', patch, keys, limit, focus)
        if (files, roots) != _registrations(user):
            raise ValueError('生成期间播放集登记发生变化，请重试。')
        _add_patch(files, patch, output / 'patch')
        (stage / 'profile/mod').mkdir(parents=True)
        for rel, raw in files.items():
            (stage / 'profile' / rel).write_bytes(raw)
        (stage / 'preview.json').write_bytes(_json(_receipt(patch, files)))
        if output.exists():
            raise FileExistsError(f'请使用新目录 {output}')
        stage.rename(output)
    return report


def verify(game, user, output, *, fresh=False):
    game, user, output = game.resolve(), user.resolve(), output.resolve()
    profile, patch = output / 'profile', output / 'patch'
    files, _ = _registrations(user)
    _add_patch(files, patch, patch)
    if patcher.read_json(output / 'preview.json') != _receipt(patch, files):
        raise ValueError('播放集登记或补丁清单发生变化，请重新生成试玩目录。')
    for rel, expected in files.items():
        actual = profile / rel
        if actual.resolve() != actual or actual.read_bytes() != expected:
            raise ValueError(f'隔离目录中的文件已变动 {rel}')
    if fresh:
        paths = {p.relative_to(profile).as_posix() for p in profile.rglob('*')}
        if paths != set(files) | {'mod'} or profile.resolve() != profile or patch.resolve() != patch:
            raise ValueError('需要全新的隔离目录，不能复用存档、日志或链接。')
    return patcher.verify(game, user, user / 'dlc_load.json', patch)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--game-root', type=Path, default=DEFAULT_GAME)
    parser.add_argument('--user-dir', type=Path, default=DEFAULT_USER)
    parser.add_argument('--keys', type=patcher.csv, default=(), help='Comma-separated modifier keys')
    parser.add_argument('--focus', type=patcher.csv, default=(), help='Prioritized source ID prefixes')
    parser.add_argument('--limit', type=int, default=256)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument('--output', type=Path, help='New preview directory')
    mode.add_argument('--verify', type=Path, help='Check a previously prepared preview directory')
    parser.add_argument('--fresh', action='store_true', help='Also verify a pristine profile before launch')
    parser.add_argument('--json', action='store_true', help='Machine-readable summary')
    args = parser.parse_args()
    output = (args.verify or args.output or new_run()).resolve()
    if args.verify and (args.keys or args.focus or args.limit != 256):
        parser.error('复核旧目录时不能更改生成参数。')
    if not args.verify:
        report = prepare(args.game_root, args.user_dir, output, args.keys, args.limit, args.focus)
    if args.verify or args.fresh:
        report = verify(args.game_root, args.user_dir, output, fresh=args.fresh)
    summary = dict(output=str(output), profile=str(output / 'profile'), sources=len(report['rows']),
                   metrics=len(report['metrics']), candidates=sum(report['candidate_counts'].values()),
                   verified=bool(args.verify or args.fresh))
    if args.json:
        print(json.dumps(summary, ensure_ascii=True))
    else:
        print('隔离试玩目录已复核。' if summary['verified'] else '隔离试玩目录已生成。')
        print(f"已选 {summary['sources']} / {summary['candidates']} 条候选来源，涉及 {summary['metrics']} 项修正。")
        print(output)
        print('未启动游戏，没有改动日常播放集。')


if __name__ == '__main__':
    try:
        main()
    except (ValueError, OSError, KeyError) as exc:
        sys.exit(str(exc))
