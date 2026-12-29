# page-tsv

Type-driven, consumer-aware rendering of tool results. The **whole wire format in
one owner**, so an LLM-facing renderer and a code/machine one can't drift.

## The seam

```python
from page_tsv import Page, render_json, render_llm

class Task(BaseModel):
    id: int
    title: str

page = Page[Task](items=[Task(id=1, title="ship it")])

render_llm(page)        # JSON envelope, items compressed to an embedded TSV string
render_json(page)       # plain JSON, for a code or machine consumer — items stays a list of objects
```

The caller picks the view, never sniffed from ambient context. That is the whole
trick: the compression decision lives with the caller, and one implementation
serves every consumer.

## CLI output policy

```python
from page_tsv import choose_format, encode_document

fmt = choose_format(flag=args.format, env=environ.get("X_FORMAT"), tty=sys.stdout.isatty(), tabular=is_table)
# flag, then non-empty env, then: terminal -> TEXT, capture -> TSV for a table, JSON for nested.
# An invalid winning value raises ValueError; a flag wins even over an invalid env.
```

The caller renders `TEXT` (its own wording), a table as `lean_wire.encode_tsv`, nested data as `encode_document`
(one JSON line) or, for explicit TSV, `encode_fields` (a `field`/`value` table).

## Type routing

`infer_format_hint` / `build_encoding_plan` map a return-type annotation to a
static plan, no runtime value needed:

| annotation | plan |
| --- | --- |
| `Page[ScalarRow]` | `page-tsv` (JSON envelope + embedded TSV `items`) |
| `list[ScalarRow]` | `tsv` |
| `Model` with a flat-array field | `envelope` (that field → TSV blob) |
| anything unproven-tabular | `json` |

"Scalar row" = a `BaseModel` whose fields are all scalar after
`model_dump(mode="json")`.

## After-the-fact encoders

A result middleware that only sees the already-plain payload (post-serialization)
uses `render_plain(payload, plan)`, `encode_page_tsv_dict(payload)`, and
`encode_envelope(value, tsv_fields)` to reproduce the same wire bytes.

## Composition

Built on [`lean-wire`](../lean-wire) for the line-oriented TSV codec and
empty-field pruning.
