"""Build the single in-game switch. No playset, machine or launcher input."""
from hashlib import sha256
import re

from check_achievement_rules import one, parse_script, script_signature, verify_rules
from live_image import require

TRIGGER_PATH = "common/scripted_triggers/nbv_achievements.txt"
LOG_PATH = "common/on_actions/nbv_achievement_mode.txt"
RULE_PATH = "common/nbv_achieves.txt"
# Native selection precedes parsing. Use a versioned scripted dependency for
# the delayed rule bodies so a mismatched installation cannot opt itself in.
TRIGGER = b"""nbv_ae_rules_091 = { always = yes }
"""
LOG = b"""on_actions = {
    on_startup = {
        effect = {
            every_country = {
                limit = { is_ai = no }
                log = "NBV_ACHIEVEMENTS [?ROOT.NBVXGateX]"
            }
        }
    }
}
"""

# Keep vanilla-only tags, focuses and ideas out of the overhaul parser. Only
# evaluate the original condition in the approved branch of the game trigger.
OPEN = "\t\tif = {\n\t\t\tlimit = { nbv_ae_rules_091 = yes }\n\t\t\tmeta_trigger = { text = {\n"
CLOSE = "\t\t\t} }\n\t\t}\n\t\telse = { always = no }\n"


def guard(rules):
    """Preserve all IDs, metadata and condition order, including the empty possible."""
    raw = rules.decode("utf-8")
    rows = parse_script(raw, "reviewed")
    lines = raw.splitlines(keepends=True)
    require(len(rows) == 298 and "[" not in raw and "]" not in raw, "Review rule text")
    for row in rows:
        for name in ("possible", "happened"):
            block = one(row.value, name)
            i = block.line - 1
            require(lines[i].strip() == f"{name} = {{", "Review rule syntax")
            depth = 1
            j = i
            while depth:
                j += 1
                line = lines[j].split("#", 1)[0]
                depth += line.count("{") - line.count("}")
            require(lines[j].strip() == "}", "Review rule ending")
            lines[i] += OPEN
            if not block.value:
                lines[i] += "\t\t\t\talways = yes\n"
            lines[j] = CLOSE + lines[j]
    result = "".join(lines).encode()
    verify_guard(rules, result)
    return result


def verify_guard(rules, guarded):
    """Audit both the initial filter and completion check of all achievements."""
    old = parse_script(rules.decode(), "source")
    new = parse_script(guarded.decode(), "in-game")
    require(len(old) == len(new) == 298, "Achievement count changed")
    for a, b in zip(old, new):
        require(a.key == b.key and a.op == b.op and len(a.value) == len(b.value), "Achievement changed")
        for before, after in zip(a.value, b.value):
            expected = script_signature(before)
            if before.key in ("possible", "happened"):
                body = expected[2] or (("always", "=", "yes"),)
                condition = ("limit", "=", (("nbv_ae_rules_091", "=", "yes"),))
                evaluate = ("meta_trigger", "=", (("text", "=", body),))
                expected = (before.key, "=", (("if", "=", (condition, evaluate)),
                                               ("else", "=", (("always", "=", "no"),))))
            require(script_signature(after) == expected, f"Changed condition: {a.key}.{before.key}")
    return len(new)


def from_game(original, expected_hash):
    """Reproduce the pinned input independently of any distribution manifest."""
    rules = re.sub(rb"(?m)^[ \t]*(?:is_ironman = yes|difficulty > 1|has_any_custom_difficulty_setting = no|"
                   rb"game_rules_allow_achievements = yes)[ \t]*\n", b"", original)
    require(sha256(rules).hexdigest() == expected_hash, "Unreviewed rule input")
    verify_rules(original, rules)
    return rules
