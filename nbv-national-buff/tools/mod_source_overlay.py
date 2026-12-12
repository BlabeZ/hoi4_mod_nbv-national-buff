"""Read-only Clausewitz file overlay used by the total-conversion adapters.

Later layers shadow the same relative file and apply their replace_path before
adding files. Nothing is copied into, or written to, a game/Workshop directory.
Conflicting localisation keys within one layer stay ambiguous (fail closed).
"""
from collections import defaultdict
from functools import lru_cache
from pathlib import Path, PurePosixPath
import fnmatch
import hashlib
import re


@lru_cache(maxsize=30000)
def contents(path):
    return path.read_bytes()


class OverlayPath:
    def __init__(self, root, relative=""):
        self.root = root
        self.relative = relative.strip("/")

    def __truediv__(self, child):
        return OverlayPath(self.root, "/".join(p for p in (self.relative, str(child)) if p))

    def __str__(self):
        return f"overlay:{self.root.label}/{self.relative}"

    def __lt__(self, other):
        return self.relative < other.relative

    def relative_to(self, root):
        assert root is self.root
        return PurePosixPath(self.relative)

    def exists(self):
        return self.relative.casefold() in self.root.files

    def read_bytes(self):
        return contents(self.root.files[self.relative.casefold()][1])

    def read_text(self, encoding="utf-8-sig", errors="strict"):
        return self.read_bytes().decode(encoding, errors)

    def glob(self, pattern):
        prefix = self.relative.casefold() + "/" if self.relative else ""
        for key, (_, path, relative) in self.root.files.items():
            if key.startswith(prefix):
                tail = key[len(prefix):]
                if "/" not in tail and fnmatch.fnmatchcase(tail, pattern.casefold()):
                    yield OverlayPath(self.root, relative)

    def rglob(self, pattern):
        prefix = self.relative.casefold() + "/" if self.relative else ""
        for key, (_, path, relative) in self.root.files.items():
            if key.startswith(prefix) and fnmatch.fnmatchcase(key.rsplit("/", 1)[-1], pattern.casefold()):
                yield OverlayPath(self.root, relative)


class OverlayRoot(OverlayPath):
    def __init__(self, label, layers):
        super().__init__(self)
        self.label, self.layers, self.files = label, list(layers), {}
        self.replacements = []
        self._localizations = None
        for order, root in enumerate(self.layers):
            descriptor = root / "descriptor.mod"
            if descriptor.exists():
                raw = descriptor.read_text(encoding="utf-8-sig")
                for replace in re.findall(r'(?m)^\s*replace_path\s*=\s*"([^"]+)"', raw):
                    replace = replace.replace("\\", "/").strip("/").casefold()
                    removed = [key for key in self.files if key == replace or key.startswith(replace + "/")]
                    for key in removed:
                        del self.files[key]
                    self.replacements.append(dict(layer=order, path=replace, removed_files=len(removed)))
            for folder in ("common", "history", "events", "localisation", "documentation"):
                for path in sorted((root / folder).rglob("*")):
                    if path.is_file() and path.suffix.lower() in {".txt", ".yml", ".md"}:
                        relative = path.relative_to(root).as_posix()
                        self.files[relative.casefold()] = (order, path, relative)

    def localizations(self):
        if self._localizations is not None:
            return self._localizations
        from build_source_bindings import LOC
        result = {lang: {} for lang in ("english", "simp_chinese")}
        # Same-file replacement has already happened. Cross-file localisation
        # replacement is key-based, in layer order; localisation/replace wins.
        for order in range(len(self.layers)):
            for replacement in (False, True):
                layer = {lang: defaultdict(list) for lang in result}
                for owner, path, relative in self.files.values():
                    if owner != order or path.suffix.lower() != ".yml":
                        continue
                    if ("/replace/" in relative.lower()) != replacement:
                        continue
                    text = contents(path).decode("utf-8-sig", "replace")
                    header = re.search(r"(?m)^\s*l_(english|simp_chinese)\s*:", text)
                    if not header:
                        continue
                    language = header.group(1)
                    for line, value in enumerate(text.splitlines(), 1):
                        match = LOC.match(value)
                        if match:
                            key, value = match.groups()
                            layer[language][key].append(dict(text=value, file=relative, line=line))
                for language in result:
                    result[language].update(layer[language])
        # English-only mods still have a real source label. Do not use a raw ID
        # or substitute an unrelated vanilla translation of a renamed source.
        for language, other in (("simp_chinese", "english"), ("english", "simp_chinese")):
            for key, values in result[other].items():
                result[language].setdefault(key, values)
        self._localizations = result
        return result

    def provenance(self, relative):
        order, path, relative = self.files[relative.casefold()]
        return dict(layer=order, root=str(self.layers[order]), file=relative,
                    sha256=hashlib.sha256(contents(path)).hexdigest())
