# HTML path bench: web extractor and clean renderer (shelf-4x0, 2026-12-02)

BENCH per ADR 0011. Two contested inherited choices in `convert_html`:

- **Q1** `web_page` kind uses **trafilatura**, falling back to html2text. Is that the best web extractor?
- **Q2** `clean` kind uses **html2text**. Is that the right canonical renderer, vs **markdownify**?

Harness: `bench/run_html_bench.py` (re-runnable, isolated `uv run --with`, nothing becomes a dependency).
Versions: trafilatura 1.12.2 (also spot-checked 2.0.0), html2text 2025.4.15, markdownify 1.2.3,
readability-lxml (latest at run time), mammoth for the docx fragments.
Corpus: 12 real pages fetched 2026-12-02 (`bench/fetch_html_corpus.sh`; snapshots git-ignored, so a re-run re-fetches and the pages will have drifted), listed in `bench/corpus/README.md`; plus the 6 docx
fixtures through mammoth, plus 6 article fragments cut from the corpus pages (main-content element only).
Grade is model-free: per page, hand-picked **MUST** phrases from the main content (recall) and **JUNK**
phrases from the site chrome (leak); a MUST phrase absent from the page's own visible text is dropped
before scoring. Counts do not measure reading quality, only presence. The anchors are one author's picks.

## Q1: web extraction

| extractor | MUST recall | JUNK leaked | total secs |
|---|---:|---:|---:|
| **trafilatura** (current) | 56/58 | 5/50 | 1.7 to 5.7 (first-call import cost dominates) |
| html2text only (no extraction) | 58/58 | **42/50** | 0.5 |
| markdownify only | 58/58 | **42/50** | 1.0 |
| readability-lxml, then html2text | **33/58** | 0/50 | 0.9 |

- **No extraction** keeps everything, chrome included: 42 of 50 junk phrases leak, output is 2 to 12x larger
  (GitHub README: 15.6 KB vs 1.8 KB; recipe 26 KB vs 2.2 KB; NASA 29 KB vs 7 KB).
- **readability** cuts chrome as well but is at half recall or worse on 6 of 12 pages (python_docs 0/5, hn_thread 0/5,
  gov 0/3, bbc_news 1/4, mdn 2/5, python_peps 2/5). It cannot serve docs, forums or listings.
- **trafilatura** misses 2 phrases: the blog essay's title (carried by an image, not text) and the recipe's
  `Ingredients` heading. Both are chrome-shaped loss, not body loss.
- The 5 leaked junk hits are short generic words (`Contents`, `login`, `Contact`, `Suggested Searches`) that
  also occur in body text on forum and landing pages.
- Comments: `include_comments=True` changed the output on two pages only: `hn_thread` +751 chars, `python_peps` -526 chars
  (the default already returned the HN comment text). No recall change. Per-page-class handling stays with the caller, as `convert_html` documents.

### Defects in trafilatura found on the way (kept as follow-ups, not shipped)

1. **Paragraph split after inline code.** Markdown output breaks the paragraph at every inline `<code>`:
   `...which class is\nright for your task, `Path`\n\nis most likely what you need.` (docs.python.org pathlib).
   Count of "backtick, blank line, lowercase continuation": python_docs 391 (html2text: 0), mdn 158 (0),
   python_peps 136 (0), rust_book 106 (3), github_readme 10 (1). Same in trafilatura 2.0.0, so a version bump does not fix it.
2. **Fused words in list items** (`1 onionfinely chopped`, `1 celerystick, finely chopped` on the recipe):
   child element text concatenated without a space. Seen on the recipe page only.
3. **Listing pages** (bbc_news) come out as run-together headline+blurb text with no separators.

None is a reason to switch: every alternative tested is worse on chrome removal or recall (above).

### Q1 verdict: **KEEP trafilatura** for `web_page`; keep html2text as the empty-result fallback.

Evidence: only extractor with both high recall (56/58) and low chrome (5/50). Without it 84% of chrome
phrases leak; readability is at half recall or worse on half the pages.
Follow-up (not done here, a2web is live): a post-pass that rejoins the paragraph split in defect 1 needs its
own tests and an a2web check. Filed as a separate bead.

## Q2: clean rendering (mammoth output, real article fragments)

| fragment set | html2text | markdownify |
|---|---|---|
| word recall (words of 4+ letters) | 1.000 on all 12 fragments | 1.000 on all 12 |
| headings | equal on all | equal on all |
| table without `<th>` (every mammoth table; Wikipedia wikitable) | header row correct: `Metric\| FY24\| FY25` then `---\|---` | **blank header row, real header pushed into the body** (docx table_nested; 6 tables on one Wikipedia page, 1 on another) |
| code blocks | 4-space indent, no language fence | ``` fences (30 in rust_book, 28 in python_docs) |
| footnote | `[1]` plain, backref arrow kept as text | `[[1]](#footnote-1)`, backref as link |
| lists | 2-space indent, extra blank lines | tighter, canonical |
| speed | 0.00 to 0.08 s | 2 to 3x slower |
| dependency | already in convert-md | adds beautifulsoup4 + markdownify |

- markdownify's one table failure is on the exact path `clean` exists for: mammoth emits `<td>` only (the docx
  `table_nested` fixture), so every docx table would gain an empty header. html2text promotes the first row.
- markdownify's win is real but cosmetic for an LLM reader: fenced code and tighter lists. Neither lost a word.
- Emphasis: html2text writes `_em_`, markdownify `*em*`. Equivalent.

### Q2 verdict: **KEEP html2text** for `clean`.

Evidence: equal word recall and headings; correct tables on th-less HTML (markdownify wrong on every such table);
no new dependency; faster. Revisit if a consumer needs fenced code (a one-flag change would be to post-process
`<pre>`), not a renderer swap.

## What changed

Only `bench/` (harness, fetch script, corpus README, this file). `convert_html` is untouched, so no convert-md tag and no ledger row
are owed (the bead's "any change ships as a tag" clause does not trigger).

## Re-run

```bash
uv run --no-project --with trafilatura==1.12.2 --with html2text==2025.4.15 --with markdownify==1.2.3 \
    --with readability-lxml --with mammoth --with lxml python -I bench/run_html_bench.py --out /tmp/html-bench
```
