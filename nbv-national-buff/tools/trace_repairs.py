"""Narrow compatibility fixes for a private preview. Never write to input paths."""
from codecs import BOM_UTF8
import hashlib
import re


GRAPHICS = "common/defines/00_graphics.lua"
TRIGGER = "common/scripted_triggers/00_scripted_triggers_FR_loc.txt"
DEBUG = "common/scripted_effects/zz_debug_effects.txt"
ICONS = "interface/modifiericons_texticons_for_cn_ver.gfx"
GENERIC = "gfx/texticons/industry_repair_texticon.dds"
MISSING = ("gfx/texticons/repair_supply_node_texticon.dds", "gfx/texticons/repair_bunker_texticon.dds")
EXTRA_FILES = (GRAPHICS, TRIGGER, DEBUG, ICONS, GENERIC, *MISSING)

# Only versions inspected against the actual engine log are eligible for
# script or graphics overrides. Unknown versions retain their original bytes.
AUDITED = {
    TRIGGER.casefold(): ("2067895531", "796f1a25fdfd837aa324147fcc1a439259a39860fd8fe285eeb451e001908183"),
    DEBUG: ("2067895531", "a68692c63d41823f5656798b002f3b3289d430373297a6744718ddc9ead66858"),
    ICONS: ("2671396187", "19843065bb2ceb8a44b0e836dacf07f223a249b504ed1be07a0051ff2fcabe56"),
    GRAPHICS: ("3266699029", "0dfc6b6f9ef686261a29fcae2fcffa23c827230bc96596890fccc71dd36e88e1"),
    "localisation/replace/vanilla/z_doctrines_l_simp_chinese.yml":
        ("2671396187", "57b46a357696896fb07490fb8ab89acfe5caebdf6a6b1f2ac83f26dbb550d4e6"),
    "localisation/replace/vanilla/z_wtt_decisions_l_simp_chinese.yml":
        ("2671396187", "6dd21320d1ec51f92a1017b00217ba839534a8a8aa65da33f0c6410eb5dbd40f"),
}


def isolated_registration(raw):
    """Drop only known invalid metadata in the private registration, never claim a version."""
    return re.sub(rb'(?m)^(?:supported_version[ \t]*=[ \t]*"(?:1\.\*\.\*|\*\.\*\.\*|\*)"'
                  rb'|thumbnail[ \t]*=[ \t]*"thumbnail\.png")[ \t]*(?:\r?\n|\Z)', b'', raw)


def repair_overlay(game, files, owners, payload):
    """Return audited changes and dependencies without ever loading or running Lua."""
    changes = []
    for rel, (workshop_id, expected) in AUDITED.items():
        info = owners.get(rel)
        if (not info or info.get("ambiguous_layer") or info.get("workshop_id") != workshop_id
                or info["sha256"] != expected or info["relative"] in payload):
            continue
        raw = files[rel].read_bytes()
        if hashlib.sha256(raw).hexdigest() != expected:
            raise ValueError(f"生成期间兼容文件已变化 {rel}")
        added = 1
        notes = []
        if rel.endswith(".yml"):
            if raw.startswith(BOM_UTF8) or not raw.decode("utf-8").lstrip().startswith("l_simp_chinese:"):
                continue
            result, action = BOM_UTF8 + raw, "localisation_bom"
        elif rel == TRIGGER.casefold():
            result, action = raw.removeprefix(BOM_UTF8), "trigger_bom"
        elif rel == DEBUG:
            result, action = raw.replace(b'log = ""', b'log = " "', 1), "empty_log"
        elif rel == ICONS:
            generic = owners.get(GENERIC)
            if not generic or generic["layer"] != info["layer"] or generic.get("ambiguous_layer"):
                continue
            result, action, added = raw, "generic_repair_icon", 0
            for missing in MISSING:
                if missing not in files:
                    result = result.replace(missing.encode(), GENERIC.encode())
                    added += 1
        elif rel == GRAPHICS:
            from trace_graphics import merge_missing
            original = game / GRAPHICS
            if not original.is_file():
                continue
            base = original.read_bytes()
            if hashlib.sha256(base).hexdigest() != info.get("base_sha256"):
                raise ValueError("原版图形定义在生成期间已变化")
            result, added = merge_missing(base, raw, diagnostics=notes)
            action = "missing_graphics_defaults"
        else:
            continue
        if result != raw:
            payload[info["relative"]] = result
            changes.append(dict(file=info["relative"], layer=info["layer"], workshop_id=workshop_id,
                                action=action, count=added, details=notes))
    return changes
