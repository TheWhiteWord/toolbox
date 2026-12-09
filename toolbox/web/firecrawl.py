"""Firecrawl Local operations: scrape, map, crawl, batch scrape.

Pure logic + plain HTTP — no Hermes imports, so apps import this module
directly while the plugin layer (``tool.py``) is only schemas + config.

- :func:`scrape` — one page; formats markdown/html/rawHtml/links, plus
  screenshot saved to a PNG file (the API returns a base64 data-URI,
  too heavy for an agent payload)
- :func:`map_site` — sitemap-driven URL discovery, no pages fetched
- :func:`crawl` — bounded site walk; the async job is polled to
  completion inside the call (partial data + ``job_id`` on deadline)
- :func:`batch_scrape` — a URL list scraped in parallel, polled the same
  way; ``job_id`` on both resumes a poll on a later call

The local engine (``firecrawl-local``, Firecrawl v2 API) reports the
origin page's own status in ``metadata.statusCode`` even on success —
it is surfaced as ``status_code`` on every page so a 404 never reads as
content.
"""
from __future__ import annotations

import base64
import json
import re
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

DEFAULT_BASE = "http://localhost:3002"
_TIMEOUT = 120          # one scrape; JS pages render through local Chrome
_JOB_TIMEOUT = 30       # one status poll
JOB_DEADLINE = 300.0    # total wait for a crawl/batch job inside one call
FORMATS = ("markdown", "html", "rawHtml", "links", "screenshot")
_CRAWL_FORMATS = ("markdown", "html", "rawHtml", "links")  # no screenshot en masse

_sleep = time.sleep
_monotonic = time.monotonic


class FirecrawlError(RuntimeError):
    """Firecrawl call failed (unreachable, HTTP error, or invalid input)."""


def _fail(message: str) -> "FirecrawlError":
    return FirecrawlError(message)


# --- HTTP ----------------------------------------------------------------------

def _request(base_url: str, path: str, payload: dict | None, timeout: int) -> dict:
    url = f"{base_url.rstrip('/')}{path}"
    data = json.dumps(payload).encode() if payload is not None else None
    headers = {"Content-Type": "application/json"} if payload is not None else {}
    req = urllib.request.Request(url, data=data, headers=headers,
                                 method="POST" if payload is not None else "GET")
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            body = resp.read()
    except urllib.error.HTTPError as exc:
        try:
            err = json.loads(exc.read())
            message = f"{err.get('code', exc.code)}: {err.get('error', '')}".strip(": ")
        except Exception:  # noqa: BLE001 - non-JSON error body
            message = f"HTTP {exc.code}"
        raise _fail(f"Firecrawl Local returned {message}") from exc
    except urllib.error.URLError as exc:
        raise _fail(f"could not reach Firecrawl Local at {base_url}: {exc.reason}") from exc
    try:
        parsed = json.loads(body)
    except ValueError as exc:
        raise _fail(f"could not parse Firecrawl response as JSON: {exc}") from exc
    if not isinstance(parsed, dict) or not parsed.get("success"):
        code = parsed.get("code", "unknown") if isinstance(parsed, dict) else "unknown"
        message = parsed.get("error", "unknown error") if isinstance(parsed, dict) else str(parsed)
        raise _fail(f"{code}: {message}")
    return parsed


# --- helpers -------------------------------------------------------------------

def _validate_formats(formats: list[str] | None, allowed: tuple[str, ...]) -> list[str]:
    if not formats:
        return ["markdown"]
    bad = [f for f in formats if f not in allowed]
    if bad:
        raise _fail(f"unknown format(s) {', '.join(bad)}. Valid: {', '.join(allowed)}")
    return list(formats)


def _slugify(url: str) -> str:
    """Host+path of *url* as a filename-safe slug."""
    parsed = urllib.parse.urlparse(url)
    text = f"{parsed.netloc}{parsed.path}".strip("/")
    slug = re.sub(r"[^a-zA-Z0-9]+", "-", text).strip("-").lower()
    return (slug or "page")[:80]


