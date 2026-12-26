"""Check the generated marker conditions and geometry against local UI files."""
from hashlib import sha256
import json
from pathlib import Path
import re

import build_bar as bar
from build_live import GUI, UI, SLOC, TRIGGERS
from build_routes import GROUP
import current_layout as layout
from catalog_ui import INDIRECT
from engine import Image
from grid_keys import grids, _registrations
from live_image import require
from validate_mod import ScriptModel, parse_script

HERE = Path(__file__).resolve().parent


def verify_grid(game, original, rows):
    image = Image(original)
    source = grids(image, game)
    registry = _registrations(image, set(range(1, 666)))
    built_in = {v["key"] for v in registry.values()} | {"max_army_group_size"}
    late = {r["id"] for r in rows if r["key"] not in built_in}
    require(late == INDIRECT, "Recheck which rows need a late-bound snapshot")
    saved = json.loads((HERE / "evidence/grid_keys.json").read_bytes())
    fields = ("group", "index", "secondary", "parent_id", "id", "key", "token", "loc")
    def bindings(items):
        return [tuple(item.get(k) for k in fields) for item in items]
    require(bindings(source) == bindings(saved), "Vanilla mappings changed")
    keys = {row["key"] for row in rows}
    hits = sum(row["key"] in keys for row in source)
    require(hits == 44 and set(bar.LINKS) <= keys, "Missing entries in the comparison index")
    return dict(checked=len(source), indexed=hits, topbar=len(bar.LINKS),
                fixed=len(rows)-len(late), indirect=len(late))


def one(items, key):
    matches = [it.value for it in items if it.key == key]
    require(len(matches) == 1, f"Expected one {key}")
    return matches[0]


def named(items, key):
    nodes = [it.value for it in items if isinstance(it.value, list)]
    hits = [n for n in nodes if any(it.key == "name" and it.value == key for it in n)]
    require(len(hits) == 1, f"Expected one child named {key}")
    return hits[0]


def point(items):
    pos = one(items, "position")
    return int(one(pos, "x")), int(one(pos, "y"))


class Visibility(ScriptModel):
    """Model only the two external read-only triggers used by the overlays."""
    def __init__(self, files, *, kr=False, tno=False):
        def parse(path):
            return parse_script(files[path].decode("utf-8-sig"), path)
        super().__init__([], parse(TRIGGERS))
        self.external = {"has_global_flag": {layout.KR_FLAG} if kr else set(),
                         "has_variable": {layout.TNO_VAR} if tno else set()}
        self.flags.add("nbq_active")
        self.frames = one(parse(UI), "guiTypes")
        self.pins = [p.value for p in one(parse(GUI), "scripted_gui") if p.key.startswith("nbg_slot_")]
        self.labels = parse(SLOC)

    def check(self, entries):
        return all((it.value in self.external[it.key] if it.key in self.external
                    else ScriptModel.check(self, [it])) for it in entries)

    def frames_for(self, metric):
        self.vars["nbq_metric"] = metric
        for pin in self.pins:
            if not self.check(one(pin, "visible")):
                continue
            frame = named(self.frames, one(pin, "window_name"))
            require(one(one(frame, "iconType"), "alwaystransparent") == "yes", "Frame could block input")
            yield (one(pin, "parent_window_name"), one(frame, "orientation"), *point(frame))

    def label(self, name):
        for item in named(self.labels, name):
            if item.key == "text":
                if not any(e.key == "trigger" and not self.check(e.value) for e in item.value):
                    return one(item.value, "localization_key")
        raise ValueError(f"Missing text for {name}")


def expected(rows, top, army, officer):
    """Derive targets from the actual game windows independently of the frame generator."""
    header = named(top, "topbar")
    for metric, (_, key, _) in bar.bar_navigation(rows).items():
        element = {"pol_power": "pol_power_value_bg", "stability": "sability_value_bg",
                   "war_support": "war_support_value_bg", "cp": "cp"}[key]
        x, y = point(named(header, element))
        require(2 <= y <= 6, f"Unexpected topbar Y position of {key}")
        yield metric, ("topbar", "upper_left", x - 5 if key == "cp" else x, 2)
    views = named(army, "countryarmyview")
    corps = named(named(officer, "countryofficercorpview"), "officer_core_view")
    for metric, (group, row, col) in bar.navigation(rows).items():
        position = (row-1) * GROUP[group][3] + col-1
        chief = group == "navy" and row > 1
        parent = "special_forces_header" if group == "special" else f"{group}_header"
        panel = named(corps if chief or group == "special" else views, parent)
        if point(panel)[0] < -1000:
            yield metric, None
            continue
        grid = named(panel, "modifiers_grid")
        x, y = point(grid)
        orientation = next((e.value for e in grid if e.key == "orientation"), "upper_left")
        r, c = divmod(position, int(one(grid, "max_slots_horizontal")))
        require(r < int(one(grid, "max_slots_vertical")), f"Slot outside grid {metric}")
        size = one(grid, "slotsize")
        x += c * int(one(size, "width"))
        y += r * int(one(size, "height"))
        if chief:
            parent = "navy_chief"
            cx, cy = point(named(panel, parent))
            x -= cx
            if orientation == "upper_left":
                y -= cy
        yield metric, (parent, orientation, x, y)


def inspect(rows, files, game, mod, replaced):
    fingerprint = sha256()

    def read(name):
        source = (mod / name) if mod and (mod / name).exists() else (game / name)
        if source.parent == game / "interface":
            require(not any(name == k or name.startswith(k + "/") for k in replaced),
                    f"Missing window after loading mod: {name}")
        data = source.read_bytes()
        fingerprint.update(name.encode() + b"\0" + sha256(data).digest())
        return data.decode("utf-8-sig")

    def window(name):
        return one(parse_script(read("interface/" + name + ".gui"), name), "guiTypes")

    kr = bool(mod and mod.name == "1521695605")
    tno = bool(mod and mod.name == "2438003901")
    if kr:
        text = read("common/on_actions/00_on_actions_global.txt")
        require(re.search(r"(?m)^\s*set_global_flag\s*=\s*" + re.escape(layout.KR_FLAG) + r"\s*$", text),
                "Review Kaiserreich startup flag")
    if tno:
        text = read("common/on_actions/TNO_on_startup_actions.txt")
        require(re.search(r"(?m)^\s*set_variable\s*=\s*\{\s*" + re.escape(layout.TNO_VAR) + r"\s*=", text),
                "Review TNO startup variable")
    actual = Visibility(files, kr=kr, tno=tno)
    targets = dict(expected(rows, window("topbar"), window("countryarmyview"), window("countryofficercorpview")))
    require(len(targets) == 50, "Incomplete index")
    hidden = []
    for metric, required in targets.items():
        result = list(actual.frames_for(metric))
        if required:
            require(result == [required], f"Unexpected pin for {metric}: {result} vs {required}")
        else:
            require(not result and actual.label("NbqLocation") == "nbx_tno_hidden", "Off-screen destination")
            hidden.append(metric)
    return dict(geometry_sha256=fingerprint.hexdigest(), aligned=50-len(hidden), hidden=len(hidden))
