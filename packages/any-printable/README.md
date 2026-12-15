# any-printable

**Untrusted text made safe to print.** A person's or an agent's text must not carry a control, format, surrogate,
private-use, unassigned or line-separator character into a terminal, a commit message (a fake trailer line) or a
tracker comment. Standard library only; pure functions.

**Default view:** `one_line(text, cap)` for anything that goes on one line; `check(text)` to refuse rather than reduce.

**Opt-ins:** `strip_ansi(text)` to remove terminal escape sequences while keeping other text; `block(text, line, total, indent)` for multi-line output; `title_line(text, cap, tail)` for a title with a fixed tail.

```python
from any_printable import block, check, one_line, strip_ansi, title_line

bad = check(text)                       # None, or Unprintable(index, char, category) for the first offender
plain = strip_ansi(text)                # remove ANSI sequences, preserving other controls and whitespace
line = one_line(text, cap=300)          # one printable line, whitespace runs collapsed, at most 300 characters
shown = block(text)                     # many lines, each through one_line, at most 20000 characters in all
title = title_line(text, 72, tail=" (#4)")   # cut at a word boundary with an ellipsis; the tail is never cut
```

## Rules

- **`check(text)`** returns `None` or `Unprintable(index, char, category)`: the first character whose Unicode category is
  `C*` (control, format, surrogate, private use, unassigned). Space, tab and newline are not offenders here; `one_line`
  turns them into single spaces.
- **`strip_ansi(text)`** removes CSI (`ESC [` parameters/intermediates/final), OSC (`ESC ]` through BEL, ST (`ESC \`), or end of text), and two-byte `ESC @-_` sequences. Other text, including a lone ESC, stays unchanged.
- **`one_line(text, cap=300)`**: ANSI sequences vanish, then every remaining `C*` character becomes a space, every whitespace run (line and paragraph
  separators included) one space, the result is cut at `cap` and stripped on the right.
- **`block(text, line=2000, total=20000, indent=20)`**: ANSI sequences vanish before splitting lines; each line through `one_line` (at most `line` characters), its
  leading spaces kept up to `indent`; more than `total` characters ends in `[shortened]`.
- **`title_line(text, cap, tail="")`**: one line that with `tail` fits `cap`; a longer one is cut at a word boundary and
  ends in an ellipsis. `tail` is never cut: a `tail` leaving under 2 characters of room still follows 2 of the text.
