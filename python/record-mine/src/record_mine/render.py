from __future__ import annotations

_MAX_RECORD_CHARS = 500
_MAX_LINKS_PER_RECORD = 10
_BODY_LEAD_TRIM = " \t\xa0:|·,.-—"


def _render_text_led(text: str, links: tuple[tuple[str, str], ...], indent: str) -> str:
    line = f"{indent}- {text[:_MAX_RECORD_CHARS]}"
    if links:
        rendered = " · ".join(f"[{anchor or href}]({href})" for anchor, href in links[:_MAX_LINKS_PER_RECORD])
        line += f"\n{indent}  {rendered}"
    return line


def render_record(
    text: str,
    links: tuple[tuple[str, str], ...],
    depth: int,
    *,
    heading_text: str | None = None,
    heading_link: tuple[str, str] | None = None,
) -> str:
    indent = "  " * depth

    if heading_text is None:
        return _render_text_led(text, links, indent)

    lines: list[str] = []
    if heading_link is not None:
        _, href = heading_link
        lines.append(f"{indent}- [{heading_text}]({href})")
    else:
        lines.append(f"{indent}- {heading_text}")

    body = text.replace(heading_text, " ", 1)
    body = " ".join(body.split())
    body = body.strip(_BODY_LEAD_TRIM)
    body = body[:_MAX_RECORD_CHARS].strip()
    if body:
        lines.append(f"{indent}  {body}")

    heading_href = heading_link[1] if heading_link is not None else None
    remaining = [(a, h) for (a, h) in links if h != heading_href]
    if remaining:
        rendered = " · ".join(f"[{anchor or href}]({href})" for anchor, href in remaining[:_MAX_LINKS_PER_RECORD])
        lines.append(f"{indent}  {rendered}")

    return "\n".join(lines)
