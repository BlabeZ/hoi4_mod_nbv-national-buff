"""Two bounded controls for an isolated event. No automatic on_actions or live profile access."""
import re
from pathlib import Path


def install(root: Path, tag: str) -> str:
    if not re.fullmatch(r"[A-Za-z0-9]{6}", tag):
        raise ValueError("Expected six ASCII letters or digits")
    stem = "nbband_" + tag.lower()
    ideas = [f"{stem}_i{x}" for x in range(5)]
    on, off = f"{stem}_da", f"{stem}_db"
    flag = stem + "_enabled"

    def add(section, content):
        path = Path(root) / "common" / section / (stem + ".txt")
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("x", encoding="utf-8", newline="\n") as file:
            file.write(content)

    def entries(keys):
        return "".join(f"  {k} = {{ picture = generic_army_support allowed = {{ always = yes }} }}\n"
                       for k in keys)

    add("ideas", "ideas = {\n country = {\n" + entries(ideas[:2]) + " }\n hidden_ideas = {\n"
        + entries(ideas[2:4]) + " }\n country = {\n" + entries(ideas[4:]) + " }\n}\n")
    add("synchronized_dynamic_tokens", f"{on}\n{off}\n")
    condition = f"has_country_flag = {flag}"
    add("dynamic_modifiers", f"""{on} = {{
 enable = {{ {condition} }}
 political_power_factor = {stem}_zero
}}
{off} = {{
 enable = {{ NOT = {{ {condition} }} }}
 political_power_factor = {stem}_zero
}}
""")

    # Only the two anchors are turned into tokens. No type-specific lookup in this band.
    def band(phase):
        out = f"""log = "NBB {tag} {phase} bounds [?{stem}_a|0] [?{stem}_b|0]"
set_variable = {{ {stem}_cursor = {stem}_a }}
set_variable = {{ {stem}_end = {stem}_b }}
if = {{
 limit = {{ check_variable = {{ {stem}_a > {stem}_b }} }}
 set_variable = {{ {stem}_cursor = {stem}_b }}
 set_variable = {{ {stem}_end = {stem}_a }}
}}
"""
        # Inclusive, at most 8 keys regardless of the distance between the anchors.
        return out + f"""if = {{
 limit = {{ NOT = {{ check_variable = {{ {stem}_cursor > {stem}_end }} }} }}
 log = "NBB {tag} {phase} key [?{stem}_cursor|0] [?{stem}_cursor.GetTokenKey]"
 add_to_variable = {{ {stem}_cursor = 1 }}
}}
""" * 8

    def membership(phase):
        return f"""if = {{
 limit = {{ {condition} }}
 log = "NBB {tag} {phase} gate da=1 db=0"
}}
else = {{ log = "NBB {tag} {phase} gate da=0 db=1" }}
for_each_loop = {{
 array = {stem}_known
 value = {stem}_item
 meta_effect = {{
  text = {{
   if = {{
    limit = {{ has_dynamic_modifier = {{ modifier = [BAND_KEY] }} }}
    log = "NBB {tag} {phase} member [BAND_KEY] yes"
   }}
   else = {{ log = "NBB {tag} {phase} member [BAND_KEY] no" }}
  }}
  BAND_KEY = "[?{stem}_item.GetTokenKey]"
 }}
}}
log = "NBB {tag} {phase} total [?modifier@political_power_factor|5]"
"""

    return f"""set_variable = {{ {stem}_a = token:{ideas[0]} }}
set_variable = {{ {stem}_b = token:{ideas[4]} }}
{band("before")}add_ideas = {ideas[1]}
add_ideas = {ideas[2]}
{band("owned")}remove_ideas = {ideas[1]}
remove_ideas = {ideas[2]}
{band("cleared")}clear_array = {stem}_known
add_to_array = {{ {stem}_known = token:{on} }}
add_to_array = {{ {stem}_known = token:{off} }}
set_variable = {{ {stem}_zero = 0 }}
set_country_flag = {flag}
{membership("empty")}add_dynamic_modifier = {{ modifier = {on} }}
add_dynamic_modifier = {{ modifier = {off} }}
force_update_dynamic_modifier = yes
{membership("held")}clr_country_flag = {flag}
force_update_dynamic_modifier = yes
{membership("switched")}remove_dynamic_modifier = {{ modifier = {on} }}
remove_dynamic_modifier = {{ modifier = {off} }}
force_update_dynamic_modifier = yes
{membership("removed")}clear_array = {stem}_known
log = "NBB {tag} done"
"""


def analyze(raw: str, tag: str) -> dict:
    """Parse game.log, keeping membership and known enable predicates separate."""
    if not re.fullmatch(r"[A-Za-z0-9]{6}", tag):
        raise ValueError("Expected six ASCII letters or digits")
    stem = "nbband_" + tag.lower()
    lines = [m[1] for m in re.finditer(r"^(?:\[[^\]\r\n]*\]\[[^\]\r\n]*\]:\s*)*NBB "
                                      + re.escape(tag) + r" ([^\r\n]+)", raw, re.M)]
    if not lines or lines[-1] != "done" or lines.count("done") != 1:
        raise ValueError("No unique final band marker")
    it = iter(lines)

    def take(pattern):
        line = next(it, "")
        m = re.fullmatch(pattern, line)
        if not m:
            raise ValueError(f"Expected {pattern}, saw {line!r}")
        return m.groups()

    rows = {}
    for phase in ("before", "owned", "cleared"):
        a, b = map(int, take(phase + r" bounds (-?\d+) (-?\d+)"))
        if a == b:
            raise ValueError("Anchors resolved to the same value")
        observed = {}
        for index in range(min(a, b), min(max(a, b) + 1, min(a, b) + 8)):
            key, = take(phase + " key " + str(index) + " (.*)")
            observed[str(index)] = key
        for n, suffix in ((a, "_i0"), (b, "_i4")):
            if str(n) in observed and observed[str(n)] != stem + suffix:
                raise ValueError("GetTokenKey did not round-trip a visible anchor")
        rows[phase] = dict(bounds=[a, b], observed=observed,
                           middle=[k for k in observed.values() if k in {stem + "_i" + x for x in "123"}],
                           truncated=abs(a - b) >= 8)
    controls = {}
    for phase, gate, result in (("empty", "da=1 db=0", "no"), ("held", "da=1 db=0", "yes"),
                                ("switched", "da=0 db=1", "yes"), ("removed", "da=0 db=1", "no")):
        take(phase + " gate " + gate)
        for key in ("da", "db"):
            take(f"{phase} member {stem}_{key} {result}")
        total, = take(phase + r" total (-?\d+(?:\.\d+)?)")
        controls[phase] = dict(enable_condition=gate, both_attached=result == "yes", total=total)
    take("done")
    if next(it, None) is not None or len({x["total"] for x in controls.values()}) != 1:
        raise ValueError("Unexpected rows or a change in political power")
    return dict(tag=tag, bands=rows, known_dynamic=controls)
