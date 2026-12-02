"""HTML path bench (shelf-4x0): web extractors and clean renderers on a real-web corpus.

Run isolated, nothing here is a declared dependency (ADR 0011, step 3)::

    uv run --no-project --with trafilatura==1.12.2 --with html2text==2025.4.15 \
        --with markdownify==1.2.3 --with readability-lxml --with mammoth \
        python -I bench/run_html_bench.py [--out DIR]

Two questions, model-free grade, anchors judged by hand per page:

Q1 web extraction: trafilatura (convert_html's ``web_page`` path) vs html2text only (its
   fallback), markdownify only, readability-lxml then html2text.
Q2 clean render: html2text (convert_html's ``clean`` path) vs markdownify, on mammoth output
   of the docx fixtures and on real article fragments cut from the corpus pages.
"""

from __future__ import annotations

import argparse
import re
import time
from pathlib import Path

HERE = Path(__file__).parent
CORPUS = HERE / "corpus" / "html"
DOCX = HERE / "corpus" / "docx"

# page -> (MUST: main-content phrases the answer needs, JUNK: chrome phrases that should not be there)
ANCHORS: dict[str, tuple[list[str], list[str]]] = {
    "wikipedia_article": (
        ["lightweight markup language", "John Gruber", "Aaron Swartz", "CommonMark", "GitHub Flavored Markdown", "Setext"],
        ["Jump to content", "Toggle the table of contents", "Create account", "Wikimedia Foundation", "Privacy policy"],
    ),
    "wikipedia_table": (
        ["Haskell", "Prolog", "Smalltalk", "Fortran", "Erlang", "Scheme"],
        ["Jump to content", "Toggle the table of contents", "Create account", "Wikimedia Foundation", "Privacy policy"],
    ),
    "python_docs": (
        ["PurePath", "Path.glob", "Concrete paths", "Pure paths", "Path.mkdir", "Correspondence to tools in the os module"],
        ["Quick search", "Report a bug", "Navigation", "Python Software Foundation", "Show source"],
    ),
    "python_peps": (
        ["Guido van Rossum", "Code Lay-out", "Naming Conventions", "Programming Recommendations", "Tabs or Spaces"],
        ["Page Source (GitHub)", "Contents", "Python Software Foundation", "Theme"],
    ),
    "hn_thread": (
        ["curlftpfs", "plug and play", "Linux port", "USN journal", "leaky abstractions"],
        ["Guidelines", "FAQ", "Apply to YC", "Contact", "login"],
    ),
    "github_readme": (
        ["simple, yet elegant, HTTP library", "Keep-Alive & Connection Pooling", "Sessions with Cookie Persistence", "Python 3.10"],
        ["Sign in", "Navigation Menu", "Terms", "Privacy", "Notifications"],
    ),
    "bbc_news": (
        ["Warren Buffett", "Michael Caine", "Jensen Huang", "Kim"],
        ["Skip to content", "Terms of Use", "Cookies", "Advertise with us", "Sign In"],
    ),
    "blog_post": (
        ["How to Do Great Work", "curiosity", "Thanks to", "original"],
        [],
    ),
    "mdn": (
        ["colspan", "<caption>", "Technical summary", "Browser compatibility", "tabular data"],
        ["Skip to main content", "Change language", "Mozilla", "Sign in"],
    ),
    "gov": (
        ["A to Z List of Missions", "Artemis", "Upcoming"],
        ["Suggested Searches", "Español", "Skip to main content", "Privacy Policy"],
    ),
    "rust_book": (
        ["ownership", "The Stack and the Heap", "Ownership Rules", "String type", "borrow"],
        ["Keyboard shortcuts", "Toggle Table of Contents", "Coal", "Navy"],
    ),
    "recipe": (
        ["olive oil", "beef mince", "crème fraîche", "Heat the oil", "Ingredients", "Method"],
        ["Sign in", "Newsletter", "Save recipe", "Privacy"],
    ),
}


def _read(path: Path) -> str:
    return path.read_text(
        encoding="utf-8", errors="replace"
    )  # lossy-ok: input: scraped web pages of unknown charset, read for measurement only


def _norm(s: str) -> str:
    s = re.sub(r"[\\*_`#>|\[\]()]", " ", s)
    return re.sub(r"\s+", " ", s).casefold()


def _visible(html: str) -> str:
    from bs4 import BeautifulSoup

    soup = BeautifulSoup(html, "lxml")
    for t in soup(["script", "style", "noscript"]):
        t.decompose()
    return soup.get_text(" ")


def _h2t(html: str) -> str:
    import html2text

    c = html2text.HTML2Text()
    c.body_width = 0
    return c.handle(html)


def _mdify(html: str) -> str:
    import markdownify

    return markdownify.markdownify(html, heading_style="ATX")


def _traf(html: str, *, comments: bool = False) -> str:
    import trafilatura

    return trafilatura.extract(html, output_format="markdown", include_tables=True, include_comments=comments, include_links=False) or ""


def _traf_comments(html: str) -> str:
    return _traf(html, comments=True)


def _readability(html: str) -> str:
    import importlib

    document = importlib.import_module("readability").Document  # isolated install, not a declared dependency
    return _h2t(document(html).summary(html_partial=True))


EXTRACTORS = {
    "trafilatura": _traf,
    "trafilatura+comments": _traf_comments,
    "html2text-only": _h2t,
    "markdownify-only": _mdify,
    "readability+html2text": _readability,
}


