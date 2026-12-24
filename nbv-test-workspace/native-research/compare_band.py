"""Offline cross-check of the discovery fixture. Never included in the game payload.

This approximates the literal names in loose common/ideas files. It does not
execute scripts or emulate the engine's recovery from malformed input. A single
key can represent several things in different databases. Matching a definition
here does not establish ownership or enablement.
"""
from collections import Counter
import json
from pathlib import Path
import re


_TOKEN = re.compile(r'"(?:[^"\\]|\\.)*"|#[^\n]*|[{}=]|[^\s"{}=#]+')
_FLAG = re.compile(r'(?:has|set|clr|modify)_(?:country|global|state|character|unit_leader)_flag')
_END = "nbd_range_last"


def _tokens(path):
    raw = path.read_text(encoding="utf-8-sig", errors="replace")
    return [s for s in _TOKEN.findall(raw) if not s.startswith("#")]


def observed_winner(packs, names):
    """Infer only the tested collision from the unique marker in game.log."""
    hits = [label for label, fields in packs.items() if fields["shared"] in names]
    if len(hits) != 1:
        raise ValueError("missing or ambiguous shared-file marker")
    return hits[0]


def pack_dirs(meta):
    """Map logical pack labels to the two physical fixture directories."""
    dirs = meta.get("pack_dirs", {"a": "a", "b": "b"})
    if set(dirs) != {"a", "b"} or set(dirs.values()) != {"a", "b"}:
        raise ValueError("invalid pack directory mapping")
    return dirs


def fixture_roots(run, meta):
    labels = {directory: label for label, directory in pack_dirs(meta).items()}
    for descriptor in meta["mods"]:
        directory = Path(descriptor).stem
        label = labels.get(directory, directory)
        root = Path(meta["folder"]) if label == "light" else run / directory
        yield label, root


def _files(roots, section, shared=None):
    """Use the observed marker only for the one controlled collision."""
    files, overrides = {}, []
    for label, root in roots:
        for path in sorted((root / "common" / section).glob("*.txt")):
            name = path.name.casefold()
            if name in files:
                previous = files[name][0]
                if name == "nbd_shared.txt" and shared == previous and {previous, label} == {"a", "b"}:
                    overrides.append(dict(file=name, previous=label, winner=previous))
                    continue
                overrides.append(dict(file=name, previous=previous, winner=label))
            files[name] = label, path
    return files, overrides


def _read_ideas(file, ideas, flags):
    tokens = _tokens(file)
    stack = []
    extra_closes = 0
    for i, token in enumerate(tokens):
        if token == "{":
            key = tokens[i - 2].strip('"') if i >= 2 and tokens[i - 1] == "=" else ""
            if key and len(stack) == 2 and stack[0] == "ideas":
                ideas.setdefault(key, stack[1])
            stack.append(key)
        elif token == "}":
            if stack:
                stack.pop()
            else:
                extra_closes += 1
        elif token == "=" and 0 < i < len(tokens) - 1:
            operator = tokens[i - 1]
            if operator == "flag" and stack:
                operator = stack[-1]
            if _FLAG.fullmatch(operator) and tokens[i + 1] != "{":
                flags.setdefault(tokens[i + 1].strip('"'), operator)
    return len(stack) + extra_closes


def classify(game: Path, run: Path, keys: dict[int, str]) -> dict:
    """Classify an observed half-open interval. Return counts and bounded samples."""
    meta = json.loads((run / "prepared.json").read_text(encoding="utf-8-sig"))
    roots = [("game", game), *fixture_roots(run, meta)]
    for _, root in roots:
        if not root.is_dir():
            raise FileNotFoundError(root)
    if not (game / "common/ideas").is_dir():
        raise FileNotFoundError(game / "common/ideas")
    seen = set(keys.values())
    observed = observed_winner(meta["keys"], seen)
    files, overrides = _files(roots, "ideas", shared=observed)
    if files.get("nbd_shared.txt", (None, None))[0] != observed:
        raise ValueError("observed shared file unavailable")
    ideas, flags, unbalanced = {}, {}, []
    for _, path in files.values():
        if _read_ideas(path, ideas, flags):
            unbalanced.append(path.name)
    synced_files, _ = _files(roots, "synchronized_dynamic_tokens")
    synced = {k.strip('"') for _, path in synced_files.values() for k in _tokens(path)}

    # Count positions in the band and unique definition names missing outside it.
    counts = Counter(ideas[k] for k in keys.values() if k in ideas)
    outside = [(i, k) for i, k in sorted(keys.items()) if k not in ideas]
    kinds = Counter(flags[k] for _, k in outside if k in flags)
    missing = set(ideas) - seen - {_END}
    return dict(
        band_keys=len(keys), distinct_keys=len(seen), idea_keys=sum(counts.values()),
        category_counts=dict(sorted(counts.items())),
        non_idea_keys=len(outside), flag_keys=sum(kinds.values()),
        flag_kinds=dict(sorted(kinds.items())),
        other_keys=len(outside) - sum(kinds.values()),
        flags_without_suffix=sum(k in flags and not k.endswith("_flag") for _, k in outside),
        missing_ideas=len(missing),
        missing_by_category=dict(sorted(Counter(ideas[k] for k in missing).items())),
        missing_synchronized=len(missing & synced),
        shadowed_files=overrides, shared_winner=observed,
        override_assumption="Use the sole in-band marker to select nbd_shared.txt. "
                            "Other same-path collisions would follow requested order. "
                            "This classification is conditional on the observation.",
        unbalanced_files=sorted(unbalanced),
        examples=dict(flags=[[i, k] for i, k in outside if k in flags][:3],
                      others=[[i, k] for i, k in outside if k not in flags][:3],
                      missing=sorted(missing)[:3]),
        limits="Loose files in this test only. Literal nested keys, first category and first "
               "flag occurrence. Brace imbalance, DLC archives and script expansion can affect counts. "
               "The upper sentinel is excluded from missing names.")
