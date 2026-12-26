"""Isolated test content. Never included in the player build."""
import argparse
import json
import re
import uuid
from pathlib import Path

from probe import put, metrics
from build_live import VERSION, view

TARGET = "army_advisor_cost_factor"  # no vanilla locator in 0.6
SECOND = "theorist_cost_factor"     # registered by the idea categories
BUILDING = "production_speed_arms_factory_factor"
KEYS = (TARGET, SECOND, BUILDING, "supply_consumption_factor", "political_power_factor")
LABELS = {"hidden": ("暗线顾问", "Hidden staff"),
          "plain": ("临时任命", "Unmarked appointment"),
          "visible": ("公开顾问", "Visible staff"),
          "icon": ("轮岗津贴", "Rotation allowance"),
          "inactive": ("未启用对照", "Disabled control")}


def contents(fix, stem, standalone):
    if standalone:
        put(fix / "common/synchronized_dynamic_tokens/nbtest.txt", SECOND + "\n" + BUILDING + "\n")

    def args(n):
        return " ".join(f"{key} = {n}" for key in KEYS[:4])

    put(fix / "common/ideas/staff.txt", f"""ideas = {{
 country = {{
  {stem}_visible = {{ picture = generic_army_support allowed = {{ always = yes }} modifier = {{ {args('0.17')} }} }}
 }}
 hidden_ideas = {{
  {stem}_hidden = {{ allowed = {{ always = yes }} modifier = {{ {args('0.05')} }} }}
 }}
}}
""")
    put(fix / "common/dynamic_modifiers/staff.txt", f"""{stem}_plain = {{
 enable = {{ always = yes }}
 {args(stem+'_amount')}
}}
{stem}_icon = {{
 icon = GFX_idea_unknown
 enable = {{ always = yes }}
 {args('-0.17')}
}}
{stem}_inactive = {{
 enable = {{ always = no }}
 {args('0.41')}
}}
""")
    for i, lang in enumerate(("simp_chinese", "english")):
        loc = "".join(f' {stem}_{k}:0 "{v[i]}"\n' for k, v in LABELS.items())
        put(fix / f"localisation/{lang}/nbl_l_{lang}.yml", f"l_{lang}:\n"+loc, True)


def sample(stage):
    return f'''if = {{ limit = {{ has_intelligence_agency = yes }} log = "NBL AGENCY {stage} yes" }}
else = {{ log = "NBL AGENCY {stage} no" }}
log = "NBL COUNTRY {stage} [ROOT.GetTag] [ROOT.GetName]"
''' + "".join(f'log = "NBL ROW {stage} {k} [?ROOT.modifier@{k}|5] <{view(k)}> ENDROW"\n'
              for k in KEYS)


def sequence(stem):
    pair = f"""add_ideas = {stem}_hidden
set_variable = {{ {stem}_amount = -0.05 }}
add_dynamic_modifier = {{ modifier = {stem}_plain }}
add_dynamic_modifier = {{ modifier = {stem}_inactive }}
force_update_dynamic_modifier = yes
"""
    four = f"""add_ideas = {stem}_visible
add_dynamic_modifier = {{ modifier = {stem}_icon }}
force_update_dynamic_modifier = yes
"""
    clear = f"""remove_ideas = {stem}_visible
remove_ideas = {stem}_hidden
remove_dynamic_modifier = {{ modifier = {stem}_plain }}
if = {{ limit = {{ has_dynamic_modifier = {{ modifier = {stem}_icon }} }}
 remove_dynamic_modifier = {{ modifier = {stem}_icon }} }}
remove_dynamic_modifier = {{ modifier = {stem}_inactive }}
force_update_dynamic_modifier = yes
"""
    return pair, four, clear


def event(stem):
    pair, four, clear = sequence(stem)
    return (sample("before") + pair + sample("pair") + sample("repeat") + four + sample("four")
            + f'set_variable = {{ {stem}_amount = -0.03 }}\n' + sample("unsettled")
            + "force_update_dynamic_modifier = yes\n" + sample("settled") + clear + sample("removed")
            + 'log = "NBL UNKNOWN <[?ROOT.NBVLive_unused_unknown_test_key]> ENDROW"\n')


def extra_keys(fix, stem, lang, tag):
    """These keys are created *after* the player build. No registry entries."""
    keys = (stem + "_rate", stem + "_flat")
    put(fix / "common/modifier_definitions/extra.txt", "".join(
        f"{key} = {{ color_type = good value_type = {kind} precision = 0 category = country }}\n"
        for key, kind in zip(keys, ("percentage", "number"))))
    put(fix / "common/synchronized_dynamic_tokens/extra.txt", "\n".join(keys) + "\n")
    put(fix / "common/ideas/extra.txt", f"""ideas = {{ hidden_ideas = {{
 {stem}_tiny = {{ allowed = {{ always = yes }} modifier = {{
    {keys[0]} = 0.00001
    {keys[1]} = -0.00017
 }} }}
}} }}
""")
    put(fix / f"localisation/{lang}/extra_l_{lang}.yml",
        f'l_{lang}:\n {stem}_tiny:0 "NBV-Extra"\n', True)
    other = "FRA" if tag != "FRA" else "GER"
    logs = ""
    for when, change in (("empty", ""), ("added", f"add_ideas = {stem}_tiny\n"),
                         ("removed", f"remove_ideas = {stem}_tiny\n")):
        logs += change
        for key in keys:
            original = view(key)
            another = original.replace("ROOT.", other+".")
            logs += (f'log = "NBL EXTRA {when} {key} [?ROOT.modifier@{key}|5] '
                     f'<{view(key, "Calc")}> <{original}> <{another}> ENDEXTRA"\n')
    return logs


