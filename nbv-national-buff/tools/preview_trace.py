"""Prepare or verify a local HOI4 play profile. This entry point never starts the game."""
from __future__ import annotations

import argparse
from datetime import datetime
import json
from pathlib import Path
import re
import shutil
import sys
from tempfile import TemporaryDirectory

import build_trace_patch as patcher
from trace_launcher import current_playset
from trace_repairs import isolated_registration
from trace_playset import _descriptor, registration_info


RUNS = Path(__file__).resolve().parents[2] / 'nbv-test-workspace/trace-probe/runs'
DEFAULT_GAME = Path('E:/Steam/steamapps/common/Hearts of Iron IV')
DEFAULT_USER = Path.home() / 'Documents/Paradox Interactive/Hearts of Iron IV'
PATCH = 'mod/nbv_trace_patch.mod'
LAST_RUN = '.nbv-trace-last.json'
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


def _check_playset(kind, required):
    if required and kind not in ('matched', 'launcher'):
        raise ValueError('未能核实启动器当前播放集，已停止。请按 L 进入原启动器，确认播放集并退出启动器。')


def _registrations(user, *, require_current=False):
    """Rebase relative paths and filter invalid metadata only in the profile copy."""
    config, source_kind = current_playset(user, patcher.read_json(user / 'dlc_load.json'))
    _check_playset(source_kind, require_current)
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
        raw = source.read_bytes()
        meta = _descriptor(source, raw)
        if not meta.get('path') or 'archive' in meta:
            raise ValueError(f'需要指向现有目录的模组登记 {name}')
        registered = Path(meta['path'].replace('\\', '/'))
        root = (user / registered).resolve(strict=True)
        if not registered.is_absolute() and ('..' in registered.parts or user not in root.parents):
            raise ValueError(f'模组相对路径超出用户目录 {name}')
        if not root.is_dir():
            raise ValueError(f'模组路径不是目录 {root}')
        if any((root / rel).is_file() for rel in ('common/on_actions/zz_nbx.txt',
                                                  'events/nbv_trace_overhaul.txt')):
            raise ValueError(f'当前组合含隔离测试脚本，不能用于试玩 {name}')
        roots.append(dict(path=str(root)))
        _, _, excluded_kind = registration_info(source, root, meta)
        if excluded_kind:
            continue
        if not registered.is_absolute():
            text = raw.decode('utf-8-sig')
            text, count = re.subn(r'(?m)^[ \t]*path[ \t]*=[ \t]*(?:"[^"\r\n]+"|[^\s#"]+)(?=[ \t]*(?:#|[\r\n]|$))',
                                  lambda _: _quoted_path(root), text)
            if count != 1:
                raise ValueError(f'无法安全转换为绝对路径 {name}')
            raw = text.encode('utf-8')
        files[name] = isolated_registration(raw)
    files['dlc_load.json'] = _json(dict(enabled_mods=[*files, PATCH], disabled_dlcs=config.get('disabled_dlcs', [])))
    files['settings.txt'] = SETTINGS
    return files, roots, config, source_kind


def _add_patch(files, patch, final_path):
    descriptor = patch / 'descriptor.mod'
    raw = descriptor.read_bytes()
    if {'path', 'archive', 'remote_file_id'} & _descriptor(descriptor, raw).keys():
        raise ValueError('补丁描述不应包含安装路径、压缩包或工坊编号。')
    text = raw.decode('utf-8-sig').rstrip()
    files[PATCH] = (text + '\n' + _quoted_path(final_path) + '\n').encode('utf-8')


def _generator_digest(root):
    """Hash the generator and its actual data/UI inputs, not the old source tables."""
    paths = [p for p in (root / 'tools').glob('*.py') if not p.name.startswith('test_')]
    paths.extend((root / 'gfx/nbv_modifier_icons').glob('*.dds'))
    paths.extend(root / name for name in (
        'preview-playset-sources.ps1',
        'interface/nbv.gui', 'interface/nbv.gfx', 'interface/nbv_modifier_icons.gfx',
        'common/scripted_localisation/nbv_scripted_localisation.txt',
        'tools/data/trace-selection.json', 'tools/data/display-layout.json', 'tools/data/display-order.md',
        'tools/data/metric-index.json', 'tools/data/modifier-format-bindings.json',
        'tools/data/modifier-icon-bindings.json'))
    paths.append(root.parent / 'hoi4-modding-guide/vanilla-modifier-catalog/data/catalog.json')
    inputs = {p.relative_to(root.parent).as_posix(): patcher.digest(p.read_bytes())
              for p in sorted(paths) if p.is_file()}
    return patcher.digest(_json(inputs))


