from __future__ import annotations

from typing import TYPE_CHECKING

import pytest
from blueprint.design_rules import node_design

if TYPE_CHECKING:
    from pathlib import Path


@pytest.mark.parametrize("suffix", ["ts", "tsx", "js"])
@pytest.mark.parametrize(
    ("rule", "red", "green"),
    [
        ("node-swallowed-error", "try { work(); } catch (e) { /* ignored */ }", "try { work(); } catch (e) { report(e); }"),
        ("node-swallowed-error", "p.catch(() => {});", "p.catch(e => { throw e; });"),
        ("node-swallowed-error", "p.catch(e => false);", "p.catch(e => recover(e));"),
        (
            "node-boolean-behavior",
            "function load(force = false) { if (force) reload(); }",
            "function load(force = false) { return send(force); }",
        ),
        (
            "node-boolean-behavior",
            "function load(force: boolean): string { return force ? a() : b(); }",
            "function setVisible(v: boolean) { if (v) show(); }",
        ),
        ("node-fixed-test-wait", "await page.waitForTimeout(100);", 'await page.waitForSelector("ready");'),
        ("node-fixed-test-wait", "await new Promise(r => setTimeout(r, 100));", "vi.advanceTimersByTime(100);"),
        ("node-fixed-test-wait", "await sleep(100);", "await sleep(backoff);"),
    ],
)
def test_planted_and_accepted(tmp_path: Path, suffix: str, rule: str, red: str, green: str) -> None:
    path = f"app.test.{suffix}"
    (tmp_path / path).write_text(red)
    found = node_design.scan(tmp_path, [path], [path])
    assert len(found[rule, path]) == 1
    (tmp_path / path).write_text(green)
    assert (rule, path) not in node_design.scan(tmp_path, [path], [path])


def test_copies_use_whole_repo_but_report_selected_files(tmp_path: Path) -> None:
    body = "const result = items.map(x => x.value); result.sort(); return result.filter(Boolean);"
    (tmp_path / "a.ts").write_text("function first(items) {" + body + "}")
    (tmp_path / "b.ts").write_text("function second(items) { /* copied */" + body + "}")
    found = node_design.scan(tmp_path, ["a.ts"], ["a.ts", "b.ts"])
    assert len(found["node-copied-helper", "a.ts"]) == 1
    assert all(path == "a.ts" for _, path in found)
    (tmp_path / "b.ts").write_text("function second(items) { return items; }")
    assert not node_design.scan(tmp_path, ["a.ts"], ["a.ts", "b.ts"])


@pytest.mark.parametrize(
    "source",
    [
        "function forward(v: boolean) { return send(v); }",
        "function isReady(v: unknown): v is boolean { return typeof v === 'boolean'; }",
        "function Widget({visible}: Props) { return visible ? <A/> : <B/>; }",
        "try { work(); } catch (e) { throw new Error('failed', {cause: e}); }",
        "try { work(); } catch (e) { if (e instanceof Missing) return null; throw e; }",
        "const literal = 'try {} catch {}';",
        "vi.advanceTimersByTime(100);",
    ],
)
def test_accepted_data_and_error_handling(tmp_path: Path, source: str) -> None:
    (tmp_path / "app.test.tsx").write_text(source, encoding="utf-8")
    assert not node_design.scan(tmp_path, ["app.test.tsx"], ["app.test.tsx"])


@pytest.mark.parametrize(
    ("source", "expected"),
    [
        ("function load(force?: boolean) { if (force) reload(); }", True),
        ("function forward(force?: boolean) { return send(force); }", False),
        ("const render = ({ open }: { open: boolean }) => { return open ? <A/> : <B/>; };", False),
        ("const render = ({ open }: { open: boolean }) => open ? <A/> : <B/>;", False),
        ("const render = ({ open }: { open: boolean }) => { return open ? <><A/></> : <B/>; };", False),
        ("const choose = ({ open }: { open: boolean }) => { return open ? first() : second(); };", True),
        ("const choose = ({ open }: { open?: boolean }) => { return open ? first() : second(); };", True),
        ("function compare(force?: boolean) { if (force && x < y) reload(); }", True),
    ],
)
def test_boolean_parameters_and_jsx_rendering(tmp_path: Path, source: str, *, expected: bool) -> None:
    path = "app.tsx"
    (tmp_path / path).write_text(source, encoding="utf-8")
    found = node_design.scan(tmp_path, [path], [path])
    assert (("node-boolean-behavior", path) in found) is expected
