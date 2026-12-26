"""Insert passive trace modifiers into one in-memory copy of a HOI4 file.

Only the caller knows the effective load order and the registered country keys.
It must reject duplicate mirrors across files and provide the definitions for
accepted mirrors. This module neither reads nor writes the source installation.
"""
from __future__ import annotations

from collections import Counter
import hashlib
import re

from build_dynamic_source_bindings import DECISION_TARGET_FIELDS
from build_source_bindings import NUMERIC, TOKEN_ID, VERIFIED_OUTER_IDEAS_EOF, parse_idea_file
from validate_mod import Entry, ParseError, TOKEN, parse_script


_KINDS = {"ideas": "idea", "country_leader": "trait", "modifiers": "status", "buildings": "building", "bop": "power_balance",
          "dynamic_modifiers": "dynamic", "decisions": "decision", "factions/goals": "faction_manifest"}
# The static database also contains weather, terrain and bilateral modifiers.
# Restrict this path to native country contexts. Copy the effective playset's
# actual coefficient so the engine applies its own scaling to both values.
COUNTRY_STATUS = {
    "stability_good_modifier", "stability_bad_modifier",
    "war_support_good_modifier", "war_support_bad_modifier", "war_support_during_war",
    "attache_sent", "country_is_at_war", "country_is_at_peace",
    "pride_of_the_fleet_country", "pride_of_the_fleet_sunk_temporary",
    "created_intelligence_agency",
}
# Only single, deterministic operands in country dynamic modifiers. The input
# can read a saved scope's variable, but both modifiers stay on the original
# recipient. Never resolve a scope, array index or party during generation.
_ID = r"[A-Za-z_][A-Za-z_0-9]*"
_VARIABLE = re.compile(rf"(?:var:)?(?:(?:ROOT|global|[A-Z]{{3}})\.)?{_ID}")
_ARRAY_SLOT = re.compile(rf"{_ID}\^(?:0|[1-9][0-9]*|{_ID})")
_PARTY = re.compile(rf"(?:ROOT\.)?party_popularity(?:_100)?@(?:var:)?{_ID}")
_EVENT_VALUE = re.compile(rf"event_target:{_ID}\.{_ID}")
_RESERVED = {"yes", "no", "true", "false", "random"}
_CONDITIONAL = {"if", "else_if", "else", "trigger", "conditional_modifier",
                "do_effect", "scale", "limit"}
# HOI4 1.20.2 documentation/triggers_documentation.md marks these as STATE
# only. A controller, an owner, a name ending in _state, or a variable called
# state does not establish which scope receives a dynamic modifier.
_STATE_TRIGGERS = {
    "has_state_flag", "has_state_category", "is_owned_by", "is_controlled_by",
    "is_fully_controlled_by", "is_owned_and_controlled_by", "is_core_of",
    "is_claimed_by", "is_coastal", "is_island_state", "is_demilitarized_zone",
    "has_resistance", "has_active_resistance", "has_occupation_modifier",
}

# Only these reviewed bytes have fully closed objects inside unfinished
# containers. A changed file or a different path always uses the strict parser.
_AUDITED_IDEA_EOF = {
    "common/ideas/iroquois_ideas.txt": (
        "7f250d0577b9e5aed8196ed8fffe3b2d42a05f1759b8d2f35d75fbb2cd48a61e",
        (("ideas", 1), ("country", 2))),
    "common/ideas/tno_brazil_dummy.txt": (
        "e606d2e608921f22882a40b06b0516ad842e4e892847a35c6eb3094b3f22ff90",
        (("ideas", 11),)),
}


