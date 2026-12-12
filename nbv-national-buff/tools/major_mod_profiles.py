"""Audited installed mod stacks, low to high file precedence."""
from pathlib import Path

WORKSHOP = Path("E:/Steam/steamapps/workshop/content/394360")
PROFILES = {
    "kr": dict(title="Kaiserreich", ids=["1521695605", "2946487287"], tag="GER"),
    "kr_lkmt": dict(title="Kaiserreich + LKMT", ids=["1521695605", "2946487287", "3131170989"], tag="CHI"),
    "kx": dict(title="Kaiserredux汉化", ids=["2142407679"], tag="GER"),
    "kx_kxx": dict(title="Kaiserredux + kx部分国家微调（新）", ids=["2142407679", "3244364529"], tag="GER"),
    "eaw": dict(title="Equestria at War", ids=["1826643372", "1728628604"], tag="EQS"),
    "pb": dict(title="Pax Britannica", ids=["2792132018", "2805152554"], tag="ENG"),
}

# Only packs with generated and audited bindings are exported to the UI.
SOURCE_FAMILIES = {"kr": ("kr", "kr_lkmt"), "kx": ("kx", "kx_kxx")}
SOURCE_PROFILES = tuple(profile for pair in SOURCE_FAMILIES.values() for profile in pair)
SOURCE_ORDER = ("vanilla", "kr_shared", "kr", "kr_lkmt", "kx_shared", "kx", "kx_kxx")
SOURCE_GATES = {"vanilla": "nbv_vanilla_sources_available",
                **{profile: f"nbv_sources_{profile}_available" for profile in SOURCE_ORDER[1:]}}

# Global technology membership tests do not dereference absent game objects.
# Both markers must exist, so a transplanted single tech does not select a pack.
MARKERS = {
    "kr": ("tech_anti_fortification_artillery", "tech_improved_field_hospitals"),
    "lkmt": ("tech_CHI_mortar", "tech_CHI_SJZZB"),
    "kx": ("afghan_jezail", "mau_mau_rifle"),
    "kxx": ("vril_saucer", "improved_elite_recon_units_tech"),
    "eaw": ("ABY_cavalry_tech", "BAR_knights"),
    "pb": ("tech_automat_great_war", "bioweapons_anthrax"),
}


def markers_script():
    lines = ["# Read-only database fingerprints; no startup flags or gameplay writes."]
    for name, tokens in MARKERS.items():
        lines.append(f"nbv_dataset_{name} = {{")
        lines.extend("    is_in_array = { array = global.technology value = token:" + token + " }" for token in tokens)
        lines.append("}")
    for profile in PROFILES:
        family = profile.split("_")[0]
        body = [f"nbv_dataset_{family} = yes"]
        allowed = {family}
        if family in {"kr", "kx"}:
            extension = "lkmt" if family == "kr" else "kxx"
            if "_" in profile:
                allowed.add(extension)
                body.append(f"nbv_dataset_{extension} = yes")
        # A partial extension or mixed conversion must not silently select the
        # base pack. Reject any foreign marker, not only complete marker pairs.
        body.append("NOT = { OR = { " + " ".join(
            "is_in_array = { array = global.technology value = token:" + token + " }"
            for name, tokens in MARKERS.items() if name not in allowed for token in tokens) + " } }")
        lines.append(f"nbv_sources_{profile}_available = {{ " + " ".join(body) + " }")
    for family, profiles in SOURCE_FAMILIES.items():
        lines.append(f"nbv_sources_{family}_shared_available = {{ OR = {{ " + " ".join(
            f"nbv_sources_{profile}_available = yes" for profile in profiles) + " } }")
    return "\n".join(lines) + "\n"


def vanilla_exclusion_script():
    # Check each individual marker here as well: an incomplete/mixed database
    # must not fall back to unsafe vanilla trait queries.
    return "NOT = { OR = { " + " ".join(
        "is_in_array = { array = global.technology value = token:" + token + " }"
        for tokens in MARKERS.values() for token in tokens) + " } }"
