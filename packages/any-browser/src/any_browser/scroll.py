from __future__ import annotations

import asyncio
import time
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    import logging

    from ._driver import DriverPage


async def scroll_and_retry(page: DriverPage, original_html: str, *, log: logging.Logger) -> str:
    log.info("StageStarted", extra={"fields": {"t_ms": 0, "step": "browser_scroll_retry"}})
    start = time.perf_counter()
    larger = original_html
    outcome = "smaller"
    try:
        await page.evaluate("window.scrollTo(0, document.body.scrollHeight)")
        try:
            await page.wait_for_load_state("networkidle", timeout=2_000)
        except Exception:
            await asyncio.sleep(0.5)
        retry_html = await page.content()
        if len(retry_html) > len(original_html):
            larger = retry_html
            outcome = "larger"
    except Exception:
        outcome = "timeout"
    dur_ms = int((time.perf_counter() - start) * 1000)
    fields = {"t_ms": 0, "step": "browser_scroll_retry", "verdict": "ok", "dur_ms": dur_ms, "extra": {"outcome": outcome}}
    log.info("StageEnded", extra={"fields": fields})
    return larger
