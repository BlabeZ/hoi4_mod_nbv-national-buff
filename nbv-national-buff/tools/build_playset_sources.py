"""Build an isolated NBV source candidate for one ordered playset; never install.

Run --verify with the live dlc_load.json before using a candidate. This proves
source inputs still match, not engine/UI acceptance or exhaustive attribution.
"""
import argparse
import hashlib
import importlib
import json
from pathlib import Path
import re
import shutil
import subprocess
import sys

sys.dont_write_bytecode = True
from mod_source_overlay import OverlayRoot

ROOT = Path(__file__).resolve().parents[1]
BUILDERS = (
    ('source-bindings', 'build_source_bindings', {}),
    ('leader-source-bindings', 'build_leader_source_bindings', {}),
    ('advisor-source-bindings', 'build_advisor_source_bindings', {'vanilla_evidence': False}),
    ('doctrine-technology-source-bindings', 'build_doctrine_technology_source_bindings', {}),
    ('dynamic-source-bindings', 'build_dynamic_source_bindings', {}),
    ('dynamic-spirit-source-bindings', 'build_dynamic_spirit_source_bindings', {}),
    ('ideology-source-bindings', 'build_ideology_source_bindings', {}),
    ('faction-source-bindings', 'build_faction_source_bindings', {}),
    ('special-source-bindings', 'build_special_source_bindings', {}),
)
MANIFEST = 'tools/data/playset-source-manifest.json'


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def field(text, key):
    found = re.findall(r'(?m)^\s*' + key + r'\s*=\s*"([^"\r\n]+)"', text)
    if len(found) != 1:
        raise ValueError(f'Expected one {key} in descriptor')
    return found[0]


def resolve_layers(playset, user_dir, game):
    layers, records, excluded = [game], [], []
    user_dir = user_dir.resolve()
    for relative in json.loads(playset.read_text(encoding='utf-8-sig'))['enabled_mods']:
        registration = (user_dir / relative).resolve()
        if user_dir not in registration.parents:
            raise ValueError(f'Mod registration outside user directory: {relative}')
        raw = registration.read_text(encoding='utf-8-sig')
        root = Path(field(raw, 'path'))
        root = (root if root.is_absolute() else user_dir / root).resolve()
        if not root.is_dir():
            raise FileNotFoundError(root)
        if (root / 'common/scripted_guis/nbv_scripted_gui.txt').is_file():
            excluded.append(relative)
            continue
        if root in layers:
            raise ValueError(f'Duplicate mod directory: {root}')
        descriptor = root / 'descriptor.mod'
        # The overlay uses the installed descriptor; disagreeing path policy
        # between the launcher registration and installed descriptor is unsafe.
        replacement = r'(?m)^\s*replace_path\s*=\s*"([^"\r\n]+)"'
        installed = descriptor.read_text(encoding='utf-8-sig') if descriptor.exists() else ''
        if re.findall(replacement, raw) != re.findall(replacement, installed):
            raise ValueError(f'replace_path mismatch: {registration}')
        layers.append(root)
        records.append(dict(path=str(root), name=field(raw, 'name'),
                            registration_sha256=digest(registration),
                            descriptor_sha256=digest(descriptor) if descriptor.exists() else None))
    if len(excluded) != 1:
        raise ValueError('The playset must contain exactly one NBV installation')
    return layers, records, excluded


def fingerprint(root):
    # Include every effective candidate input, not only previously selected
    # rows: new files and localization changes can alter source selection.
    return {relative: dict(layer=order, sha256=digest(path))
            for _, (order, path, relative) in sorted(root.files.items())}


def inputs(playset, user_dir, game):
    layers, records, excluded = resolve_layers(playset, user_dir, game)
    overlay = OverlayRoot('current_playset', layers)
    version = json.loads((game / 'launcher-settings.json').read_text())['rawVersion']
    return overlay, dict(game_root=str(game), game_version=version, mods=records,
                         effective_files=fingerprint(overlay)), excluded


def verify(manifest, playset, user_dir, game):
    expected = json.loads(manifest.read_text(encoding='utf-8'))
    _, current, _ = inputs(playset, user_dir, game)
    if expected['inputs'] != current:
        changed = [key for key in current if expected['inputs'].get(key) != current[key]]
        raise ValueError('Source candidate is stale; changed inputs: ' + ', '.join(changed))
    print('Playset source inputs match; engine/UI acceptance remains separate.')


def build(playset, user_dir, game, output):
    overlay, receipt, excluded = inputs(playset, user_dir, game)
    # This adapter is specifically an additive vanilla playset. Conversions
    # retain their existing dedicated packs and cannot silently use this one.
    from build_major_mod_sources import technology_ids
    from major_mod_profiles import MARKERS
    techs = technology_ids(overlay)
    if any(token in techs for tokens in MARKERS.values() for token in tokens):
        raise ValueError('Known conversion marker found; use its audited source adapter')
    output = output.resolve()
    for protected in [ROOT.resolve(), user_dir.resolve(), *overlay.layers]:
        if output == protected or protected in output.parents or output in protected.parents:
            raise ValueError(f'Output overlaps a protected source: {protected}')
    if output.exists():
        raise FileExistsError('Choose a new output directory; existing candidates are immutable')
    shutil.copytree(ROOT, output, ignore=shutil.ignore_patterns('__pycache__'))
    data = output / 'tools/data'
    statistics = {}
    for filename, module, options in BUILDERS:
        print('Building playset ' + filename, flush=True)
        result = importlib.import_module(module).build(overlay, data / 'metric-index.json', **options)
        result['scope'] = 'explicit_ordered_playset_candidate'
        result['source_layers'] = [str(layer) for layer in overlay.layers]
        result['source_provenance'] = {rel: overlay.provenance(rel) for rel in result['source_files']}
        (data / (filename + '.json')).write_text(json.dumps(result, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
        statistics[filename] = dict(statistics=result['statistics'],
                                    parse_failures=result.get('parse_failures', result.get('failures', [])))
    for generator in ('build_backend.py', 'build_mod.py'):
        subprocess.run([sys.executable, '-B', '-X', 'utf8', str(output / 'tools' / generator)], check=True)
    _, after, _ = inputs(playset, user_dir, game)
    if receipt != after:
        raise ValueError('Source inputs changed during the scan; candidate is not valid')
    manifest = dict(schema_version=1, kind='playset_source_candidate', inputs=receipt,
                    source_playset_sha256=digest(playset), excluded_nbv_registrations=excluded,
                    statistics=statistics, engine_verified=False, ui_verified=False,
                    limitations=['Only this ordered non-NBV mod list and these input hashes are valid.',
                                 'Verify against the live playset before launching; rescan after input changes.',
                                 'Candidate sources are incomplete; engine totals remain independent.',
                                 'Mods replacing audited vanilla dynamic-name functions or input variables require manual adaptation.',
                                 'No game, Workshop or user profile files were changed.'])
    (output / MANIFEST).write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    print('Created candidate: ' + str(output), flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--playset', type=Path, required=True)
    parser.add_argument('--user-dir', type=Path, required=True)
    parser.add_argument('--game-root', type=Path, required=True)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument('--output-runtime', type=Path)
    mode.add_argument('--verify', type=Path, help='Existing playset-source-manifest.json')
    args = parser.parse_args()
    if args.verify:
        verify(args.verify, args.playset, args.user_dir, args.game_root.resolve())
    else:
        build(args.playset, args.user_dir, args.game_root.resolve(), args.output_runtime)


if __name__ == '__main__':
    main()