def _parse_source(text, relative, bom):
    if relative in VERIFIED_OUTER_IDEAS_EOF:
        digest = hashlib.sha256(text.encode("utf-8")).hexdigest()
        return parse_idea_file(text[bom:], relative, digest)
    try:
        return parse_script(text[bom:], relative), None
    except ParseError as error:
        audit = _AUDITED_IDEA_EOF.get(relative.lower())
        if (not audit or not str(error).endswith(": unclosed block")
                or hashlib.sha256(text.encode("utf-8")).hexdigest() != audit[0]):
            raise
        tokens = [t for t in TOKEN.finditer(text, bom) if t.lastgroup not in {"space", "comment"}]
        opened = []
        for i, token in enumerate(tokens):
            if token.group() == "{":
                opened.append(i)
            elif token.group() == "}":
                if not opened:
                    raise
                opened.pop()
        if len(opened) != len(audit[1]):
            raise
        for i, (key, line) in zip(opened, audit[1]):
            if (i < 2 or tokens[i-2].group() != key or tokens[i-1].group() != "="
                    or text.count("\n", 0, tokens[i].start()) + 1 != line):
                raise
        tree = parse_script(text[bom:] + "\n}\n" * len(opened), relative)
        if any(n.key != "ideas" or not isinstance(n.value, list) for n in tree):
            raise
        return tree, dict(reason="verified_mod_ideas_eof_closure", appended_closing_braces=len(opened))


def _dynamic_input(raw):
    if _ARRAY_SLOT.fullmatch(raw):
        name, index = raw.lower().split("^")
        return name not in _RESERVED and index not in _RESERVED and index != "num"
    if _VARIABLE.fullmatch(raw) or _PARTY.fullmatch(raw) or _EVENT_VALUE.fullmatch(raw):
        return re.split(r"[:.@]", raw)[-1].lower() not in _RESERVED
    return False


def _key(node):
    return (node.key or "").lower()


def _blocks(entries):
    return (node for node in entries if isinstance(node.value, list))


def _balance_ranges(tree, parents, definitions):
    """Use the id inside range, never the repeated keys 'range' or 'side'."""
    balances = list(_blocks(tree))
    counts = Counter(map(_key, balances))
    for balance in balances:
        if not TOKEN_ID.fullmatch(balance.key or "") or balance.op != "=":
            continue
        if definitions is not None:
            definitions.append(dict(source_type="power_balance_container", source_id=balance.key))
        if counts[_key(balance)] != 1:
            continue
        for owner in _blocks(balance.value):
            # Insertions must follow file order, including neutral ranges after a side.
            candidates = _blocks(owner.value) if _key(owner) == "side" and owner.op == "=" else (owner,)
            for block in candidates:
                if _key(block) != "range" or block.op != "=":
                    continue
                ident = next((n.value for n in block.value if _key(n) == "id" and isinstance(n.value, str)), None)
                source = Entry(ident, block.op, block.value, block.line)
                parents[id(source)] = balance.key
                yield source


def _sources(tree, kind):
    """Use the database structure, never names of known mods or law slots."""
    for outer in _blocks(tree):
        if kind in {"dynamic", "faction_manifest"} or (kind == "status" and _key(outer) in COUNTRY_STATUS):
            yield outer
        elif kind == "trait" and _key(outer) == "leader_traits":
            yield from _blocks(outer.value)
        elif kind == "building" and _key(outer) == "buildings":
            # Include definitions without a country block in duplicate checks.
            yield from _blocks(outer.value)
        elif kind == "idea" and _key(outer) == "ideas":
            for slot in _blocks(outer.value):
                yield from _blocks(slot.value)
        elif kind == "decision":
            yield from _blocks(outer.value)


def _assignments(nodes, tokens, selected, hidden_offsets):
    """Replay the validated tree against the lexer to recover exact offsets.

    Line-based or substring replacements would also match comments, quotes,
    conditions and different objects sharing one line.
    """
    for node in nodes:
        first = next(tokens)
        if node.key is not None:
            next(tokens)  # assignment/comparison operator
            value = next(tokens)
            if _key(node) == "hidden_modifier" and isinstance(node.value, list):
                hidden_offsets[id(node)] = value.end()
            if _key(node) in selected:
                yield node, first.start(), value.group()
        if isinstance(node.value, list):
            yield from _assignments(node.value, tokens, selected, hidden_offsets)
            next(tokens)  # closing brace, including anonymous blocks


