"""Read the effective HOI4 source files without installing or changing any mod.

The scan uses the launcher's enabled_mods order, including for overhauls.
Only source inputs participate in the digest. Enabling the generated patch
must not itself invalidate the patch. Re-scan before comparing digests.
"""
from __future__ import annotations

import hashlib
import json
import os
from functools import lru_cache
from pathlib import Path
import re
import stat

from trace_repairs import EXTRA_FILES, GRAPHICS
from validate_mod import parse_script


SOURCE_DIRS = ('ideas', 'idea_tags', 'characters', 'country_leader', 'modifiers', 'technologies', 'buildings',
               'dynamic_modifiers', 'decisions', 'modifier_definitions', 'factions', 'bop')
LANGUAGE = re.compile(rb'(?m)^\s*l_(english|simp_chinese)\s*:')
NBV_ID = '3826858105'


def _digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _descriptor(path: Path, raw=None) -> dict:
    """Reread on every check. Only reuse parsing of byte-identical descriptors."""
    fields = _parse_descriptor(path, path.read_bytes() if raw is None else raw)
    return dict(fields, replace_path=list(fields['replace_path']))


@lru_cache(maxsize=256)
def _parse_descriptor(path: Path, raw: bytes) -> dict:
    result = {'replace_path': [], 'sha256': hashlib.sha256(raw).hexdigest()}
    text = raw.decode('utf-8-sig').replace('\r\n', '\n').replace('\r', '\n')
    for item in parse_script(text, str(path)):
        key = item.key
        if key not in ('path', 'archive', 'name', 'remote_file_id', 'replace_path'):
            continue
        if item.op != '=' or not isinstance(item.value, str) or not item.value.strip():
            raise ValueError(f'无效的 {key} 字段，文件 {path}')
        if key == 'replace_path':
            relative = item.value.replace('\\', '/').rstrip('/').casefold()
            if ':' in relative or any(part in ('', '.', '..') for part in relative.split('/')):
                raise ValueError(f'无效的 replace_path，文件 {path}')
            result[key].append(relative)
        elif key in result:
            raise ValueError(f'重复的 {key} 字段，文件 {path}')
        else:
            result[key] = item.value
    return result


def registration_info(registration: Path, root: Path, registered: dict):
    """Use one identity check for discovery, playable profiles and test profiles.

    A standalone trace build includes the viewer GUI. Neither an old patch
    nor the regular viewer may also be registered in the isolated profile.
    """
    descriptor = root / 'descriptor.mod'
    installed = _descriptor(descriptor) if descriptor.is_file() else {}
    ids = {meta['remote_file_id'] for meta in (registered, installed) if 'remote_file_id' in meta}
    if len(ids) > 1:
        raise ValueError(f'登记和模组的 remote_file_id 不一致 {registration}')
    workshop_id = next(iter(ids), None)
    if workshop_id is not None and not re.fullmatch(r'[0-9]+', workshop_id):
        raise ValueError(f'无效的 remote_file_id {registration}')
    kind = None
    if (registration.name.casefold() == 'nbv_trace_patch.mod'
            or (root / 'nbv-trace-manifest.json').is_file()):
        kind = 'trace_patch'
    elif workshop_id == NBV_ID or (root / 'common/scripted_guis/nbv_scripted_gui.txt').is_file():
        kind = 'nbv'
    return installed, workshop_id, kind