def walk():
    handlers = ""
    for band, count in (("high", 3), ("low", 4)):
        for index in range(1, count + 1):
            handlers += f""" if = {{
  limit = {{ nbv_resolve_{band}_{index} = yes nbq_mapped = yes }}
  nbq_pin = yes
  log = "NBL PIN [?nbv_page|0] [?nbq_metric|0] <[NblDetail]> ENDPIN"
  log = "NBL PAGE [?nbq_metric|0] [NblStat] <[NblPage]> ENDPAGE"
  log = "NBL PANEL [?nbq_metric|0] <[NbqMetric]> <[NblSaved]> ENDPANEL"
  nbq_return = yes
 }}
"""
    return "".join(f"nbv_select_page_{i} = yes\nfor_each_loop = {{ array = nbn_rows value = nbv_row_id\n"
                   + handlers + "}\n" for i in range(1, 7))


def coverage(fix, stem, player, lang):
    # 22 spirits x 24 dynamic modifiers give 528 distinct cancelling pairs.
    # Even neighbouring rows with identical totals must resolve different labels.
    items = metrics(player)
    ideas, dynamic, add, remove, loc = "", "", "", "", f"l_{lang}:\n"
    for i in range(22):
        name = f"{stem}_a{i}"
        block = "\n".join(f"    {k} = 0.01" for _, k in items[i*24:i*24+24])
        ideas += f"{name} = {{ allowed = {{ always = yes }} modifier = {{\n{block}\n}} }}\n"
        loc += f' {name}:0 "NBV-A{i:02d}"\n'
        add += f"add_ideas = {name}\n"
        remove += f"remove_ideas = {name}\n"
    positive, add = add, ""
    for i in range(24):
        name = f"{stem}_b{i}"
        block = "\n".join(f"    {k} = -0.01" for _, k in items[i::24])
        dynamic += f"{name} = {{ enable = {{ always = yes }}\n{block}\n}}\n"
        loc += f' {name}:0 "NBV-B{i:02d}"\n'
        add += f"add_dynamic_modifier = {{ modifier = {name} }}\n"
        remove += f"remove_dynamic_modifier = {{ modifier = {name} }}\n"
    put(fix / "common/ideas/bench.txt", "ideas = { hidden_ideas = {\n"+ideas+"} }\n")
    put(fix / "common/dynamic_modifiers/bench.txt", dynamic)
    put(fix / f"localisation/{lang}/bench_l_{lang}.yml", loc, True)

    def read(kind):
        return "".join(f'log = "NBL {kind} {i} [?ROOT.modifier@{key}|5] <{view(key)}> END{kind}"\n'
                       for i, key in items)

    def totals(stage):
        return "".join(f'set_variable = {{ nbq_metric = {i} }}\n'
                       f'log = "NBL SUM {stage} {i} [?ROOT.modifier@{key}|5] <{view(key, "Calc")}> '
                       f'<[?nbv_snapshot_total_{i}|5]> <[NblSaved]> ENDSUM"\n' for i, key in items)

    return (read("BASE") + positive + "nbv_open = yes\n" + totals("positive")
            + add + "force_update_dynamic_modifier = yes\nnbv_refresh = yes\n" + totals("balanced")
            + read("CHECK") + walk() + read("AFTER") + "nbv_close = yes\n" + remove
            + "force_update_dynamic_modifier = yes\n" + read("END"))