def _descendants(nodes):
    for node in nodes:
        yield node
        if isinstance(node.value, list):
            yield from _descendants(node.value)


def _state_gate(nodes):
    for node in nodes:
        key = _key(node)
        if key in _STATE_TRIGGERS:
            return True
        # Stay in the current scope. State tests under capital_scope, FROM,
        # an iterator, or only one alternative of an OR are not sufficient.
        if (key in {"this", "and", "not"} and isinstance(node.value, list)
                and (key != "not" or len(node.value) == 1) and _state_gate(node.value)):
            return True
    return False


def _building_fields(source):
    """Mirror only the building's own national block under its original gates."""
    groups = [n for n in source.value if _key(n) == "country_modifiers"]
    if not groups:
        return None, None, "non_country_building"
    if len(groups) != 1 or not isinstance(groups[0].value, list):
        return None, None, "ambiguous_building_country_block"
    group = groups[0].value
    fields = Counter(map(_key, group))
    if (fields["modifiers"] != 1 or fields["enable_for_controllers"] > 1
            or fields.keys() - {"modifiers", "enable_for_controllers"}
            or any(n.op != "=" or not isinstance(n.value, list) for n in group)):
        return None, None, "ambiguous_building_country_block"
    for node in group:
        if _key(node) == "enable_for_controllers":
            tags = [n.value for n in node.value]
            if (any(n.key is not None or not isinstance(n.value, str)
                    or not re.fullmatch(r"[A-Z][A-Z0-9]{2}", n.value) for n in node.value)
                    or len(set(tags)) != len(tags)):
                return None, None, "ambiguous_building_controllers"
    dlc = [n for n in source.value if _key(n) == "dlc_allowed"]
    if len(dlc) > 1 or any(not isinstance(d.value, list) or any(
            _key(n) != "has_dlc" or n.op != "=" or not isinstance(n.value, str) or not n.value
            for n in d.value) for d in dlc):
        return None, None, "ambiguous_building_dlc"
    direct = next(n.value for n in group if _key(n) == "modifiers")
    if any(not n.key or n.op != "=" or _key(n) in _CONDITIONAL
           or (isinstance(n.value, list) and _key(n) != "hidden_modifier") for n in direct):
        return None, None, "conditional_or_malformed_modifier"
    return direct, source.key, None


def _manifest_fields(source, name):
    # The engine owns the ratio, controller and activation. Only the scale
    # branch gets mirrors, never reversed rewards or progress thresholds.
    fields = {_key(n): n.value for n in source.value}
    if fields.get("is_manifest") != "yes":
        return None, None, "non_manifest_goal"
    progress = fields.get("ratio_progress")
    if (len(fields) != len(source.value) or not isinstance(progress, list)
            or fields.keys() - {"is_manifest", "name", "description", "ratio_progress"}
            or any(n.op != "=" for n in source.value)):
        return None, None, "ambiguous_manifest"
    entries = {_key(n): n.value for n in progress}
    blocks = {"scale", "reversed", "progress_sections", "range"}
    inputs = {"total_amount", "completed_amount", "total_amount_collection", "completed_amount_collection",
              "total_amount_custom_tooltip", "completed_amount_custom_tooltip"}
    direct = entries.get("scale")
    if (len(entries) != len(progress) or not isinstance(direct, list)
            or entries.keys() - blocks - inputs
            or any(n.op != "=" or (_key(n) in blocks) != isinstance(n.value, list) for n in progress)
            or any(k in entries and k + "_collection" in entries for k in ("total_amount", "completed_amount"))):
        return None, None, "ambiguous_manifest_progress"
    if any(not n.key or n.op != "=" or _key(n) in _CONDITIONAL or isinstance(n.value, list) for n in direct):
        return None, None, "conditional_or_malformed_modifier"
    return direct, name, None


