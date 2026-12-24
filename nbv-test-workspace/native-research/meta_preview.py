"""Check the event-option -> meta_effect preview path on the pinned local build."""
import argparse
from functools import cache
import hashlib
import json
from pathlib import Path

from engine import BUILD, Image, require


def inspect_preview(game):
    im = Image(game / "hoi4.exe")
    require(hashlib.sha256(im.b).hexdigest() == BUILD, "unsupported build")
    tables = {}
    for label, rva in [("CEffect", 0x285e230), ("CMetaEffect", 0x2800c00),
                       ("CEffectTooltipEffect", 0x2a3ee48), ("CHiddenEffect", 0x2a3ed78),
                       ("CAddIdeasEffect", 0x27f04c8)]:
        require(im.typename(rva) == f".?AV{label}@@", f"unexpected table {rva:#x}")
        tables[label] = {"rva": hex(rva), **{str(i): hex(im.ptr(rva+8*i))
                                             for i in (7, 8, 12, 13)}}

    @cache
    def code(fn):
        return {pc: " ".join(s.split()) for pc, s in im.disasm(fn)}

    def at(pc):
        return code(im.owner(pc) or pc)[pc]

    def ref(pc):
        return int(at(pc).split("# ")[1], 16)-im.base

    def confirm_call(pc, callee):
        require(at(pc) == f"call {im.base+callee:#x}", f"unexpected target at {pc:#x}")

    literals = {pc: im.string(ref(pc)) for pc in (0x12cd9e6, 0x1213c62, 0x1213cbb, 0x3749c6)}
    require(list(literals.values()) == ["event_option_background", "geteffectdesc",
                                        "Invalid event option index", "meta_effect"], "wrong path")
    require(im.typename(ref(0x1213025)) == ".?AVCEventOption@@", "not option ctor")
    require(ref(0x585a3c) == 0x285e230, "not base effect ctor")
    confirm_call(0x1213043, 0x585a20)
    confirm_call(0x12cda3a, 0x1213c30)
    confirm_call(0x1213d00, 0x15dcba0)
    for site in (0x15dcbbb, 0x587cf6):
        require(at(site) == "call QWORD PTR [rax+0x40]", "unexpected preview dispatch")
    require(at(0x587bf7) == "call QWORD PTR [rax+0x38]", "unexpected leaf dispatch")
    require(at(0x58666d) == "call QWORD PTR [rax+0x68]", "unexpected execute dispatch")
    require(tables["CMetaEffect"]["8"] == "0x385300" and
            tables["CMetaEffect"]["13"] == "0x374940", "review meta slots")
    require(tables["CEffectTooltipEffect"]["8"] == tables["CEffect"]["8"] and
            at(int(tables["CEffectTooltipEffect"]["13"], 16)).startswith("ret"), "check tooltip")
    for site in (0x385328, 0x37495d):
        confirm_call(site, 0x585a20)
    for site in (0x385353, 0x374988):
        confirm_call(site, 0x14c4340)
    confirm_call(0x38539f, int(tables["CEffect"]["8"], 16))
    confirm_call(0x374aa5, int(tables["CEffect"]["12"], 16))
    confirm_call(0x143b0e4, int(tables["CEffect"]["8"], 16))
    require(im.owner(0x143b0e4) == int(tables["CHiddenEffect"]["8"], 16), "check hidden preview")
    require("call 0x140586430" not in code(0x385300).values(), "preview calls execution wrapper")

    # Retain instruction samples sufficient to check scope, option index and temp object identity.
    samples = {
        "option_ctor": [0x1213025, 0x121303c, 0x1213043, 0x121307c, 0x585a3c, 0x585a43],
        "option_background": [0x12cd9e6, 0x12cd9f0, 0x12cd9fc, 0x12cda27, 0x12cda2e,
                              0x12cda3a, 0x1213c62, 0x1213c76, 0x1213cbb, 0x1213cef,
                              0x1213cfc, 0x1213d00, 0x15dcba9, 0x15dcbb0, 0x15dcbbb],
        "base_preview": [0x587b04, 0x587b0a, 0x587bf7, 0x587cc0, 0x587cc7, 0x587ce0,
                         0x587ce5, 0x587ce9, 0x587cef, 0x587cf6, 0x587dbf],
        "hidden_preview": [0x143b0da, 0x143b0dd, 0x143b0df, 0x143b0e4, 0x143b125,
                           0x143b12b, 0x143b137],
        "tooltip_execution": [0x1542e0],
        "meta_preview": [0x38531a, 0x385323, 0x385328, 0x38532e, 0x385339, 0x38533d,
                         0x385346, 0x385349, 0x385353, 0x385394, 0x38539a, 0x38539f, 0x3853aa],
        "shared_expansion": [0x14c4357, 0x14c4388, 0x14c4458, 0x14c446e, 0x14c4474,
                             0x14c4485, 0x14c4488],
        "meta_execution": [0x374952, 0x374958, 0x37495d, 0x374963, 0x37496e, 0x374972,
                           0x37497b, 0x37497e, 0x374988, 0x37498e, 0x374995, 0x3749c6,
                           0x374a9d, 0x374aa0, 0x374aa5, 0x58666d, 0x374afc],
    }
    return {
        "sha256": BUILD, "addresses": "Keys and table entries are RVAs. Operands use image base.",
        "slots": {"7": "own text", "8": "preview", "12": "execute wrapper", "13": "execute body"},
        "tables": tables, "strings": {hex(p): s for p, s in literals.items()},
        "paths": {k: {hex(p): at(p) for p in sites} for k, sites in samples.items()},
        "interpretation": [
            "The event-option background requests the indexed option's effect preview at +0x120."
            " The standard effect preview obtains own text (slot 7), then previews children (slot 8).",
            "CMetaEffect overrides slot 8. It builds a temporary effect in the supplied scope and"
            " hands it to the standard preview. The execution body calls the same builder but then"
            " invokes the execution wrapper. Only that body contains the optional meta_effect log.",
            "effect_tooltip uses standard preview and a return-only execution body.",
            "hidden_effect invokes the standard preview into a temporary and returns empty text."
            " This wrapper alone does not prevent preview-time work in nested effects.",
        ],
        "limits": [
            "Offline call paths only. Requires a reached option and a successfully parsed subtree."
            " Does not establish that any specific variable or generated syntax resolves, that text"
            " survives UI filtering, or that all nested preview handlers are free of side effects.",
            "No inference about player input timing, hover caching, other UI paths or other builds.",
        ],
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("game", type=Path)
    parser.add_argument("--out", type=Path)
    args = parser.parse_args()
    report = json.dumps(inspect_preview(args.game), indent=2) + "\n"
    if args.out:
        args.out.write_text(report, encoding="utf-8", newline="\n")
    else:
        print(report, end="")
