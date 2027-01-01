"""Make local, profile-specific GUI overlays. Never write to the game or Workshop."""
from __future__ import annotations

from pathlib import Path
import re
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "nbv-national-buff/tools"))
try:
    from validate_mod import one, parse_script, walk
finally:
    sys.path.pop(0)


TOPBAR = "interface/topbar.gui"
CW_TOPBAR = "interface/replace/topbar.gui"
ALERTS = "interface/alerts.gui"
KR, EAW, TNO, CW = "1521695605", "1826643372", "2438003901", "3297046215"
BACKPLATE = """iconType = {
    name = "nbv_overview_backplate"
    spriteType = "GFX_playlist_bg"
    position = { x = -360 y = 39 }
    Orientation = "UPPER_RIGHT"
    alwaystransparent = yes
}"""


def _named(items, kind, name):
    matches = [e for e in items if isinstance(e.value, list)
               and any(c.key == "name" and c.value == name for c in e.value)]
    if len(matches) != 1 or matches[0].key != kind:
        raise ValueError(f"Expected one {kind} named {name}")
    item = matches[0]
    one(item.value, "name")
    return item


def _expect(item, **fields):
    for key, value in fields.items():
        if one(item.value, key).value != value:
            raise ValueError(f"Review {key} on line {item.line}, expected {value}")


def _right(item):
    if [e.value.lower() for e in item.value if e.key and e.key.lower() == "orientation"] != ["upper_right"]:
        raise ValueError(f"Expected a right-anchored control on line {item.line}")
    return item


def _point(item, before, *, key="position", after=None, lines=None):
    pos = one(item.value, key)
    x, y = before
    _expect(pos, x=str(x), y=str(y))
    if after is None:
        return
    # Edit only the two scalar tokens on the parser-identified line. Preserve
    # comments, spacing, original line endings and any unrelated occurrences.
    pattern = rf"^(\s*{key}\s*=\s*\{{\s*x\s*=\s*){x}(\s+y\s*=\s*){y}(?=\s*\}})"
    i = pos.line - 1
    lines[i], n = re.subn(pattern, lambda m: f"{m[1]}{after[0]}{m[2]}{after[1]}", lines[i])
    if n != 1:
        raise ValueError(f"Unexpected {key} syntax on line {pos.line}")


def _topbar(root, lines, tno):
    bar = _named(root, "containerWindowType", "topbar")
    _point(bar, (-4, -1))
    menu = _named(bar.value, "containerWindowType", "country_menu_window")
    _point(menu, (204, 38) if tno else (217, 36))
    positions = ((-270, -1), (-230, -1), (-190, 0)) if tno else ((-275, 8), (-226, 8), (-180, 8))
    for branch, pos in zip(("army", "navy", "air"), positions):
        button = _right(_named(menu.value, "buttonType", branch + "_button"))
        _expect(button, quadTextureSprite=f"GFX_{branch}overview_button")
        _point(button, pos)

    drawer = _right(_named(bar.value, "containerWindowType", "toggle_music_commands_win"))
    _expect(one(drawer.value, "size"), width="228", height="42")
    _expect(one(drawer.value, "background"), quadTextureSprite="GFX_playlist_bg")
    _point(drawer, (-259, 34) if tno else (-289, 39))
    for name, x in zip(("music_pause_button", "music_next_button", "musicplayer_button"),
                       (-171, -141, -106) if tno else (-195, -165, -130)):
        control = _right(_named(drawer.value, "buttonType", name))
        _point(control, (x, 8 if tno else 6))
    playlist = _right(_named(bar.value, "buttonType", "playlist_button"))
    _expect(playlist, quadTextureSprite="GFX_playlist_button")
    plate = _right(_named(bar.value, "iconType", "armyoverview_buttons_bg"))
    _expect(plate, spriteType="GFX_armyoverview_buttons_bg", alwaystransparent="yes")
    _point(plate, (-399, -2))
    if not drawer.line < plate.line < playlist.line or any(
            e.key == "name" and e.value == "nbv_overview_backplate" for e in walk(root)):
        raise ValueError("Review the music drawer and topbar background order")

    if tno:
        # TNO's mutually exclusive map-name selectors occupy the fourth slot.
        names = _named(root, "containerWindowType", "topbar_endo_exo")
        _point(names, (-4, -1))
        for key in ("exonym_button", "endonym_button", "default_button"):
            button = _right(_named(names.value, "buttonType", key))
            _expect(button, quadTextureSprite="GFX_endo_exo_" + key, scale="0.50")
            _point(button, (-311, 40), after=(-343, 2), lines=lines)
        _point(playlist, (-343, 2), after=(-350, 39), lines=lines)
        _point(drawer, (-495, 34), key="show_position", after=(-535, 34), lines=lines)
        return

    _point(playlist, (-311, 46), after=(-359, 46), lines=lines)
    _point(drawer, (-450, 39), key="show_position", after=(-498, 39), lines=lines)
    # Cover the closed drawer behind the fourth slot, below the existing trim.
    i = plate.line - 1
    match = re.match(r"^([ \t]*)iconType\s*=", lines[i])
    if not match:
        raise ValueError("Cannot insert the topbar backplate safely")
    newline = "\r\n" if lines[i].endswith("\r\n") else "\n"
    lines.insert(i, "".join(match[1] + s + newline for s in BACKPLATE.splitlines()))


