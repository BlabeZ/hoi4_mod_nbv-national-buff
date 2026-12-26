"""Developer build of the private replacement EXE and its external mod.

All game bytes come from a local, separately verified Steam installation.
No game search, installation, downloads, activation changes or public ZIP.
"""
import argparse
from hashlib import sha256
import json
from pathlib import Path
from string import ascii_lowercase
import subprocess
import tempfile

import build_live as live
import catalog_ui
import live_image as image
from live_image import require
from release_target import BUILD, RETAIL, VERSION, digest

HERE = Path(__file__).resolve().parent
OUTPUT = HERE.parents[1] / "dist/local-only"
RELEASE = "0.8.7"
FOLDER = f"NBV-Native-{RELEASE}-dev"
MOD = "nbv-native"
# These names are the engine's mount-order keys, not Workshop download IDs.
# Without a matching dependency, replace_path can hide our scripted GUI
# even when the launcher orders the statistics mod last (reproduced on KR).
OVERHAULS = {
    1521695605: "Kaiserreich",
    1826643372: "Equestria at War",
    2438003901: "The New Order: Last Days of Europe",
    3297046215: "Collapsing World: Rise of Radicalism",
}
EXTRA_SPACE = 0xD0
COMPONENT = "d5182791676ee47177ecd65bd0dcc4ccbac502962ca862204a4db307a2616665"
PROGRAM = "55e827fa6cc98df304e80b2fd5c9255cf657093a8241e670d326c8c9ed59cd09"


def compile_c(tmp):
    subprocess.run([
        "gcc.exe", "-std=c11", "-Oz", "-Wall", "-Wextra", "-Werror", "-m64", "-masm=intel",
        "-ffreestanding", "-fno-ident", "-fno-jump-tables", "-fno-tree-switch-conversion",
        "-fno-strict-aliasing", "-fno-stack-protector", "-S", "-o", "nbx_catalog.s",
        str(HERE / "nbx_catalog.c")
    ], cwd=tmp, check=True)
    # The tiny, read-only topic dictionary sits beside the code. There are
    # no references to game or Workshop assets, and no absolute addresses.
    with (Path(tmp) / "nbx_catalog.s").open("a", encoding="ascii") as out:
        # In the same order as NAME..BOOK. Keeping these four-byte tags
        # here avoids switch tables and a second set of relocations.
        out.write('\nnbx_words:\n lea rax, [rip+.Lnames]\n ret\n.Lnames:\n'
                  ' .ascii "NameCodeCalcLivePageStatBook"\n.Lterms:\n')
        terms = [(word, group) for group, words in catalog_ui.HINT_WORDS.items() for word in words.split()]
        require(len(terms) == len({w for w, _ in terms}), "Duplicate topic")
        require(all(word.isascii() and word.isalpha() and word.islower()
                    and 0 < len(word) < 32 and 2 <= group <= 6 for word, group in terms), "Bad topic")
        for c in ascii_lowercase:
            out.write(f" .short .Lterms_{c} - .Lterms\n")
        for key in catalog_ui.EXISTING:
            require(key.replace("_", "").isalpha() and key.isascii(), "Bad pre-defined key")
            out.write(f' .byte {len(key)}\n .ascii "{key}"\n')
        out.write(" .byte 0\n")
        for c in ascii_lowercase:
            out.write(f".Lterms_{c}:\n")
            for word, group in terms:
                if word[0] == c:
                    # The initial is implicit. Store length and group in its byte.
                    out.write(f' .byte {(len(word) << 3) | group}\n .ascii "{word[1:]}"\n')
            out.write(" .byte 0\n")


def assemble():
    """Build the four existing modes and the late-bound catalogue in one RX section."""
    with tempfile.TemporaryDirectory(prefix="nbv-build-") as tmp:
        compile_c(tmp)
        subprocess.run(["as.exe", "--64", "--defsym", "NBX=1", "-o", "nbx.o",
                        str(HERE / "live_12021.s")], cwd=tmp, check=True)
        parts = image.read_object((Path(tmp) / "nbx.o").read_bytes())
    require(sha256(b"".join(parts)).hexdigest() == COMPONENT, "Review compiled output and toolchain")
    return parts


def replacement(original):
    require(len(original) == image.ORIGINAL_SIZE and sha256(original).hexdigest() == RETAIL,
            "Expected the verified unmodified Windows Steam release. No layered patches.")
    result = image.apply_layout(original, image.layout_parts(*assemble(), extra_space=EXTRA_SPACE))
    require(sha256(result).hexdigest() == PROGRAM, "Unexpected private build")
    return result


