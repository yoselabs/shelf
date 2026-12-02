#!/bin/sh
# Fetch the real-web corpus for run_html_bench.py into corpus/html/ (git-ignored: the pages carry
# their publishers' public keys, which the repo's secret scan rightly refuses). Pages change over
# time, so the 2026-12-02 results are tied to that day's fetch; re-fetching gives a new dated run.
set -eu
cd "$(dirname "$0")/corpus/html"
UA="Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 Chrome/120 Safari/537.36"
get() { curl -sSL -m 30 -A "$UA" -o "$1.html" "$2"; }
get wikipedia_article https://en.wikipedia.org/wiki/Markdown
get wikipedia_table https://en.wikipedia.org/wiki/List_of_programming_languages_by_type
get python_docs https://docs.python.org/3/library/pathlib.html
get python_peps https://peps.python.org/pep-0008/
get hn_thread "https://news.ycombinator.com/item?id=8863"
get github_readme https://github.com/psf/requests
get bbc_news https://www.bbc.com/news
get blog_post https://www.paulgraham.com/greatwork.html
get mdn https://developer.mozilla.org/en-US/docs/Web/HTML/Element/table
get gov https://www.nasa.gov/missions/
get rust_book https://doc.rust-lang.org/book/ch04-01-what-is-ownership.html
get recipe https://www.bbcgoodfood.com/recipes/classic-lasagne
