"""Probe native idea conditions and dynamic inputs in the disposable sample."""
from __future__ import annotations

from decimal import Decimal
import re


KEY = "nbx_prosperity"
IDEA = "nbx_extra_gate"
OPERANDS = {
    "slot": "nbx_values^nbx_slot",
    "variable": "var:GER.nbx_amount",
    "saved": "event_target:nbx_saved_country.nbx_amount",
    "ruling": "ROOT.party_popularity@ruling_party",
    "party": "party_popularity@var:nbx_party",
}
SOURCES = {"gate": IDEA, **{name: "nbx_extra_" + name for name in OPERANDS}}


def sample_files() -> dict[str, str]:
    """Use the existing sample's custom country metric, empty after its last step."""
    files = {
        "common/ideas/nbx_extra.txt": """ideas = {
    hidden_ideas = {
        nbx_extra_gate = {
            allowed = { always = no }
            do_effect = { has_country_flag = nbx_gate_active }
            modifier = { nbx_prosperity = 0.08 }
        }
    }
}
""",
        "common/dynamic_modifiers/nbx_extra.txt": "".join(
            f"{SOURCES[name]} = {{ enable = {{ always = yes }} {KEY} = {value} }}\n"
            for name, value in OPERANDS.items()),
    }
    for lang in ("english", "simp_chinese"):
        files[f"localisation/{lang}/nbx_extra_l_{lang}.yml"] = f"l_{lang}:\n" + "".join(
            f' {source}:0 "Trace {name}"\n' for name, source in SOURCES.items())
    return files


def _change(action, source):
    return f"{action}_dynamic_modifier = {{ modifier = {SOURCES[source]} }}"


# Isolate the sources so the real total can be checked independently of every
# mirror. Re-add the gated idea after flag changes to include acquisition-time
# evaluation, even when an engine build does not refresh the gate immediately.
STEPS = {
    "start": ("set_variable = { nbx_share = party_popularity@ruling_party }",),
    "gate_off": ("clr_country_flag = nbx_gate_active", f"add_ideas = {IDEA}"),
    "gate_on": (f"remove_ideas = {IDEA}", "set_country_flag = nbx_gate_active", f"add_ideas = {IDEA}"),
    "gate_reset": (f"remove_ideas = {IDEA}", "clr_country_flag = nbx_gate_active", f"add_ideas = {IDEA}"),
    "slot_zero": (f"remove_ideas = {IDEA}", "add_to_array = { nbx_values = 0.137 }",
                  "add_to_array = { nbx_values = -0.042 }", "set_variable = { nbx_slot = 0 }",
                  _change("add", "slot")),
    "slot_one": ("set_variable = { nbx_slot = 1 }",),
    "variable": (_change("remove", "slot"), "set_variable = { nbx_amount = -0.029 }",
                 _change("add", "variable")),
    "saved": (_change("remove", "variable"), "save_global_event_target_as = nbx_saved_country",
              "set_variable = { nbx_amount = 0.052 }", _change("add", "saved")),
    "ruling": (_change("remove", "saved"), "clear_global_event_target = nbx_saved_country",
               _change("add", "ruling")),
    "party": (_change("remove", "ruling"), "set_variable = { nbx_party = current_party_ideology_group }",
              _change("add", "party")),
    "end": (_change("remove", "party"), "clear_array = nbx_values", "clear_variable = nbx_slot",
            "clear_variable = nbx_amount", "clear_variable = nbx_party"),
}


def events(report: dict) -> list[str]:
    fields = [f"total=[?ROOT.modifier@{KEY}|5]", "share=[?ROOT.nbx_share|5]"]
    seen = set()
    for name, source in SOURCES.items():
        rows = [r for r in report["rows"] if r["source_id"] == source and r["key"] == KEY]
        if len(rows) != 1:
            raise ValueError(f"Expected one trace row for {source}")
        mirror = rows[0]["mirror"]
        if mirror in seen or not re.fullmatch(r"nbv_trace_[a-f0-9]{20}", mirror):
            raise ValueError(f"Invalid or duplicate trace binding for {source}")
        seen.add(mirror)
        fields.append(f"{name}=[?ROOT.modifier@{mirror}|5]")
    lines = []
    for phase, commands in STEPS.items():
        lines.extend("    " + cmd for cmd in commands)
        lines.append("    force_update_dynamic_modifier = yes")
        lines.append(f'    log = "NBV_EXTRA {phase} {" ".join(fields)} END_EXTRA"')
    return lines + ["    clear_variable = nbx_share"]


def check(log: str, failures: list) -> list:
    observed = []
    samples = re.findall(r"NBV_EXTRA (\w+) ([^\r\n]*?) END_EXTRA", log)
    if [phase for phase, _ in samples] != list(STEPS):
        failures.append(["extra_phase_order", [phase for phase, _ in samples]])
    share = None
    for phase, text in samples:
        pairs = re.findall(r"(?:^| )(\w+)=([-+]?\d+(?:\.\d+)?)(?= |$)", text)
        values = {k: Decimal(v) for k, v in pairs}
        if (len(values) != len(text.split()) or set(values) != {"total", "share", *SOURCES}):
            failures.append(["extra_fields", phase, text])
            continue
        observed.append(dict(phase=phase, **{k: str(v) for k, v in values.items()}))
        if share is None:
            share = values["share"]
        if not 0 < share <= 1 or values["share"] != share:
            failures.append(["extra_party_share", phase, str(values["share"])])
        total = values["total"]
        # A condition can be ignored by the native engine. Record exactly what
        # it did, never infer a source from the flag instead of the real total.
        if phase in ("gate_off", "gate_reset"):
            if total not in (0, Decimal(".08")):
                failures.append(["extra_gate_unexpected_total", phase, str(total)])
            observed[-1]["native_gate_suppressed"] = total == 0
            expected = total
        else:
            expected = {"gate_on": Decimal(".08"), "slot_zero": Decimal(".137"),
                        "slot_one": Decimal("-.042"), "variable": Decimal("-.029"),
                        "saved": Decimal(".052"), "ruling": share, "party": share}.get(phase, 0)
        active = phase.partition("_")[0]
        if total != expected:
            failures.append(["extra_total", phase, str(expected), str(total)])
        for name in SOURCES:
            want = total if name == active else 0
            if values[name] != want:
                failures.append(["extra_mirror", phase, name, str(want), str(values[name])])
    return observed
