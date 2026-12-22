"""Isolated public reading workers. Never reuse a signed-in browser context."""

import asyncio
import time
from urllib.parse import urlsplit

from playwright.async_api import async_playwright, Error as PlaywrightError

from .browser import Browser, validate
from .runtime import digest


def route(intent):
    if intent in {"native", "desktop"}:
        return "native"
    if intent in {"signed_in", "interactive", "write"}:
        return "browser"
    if intent == "public_read":
        return "isolated_chrome"
    raise ValueError("Unknown intent")


def comparable(result):
    return {
        k: result.get(k)
        for k in ("count", "items", "texts", "truncated", "verification")
    }


async def fetch(page, job):
    start = time.monotonic()
    response = await page.goto(job["url"], wait_until="domcontentloaded", timeout=15000)
    if not response or not response.ok:
        raise RuntimeError("Navigation failed")
    if urlsplit(page.url).netloc != urlsplit(job["url"]).netloc:
        raise RuntimeError("Site changed")
    adapter = Browser()
    adapter.context = page.context
    adapter.page = page
    data = await adapter.execute(job["query"])
    return data, round((time.monotonic() - start) * 1000)


def validate_jobs(jobs, parallel):
    if not 1 <= len(jobs) <= 20 or not 1 <= parallel <= 4:
        raise ValueError("Use 1–20 reads and 1–4 workers")

    for job in jobs:
        if set(job) != {"url", "query"}:
            raise ValueError("Expected url and query only")
        validate({"action": "goto", "url": job["url"]})
        spec = job["query"]
        if spec["action"] not in ("read", "extract"):
            raise ValueError("Read-only pool")
        validate(spec)


async def batch(jobs, parallel=2, shadow_port=None):
    validate_jobs(jobs, parallel)
    if shadow_port is not None and not 1024 <= shadow_port <= 65535:
        raise ValueError("Invalid shadow port")
    limit = asyncio.Semaphore(parallel)
    async with async_playwright() as pw:
        chrome = await pw.chromium.launch(channel="chrome", headless=True)
        shadow = None
        if shadow_port:
            try:
                shadow = await pw.chromium.connect_over_cdp(
                    f"http://127.0.0.1:{shadow_port}", timeout=3000
                )
            except PlaywrightError:
                shadow = None

        async def worker(job):
            async with limit:

                async def read(engine):
                    ctx = await engine.new_context(accept_downloads=False)
                    try:
                        page = await ctx.new_page()
                        page.set_default_timeout(5000)
                        return await fetch(page, job)
                    finally:
                        await ctx.close()

                try:
                    data, ms = await read(chrome)
                except (
                    AssertionError,
                    ValueError,
                    RuntimeError,
                    TimeoutError,
                    PlaywrightError,
                ) as exc:
                    return {"status": "failed", "error": type(exc).__name__}
                result = {
                    "status": data.get("verification", "unverified"),
                    "engine": "chrome",
                    "elapsed_ms": ms,
                    "data": data,
                }
                if shadow_port:
                    result["shadow"] = {"status": "unavailable"}
                    if shadow:
                        try:
                            candidate, took = await asyncio.wait_for(read(shadow), 20)
                            same = digest(comparable(candidate)) == digest(
                                comparable(data)
                            )
                            result["shadow"] = {
                                "status": "match" if same else "mismatch",
                                "elapsed_ms": took,
                            }
                        except (
                            AssertionError,
                            ValueError,
                            RuntimeError,
                            TimeoutError,
                            PlaywrightError,
                        ) as exc:
                            result["shadow"] = {
                                "status": "failed",
                                "error": type(exc).__name__,
                            }
                return result

        try:
            return await asyncio.gather(*(worker(job) for job in jobs))
        finally:
            await chrome.close()
