"""Compare two existing HOI4 1.20.2.1 achievement scripts, without running the game."""
from hashlib import sha256
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "nbv-national-buff/tools"))
from validate_mod import one, parse_script, script_signature, walk

# Ordered retail script, including repeated keys and hidden metadata, without line numbers.
BASE_RULES = "4ac3d643f18bcd8f420c3532d7b6d62ccc2a980d5dcf93e9cd1afd1dba219c5e"
START_CHECKS = (
    ("is_ironman", "=", "yes"),
    ("difficulty", ">", "1"),
    ("has_any_custom_difficulty_setting", "=", "no"),
    ("game_rules_allow_achievements", "=", "yes"),
)


def _fixed(row):
    # Include the ID, full happened tree and any extra metadata such as hidden.
    return [script_signature(e) for e in row.value if e.key != "possible"]


def verify_rules(base: bytes, enabled: bytes) -> dict:
    original = parse_script(base.decode("utf-8-sig"), "base")
    candidate = parse_script(enabled.decode("utf-8-sig"), "enabled")
    if len(original) != 298 or len(candidate) != len(original):
        raise ValueError("Expected 298 achievements in each script")
    canonical = json.dumps([script_signature(r) for r in original], separators=(",", ":"))
    if sha256(canonical.encode()).hexdigest() != BASE_RULES:
        raise ValueError("Unexpected base achievement rules for 1.20.2.1")

    dated = dlc = empty = 0
    for old, new in zip(original, candidate):
        if old.key != new.key or not isinstance(new.value, list):
            raise ValueError(f"Missing or reordered achievement: {old.key}")
        if _fixed(old) != _fixed(new):
            raise ValueError(f"Changed ID, happened or metadata: {old.key}")
        before = script_signature(one(old.value, "possible"))[2]
        after = one(new.value, "possible")
        if any(before.count(check) != 1 for check in START_CHECKS):
            raise ValueError(f"Unexpected base start checks: {old.key}")
        remaining = tuple(item for item in before if item not in START_CHECKS)
        if script_signature(after) != ("possible", "=", remaining):
            raise ValueError(f"Changed other start conditions: {old.key}")
        keys = {e.key for e in walk(after.value)}
        dated += "has_start_date" in keys
        dlc += "has_dlc" in keys
        empty += not after.value
    return dict(achievements=len(original), unchanged_happened=len(original),
                removed_start_checks=len(original) * len(START_CHECKS),
                date_gated=dated, dlc_gated=dlc, empty_possible=empty)