def _source_fields(source, kind):
    fields = Counter(map(_key, source.value))
    if not TOKEN_ID.fullmatch(source.key or ""):
        return None, None, "invalid_source_id"
    conditions = fields.keys() & _CONDITIONAL
    if kind == "idea" and fields["do_effect"] == 1:
        # This trigger belongs to the entire idea. Leave it untouched and
        # mirror only the one ordinary modifier block checked below. Both
        # values then follow the engine's own activation and refresh timing.
        gate = next(n for n in source.value if _key(n) == "do_effect")
        if (gate.op == "=" and isinstance(gate.value, list) and gate.value
                and all(n.key and n.op for n in gate.value)):
            conditions.remove("do_effect")
    if "" in fields or conditions:
        return None, None, "conditional_or_malformed_source"
    if kind == "decision" and fields.keys() & DECISION_TARGET_FIELDS:
        return None, None, "targeted_decision"
    if kind == "status" and any(isinstance(n.value, list) and _key(n) != "hidden_modifier"
                                for n in source.value):
        return None, None, "conditional_status"
    if kind != "dynamic" and "enable" in fields:
        return None, None, "conditional_source"
    if kind == "building":
        return _building_fields(source)
    if kind == "dynamic":
        # An enable block gates the entire dynamic modifier, including the
        # mirror. Never evaluate or instrument assignments inside the trigger.
        if fields["enable"] > 1 or any(_key(n) == "enable" and not isinstance(n.value, list)
                                       for n in source.value):
            return None, None, "ambiguous_enable"
        # The stock documentation says attacker_modifier also applies in a
        # battle to participants outside the state. A national mirror cannot
        # disambiguate that combat component.
        attackers = [n for n in source.value if _key(n) == "attacker_modifier"]
        if len(attackers) > 1 or any(n.op != "=" or n.value not in ("yes", "no") for n in attackers):
            return None, None, "ambiguous_attacker_modifier"
        if attackers and attackers[0].value == "yes":
            return None, None, "combat_attacker_modifier"
        if any(_key(n) in {"enable", "remove_trigger"} and isinstance(n.value, list)
               and _state_gate(n.value) for n in source.value):
            return None, None, "state_scope_dynamic"
    name = next((n.value for n in source.value if _key(n) == "name"), source.key)
    if fields["name"] > 1 or not isinstance(name, str) or not TOKEN_ID.fullmatch(name):
        return None, None, "ambiguous_name"
    if kind == "faction_manifest":
        return _manifest_fields(source, name)
    direct = source.value
    if kind == "power_balance":
        # Do not infer active sides, ranges or boundary rounding. The original
        # engine-owned modifier gives the contribution, never on_activate.
        if (any(fields[k] != 1 for k in ("id", "min", "max", "modifier"))
                or fields.keys() - {"id", "min", "max", "modifier", "on_activate", "on_deactivate"}
                or any(n.op != "=" for n in source.value)
                or any(not isinstance(n.value, str) or not NUMERIC.fullmatch(n.value)
                       for n in source.value if _key(n) in ("min", "max"))):
            return None, None, "ambiguous_power_balance_range"
    if kind in {"idea", "decision", "power_balance"}:
        blocks = [n for n in source.value if _key(n) == "modifier"]
        if len(blocks) != 1 or not isinstance(blocks[0].value, list):
            return None, None, "ambiguous_modifier_block"
        direct = blocks[0].value
        if kind == "power_balance" and any(isinstance(n.value, list) and _key(n) != "hidden_modifier" for n in direct):
            return None, None, "conditional_or_malformed_modifier"
        if any(not n.key or _key(n) in _CONDITIONAL for n in direct):
            return None, None, "conditional_or_malformed_modifier"
    return direct, name, None


def _mirror(kind, source_id, key):
    # Deliberately independent of value, path, formatting and file order.
    identity = "\0".join((kind, source_id.lower(), key.lower()))
    return "nbv_trace_" + hashlib.sha256(identity.encode("ascii")).hexdigest()[:20]