def save_screenshot(directory: str | Path, url: str, data_uri: str,
                    now: float | None = None) -> Path:
    """Decode a ``data:image/png;base64,...`` URI into a PNG file and return
    its path. One file per screenshot: slug + timestamp."""
    if not isinstance(data_uri, str) or "," not in data_uri:
        raise _fail("screenshot payload is not a data URI")
    raw = base64.b64decode(data_uri.split(",", 1)[1])
    if not raw.startswith(b"\x89PNG"):
        raise _fail("screenshot payload is not a PNG")
    out_dir = Path(directory)
    out_dir.mkdir(parents=True, exist_ok=True)
    stamp = time.strftime("%Y%m%d-%H%M%S", time.localtime(now or time.time()))
    path = out_dir / f"{_slugify(url)}-{stamp}.png"
    path.write_bytes(raw)
    return path


def _prune_doc(doc: dict, screenshot_dir: str | None) -> dict:
    """A scraped document (scrape/crawl/batch) -> the agent-facing shape:
    page facts inline, only requested content keys, screenshot to file."""
    if not isinstance(doc, dict):
        return {}
    metadata = doc.get("metadata") or {}
    out: dict = {
        "url": metadata.get("url") or metadata.get("sourceURL"),
        "title": metadata.get("title", ""),
        "status_code": metadata.get("statusCode"),
        "engine": metadata.get("engine", ""),
    }
    if metadata.get("numPages"):
        out["num_pages"] = metadata["numPages"]
    for key in _CRAWL_FORMATS:
        if doc.get(key):
            out[key] = doc[key]
    if doc.get("warning"):
        out["warning"] = doc["warning"]
    shot = doc.get("screenshot")
    if isinstance(shot, str) and shot.startswith("data:"):
        if screenshot_dir:
            out["screenshot"] = str(save_screenshot(screenshot_dir, out.get("url") or "page", shot))
        else:
            out["warning"] = (out.get("warning", "") +
                              " screenshot skipped: no output directory configured").strip()
    return out


# --- operations ----------------------------------------------------------------

def scrape(base_url: str, url: str, *, formats: list[str] | None = None,
           only_main_content: bool = True, include_tags: list[str] | None = None,
           exclude_tags: list[str] | None = None, wait_for: int | None = None,
           screenshot_dir: str | None = None) -> dict:
    """Scrape one page. Returns page facts (url, title, status_code, engine)
    plus one key per requested format; ``screenshot`` becomes a saved
    ``output_path``."""
    url = (url or "").strip()
    if not url:
        raise _fail("empty url")
    fmts = _validate_formats(formats, FORMATS)
    payload: dict = {"url": url, "formats": fmts,
                     "onlyMainContent": bool(only_main_content)}
    if include_tags:
        payload["includeTags"] = list(include_tags)
    if exclude_tags:
        payload["excludeTags"] = list(exclude_tags)
    if wait_for:
        payload["waitFor"] = int(wait_for)
    data = _request(base_url, "/v2/scrape", payload, _TIMEOUT)["data"]
    page = _prune_doc(data, screenshot_dir)
    page["requested_url"] = url
    return page


def map_site(base_url: str, url: str, *, search: str | None = None,
             limit: int | None = None, include_subdomains: bool = False) -> dict:
    """Discover a site's URLs from its sitemaps and start page — no pages
    fetched, no content returned."""
    url = (url or "").strip()
    if not url:
        raise _fail("empty url")
    payload: dict = {"url": url}
    if search:
        payload["search"] = search
    if limit:
        payload["limit"] = int(limit)
    if include_subdomains:
        payload["includeSubdomains"] = True
    data = _request(base_url, "/v2/map", payload, _JOB_TIMEOUT)
    links = [entry.get("url") for entry in (data.get("links") or [])
             if isinstance(entry, dict) and entry.get("url")]
    return {"url": url, "links": links, "returned": len(links),
            "search": search or None}