def controls(fix, stem, lang):
    pair, four, clear = sequence(stem)
    many = [f"{stem}_staff_{i}" for i in range(1, 13)]
    put(fix / "common/ideas/long.txt", "ideas = { hidden_ideas = {\n" + "".join(
        f"{idea} = {{ allowed = {{ always = yes }} modifier = {{ {TARGET} = 0.01 }} }}\n"
        for idea in many) + "} }\n")
    buttons = (("clear", "移除测试项", "Clear sample", clear + sample("cleared")),
               ("long", "长名单", "Long list", "".join(f"add_ideas = {i}\n" for i in many)),
               ("pair", "两笔相抵", "Two entries", "".join(f"remove_ideas = {i}\n" for i in many) + pair),
               ("four", "再加两笔", "Add pair", four))
    labels, interface, clicks = "", "", ""
    for i, (key, zh, en, effect) in enumerate(buttons):
        labels += f' nbt_{key}:0 "{zh if lang == "simp_chinese" else en}"\n'
        interface += (f' buttonType = {{ name = "nbt_{key}" position = {{ x = 0 y = {i*39} }} '
                      f'quadTextureSprite = "GFX_button_123x34" buttonText = "nbt_{key}" buttonFont = "hoi_16mbs" }}\n')
        clicks += f' nbt_{key}_click = {{ log = "NBL BUTTON {key}"\n{effect} }}\n'
    labels += "".join(f' {idea}:0 "Test {i:02d}"\n' for i, idea in enumerate(many, 1))
    put(fix / f"localisation/{lang}/controls_l_{lang}.yml", f"l_{lang}:\n"+labels, True)
    put(fix / "interface/nbl_test.gui", """guiTypes = {
 containerWindowType = {
  name = "nbt_controls" position = { x = 30 y = 306 } size = { width = 128 height = 160 }
""" + interface + " }\n}\n")
    put(fix / "common/scripted_guis/nbt_test.txt", """scripted_gui = {
 nbt_gui = {
  context_type = player_context window_name = "nbt_controls"
  visible = { has_country_flag = nbq_active }
  effects = {
""" + clicks + "  }\n }\n}\n")
    steps = "".join(f'set_variable = {{ nbl_page = {j} }}\n'
                    f'log = "NBL CURSOR {j} [NblStat] <[NblPage]> ENDCURSOR"\n'
                    for j in (0, 1, 2, 3, -1, -2, -3, 200, -200))
    return ("nbv_open = yes\nnbv_select_page_1 = yes\n"
            "set_temp_variable = { nbv_entry_id = 255 }\nnbq_pin = yes\n"
            + "".join(f"add_ideas = {i}\n" for i in many)
            + 'log = "NBL LONG <[NblDetail]> ENDLONG"\n' + steps
            + "".join(f"remove_ideas = {i}\n" for i in many)
            + 'log = "NBL SHORT [NblStat] <[NblPage]> ENDSHORT"\n'
            + "nbq_return = yes\n" + pair + four)


def prepare(root: Path, player=None, lang="simp_chinese", tag="GER", audit=True, review=True,
            *, version=VERSION, catalogue=None):
    if lang not in ("simp_chinese", "english") or not re.fullmatch("[A-Z]{3}", tag):
        raise ValueError("Invalid profile")
    if player is not None:
        descriptor = (player / "descriptor.mod").read_text("utf-8-sig")
        if f'version="{version}"' not in descriptor or len(metrics(player)) != 528:
            raise ValueError("Use the live package")
        if player.resolve() == root.resolve() or player.resolve() in root.resolve().parents:
            raise ValueError("Keep fixtures outside the player package")
    root.mkdir(parents=True, exist_ok=False)
    profile, fix = root/"profile", root/"fixture"
    put(fix / "descriptor.mod", 'name="NBV test only"\nsupported_version="1.20.2.*"\n')
    mods = {"test": fix}
    if player is not None:
        mods = {"live": player, **mods}
    for key, path in mods.items():
        put(profile / f"mod/{key}.mod", (path / "descriptor.mod").read_text("utf-8-sig")
            + f'\npath="{path.resolve().as_posix()}"\n')
    put(profile / "dlc_load.json", json.dumps({"enabled_mods": [f"mod/{k}.mod" for k in mods],
                                                "disabled_dlcs": []}))
    put(profile / "settings.txt", f'language="l_{lang}"\n'
        'graphics={ size={ x=1366 y=768 } fullScreen=no borderless=no vsync=yes }\n'
        'autosave="NEVER"\nmaster_volume=0.000000\nmusic_volume=0.000000\n'
        'autosave_tocloud=no\nsave_career_to_cloud=no\nhints=no\n')
    stem = "nbtest_" + uuid.uuid4().hex[:8]
    marker = "NBL_DONE_" + uuid.uuid4().hex
    contents(fix, stem, not player)
    put(fix / "common/on_actions/start.txt", "on_actions = { on_startup = { effect = { "
        + tag + " = { country_event = { id = nbl.1 } } } } }\n")
    script = event(stem)
    if player and audit:
        script += extra_keys(fix, stem, lang, tag) + coverage(fix, stem, player, lang)
        if catalogue is not None:
            script += catalogue(fix, stem, lang)
    if player and review:
        script += controls(fix, stem, lang)
    put(fix / "events/staff.txt", """add_namespace = nbl
country_event = {
 id = nbl.1 hidden = yes is_triggered_only = yes
 immediate = {
""" + script + f'log = "{marker}"\n }}\n}}\n')
    put(root / "marker.txt", marker)
    return marker


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("run", type=Path, help="new isolated test directory")
    parser.add_argument("player", type=Path, help="extracted mod/nbv-live directory")
    parser.add_argument("--language", default="simp_chinese", choices=("simp_chinese", "english"))
    parser.add_argument("--tag", default="GER", choices=("GER", "ENG"))
    args = parser.parse_args()
    print(prepare(args.run, args.player, args.language, args.tag))