def instrument_file(relative: str, text: str, keys: set[str], *,
                    exclude_mirrors: set[str] | None = None,
                    definitions: list[dict] | None = None) -> tuple[str, list[dict], list[dict]]:
    """Apply a single source file immediately, without a cross-file budget."""
    plan, rows, issues = plan_file(relative, text, keys, exclude_mirrors=exclude_mirrors,
                                   definitions=definitions)
    return render_plan(text, plan), rows, issues


def plan_file(relative: str, text: str, keys: set[str], *,
              exclude_mirrors: set[str] | None = None,
              definitions: list[dict] | None = None):
    """Keep validated insertion offsets until cross-file selection is complete.

    A plan contains no parser tree or original source text. The caller must
    verify that the input bytes are unchanged before applying it.
    """
    relative = relative.replace("\\", "/")
    parts = relative.lower().split("/")
    folder = "/".join(parts[1:-1])
    if (parts[0] != "common" or folder not in _KINDS or not parts[-1].endswith(".txt")):
        return None, [], [dict(file=relative, reason="unsupported_path")]
    kind = _KINDS[folder]
    if kind == "power_balance" and parts[-1] == "_test.txt":
        return None, [], [dict(file=relative, reason="unsupported_path")]
    selected = {key.lower(): key for key in sorted(keys)}
    if (len(selected) != len(keys) or
            any(not TOKEN_ID.fullmatch(k) or k.lower().startswith("nbv_trace_") for k in keys)):
        return None, [], [dict(file=relative, reason="invalid_or_ambiguous_target_keys")]
    may_match = True
    if len(selected) <= 8:
        lower = text.lower()
        may_match = any(k in lower for k in selected)
        if not may_match and definitions is None:
            return None, [], []
    bom = int(text.startswith("\ufeff"))
    try:
        tree, recovery = _parse_source(text, relative, bom)
        parents = {}
        sources = list(_balance_ranges(tree, parents, definitions) if kind == "power_balance" else _sources(tree, kind))
        if definitions is not None:
            definitions.extend(dict(source_type=kind, source_id=obj.key) for obj in sources if obj.key)
        if not may_match:
            return None, [], []
        # Token replay needs the same synthetic closing brace as the parsed
        # tree. Return original bytes on every no-op, including budget pruning.
        replay = text + "\n}\n" * recovery["appended_closing_braces"] if recovery else text
        tokens = (t for t in TOKEN.finditer(replay, bom) if t.lastgroup not in {"space", "comment"})
        hidden_offsets = {}
        targets = {id(n): (n, pos, raw) for n, pos, raw in _assignments(tree, tokens, selected, hidden_offsets)}
    except (ParseError, RecursionError) as exc:
        return None, [], [dict(file=relative, reason="parse_error", detail=str(exc))]
    if not targets:
        return None, [], []

    laws = set()
    if kind == "idea":
        for outer in _blocks(tree):
            for slot in _blocks(outer.value):
                if any(_key(n) == "law" and n.value == "yes" for n in slot.value):
                    laws.update(id(obj) for obj in _blocks(slot.value))
    counts = Counter(map(_key, sources))
    constants = Counter(n.key for n in tree if (n.key or "").startswith("@"))
    literals = {n.key for n in tree if constants[n.key] == 1 and n.op == "="
                and isinstance(n.value, str) and NUMERIC.fullmatch(n.value)}
    edits, diagnostics = [], []
    for source in sources:
        if kind == "building":
            # A building's own repair_speed_factor is not a national effect.
            for attribute in source.value:
                targets.pop(id(attribute), None)
        direct, name, reason = _source_fields(source, kind)
        if counts[_key(source)] != 1:
            reason = "duplicate_source_id"
        if reason:
            before = len(targets)
            for n in _descendants(source.value):
                targets.pop(id(n), None)
            if len(targets) != before:
                diagnostics.append(dict(file=relative, line=source.line, source_type=kind,
                                        source_id=source.key, reason=reason))
            continue
        fields = Counter(map(_key, direct))
        hidden = [n for n in direct if _key(n) == "hidden_modifier"] if kind != "dynamic" else []
        ambiguous = len(hidden) > 1 or any(
            not isinstance(h.value, list) or any(not n.key or n.op != "=" or isinstance(n.value, list)
                                                 or _key(n) in _CONDITIONAL for n in h.value) for h in hidden)
        if hidden and not ambiguous:
            # A single, flat hidden_modifier is still part of this source's
            # country modifier. Keep its mirrors in the very same block.
            fields.update(map(_key, hidden[0].value))
            direct = direct + hidden[0].value
        group = []
        for node in direct:
            if id(node) not in targets:
                continue
            _, pos, raw = targets.pop(id(node))
            key = selected[_key(node)]
            mirror = _mirror(kind, source.key, key)
            row = dict(file=relative, line=node.line, source_type=kind, source_id=source.key,
                       key=key, mirror=mirror, name_loc_key=name, value=raw)
            if recovery:
                row["source_recovery"] = recovery["reason"]
            if kind == "power_balance":
                row["power_balance_id"] = parents[id(source)]
            if id(source) in laws:
                row["law"] = True
            reason = None
            if ambiguous:
                reason = "ambiguous_hidden_modifier"
            elif fields[_key(node)] != 1:
                reason = "duplicate_modifier_key"
            elif mirror in fields:
                reason = "existing_mirror"
            elif exclude_mirrors and mirror in exclude_mirrors:
                reason = "excluded_mirror"
            elif node.op != "=" or not isinstance(node.value, str) or raw != node.value:
                reason = "unsupported_assignment"
            elif not (NUMERIC.fullmatch(raw) or raw in literals or
                      (kind == "dynamic" and _dynamic_input(raw))):
                reason = "unsupported_value"
            if reason:
                diagnostics.append(dict(row, reason=reason))
            else:
                group.append((pos, row))
        if not group:
            continue
        if kind == "dynamic":
            edits.extend((pos, [(pos, row)], "flat") for pos, row in group)
        else:
            pos = hidden_offsets[id(hidden[0])] if hidden else group[0][0]
            edits.append((pos, group, "append" if hidden else "hidden"))
    for node, _, _ in targets.values():
        if kind == "status":
            # Other static contexts are deliberately outside this scanner.
            continue
        diagnostics.append(dict(file=relative, line=node.line, key=node.key,
                                reason="outside_supported_direct_modifier"))
    if not edits:
        return None, [], diagnostics

    rows = [row for _, group, _ in edits for _, row in group]
    return (edits, replay[len(text):]), rows, diagnostics


def render_plan(text, plan, keep=None):
    """Insert only retained values. Even a repaired file stays untouched on a no-op."""
    if not plan:
        return text
    edits, suffix = plan
    # Insert before the original assignment so trailing comments stay with it.
    pieces, cursor = [], 0
    newline = "\r\n" if "\r\n" in text else "\n"
    for pos, group, mode in edits:
        if keep is not None:
            group = [(offset, row) for offset, row in group if row["mirror"] in keep]
            if not group:
                continue
            if mode == "hidden":
                pos = group[0][0]
        # The previous insertion always begins with a nonblank key, so the
        # search can be bounded even on generated files with very long lines.
        start = text.rfind("\n", cursor, pos) + 1 or cursor
        indent = text[start:pos]
        separator = newline + indent if not indent.strip() else " "
        values = " ".join(f"{row['mirror']} = {row['value']}" for _, row in group)
        if mode == "hidden":
            values = "hidden_modifier = { " + values + " }"
        elif mode == "append":
            values = " " + values
            separator = "" if text[pos:pos+1].isspace() else " "
        pieces.extend((text[cursor:pos], values, separator))
        cursor = pos
    if not pieces:
        return text
    pieces.extend((text[cursor:], suffix))
    return "".join(pieces)
