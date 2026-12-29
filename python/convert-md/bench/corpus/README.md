# Bench corpus

Public-domain (or, where noted, openly-licensed-for-non-redistribution) PDFs
only — never a user's own document, per design.md D2. Each trimmed to a small
page range so the full engine matrix runs in reasonable time; the *class* of
document matters for the fidelity axes, not full-book coverage.

| File | Source | License | Pages kept | Why this document |
|---|---|---|---|---|
| `prose_report.pdf` | [arXiv:2303.08774](https://arxiv.org/abs/2303.08774) ("GPT-4 Technical Report") | arXiv non-exclusive license (author copyright) | 2-11 of 100 | Baseline prose + headings, minimal tables/figures |
| `table_heavy.pdf` | [IRS Form 1040 Instructions](https://www.irs.gov/pub/irs-pdf/i1040gi.pdf) | US government work — public domain | 101-112 of 126 | Genuinely public-domain, dense tax-bracket / worksheet tables |
| `multicolumn_academic.pdf` | [arXiv:1512.03385](https://arxiv.org/abs/1512.03385) ("Deep Residual Learning for Image Recognition") | arXiv non-exclusive license (author copyright) | 1-8 of 12 | Two-column CVPR layout, figures + result tables, reading-order test |
| `scanned_ocr.pdf` | [Internet Archive: leavesofgrass00whit](https://archive.org/details/leavesofgrass00whit) (Whitman, *Leaves of Grass*, early edition scan) | Public domain (pre-1929 US publication) | 11-18 of ~300 | Genuine scanned page images, no embedded text layer — OCR fidelity test |
| `math_heavy.pdf` | [arXiv:2502.17533](https://arxiv.org/abs/2502.17533) ("From Euler to AI: Unifying Formulas for Mathematical Constants") | arXiv non-exclusive license (author copyright) | 1, 3-10, 12 of 82 (page 2 skipped — an 8MB embedded figure that bloated the trim for no fidelity value) | Dense LaTeX-rendered formula blocks, inline math, theorem/proof structure — a fidelity axis the original 4-category corpus didn't cover |
| `ja_service_manual.pdf` | [Brother Innovis 80 sewing machine manual](https://download.brother.com/welcome/doch010033/inov80ug01jp.pdf) (official manufacturer download) | Copyrighted, freely published by Brother for product owners/support use (not public domain) | 25-34 of 168 | Japanese-language (CJK) instructional content — numbered steps, UI screenshots, mixed vertical/horizontal label callouts. Non-Latin script + real service-manual shape (the original "doc link problem" a2web trigger case) that no file in the base corpus tested |
| `zh_service_manual.pdf` | [Brother DCP-9020CDN manual, Simplified Chinese](https://download.brother.com/welcome/doc003072/dcp9020cdn_sch_busr_lef348020_a.pdf) (official manufacturer download) | Copyrighted, freely published by Brother for product owners/support use (not public domain) | 15-24 of 180 | Simplified-Chinese (CJK) instructional content — control-panel diagrams, numbered callouts. Second CJK script family, distinct from Japanese's mixed kanji/kana/furigana shape |
| `investor_infographics.pdf` | [Toyota Motor Corporation Integrated Report 2025](https://global.toyota/pages/global_toyota/ir/library/annual/2025_001_integrated_en.pdf) (official IR library) | Copyrighted, freely published by Toyota for public/investor consumption (not public domain) | 162-166 of 168 (re-trimmed 2026-07-09 — the original 12-23 landed on CEO-message prose, not chart content; "History" timeline infographic + "Domestic/Overseas Vehicle Production" chart + "Financial Summary (Consolidated)" multi-year data table) | Infographic-dense investor-report layout — timeline graphics, production charts, and a real financial data table. Tests text/table content retention when the source layout is chart/graphic-driven, not prose |

## Deviation from strict "public domain only"

Six of ten files are not strictly public domain:

- `prose_report.pdf`, `multicolumn_academic.pdf`, `math_heavy.pdf` are arXiv
  papers (authors retain copyright; arXiv holds a non-exclusive distribution
  license). Substituting genuinely public-domain equivalents proved harder to
  source reliably than expected — public-domain-and-conveniently-hosted
  rarely overlap for *modern-shaped* layouts (multi-column CVPR/IEEE
  templates, LaTeX-rendered math) specifically.
- `ja_service_manual.pdf`, `zh_service_manual.pdf`, `investor_infographics.pdf`
  are manufacturer/corporate documents: copyrighted, but officially and
  freely published by their owners (Brother, Toyota) for exactly the kind of
  use this bench makes of them (reading, not redistribution-for-profit).
  Genuinely public-domain CJK-script service manuals or infographic-dense
  investor reports do not meaningfully exist — the document *class* itself
  is inherently commercial.

design.md's actual stated concern behind "public domain only" was **"never
the user's own documents"** — a privacy/scope boundary, not copyright
purism. All six files satisfy that intent (freely and legally readable by
anyone, not private data) even though they fail strict public-domain status.
Flagging this explicitly rather than silently reinterpreting the rule;
revisit if this corpus is ever redistributed rather than used as a private,
local bench fixture.

## docx corpus (`docx/`) — synthesized, one capability per file

Unlike the PDF corpus (real documents, isolated *by selection*), the docx
fixtures are **synthesized, isolated by *synthesis*** — one docx capability
each, otherwise-minimal body (docx-engine-verification design.md D2). docx is
semantic OOXML, so a hand-authored single-feature file loses no realism the
bench cares about, and gives clean failure attribution. Generated
deterministically by `docx/_generate.py` (python-docx, run isolated:
`uv run --no-project --with python-docx python3 _generate.py`). None is a user
document.

| File | Isolated capability |
|---|---|
| `clean_baseline.docx` | Headings (h1/h2/h3) + bold/italic — the convergent common case |
| `table_nested.docx` | A 3-column table (unmarked header row — the case that splits markdownify vs html2text) |
| `list_nested.docx` | Nested bullet + numbered lists (named-style nesting; see findings caveat) |
| `footnote.docx` | One real footnote reference + footnotes part |
| `tracked_changes.docx` | One `w:ins` + one `w:del` revision — pandoc's sole differentiator |
| `image_embedded.docx` | One embedded PNG — image handling (extract / inline / drop) |

Findings: `bench/results/2026-07-10-docx-findings.md`. Open axes not yet in the
corpus: OMML equations (synthesis-weak, D2 exception) and a marked-header table
variant.

## `html/` — real-web corpus (shelf-4x0, 2026-12-02)

Twelve public pages fetched with `curl` on 2026-12-02 by `fetch_html_corpus.sh` into
`corpus/html/<name>.html` (~3.3 MB, git-ignored: the pages embed their publishers' public keys and the
repo's secret scan refuses them). No private data. Pages drift, so a re-fetch is a new dated run, not a replay.

| File | URL | Page class |
|---|---|---|
| `wikipedia_article` | en.wikipedia.org/wiki/Markdown | encyclopedia article, infobox, navboxes |
| `wikipedia_table` | en.wikipedia.org/wiki/List_of_programming_languages_by_type | huge list page (700 KB) |
| `python_docs` | docs.python.org/3/library/pathlib.html | API reference, inline code everywhere |
| `python_peps` | peps.python.org/pep-0008/ | long technical text |
| `hn_thread` | news.ycombinator.com/item?id=8863 | forum: comments are the content |
| `github_readme` | github.com/psf/requests | app page, README inside heavy chrome |
| `bbc_news` | bbc.com/news | news index (listing, no article) |
| `blog_post` | paulgraham.com/greatwork.html | plain-HTML essay, almost no chrome |
| `mdn` | developer.mozilla.org/en-US/docs/Web/HTML/Element/table | reference, code samples, tables |
| `gov` | nasa.gov/missions/ | government landing/listing page |
| `rust_book` | doc.rust-lang.org/book/ch04-01-what-is-ownership.html | mdBook chapter, code listings |
| `recipe` | bbcgoodfood.com/recipes/classic-lasagne | recipe: list + steps + heavy ads/nav |

Fetch attempts for stackoverflow.com (403), lobste.rs (404) and gutenberg.org (503) failed and are not in the corpus.
