#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""Build paper.pdf in a temporary directory and summarize warnings/errors.

Usage:  python build.py             build build/paper.pdf (if out of date)
        python build.py arxiv.zip   build, then pack arxiv.zip (with paper.bbl)
        python build.py ieee.zip    build, then pack ieee.zip (with paper.bib)
        python build.py clean       remove build directory, arxiv.zip and ieee.zip

Dependencies are tracked via pdflatex -recorder (build/paper.fls) and SHA-256
hashes of all files in the project and build directory stored in
build/paper.json, which is written only after a successful build. pdflatex is
rerun until the files it both reads and writes (.aux, .out, .toc, ...) stop
changing. bibtex is rerun when the citations in the .aux files or the .bib/.bst
files change. Any failing command aborts the build.
"""

import enum
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

NAME = "paper"
BUILD = Path("build")
STAMP = BUILD / f"{NAME}.json"
MAX_RUNS = 5                 # pdflatex runs before giving up on convergence
MIN_DPI, MAX_DPI = 250, 350  # safe image resolution range (ppi)

# a matching line starts a new message, which continues until the next blank
# line (overfull boxes: only the box content lines starting with "[]" or " ")
re_error = re.compile(r"^! |^.+?:\d+: "                   # pdflatex -file-line-error
                      r"|---line \d+ of file|^I couldn't open|^I found no")  # bibtex
re_overfull = re.compile(r"^Overfull \\[hv]box")
re_warning = re.compile(r"Warning:|pdfTeX warning|^Warning--")
re_continued = re.compile(r"^\([\w.-]+\)\s+(.*)")  # package warnings: "(pkgname)   text"

# ANSI colors; enabled only on terminals, and NO_COLOR is honored
if os.name == "nt":
    os.system("")  # enables ANSI escape sequences in the Windows console
USE_COLOR = sys.stdout.isatty() and "NO_COLOR" not in os.environ


class Color(enum.Enum):
    RESET = "\033[0m"
    ERROR = "\033[1;31m"
    WARN = "\033[33m"
    OVERFULL = "\033[36m"

    def colorize(self, text: str) -> str:
        return f"{self.value}{text}{self.RESET.value}" if USE_COLOR else text


def fail(message: str) -> None:
    """Abort with a red error message."""
    sys.exit(Color.ERROR.colorize(f"error: {message}"))


def clean() -> None:
    Path("arxiv.zip").unlink(missing_ok=True)
    Path("ieee.zip").unlink(missing_ok=True)
    if BUILD.is_symlink():
        shutil.rmtree(os.readlink(BUILD), ignore_errors=True)
        BUILD.unlink()
    elif BUILD.exists():
        shutil.rmtree(BUILD)


def make_build_dir() -> None:
    # Windows: create build directory in working directory
    if os.name == "nt":
        if not BUILD.exists():
            BUILD.mkdir()
        return

    # POSIX: presume tempfile.mkdtemp() results in tmpfs-backed directory
    if BUILD.is_symlink() and not BUILD.exists():
        BUILD.unlink()  # dangling link, e.g., temp dir was wiped on reboot
    if BUILD.exists():
        return
    tmp = tempfile.mkdtemp(prefix=f"{NAME}-build.")  # created with mode 700
    os.symlink(tmp, BUILD, target_is_directory=True)


def run(cmd: list[str], env: dict[str, str] | None = None
        ) -> tuple[list[str], list[str], list[str]]:
    """Run cmd, echo its output with highlighting, abort if it fails.

    Returns (errors, warnings, overfulls)."""
    print("$ " + " ".join(cmd))
    try:
        proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                stdin=subprocess.DEVNULL, env=env)
    except FileNotFoundError:
        fail(f"'{cmd[0]}' not found -- is LaTeX installed and in PATH?")

    errors: list[str] = []
    warnings: list[str] = []
    overfulls: list[str] = []
    current: list[str] | None = None  # list the current message was appended to
    color: Color | None = None        # color of the current message
    for raw in proc.stdout:
        line = raw.decode("utf-8", errors="replace").rstrip()
        if re_error.search(line):
            current, color = errors, Color.ERROR
            current.append(line)
        elif re_overfull.search(line):
            current, color = overfulls, Color.OVERFULL
            current.append(line)
        elif re_warning.search(line):
            current, color = warnings, Color.WARN
            current.append(line)
        elif not line or (current is overfulls and not line.startswith(("[]", " "))):
            current, color = None, None
        elif current is warnings and (m := re_continued.match(line)):
            warnings[-1] += " " + m.group(1)
        print(color.colorize(line) if color else line)

    if (returncode := proc.wait()) != 0:
        fail(f"{cmd[0]} failed with exit code {returncode}, see highlighted errors above")
    return errors, warnings, overfulls


def pdflatex() -> tuple[list[str], list[str], list[str]]:
    env = dict(os.environ, max_print_line="10000")  # stop TeX Live wrapping at 79 chars
    return run(["pdflatex", "-recorder", "-interaction=nonstopmode", "-file-line-error",
                f"-output-directory={BUILD}", f"{NAME}.tex"], env)


def bibtex() -> tuple[list[str], list[str], list[str]]:
    env = dict(os.environ, TEXMFOUTPUT=str(BUILD))
    return run(["bibtex", str(BUILD / NAME)], env)


def digest(path: Path) -> str:
    """SHA-256 of the file at path, or "" if it cannot be read."""
    try:
        return hashlib.sha256(path.read_bytes()).hexdigest()
    except OSError:
        return ""


def read_fls() -> tuple[set[Path], set[Path]]:
    """Return (inputs, outputs) of the last pdflatex run as absolute paths.

    Only files in the project or build directory are returned, i.e., system
    LaTeX files are ignored."""
    inputs: set[Path] = set()
    outputs: set[Path] = set()
    try:
        lines = (BUILD / f"{NAME}.fls").read_text(encoding="utf-8", errors="replace")
    except FileNotFoundError:
        return inputs, outputs
    project, build_dir = Path.cwd().resolve(), BUILD.resolve()
    pwd = Path.cwd()
    for line in lines.splitlines():
        kind, _, name = line.partition(" ")
        if kind == "PWD":
            pwd = Path(name)
            continue
        path = (pwd / name).resolve()
        if not (path.is_relative_to(project) or path.is_relative_to(build_dir)):
            continue
        if kind == "INPUT":
            inputs.add(path)
        elif kind == "OUTPUT":
            outputs.add(path)
    return inputs, outputs


def aux_digests() -> dict[Path, str]:
    """Hashes of files pdflatex both read and wrote (.aux, .out, .toc, ...)."""
    inputs, outputs = read_fls()
    return {path: digest(path) for path in inputs & outputs}


def bib_digest() -> str:
    """Hash of everything bibtex depends on: .aux citations and .bib/.bst files."""
    h = hashlib.sha256()
    for aux in sorted(BUILD.rglob("*.aux")):
        for line in aux.read_text(encoding="utf-8", errors="replace").splitlines():
            if line.startswith(("\\citation", "\\bibdata", "\\bibstyle")):
                h.update(line.encode())
            if m := re.match(r"\\bib(data|style)\{(.+)\}", line):
                ext = ".bib" if m.group(1) == "data" else ".bst"
                for name in m.group(2).split(","):
                    h.update(digest(Path(name + ext)).encode())
    return h.hexdigest()


def summary(errors: list[str], warnings: list[str], overfulls: list[str]) -> None:
    print("\n" + "=" * 30 + " SUMMARY " + "=" * 30)
    for name, found, color in (("error", errors, Color.ERROR),
                               ("warning", warnings, Color.WARN),
                               ("overfull", overfulls, Color.OVERFULL)):
        print(color.colorize(f"{len(found)} {name}(s)") if found else f"0 {name}(s)")
        for text in found:
            print(color.colorize("  " + text))


def build() -> int:
    """Build paper.pdf if out of date, print summary, return 1 if there were errors."""
    make_build_dir()
    pdf = BUILD / f"{NAME}.pdf"
    try:
        stamp = json.loads(STAMP.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        stamp = {}

    # up to date if no input of the last successful build has changed
    if (stamp and pdf.exists() and stamp["bib"] == bib_digest()
            and all(digest(Path(p)) == h for p, h in stamp["inputs"].items())):
        print(f"{pdf} is up to date")
        errors, warnings, overfulls = stamp.get("errors", []), stamp["warnings"], stamp["overfulls"]
        summary(errors, stamp["bib_warnings"] + warnings + check_images(pdf), overfulls)
        return 1 if errors else 0
    STAMP.unlink(missing_ok=True)

    bib = stamp.get("bib") if (BUILD / f"{NAME}.bbl").exists() else None
    bib_warnings: list[str] = stamp.get("bib_warnings", [])
    for _ in range(MAX_RUNS):
        before = aux_digests()
        errors, warnings, overfulls = pdflatex()
        if bib_digest() != bib:
            bib_errors, bib_warnings, _ = bibtex()
            errors += bib_errors
            bib = bib_digest()
            continue  # pdflatex needs to read the new .bbl
        if aux_digests() == before:
            break
    else:
        warnings.append(f"pdflatex output did not converge after {MAX_RUNS} runs")

    inputs, _ = read_fls()
    STAMP.write_text(json.dumps({"inputs": {str(p): digest(p) for p in sorted(inputs)},
                                 "bib": bib, "bib_warnings": bib_warnings, "errors": errors,
                                 "warnings": warnings, "overfulls": overfulls}, indent=1),
                     encoding="utf-8")
    summary(errors, bib_warnings + warnings + check_images(pdf), overfulls)
    return 1 if errors else 0


def check_images(pdf: Path) -> list[str]:
    """Print resolution of all images in pdf, colorizing values outside the safe range."""
    try:
        import pymupdf
    except ModuleNotFoundError:
        try:
            import fitz as pymupdf
        except ModuleNotFoundError:
            return ["Image resolution check skipped: PyMuPDF not installed (pip install pymupdf)"]

    def ppi(dpi: int) -> str:
        return f"{dpi:6d}" if MIN_DPI <= dpi <= MAX_DPI else Color.WARN.colorize(f"{dpi:6d}")

    sum_size = 0
    print("\n" + "=" * 30 + " IMAGES " + "=" * 30)
    print("Page X(mm) Y(mm) X(ppi) Y(ppi) W(px) H(px)   Size")
    for pagenum, page in enumerate(pymupdf.open(pdf), 1):
        for img in page.get_image_info():
            sum_size += img["size"]
            x0, y0, x1, y1 = img["bbox"]
            if (x1 <= x0 or y1 <= y0) and img["size"] < 1024:
                continue  # zero-sized, i.e., invisible
            w, h = img["width"], img["height"]
            try:
                xdpi = round(w / (x1 - x0) * 72)
                ydpi = round(h / (y1 - y0) * 72)
            except ZeroDivisionError:
                xdpi, ydpi = -1, -1
            print(f"{pagenum:4d} {round(x0 / 72 * 25.4):5d} {round(y0 / 72 * 25.4):5d} "
                  f"{ppi(xdpi)} {ppi(ydpi)} {w:5d} {h:5d} {img['size'] >> 10:5d}K")
    print(f" SUM {sum_size >> 10:43d}K")
    return []


def strip_comments(tex: str) -> str:
    # convert CRLF to LF
    tex = tex.replace("\r\n", "\n")
    # remove block comments
    tex = re.sub(r"\\begin\{comment\}.+?\\end\{comment\}[ \t]*\n?", "", tex, flags=re.DOTALL)
    # remove line comments, possibly prefixed by whitespace
    tex = re.sub(r"^[ \t]*%.+\n?", "", tex, flags=re.MULTILINE)
    # remove trailing comments, but keep the % (suppresses the line end space)
    # and escaped \% (limitation: comments after \\% are kept)
    tex = re.sub(r"(?<!\\)%.+", "%", tex)
    # collapse 3 or more consecutive newlines into 2 newlines
    return re.sub(r"\n{3,}", "\n\n", tex)


def make_zip(zip_name: str, *extras: Path) -> None:
    """Pack all project files read by pdflatex, plus extras, into zip_name.

    Paths are stored relative to the build directory (e.g., paper.bbl) or the
    project directory. Comments are stripped from .tex files."""
    print("\n" + "=" * 30 + f" {zip_name} " + "=" * 30)
    project, build_dir = Path.cwd().resolve(), BUILD.resolve()
    inputs, _ = read_fls()
    files = {p for p in inputs if not p.is_relative_to(build_dir)}
    files |= {p.resolve() for p in extras}
    with zipfile.ZipFile(zip_name, "w", zipfile.ZIP_DEFLATED) as zf:
        for path in sorted(files):
            base = build_dir if path.is_relative_to(build_dir) else project
            name = path.relative_to(base).as_posix()
            print(f"+{name}")
            if path.suffix == ".tex":
                zf.writestr(name, strip_comments(path.read_text(encoding="utf-8")))
            else:
                zf.write(path, name)
    print(f"Wrote {zip_name}")


if __name__ == "__main__":
    os.chdir(Path(__file__).resolve().parent)
    match sys.argv[1:]:
        case []:
            sys.exit(build())
        case ["arxiv.zip"]:
            if build() != 0:
                sys.exit(1)
            make_zip("arxiv.zip", BUILD / f"{NAME}.bbl")
        case ["ieee.zip"]:
            if build() != 0:
                sys.exit(1)
            make_zip("ieee.zip", Path(f"{NAME}.bib"), Path("IEEEtran-mod.bst"))
        case ["clean"]:
            clean()
        case _:
            sys.exit(__doc__)