def _struct(md: str) -> dict[str, int]:
    return {
        "headings": len(re.findall(r"^#{1,6} ", md, re.MULTILINE)),
        "list_items": len(re.findall(r"^\s*(?:[-*+]|\d+[.)]) ", md, re.MULTILINE)),
        "tables": len(re.findall(r"^\|?\s*:?-{3,}:?\s*\|", md, re.MULTILINE)),
        "empty_headers": len(re.findall(r"\A(?:\|\s*)+\n\|\s*-|^\|(?:\s*\|)+\s*\n\|\s*:?-{3}", md, re.MULTILINE)),
        "indented_code": len(re.findall(r"^(?: {4}|\t)\S", md, re.MULTILINE)),
        "fences": len(re.findall(r"^```", md, re.MULTILINE)),
        "links": len(re.findall(r"\[[^\]]*\]\([^)]*\)", md)),
    }


def q1(out: Path | None) -> str:
    rows = ["| page | extractor | chars | recall | junk | secs | missed |", "|---|---|---:|---:|---:|---:|---|"]
    totals: dict[str, list[float]] = {k: [0, 0, 0, 0, 0] for k in EXTRACTORS}  # must hit, must total, junk hit, junk total, secs
    notes: list[str] = []
    for page, (must, junk) in ANCHORS.items():
        html = _read(CORPUS / f"{page}.html")
        vis = _norm(_visible(html))
        gone = [m for m in must if _norm(m) not in vis]
        if gone:
            notes.append(f"{page}: anchors absent from the source text, dropped: {gone}")
        kept = [m for m in must if m not in gone]
        for name, fn in EXTRACTORS.items():
            t0 = time.monotonic()
            md = fn(html)
            dt = time.monotonic() - t0
            if out:
                (out / f"{page}.{name}.md").write_text(md)
            n = _norm(md)
            hit = sum(_norm(m) in n for m in kept)
            jh = sum(_norm(j) in n for j in junk)
            missed = "; ".join(m for m in kept if _norm(m) not in n)
            rows.append(f"| {page} | {name} | {len(md)} | {hit}/{len(kept)} | {jh}/{len(junk)} | {dt:.2f} | {missed} |")
            t = totals[name]
            t[0] += hit
            t[1] += len(kept)
            t[2] += jh
            t[3] += len(junk)
            t[4] += dt
    summary = ["| extractor | recall | junk leaked | total secs |", "|---|---:|---:|---:|"]
    for name, t in totals.items():
        summary.append(f"| {name} | {t[0]:.0f}/{t[1]:.0f} | {t[2]:.0f}/{t[3]:.0f} | {t[4]:.2f} |")
    return "\n".join(summary) + "\n\n" + "\n".join(rows) + "\n\n" + "\n".join(notes)


def _fragments() -> dict[str, str]:
    """Clean article fragments: the main-content element of real pages, no site chrome."""
    from bs4 import BeautifulSoup

    cuts = {
        "rust_book_main": ("rust_book", "main"),
        "pep_article": ("python_peps", "article"),
        "mdn_article": ("mdn", "article"),
        "wikipedia_content": ("wikipedia_article", "#mw-content-text"),
        "wikipedia_table_content": ("wikipedia_table", "#mw-content-text"),
        "python_docs_body": ("python_docs", "div.body"),
    }
    out = {}
    for name, (page, sel) in cuts.items():
        soup = BeautifulSoup(_read(CORPUS / f"{page}.html"), "lxml")
        el = soup.select_one(sel)
        if el:
            out[name] = str(el)
    return out


def _word_recall(src_html: str, md: str) -> float:
    words = re.findall(r"[^\W_]{4,}", _visible(src_html).casefold())
    have = set(re.findall(r"[^\W_]{4,}", md.casefold()))
    return sum(w in have for w in words) / max(len(words), 1)


def q2(out: Path | None) -> str:
    frags = _fragments()
    try:
        import mammoth

        for f in sorted(DOCX.glob("*.docx")):
            with f.open("rb") as fh:
                frags[f"docx:{f.stem}"] = mammoth.convert_to_html(fh).value
    except ImportError:
        pass
    header = (
        "| fragment | renderer | chars | word recall | headings | list items | tables | empty table headers "
        "| indented code lines | fences | links | secs |"
    )
    rows = [
        header,
        "|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for name, html in frags.items():
        for rn, fn in (("html2text", _h2t), ("markdownify", _mdify)):
            t0 = time.monotonic()
            md = fn(html)
            dt = time.monotonic() - t0
            if out:
                safe = name.replace(":", "_")
                (out / f"clean.{safe}.{rn}.md").write_text(md)
            s = _struct(md)
            cells = [name, rn, len(md), f"{_word_recall(html, md):.3f}", *s.values(), f"{dt:.2f}"]
            rows.append("| " + " | ".join(str(c) for c in cells) + " |")
    return "\n".join(rows)


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--out", type=Path, default=None, help="write every rendered markdown here (not committed)")
    a = ap.parse_args()
    if a.out:
        a.out.mkdir(parents=True, exist_ok=True)
    print("## Q1 web extraction\n\n" + q1(a.out))
    print("\n## Q2 clean render\n\n" + q2(a.out))


if __name__ == "__main__":
    main()
