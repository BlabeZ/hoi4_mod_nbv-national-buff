"""Fill missing fields of the stock 00_graphics.lua table without running Lua."""
from __future__ import annotations

from dataclasses import dataclass
import re


# Only the stock table and its fixed export loop are recognised. Long comments
# must close: never reinterpret an unsupported long bracket as a line comment.
_TOKEN = re.compile(
    r'(\s+|--\[\[.*?\]\]|--(?!\[=*\[)[^\r\n]*)|'
    r'"[^"\\\r\n]*"|[a-zA-Z_]\w*|-?\d+(?:\.\d+)?|[{},;=/*()[\]]', re.S | re.ASCII)
_NUMBER = re.compile(r'-?\d{1,20}(?:\.\d{1,20})?')
_EXPORT = 'for k , v in pairs ( NDefines_Graphics ) do NDefines [ k ] = v end'.split()
_PALETTE = ('NGraphics', 'BORDER_COLOR_CUSTOM_HIGHLIGHTS')


@dataclass(frozen=True)
class _Value:
    tokens: tuple[str, ...]
    start: int
    end: int


def _parse(source):
    if '\x00' in source:
        raise ValueError
    matches = []
    pos = int(source.startswith('\ufeff'))
    while pos < len(source):
        token = _TOKEN.match(source, pos)
        if token is None:
            raise ValueError
        pos = token.end()
        if not token[1]:
            matches.append(token)
    tokens = [m[0] for m in matches]
    i = 0

    def take(expected=None):
        nonlocal i
        value = tokens[i]
        if expected is not None and value != expected:
            raise ValueError
        i += 1
        return value

    def separator():
        if tokens[i] != '}':
            if take() not in (',', ';'):
                raise ValueError

    def literal(depth=0):
        token = take()
        if token == '{' and depth < 2:
            while tokens[i] != '}':
                literal(depth + 1)
                separator()
            take('}')
        elif _NUMBER.fullmatch(token):
            # Stock colours use ratios such as 140.0/255, and one duration
            # uses 365*5. Preserve these verbatim, never evaluate expressions.
            if tokens[i] in ('/', '*'):
                operator, operand = take(), take()
                if not _NUMBER.fullmatch(operand) or (operator == '/' and not operand.strip('-0.')):
                    raise ValueError
        elif token not in ('true', 'false') and not token.startswith('"'):
            raise ValueError

    take('NDefines_Graphics')
    take('=')
    take('{')
    sections, fields = {}, {}
    while tokens[i] != '}':
        section = take()
        if not re.fullmatch(r'N[A-Za-z0-9_]+', section) or section in sections:
            raise ValueError
        take('=')
        take('{')
        sections[section] = matches[i - 1].end()
        while tokens[i] != '}':
            key = take()
            if not re.fullmatch(r'[A-Z][A-Z_0-9]*', key):
                raise ValueError
            take('=')
            start = i
            literal()
            value = _Value(tuple(tokens[start:i]), matches[start].start(), matches[i - 1].end())
            # Vanilla itself repeats two numeric priorities with the same value.
            old = fields.setdefault((section, key), value)
            if old.tokens != value.tokens or (old is not value and value.tokens[0] == '{'):
                raise ValueError
            separator()
        take('}')
        separator()
    take('}')
    if tokens[i:] != _EXPORT:
        raise ValueError
    return sections, fields


def _colors(fields):
    palette = fields.get(_PALETTE)
    if not palette or palette.tokens[0] != '{':
        return ()
    values = tuple(t for t in palette.tokens[1:-1] if t not in (',', ';'))
    return values if len(values) % 4 == 0 and all(map(_NUMBER.fullmatch, values)) else ()


def _index(value):
    if len(value.tokens) != 1 or not value.tokens[0].isdigit():
        raise ValueError
    return int(value.tokens[0])


def _merge(base, mod, notes):
    _, original = _parse(base)
    sections, current = _parse(mod)
    missing = {k: v for k, v in original.items() if k not in current and k[0] in sections}
    newline = '\r\n' if '\r\n' in mod else '\n'
    edits = []
    # A new border colour index must have a matching RGBA entry. Only append
    # to an exact stock prefix. Never replace old colours or reassign indices.
    indices = [k for k in missing if k[0] == 'NMapMode' and '_COLOR_INDEX' in k[1]]
    if indices:
        stock = _colors(original)
        colors = stock if _PALETTE in missing else _colors(current)
        if (colors and len(colors) < len(stock) and stock[:len(colors)] == colors
                and any(len(colors) // 4 <= _index(missing[k]) < len(stock) // 4 for k in indices)
                and all(k in original and original[k].tokens == v.tokens and _index(v) < len(colors) // 4
                        for k, v in current.items() if k[0] == 'NMapMode' and '_COLOR_INDEX' in k[1])):
            palette = current[_PALETTE]
            suffix = [', '.join(stock[n:n+4]) + ',' for n in range(len(colors), len(stock), 4)]
            insert = '' if palette.tokens[-2] in (',', ';') else ','
            insert += ''.join(newline + '\t\t' + line for line in suffix) + newline + '\t'
            edits.append((palette.end - 1, insert))
            notes.append(dict(reason='graphics_palette_extended', before=len(colors)//4, after=len(stock)//4))
            colors = stock
        for key in indices:
            if _index(missing[key]) >= min(len(colors), len(stock)) // 4:
                del missing[key]
                notes.append(dict(reason='graphics_index_skipped', key=key[1]))

    for section, pos in sections.items():
        lines = [newline + '\t' + key + ' = ' + base[v.start:v.end] + ','
                 for (group, key), v in missing.items() if group == section]
        if lines:
            edits.append((pos, ''.join(lines)))
    for pos, text in sorted(edits, reverse=True):
        mod = mod[:pos] + text + mod[pos:]
    if edits:
        _, merged = _parse(mod)
        expected = {k: v.tokens for k, v in (current | missing).items()}
        if any(n['reason'] == 'graphics_palette_extended' for n in notes):
            if _colors(merged) != _colors(original):
                raise ValueError
            expected[_PALETTE] = merged[_PALETTE].tokens
        if expected != {k: v.tokens for k, v in merged.items()}:
            raise ValueError
    return mod, len(missing)


def merge_missing(vanilla: bytes, mod: bytes, *, diagnostics=None) -> tuple[bytes, int]:
    """Return only an in-memory overlay. Unsupported syntax leaves the input intact."""
    notes = []
    try:
        text, count = _merge(vanilla.decode('utf-8'), mod.decode('utf-8'), notes)
    except (IndexError, ValueError):
        if diagnostics is not None:
            diagnostics.append(dict(reason='graphics_unsupported'))
        return mod, 0
    if diagnostics is not None:
        diagnostics.extend(notes)
    return (text.encode('utf-8'), count) if count else (mod, 0)
