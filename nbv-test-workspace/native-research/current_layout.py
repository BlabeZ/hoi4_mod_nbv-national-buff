"""Coordinates verified against the current local UI files, never loaded from a save."""
import re

import build_bar
from build_guide import overlays, placement
from build_live import GUI, UI, SLOC, TRIGGERS, once, style

# Named in the two mods' own on_startup effects. Read only, no dependency on
# a tag or a scripted effect that is undefined without the other mod.
KR_FLAG = "KR_CURRENT_VERSION_1.7.2"
TNO_VAR = "global.TNO_World_Tension"
TRIGGERS_TEXT = f"""
nbx_tno_layout = {{ has_variable = {TNO_VAR} }}
nbx_kr_layout = {{ has_global_flag = {KR_FLAG} nbx_tno_layout = no }}
"""
TOPBAR = {
    "base": (100, 173, 246, 727),
    "kr": (100, 246, 319, 798),
    "tno": (109, 181, 253, 775),
}
SPOTS = ("pol_power", "stability", "war_support", "cp")
TOP_GROUPS = dict(zip((3, 5, 6, 229), SPOTS))
TNO_OFFICER = {426: 2, 439: 4}  # Original slots 8 and 10, six per row.
TNO_HIDDEN = (250, 249, 252, 353, 251, 339, 296, 341, 345)


def align(files, rows):
    nav = build_bar.navigation(rows)
    bar = build_bar.bar_navigation(rows)
    if (tuple(k for k, v in nav.items() if v[0] == "special") != TNO_HIDDEN or
        {k for k, v in nav.items() if placement(*v)[0] == "navy_corps"} != TNO_OFFICER.keys() or
        {k: bar[k][1] for k in TOP_GROUPS} != TOP_GROUPS):
        raise ValueError("Review comparison routes")
    pins = [*overlays(nav), *overlays(bar, build_bar.position, {"topbar": "topbar"})]
    for script, frame in pins:
        gui, ui = [], []
        tag = re.search(r"nbg_slot_(\d+)", script)
        metric = int(tag[1])
        name = tag[0]

        def emit(test="", suffix="", xy=None):
            variant = name + suffix
            clause = "has_country_flag = nbq_active"
            use = once(script, clause, clause + " " + test) if test else script
            picture = frame
            if xy:
                location, = re.findall(r"orientation = \w+ position = \{ x = -?\d+ y = -?\d+ \}", frame)
                picture = once(frame, location, f"orientation = upper_left position = {{ x = {xy[0]} y = {xy[1]} }}")
            gui.append(use.replace(name, variant))
            ui.append(picture.replace(name, variant))

        if metric in TOP_GROUPS:
            spot = SPOTS.index(TOP_GROUPS[metric])
            kr = TOPBAR["kr"][spot] != TOPBAR["base"][spot]
            emit("nbx_tno_layout = no" + (" nbx_kr_layout = no" if kr else ""))
            if kr:
                emit("nbx_kr_layout = yes", "_kr", (TOPBAR["kr"][spot], 2))
            emit("nbx_tno_layout = yes", "_tno", (TOPBAR["tno"][spot], 2))
        elif metric in TNO_HIDDEN:
            emit("nbx_tno_layout = no")
        elif metric in TNO_OFFICER:
            emit("nbx_tno_layout = no")
            # navy_chief is at (90,-30). Row 2 starts at (4,197).
            x = 4 + 80 * (TNO_OFFICER[metric] - 1) - 90
            emit("nbx_tno_layout = yes", "_tno", (x, 227))
        elif nav[metric][0] == "army":
            _, x, y = placement(*nav[metric])
            emit("nbx_tno_layout = no")
            emit("nbx_tno_layout = yes", "_tno", (x - 2, y))
        else:
            emit()
        style(files, GUI, lambda s: once(s, script, "".join(gui)))
        style(files, UI, lambda s: once(s, frame, "".join(ui)))
    files[TRIGGERS] += TRIGGERS_TEXT.encode()
    hidden = " ".join(f"check_variable = {{ nbq_metric = {m} }}" for m in TNO_HIDDEN)
    additions = f"""
    text = {{ trigger = {{ nbx_tno_layout = yes OR = {{ {hidden} }} }} localization_key = nbx_tno_hidden }}
"""
    for key in TNO_OFFICER:
        additions += (f"    text = {{ trigger = {{ nbx_tno_layout = yes check_variable = {{ nbq_metric = {key} }} }}"
                      f" localization_key = nbx_tno_{key} }}\n")
    group = (" text = { trigger = { nbx_tno_layout = yes check_variable = { nbv_row_id = 10003 } }"
             " localization_key = nbx_tno_special } ")
    for marker, extra in (("name = NbqLocation ", additions), ("name = NbgGroup ", group)):
        style(files, SLOC, lambda s: once(s, marker, marker + extra))


def messages():
    yield "nbx_tno_special", ("§Y特种部队§!     TNO 隐藏了原版栏", "§YSpecial forces§!     Panel hidden in TNO")
    yield "nbx_tno_hidden", ("TNO 隐藏了军官团的特种部队栏。\\n请直接查看上方的来源和合计。",
                             "TNO hides the Special Forces panel.\\nRead the contributions and total above.")
    for key, column in TNO_OFFICER.items():
        yield f"nbx_tno_{key}", (f"打开军官团的海军栏（Shift+E）。\\n悬停在修正栏第 2 行第 {column} 格查看来源。",
                                f"Open Officer Corps > Navy (Shift+E).\\nHover over row 2, column {column}.")
