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
from validate_mod import ParseError, TOKEN, parse_script


_KINDS = {"ideas": "idea", "country_leader": "trait", "modifiers": "status",
          "dynamic_modifiers": "dynamic", "decisions": "decision"}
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
_VARIABLE = re.compile(r"(?:(?:ROOT|global|[A-Z]{3})\.)?[A-Za-z_][A-Za-z_0-9]*")
# An indexed dynamic modifier can use a literal slot of a local array. Copy
# that exact operand next to the original, without interpreting its value.
_ARRAY_SLOT = re.compile(r"[A-Za-z_][A-Za-z_0-9]*\^(?:0|[1-9][0-9]*)")
_CONDITIONAL = {"if", "else_if", "else", "trigger", "conditional_modifier",
                "do_effect", "scale", "limit"}


def _key(node):
    return (node.key or "").lower()


def _blocks(entries):
    return (node for node in entries if isinstance(node.value, list))


def _sources(tree, kind):
    """Use the database structure, never names of known mods or law slots."""
    for outer in _blocks(tree):
        if kind == "dynamic" or (kind == "status" and _key(outer) in COUNTRY_STATUS):
            yield outer
        elif kind == "trait" and _key(outer) == "leader_traits":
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


def _source_fields(source, kind):
    fields = Counter(map(_key, source.value))
    if not TOKEN_ID.fullmatch(source.key or ""):
        return None, None, "invalid_source_id"
    if "" in fields or fields.keys() & _CONDITIONAL:
        return None, None, "conditional_or_malformed_source"
    if kind == "decision" and fields.keys() & DECISION_TARGET_FIELDS:
        return None, None, "targeted_decision"
    if kind == "status" and any(isinstance(n.value, list) and _key(n) != "hidden_modifier"
                                for n in source.value):
        return None, None, "conditional_status"
    if kind != "dynamic" and "enable" in fields:
        return None, None, "conditional_source"
    if kind == "dynamic":
        # An enable block gates the entire dynamic modifier, including the
        # mirror. Never evaluate or instrument assignments inside the trigger.
        if fields["enable"] > 1 or any(_key(n) == "enable" and not isinstance(n.value, list)
                                       for n in source.value):
            return None, None, "ambiguous_enable"
    name = next((n.value for n in source.value if _key(n) == "name"), source.key)
    if fields["name"] > 1 or not isinstance(name, str) or not TOKEN_ID.fullmatch(name):
        return None, None, "ambiguous_name"
    direct = source.value
    if kind in {"idea", "decision"}:
        blocks = [n for n in source.value if _key(n) == "modifier"]
        if len(blocks) != 1 or not isinstance(blocks[0].value, list):
            return None, None, "ambiguous_modifier_block"
        direct = blocks[0].value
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
    """Return patched text, accepted rows and diagnostics, with original line numbers.

    The caller may repeat this function on *original* text with exclude_mirrors
    after detecting cross-file conflicts or applying a generation budget.
    On the first pass, supply definitions to collect every named object once
    per definition, even if the object has no eligible modifier.
    """
    relative = relative.replace("\\", "/")
    parts = relative.lower().split("/")
    if (len(parts) != 3 or parts[0] != "common" or parts[1] not in _KINDS
            or not parts[2].endswith(".txt")):
        return text, [], [dict(file=relative, reason="unsupported_path")]
    kind = _KINDS[parts[1]]
    selected = {key.lower(): key for key in sorted(keys)}
    if (len(selected) != len(keys) or
            any(not TOKEN_ID.fullmatch(k) or k.lower().startswith("nbv_trace_") for k in keys)):
        return text, [], [dict(file=relative, reason="invalid_or_ambiguous_target_keys")]
    may_match = True
    if len(selected) <= 8:
        lower = text.lower()
        may_match = any(k in lower for k in selected)
        if not may_match and definitions is None:
            return text, [], []
    bom = int(text.startswith("\ufeff"))
    recovery = None
    try:
        if relative in VERIFIED_OUTER_IDEAS_EOF:
            # Match the exact bytes, including any BOM/CRLF. The existing
            # audited parser also requires exactly one unclosed outer wrapper.
            digest = hashlib.sha256(text.encode("utf-8")).hexdigest()
            tree, recovery = parse_idea_file(text[bom:], relative, digest)
        else:
            tree = parse_script(text[bom:], relative)
        sources = list(_sources(tree, kind))
        if definitions is not None:
            definitions.extend(dict(source_type=kind, source_id=obj.key) for obj in sources if obj.key)
        if not may_match:
            return text, [], []
        # Token replay needs the same synthetic closing brace as the parsed
        # tree. Return original bytes on every no-op, including budget pruning.
        replay = text + "\n}\n" if recovery else text
        tokens = (t for t in TOKEN.finditer(replay, bom) if t.lastgroup not in {"space", "comment"})
        hidden_offsets = {}
        targets = {id(n): (n, pos, raw) for n, pos, raw in _assignments(tree, tokens, selected, hidden_offsets)}
    except (ParseError, RecursionError) as exc:
        return text, [], [dict(file=relative, reason="parse_error", detail=str(exc))]
    if not targets:
        return text, [], []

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
                      (kind == "dynamic" and (_VARIABLE.fullmatch(raw) or _ARRAY_SLOT.fullmatch(raw))
                       and raw.partition("^")[0].lower() not in {"yes", "no", "true", "false"})):
                reason = "unsupported_value"
            if reason:
                diagnostics.append(dict(row, reason=reason))
            else:
                group.append((pos, row))
        if not group:
            continue
        if kind == "dynamic":
            edits.extend((pos, [row], "flat") for pos, row in group)
        else:
            pos = hidden_offsets[id(hidden[0])] if hidden else group[0][0]
            edits.append((pos, [row for _, row in group], "append" if hidden else "hidden"))
    for node, _, _ in targets.values():
        if kind == "status":
            # Other static contexts are deliberately outside this scanner.
            continue
        diagnostics.append(dict(file=relative, line=node.line, key=node.key,
                                reason="outside_supported_direct_modifier"))
    if not edits:
        return text, [], diagnostics

    # Insert before the original assignment so trailing comments stay with it.
    pieces, rows, cursor = [], [], 0
    newline = "\r\n" if "\r\n" in text else "\n"
    for pos, group, mode in edits:
        # The previous insertion always begins with a nonblank key, so the
        # search can be bounded even on generated files with very long lines.
        start = text.rfind("\n", cursor, pos) + 1 or cursor
        indent = text[start:pos]
        separator = newline + indent if not indent.strip() else " "
        values = " ".join(f"{row['mirror']} = {row['value']}" for row in group)
        if mode == "hidden":
            values = "hidden_modifier = { " + values + " }"
        elif mode == "append":
            values = " " + values
            separator = "" if text[pos:pos+1].isspace() else " "
        pieces.extend((text[cursor:pos], values, separator))
        rows.extend(group)
        cursor = pos
    pieces.append(replay[cursor:])
    return "".join(pieces), rows, diagnostics
