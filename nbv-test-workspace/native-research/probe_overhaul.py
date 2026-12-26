"""One-shot checks for the isolated playset. Never part of the player mod.

Inspect the registry created by the actual game. Missing vanilla definitions
and untranslated, dynamically generated names are distinct from empty slots.
The caller separately verifies the program, playset, DLC list and fresh logs.
"""
import re
from uuid import uuid4

import build_current
import catalog_labels
from catalog_ui import SLOTS
from live_image import require
from probe import put

COUNTRIES = {1521695605: "GER", 1826643372: "EQS", 2438003901: "USA", 3297046215: "TUS"}
PAGES = 110


def prepare(root, item, *, standalone=False):
    tag = COUNTRIES[item]
    marker = "NBX_SCAN_" + uuid4().hex
    root.mkdir(parents=True, exist_ok=False)
    descriptor = 'name="NBV catalogue audit only"\nversion="1.0"\nsupported_version="1.20.2.*"\n'
    if not standalone:
        descriptor += f'dependencies={{ "{build_current.OVERHAULS[item]}" }}\n'
    put(root / "descriptor.mod", descriptor)
    put(root / "common/on_actions/nbx_scan.txt", "on_actions = { on_startup = { effect = { "
        + tag + " = { country_event = { id = nbxscan.1 } } } } }\n")
    rows, _ = build_current.make_payload()
    steps = ['add_namespace = nbxscan', 'country_event = { id = nbxscan.1 hidden = yes',
             'is_triggered_only = yes immediate = {', f'log = "{marker} BEGIN"']
    for row in rows:
        key = row["key"]
        steps.append(f'log = "NBX METRIC {key} <[?ROOT.NBVStat_{key}]> METRICEND"')
    steps += ['set_variable = { nbx_kind = 0 }']
    for page in range(PAGES):
        steps += [f'set_variable = {{ nbx_page = {page} }}',
                  f'log = "NBX SCAN {page} [?ROOT.NBVXBookX] SCANEND"']
        for slot in range(SLOTS):
            steps.append(f'log = "NBX LABEL {page} {slot} <[?ROOT.NBVXCode{slot}]> '
                         f'<[?ROOT.NBVXName{slot}]> LABELEND"')
    steps += ['set_variable = { nbx_page = 0 }', f'log = "{marker} END"', '} }']
    put(root / "events/nbx_scan.txt", "\n".join(steps) + "\n")
    return marker


def inspect(log, marker, keys, *, pages=PAGES):
    require(re.fullmatch(r"NBX_SCAN_[0-9a-f]{32}", marker) and log.count(marker) == 2,
            "Missing or repeated one-shot scan")
    start, end = marker + " BEGIN", marker + " END"
    require(start in log and end in log and log.index(start) < log.index(end), "Incomplete scan")
    log = log.split(start, 1)[1].split(end, 1)[0]
    fixed = re.findall(r"NBX METRIC (\w+) <([^<>\n]*)> METRICEND", log)
    require([k for k, _ in fixed] == keys and all(v == "?" or re.fullmatch(r"1 / [1-9]\d*", v)
                                                for _, v in fixed), "Invalid fixed query results")
    books = re.findall(r"NBX SCAN (\d+) (\d+) / (\d+) SCANEND", log)
    require(len(books) == pages, "Missing catalogue pages")
    count = int(books[0][2])
    require(0 < count < pages and books == [(str(n), str(1 + n % count), str(count))
                                             for n in range(pages)], "Review page count or wraparound")
    # Equestria's army limit descriptions contain literal comparisons like <15.
    rows = re.findall(r"NBX LABEL (\d+) (\d+) <(\w*)> <([^\r\n]*?)> LABELEND", log)
    require(len(rows) == pages * SLOTS, "Missing or multiline catalogue label")
    labels = {}
    for i, (p, s, key, name) in enumerate(rows):
        require(divmod(i, SLOTS) == (int(p), int(s)), "Out-of-order catalogue slots")
        if i >= count * SLOTS:
            require((key, name) == rows[i % (count * SLOTS)][2:], "Inconsistent wraparound")
        elif key:
            require(i == len(labels) and key not in labels, "Duplicate key or gap")
            labels[key] = name
        else:
            require(not name, "Stale name in an empty slot")
    require((len(labels) + SLOTS - 1) // SLOTS == count, "Wrong list size")
    return dict(fixed=len(fixed), missing=[k for k, v in fixed if v == "?"], rows=len(labels),
                pages=count, wrap=pages-count, blank=[k for k, v in labels.items() if not v.strip()],
                raw=[k for k, v in labels.items() if v.strip() == k or v.startswith(("nbw_", "nbf_"))],
                unresolved=[k for k, v in labels.items() if re.search(r"\$[^$]+\$|\[\?[^]]+\]", v)],
                markup=[k for k, v in labels.items() if catalog_labels.unsafe_title(v)]), labels
