"""Deterministic offline Windows player package. No installed game needed."""
import argparse
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path, PurePosixPath
import subprocess
import tempfile
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo

from build_live import MOD, VERSION, make_payload
from live_image import ORIGINAL_SIZE, ORIGINAL, COMPONENT, DERIVED, assemble, layout, require

HERE = Path(__file__).resolve().parent
NAME = f"NBV-Native-Live-{VERSION}.zip"
OUTPUT = HERE / "runs/live-final"
SETUP = "NBV-Setup.exe"


def header(component):
    blocks = layout(component)
    length = blocks[-1][0] + len(blocks[-1][1])

    def literal(data):
        return ",".join(f"0x{x:02x}" for x in data)

    text = f"""#define NBV_SOURCE_SIZE {ORIGINAL_SIZE}u
#define NBV_TARGET_SIZE {length}u
static const BYTE nbv_source[] = {{ {literal(bytes.fromhex(ORIGINAL))} }};
static const BYTE nbv_target[] = {{ {literal(bytes.fromhex(DERIVED))} }};
struct nbv_block {{ DWORD offset; DWORD length; const BYTE *data; }};
"""
    records = []
    for i, (offset, data) in enumerate(blocks):
        text += f"static const BYTE data_{i}[] = {{ {literal(data)} }};\n"
        records.append(f"    {{ {offset}, sizeof(data_{i}), data_{i} }},")
    return (text + "static const struct nbv_block nbv_blocks[] = {\n" +
            "\n".join(records) + "\n};\n").encode("ascii")


def build_installer(component):
    with tempfile.TemporaryDirectory(prefix="nbv-setup-") as tmp:
        target = Path(tmp) / SETUP
        (Path(tmp) / "nbv_setup.h").write_bytes(header(component))
        subprocess.run([
            "gcc.exe", "-std=c11", "-municode", "-mwindows", "-m64", "-Os", "-s",
            "-Wall", "-Wextra", "-Werror", "-finput-charset=UTF-8", "-static-libgcc",
            "-Wl,--no-insert-timestamp,--nxcompat,--dynamicbase", "-I", tmp,
            "-o", str(target), str(HERE / "live_setup.c"), "-lbcrypt", "-lcomdlg32", "-lshell32"
        ], check=True)
        data = target.read_bytes()
    require(data[:2] == b"MZ" and 0 < len(data) < 256000, "Unexpected setup file")
    return data


def archive(files):
    stream = BytesIO()
    with ZipFile(stream, "w") as out:
        for name, data in sorted(files.items()):
            path = PurePosixPath(name)
            require(not path.is_absolute() and ".." not in path.parts and "\\" not in name,
                    f"Invalid package path {name}")
            info = ZipInfo(name, date_time=(2026, 1, 1, 0, 0, 0))
            info.create_system = 0
            info.external_attr = 0x20
            out.writestr(info, data, compress_type=ZIP_DEFLATED, compresslevel=9)
    return stream.getvalue()


def player_files(installer):
    _, content = make_payload()
    files = {f"mod/{MOD}/{k}": v for k, v in content.items()}
    files[f"mod/{MOD}.mod"] = (content["descriptor.mod"].rstrip() +
                              f'\npath="mod/{MOD}"\n'.encode("ascii"))
    files[SETUP] = installer
    instructions = (HERE / "LIVE-INSTALL.md").read_text(encoding="utf-8")
    files["README.txt"] = instructions.replace("\n", "\r\n").encode("utf-8-sig")
    return files


def build(destination):
    component = assemble()
    setup = build_installer(component)
    data = archive(player_files(setup))
    destination.mkdir(parents=True, exist_ok=True)
    target = destination / NAME
    if target.exists():
        require(target.read_bytes() == data, f"Refusing to overwrite a different package at {target}")
    else:
        with target.open("xb") as out:
            out.write(data)
    with ZipFile(target) as check:
        require(check.testzip() is None, "Corrupt ZIP")
        return {"file": target.name, "entries": len(check.infolist()), "bytes": len(data),
                "package_sha256": sha256(data).hexdigest(), "setup_sha256": sha256(setup).hexdigest(),
                "component_sha256": COMPONENT, "input_sha256": ORIGINAL, "output_sha256": DERIVED}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, default=OUTPUT)
    print(json.dumps(build(parser.parse_args().out), indent=2))
