# IEEEtran Paper Template

A LaTeX template for IEEE conference and journal papers, based on the
[IEEEtran](https://www.ctan.org/pkg/ieeetran) class. It adds a curated
preamble, an improved bibliography style, and a cross-platform Python build
script that does incremental builds, highlights warnings, and packs
comment-stripped submission archives for arXiv and IEEE.

```
python build.py             # build build/paper.pdf (only if something changed)
python build.py arxiv.zip   # build, then pack the arXiv submission
python build.py ieee.zip    # build, then pack the IEEE submission
python build.py clean       # remove build directory and zip files
```

## Additions over the stock IEEEtran template

### Build script (`build.py`)

A single, dependency-free Python script that runs on Linux and Windows.

- **Out-of-tree builds.** All build files go into `build/`. On Linux, `build`
  is a symlink to a private temporary directory (created via
  `tempfile.mkdtemp()`), so the source tree stays clean. On Windows, `build/`
  is a plain directory.
- **Incremental builds.** pdflatex is run with `-recorder`, which lists every
  file it reads in `build/paper.fls`. After a successful build, SHA-256 hashes
  of all files read from the project and build directory are stored in
  `build/paper.json`. If none of them changed, nothing is rebuilt. Touching
  files or switching git branches back and forth does not trigger rebuilds.
- **Automatic reruns.** pdflatex is rerun until the files it both reads and
  writes (`.aux`, `.out`, ...) stop changing. bibtex is rerun only when the
  citations in the `.aux` file or the `.bib`/`.bst` files change, so new
  `\cite{}`s are picked up automatically.
- **Highlighted output.** Errors (red), warnings (yellow), and overfull boxes
  (cyan) are colored in the pdflatex and bibtex output. Errors are reported
  with file and line number (`-file-line-error`).
- **Fail fast.** If pdflatex or bibtex fails, the build aborts immediately
  with a red error message.
- **Summary.** A successful build ends with a summary of all warnings and
  overfull boxes, so they are not lost in the scroll-back. The summary is
  shown again for up-to-date builds.
- **Image resolution check.** If [PyMuPDF](https://pypi.org/project/PyMuPDF/)
  is installed, the script lists all images in the PDF with their position,
  pixel size, and effective resolution. Values outside 250 to 350 ppi are
  highlighted.

Example summary:

```
============================== SUMMARY ==============================
0 error(s)
2 warning(s)
  LaTeX Warning: Citation `foo' on page 1 undefined on input line 98.
  Warning--empty journal in bar
1 overfull(s)
  Overfull \hbox (12.3pt too wide) in paragraph at lines 120--122
```

### Submission archives with comment stripping

`arxiv.zip` and `ieee.zip` contain exactly the project files that pdflatex
read during the build: `paper.tex`, `\input`/`\include`d files, figures, and
local class or style files. No unused figures and no forgotten files.

Comments are stripped from all `.tex` files, so drafts, notes, and
internal remarks are not published:

- comment lines,
- trailing comments (the `%` is kept, so line-end space suppression still
  works),
- `\begin{comment}` ... `\end{comment}` blocks.

| Archive     | Contents                                  | Bibliography         |
|-------------|-------------------------------------------|----------------------|
| `arxiv.zip` | sources, figures                          | `paper.bbl` (arXiv does not run bibtex) |
| `ieee.zip`  | sources, figures, `IEEEtran-mod.bst`      | `paper.bib`          |

### Bibliography style (`IEEEtran-mod.bst`)

A modified version of IEEEtran.bst 1.14 that follows the
[IEEE Reference Guide](https://ieeeauthorcenter.ieee.org/wp-content/uploads/IEEE-Reference-Guide.pdf):

- **DOIs** of `@article` and `@inproceedings` entries are printed as links:
  `doi: 10.1109/...`.
- **arXiv preprints** in `@misc` entries are printed as links:
  `arXiv:2401.00001 [eess.SP]`. Use the fields that arXiv's BibTeX export
  provides:

  ```bibtex
  @misc{doe2024,
    author        = {John Doe},
    title         = {A Preprint},
    year          = {2024},
    eprint        = {2401.00001},
    archivePrefix = {arXiv},
    primaryClass  = {eess.SP}
  }
  ```

### Preamble (`paper.tex`)

- `\pdfoutput=1` in the first lines, so arXiv uses pdfLaTeX.
- `hyperref` with `\autoref{}` names matching IEEE style (*Fig.*, *Sec.*) and
  subtle gray underlines instead of link boxes that can hide punctuation.
- `orcidlink` for ORCID icons next to author names.
- `glossaries` for acronyms (`\gls{snr}` gives "signal-to-noise ratio (SNR)"
  on first use, "SNR" afterwards).
- `balance` to balance the columns on the last page automatically.
- `booktabs`, `xurl` (line breaks in long URLs), `xcolor`, `comment`, and
  `lipsum`.
- An error if `caption` or `subcaption` is loaded, which break IEEEtran's
  caption formatting.
- An IEEE copyright notice for preprints, disabled by default (inside a
  `comment` block).
- `TODO` markers for the PDF metadata (title, authors).

## Requirements

- A TeX distribution with pdflatex and bibtex:
  [TeX Live](https://tug.org/texlive/) (Linux) or
  [MiKTeX](https://miktex.org/) (Windows), including the `IEEEtran` class.
- Python 3.10 or later.
- Optional: [PyMuPDF](https://pypi.org/project/PyMuPDF/) for the image
  resolution check (`pip install pymupdf`).

## Notes and limitations

- System LaTeX files are not hashed. After updating your TeX distribution,
  run `python build.py clean`.
- Comment stripping works line by line with regular expressions, not with a
  TeX parser. Write `%` in URLs as `\%`, otherwise the rest of the URL is
  stripped. Comments after `\\%` are kept.
- Colored output needs a terminal with ANSI support (any Linux terminal,
  Windows Terminal, or the Windows 10+ console). It is disabled when the
  output is redirected or `NO_COLOR` is set.

## TODO

- `python build.py shrink`: downsample high-resolution images in the final
  PDF with PyMuPDF's `Document.rewrite_images()`. Postponed because it
  subsamples only by powers of two (a 1000 ppi image targeted at 300 ppi ends
  up at 500 ppi), behaved inconsistently on pdflatex output, and
  `lossless=True` re-encodes line art as JPEG, which can even grow the file.

## License

- `build.py`: MIT
- `IEEEtran-mod.bst`: LaTeX Project Public License (LPPL) 1.3; modified from the
  original by Michael Shell.
