"""Identify generated vanilla metrics whose defining data is replaced by a mod."""
from collections import defaultdict
from hashlib import sha256
import re

from catalog_ui import EXISTING
from live_image import require
from validate_mod import parse_script


def index(text, rows):
    """Include the parameterized sections of the shipped reference, not just literal headings."""
    types = {key: ("literal", key) for key in re.findall(r"^## (\w+)$", text, re.M)}
    for section in re.split(r"(?m)^## +", text):
        pair = re.match(r'<span [^>]+></span>(\w*)<(\w+)>(\w*)\n', section)
        if not pair:
            continue
        a, family, b = pair.groups()
        for line in re.findall(r"(?m)^\* \*\*Modified types\*\*: (.*)$", section):
            for token in line.split(", "):
                types[a + token + b] = (family, token)
    for k in tuple(types):
        if k in EXISTING:
            types[k] = "Definition", k
        match = re.fullmatch(r"modifier_army_sub_unit_(.+?)_(attack|defence|max_org|speed|org_recovery_cap)_factor", k)
        if match:
            types[k] = "Unit", match[1]
    wanted = {row["key"] for row in rows}
    require(wanted <= types.keys(), f"Undocumented keys: {sorted(wanted-types.keys())}")
    return {k: types[k] for k in sorted(wanted)}


def inspect(game, mod, replaced, expected, definitions):
    """File-level evidence only. A missing input is a review item, not proof of an engine failure."""
    digest = sha256()

    def read(folder):
        name = "common/" + folder
        remove = mod and any(name == k or name.startswith(k + "/") for k in replaced)
        paths = {} if remove else {f.name.casefold(): f for f in (game/name).glob("*.txt")}
        if mod:
            paths.update({f.name.casefold(): f for f in (mod/name).glob("*.txt")})
        for key, source in sorted(paths.items()):
            data = source.read_bytes()
            digest.update((name + "/" + key).encode() + b"\0" + sha256(data).digest())
            yield from parse_script(data.decode("utf-8-sig"), source.name)

    found = defaultdict(set)
    for folder, group, family in (("units", "sub_units", "Unit"), ("resources", "resources", "Resource"),
                                  ("ideologies", "ideologies", "Ideology"), ("buildings", "buildings", "Building")):
        for entry in read(folder):
            if entry.key == group:
                found[family].update(x.key for x in entry.value if isinstance(x.value, list))
    for group in read("unit_tags"):
        if group.key == "sub_unit_categories":
            found["Unit"].update(it.value for it in group.value if it.key is None)
    for group in read("idea_tags"):
        if group.key != "idea_categories":
            continue
        for block in group.value:
            if not isinstance(block.value, list):
                continue
            for it in block.value:
                if it.key in ("character_slot", "slot"):
                    found["IdeaGroup"].add(it.value)
                if it.key == "type":
                    found["IdeaCategory"].add(it.value)
    for entry in read("operations"):
        if isinstance(entry.value, list):
            found["Operation"].update(entry.key + suffix for suffix in ("_cost", "_outcome", "_risk"))
            for it in entry.value:
                if it.key in ("outcome_modifiers", "cost_modifiers", "risk_modifiers"):
                    found["Operation"].update(x.value for x in it.value if x.key is None)
    for folder, group in (("special_projects/specialization", "SpecialProject"),
                          ("modifiers", "ModifierStat"), ("doctrines/folders", "Doctrine")):
        found[group].update(x.key for x in read(folder) if isinstance(x.value, list))
    found["ModifierStatValue"] = found["ModifierStat"]
    review = defaultdict(list)
    for key, (family, token) in expected.items():
        if family == "literal" or key in definitions:
            continue
        if (key if family == "Operation" else token) not in found[family]:
            review[family].append(key)
    return dict(data_sha256=digest.hexdigest(), checked=sum(v[0] != "literal" for v in expected.values()),
                review=dict(sorted(review.items())))