def _layers(game: Path, user_dir: Path, enabled: list):
    roots, mods, excluded = [game], [], []
    workshop_ids = set()
    for entry in enabled:
        if not isinstance(entry, str) or not entry.lower().endswith('.mod'):
            raise ValueError(f'播放集含无效登记项 {entry!r}')
        reg_path = Path(entry.replace('\\', '/'))
        registration = (user_dir / reg_path).resolve()
        if '..' in reg_path.parts or user_dir not in registration.parents:
            raise ValueError(f'播放集登记在用户目录之外 {entry}')
        relative = registration.relative_to(user_dir).as_posix()
        registered = _descriptor(registration)
        if 'archive' in registered:
            raise ValueError(f'暂不支持 archive 压缩包形式的模组，请使用目录版 {entry}')
        if not registered.get('path') or not registered.get('name'):
            raise ValueError(f'模组登记缺少 path 或 name 字段 {entry}')
        mod_path = Path(registered['path'].replace('\\', '/'))
        root = (user_dir / mod_path).resolve()
        if not mod_path.is_absolute() and ('..' in mod_path.parts or user_dir not in root.parents):
            raise ValueError(f'模组相对路径超出用户目录 {entry}')
        if root == game or root in game.parents or root == user_dir or root in user_dir.parents:
            raise ValueError(f'模组目录不能包含游戏或用户目录 {entry}')
        if not root.is_dir():
            raise FileNotFoundError(f'登记 {entry} 指向的模组目录不存在 {root}')
        installed, workshop_id, excluded_kind = registration_info(registration, root, registered)
        info = dict(registration=relative, name=registered['name'], workshop_id=workshop_id, path=str(root))
        if excluded_kind:
            excluded.append(dict(info, kind=excluded_kind))
            continue
        if root in roots or (workshop_id and workshop_id in workshop_ids):
            raise ValueError(f'重复启用了同一模组 {entry}')
        if workshop_id:
            workshop_ids.add(workshop_id)
        external = set(registered['replace_path'])
        internal = set(installed.get('replace_path', []))
        if external and internal and external != internal:
            raise ValueError(f'登记和模组的 replace_path 不一致 {entry}')
        source = ('both' if external and internal else 'registration' if external
                  else 'descriptor' if internal else None)
        mods.append(dict(info, layer=len(roots), replace_path=sorted(external or internal),
                         replace_path_source=source,
                         registration_sha256=registered['sha256'],
                         descriptor_sha256=installed.get('sha256')))
        roots.append(root)
    return roots, mods, excluded


def _source_files(root, country=""):
    """Visit just the trace inputs. Keep actual spelling, including nested directories."""
    entries = {}

    def visit(folder, prefix='', suffix=None):
        with os.scandir(folder) as iterator:
            children = sorted(iterator, key=lambda item: item.name)
        for entry in children:
            name = entry.name.casefold()
            if not prefix and name not in ('common', 'localisation'):
                continue
            if prefix.casefold() == 'common/' and name not in SOURCE_DIRS:
                continue
            if prefix.casefold() == 'common/factions/' and name != 'goals':
                continue
            if prefix.casefold() == 'common/bop/' and (name == '_test.txt' or entry.is_dir(follow_symlinks=False)):
                continue
            rel = prefix + entry.name
            if entry.is_dir(follow_symlinks=False):
                if prefix.casefold() == 'common/factions/goals/':
                    continue
                # Do not follow Windows junctions into another tree.
                if (os.name == 'nt' and entry.stat(follow_symlinks=False).st_file_attributes
                        & stat.FILE_ATTRIBUTE_REPARSE_POINT):
                    continue
                ext = suffix or ('.yml' if name == 'localisation' else '.txt')
                visit(entry.path, rel + '/', ext)
            elif suffix and name.endswith(suffix) and entry.is_file():
                path = Path(entry.path)
                if entry.is_symlink() and root not in path.resolve().parents:
                    raise ValueError(f'来源文件超出模组目录 {path}')
                entries[rel.casefold()] = path, rel

    visit(root)
    if country:
        # A country preference needs only that country's history, not the entire
        # history or state database. These files are read for ranking, never patched.
        folder = root / "history/countries"
        if folder.is_dir() and root in folder.resolve().parents:
            for path in sorted(folder.glob("*.txt")):
                if (path.stem[:3].upper() == country and path.stem[3:4] in ("", " ", "-", "_")
                        and path.is_file() and root in path.resolve().parents):
                    rel = path.relative_to(root).as_posix()
                    entries[rel.casefold()] = path, rel
    for rel in EXTRA_FILES:
        path = root / rel
        if path.is_file():
            if root not in path.resolve().parents:
                raise ValueError(f'兼容文件超出模组目录 {path}')
            entries[rel.casefold()] = path, rel
    return entries


def _effective_files(roots, layers, country=""):
    # Apply replacements before merging each layer, including external-only declarations.
    chosen, vanilla, providers = {}, {}, {}
    for layer, root in enumerate(roots):
        replaced = layers[layer].get('replace_path', [])
        if replaced:
            prefixes = tuple(rel + '/' for rel in replaced)
            chosen = {k: v for k, v in chosen.items() if k not in replaced and not k.startswith(prefixes)}
        for key, (path, relative) in _source_files(root, country).items():
            chosen[key] = (layer, path, relative)
            if layer == 0:
                vanilla[key] = relative
            else:
                # Keep even sources later removed by a directory replacement.
                providers.setdefault(key, []).append((layer, path, relative))
    return chosen, vanilla, providers