def _receipt(patch, files, generator):
    return dict(manifest_sha256=patcher.digest((patch / patcher.MANIFEST).read_bytes()),
                generator_sha256=generator,
                profile_files={rel: patcher.digest(raw) for rel, raw in files.items()})


def _reuse(game, user, parent, target, request, config):
    """Only inspect the last successful sibling. Never read its player profile."""
    index = parent / LAST_RUN
    try:
        if not index.is_file() or index.resolve() != index:
            return None
        entry = patcher.read_json(index)
        name = entry['run']
        if (entry['request'] != request or not isinstance(name, str) or name in ('', '.', '..')
                or any(c in name for c in '/\\:') or name != name.strip(' .')):
            return None
        previous = parent / name
        patch, receipt = previous / 'patch', previous / 'preview.json'
        if patch.resolve() != patch or receipt.resolve() != receipt:
            return None
        raw = receipt.read_bytes()
        if patcher.digest(raw) != entry['receipt_sha256']:
            return None
        evidence = json.loads(raw)
        if evidence['generator_sha256'] != request['generator']:
            return None
        if any(p.resolve() != p for p in patch.rglob('*')):
            return None
        if patcher.digest((patch / patcher.MANIFEST).read_bytes()) != evidence['manifest_sha256']:
            return None
        # Re-read the effective playset and every patch file. Never trust a
        # timestamp, the old game's logs or the index as proof of validity.
        report = patcher.verify(game, user, config, patch)
        if any(report[k] != request[k] for k in ('keys', 'focus', 'limit', 'all_metrics', 'country')):
            return None
        # An independent copy survives deletion or modification of the old run.
        # Stage separately so a failed copy can fall back to a clean build.
        copied = target.parent.parent / 'cached'
        shutil.copytree(patch, copied, copy_function=shutil.copyfile)
        if (patcher.digest((copied / patcher.MANIFEST).read_bytes()) != evidence['manifest_sha256']
                or patcher.fingerprint(copied) != report['files']):
            return None
        copied.rename(target)
        return report
    except (ValueError, OSError, TypeError, KeyError, RecursionError):
        # A stale playset, interrupted write or malformed pointer is a miss.
        return None


def prepare(game, user, output, keys=(), limit=None, focus=(), *, all_metrics=False, rebuild=False,
            require_current=False, country=''):
    game, user, output = game.resolve(), user.resolve(), output.resolve()
    if limit is None:
        limit = patcher.DEFAULT_LIMIT
    files, roots, config, source_kind = _registrations(user, require_current=require_current)
    patcher.guard_destination(output, game, user, dict(mods=roots, excluded=[]))
    _quoted_path(output / 'patch')
    output.parent.mkdir(parents=True, exist_ok=True)
    generator = _generator_digest(patcher.ROOT)
    request = dict(generator=generator, keys=sorted(keys), limit=limit, country=country.upper(),
                   focus=list(focus), all_metrics=all_metrics)
    with TemporaryDirectory(dir=output.parent, prefix='.nbv-preview-') as temp:
        stage = Path(temp) / 'run'
        stage.mkdir()
        patch = stage / 'patch'
        report = None if rebuild else _reuse(game, user, output.parent, patch, request, config)
        reused = report is not None
        if not reused:
            report = patcher.build(game, user, config, patch, keys, limit, focus,
                                   all_metrics=all_metrics, country=country)
        if (files, roots, config, source_kind) != _registrations(user):
            raise ValueError('生成期间播放集登记发生变化，请重试。')
        if _generator_digest(patcher.ROOT) != generator:
            raise ValueError('生成期间工具或界面资源发生变化，请重试。')
        _add_patch(files, patch, output / 'patch')
        (stage / 'profile/mod').mkdir(parents=True)
        for rel, raw in files.items():
            (stage / 'profile' / rel).write_bytes(raw)
        receipt = _json(_receipt(patch, files, generator))
        (stage / 'preview.json').write_bytes(receipt)
        if output.exists():
            raise FileExistsError(f'请使用新目录 {output}')
        stage.rename(output)
        index = output.parent / LAST_RUN
        pointer = Path(temp) / 'index.json'
        pointer.write_bytes(_json(dict(run=output.name, request=request, receipt_sha256=patcher.digest(receipt))))
        if index.resolve() == index and (not index.exists() or index.is_file()):
            pointer.replace(index)
    return dict(report, reused=reused, playset_source=source_kind)


