# Engine benches: the record

What was tried, how, and where the results are. The probes for rejected engines are removed (2026-12-25); their code is at
commit `b4def8b4` (on `main`): `git show b4def8b4:packages/convert-md/bench/engines/run_<name>.py`.
A new comparison gets new code.

## Libraries tried

The bench installed each engine unpinned (`uv run --no-project --with <spec>`), so **the versions that ran were not recorded**.
"Locked then" is what the repo's `uv.lock` held for that library just before the change that dropped it: a hint, not the run's version.

| format | library (spec) | locked then | outcome | probe |
|---|---|---|---|---|
| pdf | `pymupdf4llm` | 0.3.4 | adopted, the only PDF engine | `engines/run_pymupdf4llm.py` |
| pdf | `markitdown[pdf]` | 0.1.6 (no `pdf` extra) | rejected for PDF: false tables | `engines/run_markitdown.py` |
| pdf | `docling` | 2.99.0 and 2.110.0 | dropped in v0.5.0: loses every formula | removed |
| pdf | `unstructured[pdf]` | never locked | rejected | removed |
| pdf | `marker-pdf` | never locked | rejected: 492 to 877 s per document on CPU, GPL-3.0 | removed |
| docx | `mammoth` + `html2text` | html2text 2025.4.15 | adopted, the first docx engine | `engines/run_mammoth.py` |
| docx | `markitdown[docx]` | 0.1.6 | kept as the docx fallback | `engines/run_markitdown.py` |
| docx | `pypandoc-binary` | 1.17 | dropped in v0.7.0 | removed |

The HTML bench (`run_html_bench.py`) pins its libraries in its own docstring.

## Method

- `run_bench.py [.pdf|.docx] [engine] [file,file]` ran every engine over every corpus file, one process per cell:
  `uv run --no-project --with <spec> python3 engines/run_<name>.py SRC DST [mode]`.
- Output: `outputs/<engine>__<file>.md`. Status and time per cell were printed as JSON; the times that matter are in the findings.
- A timeout or a crash is a result. Timeouts: docling and unstructured 300 s, marker 1800 s, the rest 120 s.
- Scoring: by hand, no model, per fidelity axis.
- Corpus and its sources: [corpus/README.md](corpus/README.md). The docx fixtures come from `corpus/docx/_generate.py`.
- Design notes ("design.md D2" and the like in the findings): `git show ef88775f^:openspec/changes/archive/<change>/design.md`, the
  change being `2026-07-09-2026-07-09-pdf-engine-verification` or `2026-07-10-docx-engine-verification`.

## What the removed probes did

- **docling**: `DocumentConverter` with the accelerator forced to CPU (its Apple GPU path fails on float64), then
  `export_to_markdown()`.
- **unstructured**: `partition_pdf(filename=src, strategy="fast")` (no OCR; no `tesseract` on the machine). Elements joined with
  blank lines; `Title` and `Header` got `## `. Table HTML (`metadata.text_as_html`) was ignored, so its table score is the
  runner's, not necessarily the engine's.
- **marker**: `PdfConverter(artifact_dict=create_model_dict())`, then `text_from_rendered`. CPU only.
- **pandoc**: `pypandoc.convert_file(src, "gfm", extra_args=["--track-changes=<mode>", "--wrap=none"])`, run twice:
  `pandoc-accept` and `pandoc-all`.

## Results

- [PDF, 2026-07-09](results/2026-07-09-findings.md)
- [docx, 2026-07-10](results/2026-07-10-docx-findings.md)
- [HTML, 2026-12-02](results/2026-12-02-html-findings.md)
- Raw engine output: `outputs/`.