def _layer_conflicts(providers, mods):
    """Identify paths for which changing mod precedence can change the winner.

    Vanilla has fixed precedence. A mod may replace an entire directory and
    supply its own files there without conflicting with itself.
    """
    replacements = {}
    for mod in mods:
        for prefix in mod['replace_path']:
            replacements.setdefault(prefix, set()).add(mod['layer'])
    conflicts = {}
    for key, entries in providers.items():
        replacing = set()
        prefix = key
        while prefix:
            replacing.update(replacements.get(prefix, ()))
            prefix = prefix.rpartition('/')[0]
        if len(replacing | {layer for layer, _, _ in entries}) > 1:
            conflicts[key] = dict(
                replace_path_layers=sorted(replacing),
                providers=[dict(layer=layer, relative=rel, sha256=_digest(path))
                           for layer, path, rel in entries])
    return conflicts


def scan_playset(game: Path, user_dir: Path, playset: Path | dict, *, country="") -> tuple[dict[str, Path], dict[str, dict], dict]:
    """Return effective files, their owners, and a JSON-safe input receipt.

    Keys use case-insensitive forward-slash paths. The original spelling is
    kept in the owner record. An ambiguous_layer winner is only a prediction,
    unsuitable for rewriting. Compare receipt['sha256'] across invocations.
    """
    game, user_dir = game.resolve(), user_dir.resolve()
    if not (game / 'common').is_dir() or not user_dir.is_dir():
        raise ValueError(f'请检查游戏目录 {game} 和游戏用户目录 {user_dir}')
    # The preview can supply a validated launcher snapshot without ever
    # overwriting the player's exported dlc_load.json.
    data = playset if isinstance(playset, dict) else json.loads(playset.read_text(encoding='utf-8-sig'))
    if not isinstance(data, dict) or not isinstance(data.get('enabled_mods'), list):
        raise ValueError(f'播放集缺少 enabled_mods 数组 {playset}')
    disabled = data.get('disabled_dlcs', [])
    if not isinstance(disabled, list) or not all(isinstance(item, str) for item in disabled):
        raise ValueError(f'播放集 disabled_dlcs 格式无效 {playset}')
    roots, mods, excluded = _layers(game, user_dir, data['enabled_mods'])
    settings = game / 'launcher-settings.json'
    metadata = json.loads(settings.read_text(encoding='utf-8-sig')) if settings.is_file() else {}
    files, owners, effective = {}, {}, {}
    layers = [dict(name='原版', workshop_id=None)] + mods
    if country and not re.fullmatch('[A-Z][A-Z0-9]{2}', country):
        raise ValueError('国家代码应为三位大写字母或数字，以字母开头。')
    chosen, vanilla, providers = _effective_files(roots, layers, country)
    conflicts = _layer_conflicts(providers, mods)
    for key, (layer, path, relative) in sorted(chosen.items()):
        if key.startswith('localisation/'):
            raw = path.read_bytes()
            # Most vanilla translations are in other languages. A byte search
            # can rule them out without running a multiline regex over every line.
            if b'l_english' not in raw and b'l_simp_chinese' not in raw:
                continue
            if not LANGUAGE.search(raw.removeprefix(b'\xef\xbb\xbf')):
                continue
            file_hash = hashlib.sha256(raw).hexdigest()
        else:
            file_hash = _digest(path)
        files[key] = path
        owner = layers[layer]
        effective[key] = dict(layer=layer, relative=relative, vanilla_relative=vanilla.get(key),
                              sha256=file_hash)
        if layer and key == GRAPHICS and (game / GRAPHICS).is_file():
            effective[key]['base_sha256'] = _digest(game / GRAPHICS)
        owners[key] = dict(effective[key], name=owner['name'], workshop_id=owner['workshop_id'],
                           ambiguous_layer=key in conflicts)
    receipt = dict(game_version=metadata.get('rawVersion'), game_root=str(game), disabled_dlcs=disabled,
                   mods=mods, effective_files=effective)
    if country:
        receipt['preferred_country'] = country
    # Hotfix builds can have the same numeric supported_version but a new checksum.
    if 'version' in metadata:
        receipt['game_build'] = metadata['version']
    # Keep old conflict-free receipts valid. A new shadowed provider must
    # invalidate a patch even when the predicted winning bytes did not change.
    if conflicts:
        receipt['layer_conflicts'] = conflicts
    packed = json.dumps(receipt, sort_keys=True, ensure_ascii=False, separators=(',', ':'))
    receipt.update(sha256=hashlib.sha256(packed.encode('utf-8')).hexdigest(), excluded=excluded)
    return files, owners, receipt