def make_payload():
    rows, files = live.make_payload()
    catalog_ui.extend(files, rows)
    dependencies = "".join(f'    "{name}"\n' for name in OVERHAULS.values())
    files["descriptor.mod"] = (
        'name="国家修正统计 · 实时来源（本地测试）"\n'
        f'version="{RELEASE}"\nsupported_version="{VERSION}"\ntags={{ "Utilities" }}\n'
        f'dependencies={{\n{dependencies}}}\n'
    ).encode("utf-8")
    return rows, files


def player_files():
    _, payload = make_payload()
    files = {f"mod/{MOD}/{name}": data for name, data in payload.items()}
    files[f"mod/{MOD}.mod"] = payload["descriptor.mod"] + f'path="mod/{MOD}"\n'.encode()
    notes = (HERE / "CURRENT-INSTALL.md").read_text(encoding="utf-8")
    files["README.txt"] = notes.replace("{RELEASE}", RELEASE).replace("\n", "\r\n").encode("utf-8-sig")
    return files


def file_plan(player, source_digest, program_digest, **metadata):
    hashes = {name: sha256(data).hexdigest() for name, data in sorted(player.items())}
    hashes["game/hoi4.exe"] = program_digest
    manifest = dict(release=RELEASE, status="development", game_version=VERSION, steam_build=BUILD,
                    source_sha256=source_digest, sha256=hashes, **metadata)
    manifest_bytes = (json.dumps(manifest, indent=2) + "\n").encode("ascii")
    return player, manifest_bytes, hashes


def expected():
    return file_plan(player_files(), RETAIL, PROGRAM)


def verify_tree(folder, plan):
    _, manifest, pinned = plan
    hashes = {**pinned, "manifest.json": sha256(manifest).hexdigest()}
    require(not any(p.is_symlink() or p.is_junction() for p in folder.parents), "Redirected build path")
    allowed = {p.as_posix() for name in hashes for p in Path(name).parents}
    todo, actual = [folder], {}
    while todo:
        item = todo.pop()
        key = item.relative_to(folder).as_posix()
        require(not item.is_symlink() and not item.is_junction(), "No links in build")
        if item.is_dir():
            require(key in allowed, f"Unexpected folder: {key}")
            todo.extend(item.iterdir())
        else:
            require(key in hashes and item.is_file(), f"Unexpected build entry: {key}")
            actual[key] = digest(item)
    require(actual == hashes, "Incomplete, mixed or changed local build")
    return dict(folder=folder.name, executable=hashes["game/hoi4.exe"], files=len(actual),
                mod_bytes=sum((folder / f).stat().st_size for f in actual if f.startswith(f"mod/{MOD}/")),
                manifest=hashes["manifest.json"])


def verify(folder):
    return verify_tree(folder, expected())


def stage_build(root, name, program, plan, check_sources):
    """Only publish a fully verified private folder, never overwrite another build."""
    require(name not in ("", ".", "..") and Path(name).name == name, "Invalid build folder name")
    target = root / name
    files, manifest, hashes = plan
    require(sha256(program).hexdigest() == hashes["game/hoi4.exe"], "Unexpected build program")
    require(not any(f.is_symlink() or f.is_junction() for f in [root, *root.parents]),
            "Refusing redirected output path")
    root.mkdir(parents=True, exist_ok=True)
    if target.exists() or target.is_symlink() or target.is_junction():
        check_sources()
        return verify_tree(target, plan)
    with tempfile.TemporaryDirectory(dir=root, prefix=".stage-") as tmp:
        folder = Path(tmp) / name
        for key, data in {**files, "manifest.json": manifest, "game/hoi4.exe": program}.items():
            f = folder / key
            require(f.resolve().is_relative_to(folder.resolve()), f"Bad output path {key}")
            f.parent.mkdir(parents=True, exist_ok=True)
            with f.open("xb") as out:
                out.write(data)
        verify_tree(folder, plan)
        check_sources()
        require(not target.exists(), "Another build appeared during verification")
        folder.rename(target)
    return verify_tree(target, plan)


def build(source, root=OUTPUT):
    require(source.is_file() and source.stat().st_size == image.ORIGINAL_SIZE, "Invalid input size")
    program = replacement(source.read_bytes())

    def check_source():
        require(digest(source) == RETAIL, "Input changed during build")

    return stage_build(root, FOLDER, program, expected(), check_source)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    args = parser.add_mutually_exclusive_group(required=True)
    args.add_argument("--source", type=Path, help="Trusted original hoi4.exe. Read only.")
    args.add_argument("--verify", action="store_true", help="Verify the private output without game input.")
    options = parser.parse_args()
    try:
        print(json.dumps(verify(OUTPUT / FOLDER) if options.verify else build(options.source), indent=2))
    except (ValueError, OSError, subprocess.CalledProcessError) as exc:
        parser.error(str(exc))