def verify(game, user, output, *, fresh=False, require_current=False):
    game, user, output = game.resolve(), user.resolve(), output.resolve()
    profile, patch = output / 'profile', output / 'patch'
    snapshot = _registrations(user, require_current=require_current)
    original, _, config, source_kind = snapshot
    files = original.copy()
    _add_patch(files, patch, patch)
    if patcher.read_json(output / 'preview.json') != _receipt(patch, files, _generator_digest(patcher.ROOT)):
        raise ValueError('播放集登记、生成工具、界面资源或补丁清单发生变化，请重新生成试玩目录。')
    for rel, expected in files.items():
        actual = profile / rel
        if actual.resolve() != actual or actual.read_bytes() != expected:
            raise ValueError(f'隔离目录中的文件已变动 {rel}')
    if fresh:
        paths = {p.relative_to(profile).as_posix() for p in profile.rglob('*')}
        if paths != set(files) | {'mod'} or profile.resolve() != profile or patch.resolve() != patch:
            raise ValueError('需要全新的隔离目录，不能复用存档、日志或链接。')
    report = patcher.verify(game, user, config, patch)
    if snapshot != _registrations(user):
        raise ValueError('复核期间播放集登记发生变化，请重试。')
    return dict(report, playset_source=source_kind)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--game-root', type=Path, default=DEFAULT_GAME)
    parser.add_argument('--user-dir', type=Path, default=DEFAULT_USER)
    parser.add_argument('--keys', type=patcher.csv, default=(), help='Comma-separated modifier keys')
    parser.add_argument('--focus', type=patcher.csv, default=(), help='Prioritized source ID prefixes')
    parser.add_argument('--limit', type=int, help=f'Maximum passive modifier count (default {patcher.DEFAULT_LIMIT})')
    parser.add_argument('--all-metrics', action='store_true', help='Display the full metric layout')
    parser.add_argument('--rebuild', action='store_true', help='Ignore the previous patch and build from scratch')
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument('--output', type=Path, help='New preview directory')
    mode.add_argument('--verify', type=Path, help='Check a previously prepared preview directory')
    parser.add_argument('--fresh', action='store_true', help='Also verify a pristine profile before launch')
    parser.add_argument('--require-current-playset', action='store_true',
                        help='Stop if the active launcher playset cannot be confirmed')
    parser.add_argument('--country', default='', help='Prioritise this country if the source limit is reached')
    parser.add_argument('--json', action='store_true', help='Machine-readable summary')
    args = parser.parse_args()
    output = (args.verify or args.output or new_run()).resolve()
    if args.verify and (args.keys or args.focus or args.country or args.limit is not None or args.rebuild or args.all_metrics):
        parser.error('复核旧目录时不能更改生成参数。')
    reused = False
    if not args.verify:
        report = prepare(args.game_root, args.user_dir, output, args.keys, args.limit, args.focus,
                         all_metrics=args.all_metrics, rebuild=args.rebuild, country=args.country,
                         require_current=args.require_current_playset)
        reused = report['reused']
    if args.verify or args.fresh:
        report = verify(args.game_root, args.user_dir, output, fresh=args.fresh,
                        require_current=args.require_current_playset)
    _check_playset(report.get('playset_source'), args.require_current_playset)
    summary = dict(output=str(output), profile=str(output / 'profile'), sources=len(report['rows']),
                   displayed=len(report['layout']), metrics=len(report['metrics']),
                   candidates=report['selection']['eligible_candidates'],
                   country=report.get('country', ''),
                   over_budget=report['selection'].get('over_budget', 0),
                   technology_checks=report['selection'].get('technology_checks', 0),
                   repairs=report.get('repairs', []),
                   fully_traced=report['selection']['fully_traced'],
                   playset_source=report.get('playset_source', 'export'),
                   reused=reused, verified=bool(args.verify or args.fresh))
    if args.json:
        print(json.dumps(summary, ensure_ascii=True))
    else:
        if summary['playset_source'] == 'launcher':
            print('启动器当前组合与上次导出不同，已采用当前启用组合。')
        elif summary['playset_source'] == 'fallback':
            print('无法确认启动器当前组合，沿用上次导出的 dlc_load.json。')
        if not args.verify:
            print('复核后复用了上次补丁，试玩资料目录为新建。' if reused else '已重新生成播放集补丁。')
        print('隔离试玩目录已复核。' if summary['verified'] else '隔离试玩目录已生成。')
        print(f"面板保留 {summary['displayed']} 项，{summary['metrics']} 项已接入来源，"
              f"已追踪 {summary['sources']} / {summary['candidates']} 条筛选后的可识别来源，"
              f"其中 {summary['fully_traced']} 项覆盖该项的全部可识别候选。")
        if summary['technology_checks']:
            print(f"以上来源中有 {summary['technology_checks']} 条按研究状态判断的科技贡献，不占独立统计修正名额。")
        print(output)
        print('未启动游戏，没有改动日常播放集。')


if __name__ == '__main__':
    try:
        main()
    except (ValueError, OSError, KeyError) as exc:
        sys.exit(str(exc))