def _poll_job(base_url: str, kind: str, job_id: str,
              screenshot_dir: str | None, deadline: float) -> dict:
    """Poll a crawl/batch job to completion. On the deadline returns the
    partial data with ``job_id`` so a later call can resume the poll."""
    start = _monotonic()
    while True:
        status = _request(base_url, f"/v2/{kind}/{job_id}", None, _JOB_TIMEOUT)
        state = status.get("status", "unknown")
        if state != "scraping":
            pages = [_prune_doc(doc, screenshot_dir)
                     for doc in (status.get("data") or [])]
            pages = [p for p in pages if p]
            return {
                "status": state,
                "job_id": job_id,
                "total": status.get("total", len(pages)),
                "completed": status.get("completed", len(pages)),
                "pages": pages,
                "errors": status.get("errors") or [],
            }
        if _monotonic() - start > deadline:
            pages = [_prune_doc(doc, screenshot_dir)
                     for doc in (status.get("data") or [])]
            return {
                "status": "scraping",
                "job_id": job_id,
                "total": status.get("total", 0),
                "completed": status.get("completed", 0),
                "pages": [p for p in pages if p],
                "errors": status.get("errors") or [],
                "hint": (f"still scraping after {int(deadline)}s; partial pages "
                         f"included. Re-call with job_id '{job_id}' to get the rest "
                         "(the job lives server-side for up to an hour)"),
            }
        _sleep(1.0)


def crawl(base_url: str, url: str | None = None, *, job_id: str | None = None,
          limit: int = 10, max_depth: int | None = None,
          include_paths: list[str] | None = None,
          exclude_paths: list[str] | None = None,
          formats: list[str] | None = None, only_main_content: bool = True,
          screenshot_dir: str | None = None, deadline: float = JOB_DEADLINE) -> dict:
    """Walk a site from a start URL, scraping each page found (up to
    *limit*). With *job_id*, resume polling a crawl started earlier."""
    if job_id:
        return _poll_job(base_url, "crawl", job_id, screenshot_dir, deadline)
    url = (url or "").strip()
    if not url:
        raise _fail("empty url")
    fmts = _validate_formats(formats, _CRAWL_FORMATS)
    payload: dict = {"url": url, "limit": max(int(limit), 1),
                     "scrapeOptions": {"formats": fmts,
                                       "onlyMainContent": bool(only_main_content)}}
    if max_depth:
        payload["maxDiscoveryDepth"] = int(max_depth)
    if include_paths:
        payload["includePaths"] = list(include_paths)
    if exclude_paths:
        payload["excludePaths"] = list(exclude_paths)
    started = _request(base_url, "/v2/crawl", payload, _JOB_TIMEOUT)
    return _poll_job(base_url, "crawl", started["id"], screenshot_dir, deadline)


def batch_scrape(base_url: str, urls: list[str] | None, *, job_id: str | None = None,
                 formats: list[str] | None = None, only_main_content: bool = True,
                 include_tags: list[str] | None = None,
                 exclude_tags: list[str] | None = None,
                 screenshot_dir: str | None = None,
                 deadline: float = JOB_DEADLINE) -> dict:
    """Scrape a list of pages in parallel. With *job_id*, resume polling a
    batch started earlier."""
    if job_id:
        return _poll_job(base_url, "batch/scrape", job_id, screenshot_dir, deadline)
    clean = [u.strip() for u in (urls or []) if str(u).strip()]
    if not clean:
        raise _fail("empty url list")
    fmts = _validate_formats(formats, _CRAWL_FORMATS)
    payload: dict = {"urls": clean,
                     "formats": fmts,
                     "onlyMainContent": bool(only_main_content)}
    if include_tags:
        payload["includeTags"] = list(include_tags)
    if exclude_tags:
        payload["excludeTags"] = list(exclude_tags)
    started = _request(base_url, "/v2/batch/scrape", payload, _JOB_TIMEOUT)
    return _poll_job(base_url, "batch/scrape", started["id"], screenshot_dir, deadline)