def _alerts(root, lines, tno):
    _point(_named(root, "positionType", "alerticon_offset"), (48, 44))
    end = _named(root, "positionType", "alerticon_endposition")
    if tno:
        _point(end, (600, 0))
    else:
        # The *expanded* drawer starts with pause at -498 + 228 - 195 = -465.
        # With only 365 reserved the last two notifications cover pause/next.
        # Leave room for two columns at 1280, without tightening the icon pitch.
        extended = _named(root, "positionType", "alerticon_startposition_extended")
        _point(extended, (718, 38), after=(710, 38), lines=lines)
        _point(end, (315, 0), after=(472, 0), lines=lines)


def _edit(path, change, tno):
    data = path.read_bytes()
    lines = data.decode("utf-8").splitlines(keepends=True)
    try:
        root = one(parse_script(data.decode("utf-8-sig"), str(path)), "guiTypes")
        change(root.value, lines, tno)
    except ValueError as exc:
        raise ValueError(f"Unrecognized GUI layout in {path}: {exc}") from exc
    return "".join(lines).encode("utf-8")


def check_overview(files, prefix, ui, script):
    """Check the shipped row after integration, including its native neighbours."""
    def root(path, kind="guiTypes"):
        if prefix + path not in files:
            raise ValueError(f"Missing overview layout: {path}")
        text = files[prefix + path].decode("utf-8-sig")
        return one(parse_script(text, path), kind).value

    binding = one(root(script, "scripted_gui"), "nbv_entry")
    _expect(binding, parent_window_name="topbar", window_name="nbv_entry_window")
    entry = _right(_named(root(ui), "containerWindowType", "nbv_entry_window"))
    _point(entry, (-323, 44))
    _expect(one(entry.value, "size"), width="38", height="38")
    button = _named(entry.value, "buttonType", "nbv_open_button")
    _point(button, (0, 0))
    _expect(button, quadTextureSprite="GFX_nbv_overview")

    bar = _named(root(TOPBAR), "containerWindowType", "topbar").value
    menu = _named(bar, "containerWindowType", "country_menu_window")
    _point(menu, (217, 36))
    for branch, x in (("army", -275), ("navy", -226), ("air", -180)):
        _point(_right(_named(menu.value, "buttonType", branch + "_button")), (x, 8))
    _point(_right(_named(bar, "buttonType", "playlist_button")), (-359, 46))
    drawer = _right(_named(bar, "containerWindowType", "toggle_music_commands_win"))
    _point(drawer, (-498, 39), key="show_position")
    plate = _right(_named(bar, "iconType", "nbv_overview_backplate"))
    _expect(plate, alwaystransparent="yes")
    _point(plate, (-360, 39))
    alerts = root(ALERTS)
    _point(_named(alerts, "positionType", "alerticon_endposition"), (472, 0))
    _point(_named(alerts, "positionType", "alerticon_startposition_extended"), (710, 38))


def overlays(game: Path, mod: Path | None = None) -> dict[str, bytes]:
    """Read one known layout, returning only files changed for that playset."""
    profile = mod.name if mod is not None else None
    if mod is not None:
        if profile not in (KR, EAW, TNO, CW) or not mod.is_dir():
            raise ValueError(f"Unsupported topbar profile: {mod}")
        expected = {KR: {TOPBAR}, EAW: set(), TNO: {TOPBAR, ALERTS}, CW: {CW_TOPBAR}}
        found = {p for p in (TOPBAR, CW_TOPBAR, ALERTS, "interface/replace/alerts.gui")
                 if (mod / p).is_file()}
        if found != expected[profile]:
            raise ValueError(f"Unexpected GUI layers in {mod}: {sorted(found)}")

    tno = profile == TNO
    key = CW_TOPBAR if profile == CW else TOPBAR
    source = game if profile in (None, EAW) else mod
    files = {key: _edit(source / key, _topbar, tno)}
    alerts = _edit((mod if tno else game) / ALERTS, _alerts, tno)
    if not tno:
        files[ALERTS] = alerts
    return files
