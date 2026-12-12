"""Read direct national technology bonuses without rewriting technology files."""
from collections import Counter
import hashlib
import re

from build_source_bindings import TOKEN_ID, number
from trace_instrument import _assignments
from validate_mod import ParseError, TOKEN, parse_script


_ID = re.compile(r"[A-Za-z_][A-Za-z_0-9]*")
_PATH = re.compile(r"common/technologies/[^/:\\]+\.txt", re.I)
_CONDITIONAL = {"if", "else", "else_if", "limit", "trigger", "enable", "do_effect",
                "conditional_modifier", "scale", "levels"}
_META = {"research_cost", "start_year", "name", "xp_research_type", "xp_boost_cost",
         "xp_research_bonus", "show_effect_as_desc", "show_equipment_icon"}


def _row(info, source, name, entry, key):
    tech = source.key
    identity = (tech.lower() + "\0" + key.lower()).encode("ascii")
    # This identifier indexes localisation only. It is never an engine modifier.
    mirror = "nbvt_tech_" + hashlib.sha256(identity).hexdigest()[:20]
    activation = (f"AND = {{ has_tech = {tech} "
                  f"is_in_array = {{ array = researched_techs value = token:{tech} }} }}")
    return dict(file=info["relative"], line=entry.line, source_type="technology",
                source_id=tech, name_loc_key=name, key=key, value=entry.value,
                mirror=mirror, activation=activation, layer=info["layer"], owner=info["name"],
                workshop_id=info.get("workshop_id"), new_file=not info.get("vanilla_relative"))


def collect_technologies(files, owners, keys, diagnostics):
    """Return only unique, literal national assignments in technologies/ID.

    Count definitions even in files with no matching modifier. A technology
    with the same ID elsewhere could otherwise inherit the wrong bonus.
    """
    selected = {k.lower(): k for k in keys if _ID.fullmatch(k)}
    if len(selected) != len(keys):
        diagnostics.append(dict(source_type="technology", reason="invalid_or_ambiguous_target_keys"))
        return []
    for name in _META:
        selected.pop(name, None)
    if not selected:
        return []

    counts, suspect, candidates = Counter(), set(), []
    paths = Counter(rel.casefold() for rel in files if _PATH.fullmatch(rel))
    for rel, path in sorted(files.items()):
        if not _PATH.fullmatch(rel):
            continue
        info = owners[rel]
        filename = info["relative"]
        raw = path.read_bytes()
        if info.get("sha256") and hashlib.sha256(raw).hexdigest() != info["sha256"]:
            raise ValueError(f"Technology input changed during scan: {filename}")
        try:
            text = raw.decode("utf-8-sig")
            tree = parse_script(text, filename)
            tokens = (t for t in TOKEN.finditer(text) if t.lastgroup not in {"space", "comment"})
            literals = {id(n): value for n, pos, value in _assignments(tree, tokens, selected, {})
                        if text[pos] != '"'}
        except (UnicodeError, ParseError, RecursionError) as exc:
            # Never salvage assignments. Conservatively quarantine possible
            # duplicate IDs across files when one cannot be fully parsed.
            suspect.update(x.decode("ascii").lower() for x in
                           re.findall(rb'"?([a-zA-Z_][a-zA-Z0-9_]*)"?\s*=\s*\{', raw))
            diagnostics.append(dict(file=filename, reason="technology_parse_error", detail=str(exc)))
            continue
        sources = [s for root in tree if root.key == "technologies" and isinstance(root.value, list)
                   for s in root.value if s.key and not s.key.startswith("@")]
        counts.update(s.key.lower() for s in sources)
        if info.get("ambiguous_layer") or filename.casefold() != rel.casefold() or paths[rel.casefold()] != 1:
            diagnostics.append(dict(file=filename, reason="ambiguous_technology_file"))
            continue
        for source in sources:
            location = dict(file=filename, line=source.line, source_type="technology", source_id=source.key)
            if not _ID.fullmatch(source.key) or not isinstance(source.value, list):
                diagnostics.append(dict(location, reason="invalid_technology_definition"))
                continue
            fields = Counter((n.key or "").lower() for n in source.value)
            if "" in fields or fields.keys() & _CONDITIONAL:
                diagnostics.append(dict(location, reason="conditional_or_malformed_technology"))
                continue
            names = [n for n in source.value if n.key.lower() == "name"]
            if names and (len(names) != 1 or names[0].op != "=" or not isinstance(names[0].value, str)
                          or not TOKEN_ID.fullmatch(names[0].value)):
                diagnostics.append(dict(location, reason="ambiguous_technology_name"))
                continue
            name = names[0].value if names else source.key
            # Never descend into equipment, units, unlock effects or filters.
            for entry in source.value:
                key = selected.get(entry.key.lower())
                if not key:
                    continue
                value = number(entry.value)
                if fields[entry.key.lower()] != 1:
                    reason = "duplicate_modifier_key"
                elif entry.op != "=" or value is None or literals.get(id(entry)) != entry.value:
                    reason = "nonliteral_technology_modifier"
                elif not value:
                    continue
                elif not -8 <= value.adjusted() <= 8:
                    # Avoid displaying a nonzero as zero or expanding extreme
                    # scientific notation into a very long localisation.
                    reason = "unsupported_technology_magnitude"
                else:
                    candidates.append(_row(info, source, name, entry, key))
                    continue
                diagnostics.append(dict(location, line=entry.line, key=key, reason=reason))
    rows = []
    for row in candidates:
        token = row["source_id"].lower()
        if counts[token] != 1 or token in suspect:
            diagnostics.append(dict(row, reason="duplicate_or_unverifiable_technology"))
        else:
            rows.append(row)
    return rows
