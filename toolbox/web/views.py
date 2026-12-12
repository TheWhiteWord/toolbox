"""Markdown view model: read less, keep the evidence.

Pure functions over a markdown string — no HTTP, no Hermes, stdlib only, so
this module is unit-testable on its own and importable by any application.

The transport stays in :mod:`firecrawl`; views are applied here so
``scrape``, ``batch_scrape`` and ``crawl`` share one implementation and a
backend swap never changes the agent-facing contract.

A page is parsed into headings (with stable ``sN`` ids) and blocks
(paragraph, list item, table row, code), each carrying the path of its
enclosing headings. Views then select from that structure:

- :func:`toc` — the outline, with per-section sizes
- :func:`section` — one section and its subsections, by id or title
- :func:`focus` — the passages that answer a question, best first
- :func:`must_contain` — presence/absence verdicts for up to eight needles
- :func:`truncate` — the plain read, bounded, with a continuation offset

:func:`apply` is the single entry point the plugin layer calls; it also
enforces that the content views are mutually exclusive.
"""
from __future__ import annotations

import math
import re
from dataclasses import dataclass

DEFAULT_MAX_CHARS = 12000
# A crawl returns many pages in one payload: per-page caps alone let a
# 25-page walk fill the context several times over.
DEFAULT_TOTAL_CHARS = 48000
_MINCAP = 500
MAX_FOCUS_PASSAGES = 5
MAX_NEEDLES = 8
_EXCERPT_CHARS = 220
_EXCERPT_LEAD = 80

_HEADING = re.compile(r"^(#{1,6})[ \t]+(.+?)[ \t]*#*[ \t]*$")
_FENCE = re.compile(r"^[ \t]*(?:```|~~~)")
_LIST_ITEM = re.compile(r"^[ \t]*(?:[-*+]|\d{1,3}[.)])[ \t]+")
_TABLE_ROW = re.compile(r"^[ \t]*\|")
_TOKEN = re.compile(r"[^\W_]+", re.UNICODE)
_REGEX_NEEDLE = re.compile(r"^/(.*)/([imsx]*)$", re.DOTALL)
_LINK = re.compile(r"\[([^\]]*)\]\([^)]*\)")
_CODE_SPAN = re.compile(r"`([^`]*)`")
_EMPHASIS = re.compile(r"(\*\*|__|\*|_)(.+?)\1")

# Small embedded list: enough to stop "the/what/is" from dominating ranking.
_STOP = frozenset(
    "a an and any are as at be been but by can could do does did for from had has "
    "have how if in into is it its may might must no not of on or our so than that "
    "the their them then there these they this to up us was we were what when where "
    "which who why will with would you your".split()
)


class ViewError(ValueError):
    """Invalid or conflicting view parameters."""


def _int_arg(args: dict, key: str, default: int) -> int:
    """Coerce a numeric argument, refusing a value the agent cannot have
    meant — ``max_chars: "big"`` must read as a mistake, not as a crash
    message from ``int()``."""
    value = args.get(key)
    if value is None or value == "":
        return default
    if isinstance(value, bool):
        raise ViewError(f"{key} must be an integer, got a boolean")
    try:
        return int(value)
    except (TypeError, ValueError):
        raise ViewError(f"{key} must be an integer, got {value!r}")


def _needle_list(value) -> list | None:
    """``must_contain`` arrives as a list, but a model may send one string.
    Iterating that string would silently ask about single characters and
    report a match on any page containing them."""
    if value is None:
        return None
    if isinstance(value, str):
        return [value] if value.strip() else None
    if isinstance(value, (list, tuple)):
        return [str(v) for v in value if str(v).strip()] or None
    return [str(value)]


@dataclass(frozen=True)
class Heading:
    level: int
    title: str
    sid: str
    start: int
    end: int
    path: tuple[str, ...]


@dataclass(frozen=True)
class Block:
    kind: str
    text: str
    start: int
    end: int
    sid: str | None
    path: tuple[str, ...]


@dataclass(frozen=True)
class Doc:
    markdown: str
    headings: tuple[Heading, ...]
    blocks: tuple[Block, ...]


# --- parsing -------------------------------------------------------------------

def _classify(body: str) -> str:
    if _FENCE.match(body):
        return "code"
    if _TABLE_ROW.match(body):
        return "table_row"
    if _LIST_ITEM.match(body):
        return "list_item"
    return "para"


def _clean_title(title: str) -> str:
    """Headings scraped from real pages carry link and code markup —
    ``[Task cancellation](https://…#id5)``. Titles are matched against and
    cited by the agent, so keep the words and drop the markup."""
    text = _LINK.sub(r"\1", title)
    text = _CODE_SPAN.sub(r"\1", text)
    text = _EMPHASIS.sub(r"\2", text)
    return " ".join(text.split()).strip()


def parse(markdown: str) -> Doc:
    """Split markdown into headings and blocks, assigning ``sN`` ids in
    document order. Code fences are kept whole and never treated as
    headings — the usual failure when scraping a page that quotes markdown."""
    text = markdown or ""
    headings: list[Heading] = []
    blocks: list[Block] = []
    stack: list[tuple[int, str]] = []
    pending: list[str] = []
    pending_start = 0
    in_code = False
    sid: str | None = None
    path: tuple[str, ...] = ()
    counter = 0
    offset = 0

    def flush(end: int) -> None:
        nonlocal pending
        if not pending:
            return
        body = "\n".join(pending).strip("\n")
        if body.strip():
            blocks.append(Block(_classify(body), body, pending_start, end, sid, path))
        pending = []

    for raw in text.splitlines(keepends=True):
        line = raw.rstrip("\r\n")
        start = offset
        offset += len(raw)

        if in_code:
            pending.append(line)
            if _FENCE.match(line):
                in_code = False
                flush(offset)
            continue

        if _FENCE.match(line):
            if not pending:
                pending_start = start
            pending.append(line)
            in_code = True
            continue

        match = _HEADING.match(line)
        if match:
            flush(start)
            level = len(match.group(1))
            title = _clean_title(match.group(2))
            while stack and stack[-1][0] >= level:
                stack.pop()
            stack.append((level, title))
            counter += 1
            sid = f"s{counter}"
            path = tuple(name for _, name in stack)
            headings.append(Heading(level, title, sid, start, offset, path))
            continue

        if not line.strip():
            flush(start)
            continue

        if not pending:
            pending_start = start
        pending.append(line)

    flush(offset)
    return Doc(text, tuple(headings), tuple(blocks))


def _section_span(doc: Doc, index: int) -> tuple[int, int]:
    """Character span of heading *index*, up to the next heading of the same
    or shallower level."""
    head = doc.headings[index]
    end = len(doc.markdown)
    for later in doc.headings[index + 1:]:
        if later.level <= head.level:
            end = later.start
            break
    return head.start, end


def _find_heading(doc: Doc, ref: str) -> tuple[int | None, str | None]:
    """Resolve a section reference: ``sN`` id, exact title, or a unique
    case-insensitive substring. Returns ``(index, error)``."""
    want = (ref or "").strip()
    if not want:
        return None, "empty section reference"
    lowered = want.lower()
    for i, head in enumerate(doc.headings):
        if head.sid.lower() == lowered:
            return i, None
    for i, head in enumerate(doc.headings):
        if head.title.lower() == lowered:
            return i, None
    hits = [i for i, head in enumerate(doc.headings) if lowered in head.title.lower()]
    if len(hits) == 1:
        return hits[0], None
    if not hits:
        available = ", ".join(f"{h.sid}={h.title!r}" for h in doc.headings) or "none"
        return None, f"no section matching {want!r}. Sections: {available}"
    options = ", ".join(f"{doc.headings[i].sid}={doc.headings[i].title!r}" for i in hits)
    return None, f"ambiguous section {want!r}; matches {options}"


# --- views ---------------------------------------------------------------------

def truncate(text: str, max_chars: int, offset: int = 0) -> dict:
    """Bounded read with a continuation offset, measured in characters."""
    text = text or ""
    total = len(text)
    start = max(int(offset), 0)
    limit = max(int(max_chars), 1)
    chunk = text[start:start + limit]
    end = start + len(chunk)
    return {
        "text": chunk,
        "chars": total,
        "returned": len(chunk),
        "next_offset": end if end < total else None,
        "truncated": end < total,
    }


def toc(doc: Doc, max_depth: int | None = None,
        max_chars: int = DEFAULT_MAX_CHARS) -> dict:
    """The outline only — no body. Cheapest way to see what a page holds.

    Capped like every other view: a generated index page can carry hundreds
    of headings, and an outline that blows up the context is the same
    failure it exists to prevent.
    """
    entries: list[dict] = []
    for i, head in enumerate(doc.headings):
        if max_depth is not None and head.level > max_depth:
            continue
        start, end = _section_span(doc, i)
        entries.append({
            "id": head.sid,
            "level": head.level,
            "title": head.title,
            "path": list(head.path),
            "chars": end - start,
        })

    budget = max(int(max_chars), 200)
    kept: list[dict] = []
    spent = 0
    for entry in entries:
        cost = len(entry["title"]) + 60  # JSON overhead per entry
        if kept and spent + cost > budget:
            break
        kept.append(entry)
        spent += cost

    return {
        "view": "toc",
        "sections": kept,
        "returned": len(kept),
        "total_sections": len(entries),
        "truncated": len(kept) < len(entries),
        "total_chars": len(doc.markdown),
    }


def section(doc: Doc, ref: str, max_chars: int = DEFAULT_MAX_CHARS,
            offset: int = 0) -> dict:
    """One section and its subsections, by ``sN`` id or heading title."""
    index, error = _find_heading(doc, ref)
    if error:
        raise ViewError(error)
    assert index is not None
    head = doc.headings[index]
    start, end = _section_span(doc, index)
    body = doc.markdown[start:end]
    chunk = truncate(body, max_chars, offset)
    return {
        "view": "section",
        "id": head.sid,
        "title": head.title,
        "path": list(head.path),
        "markdown": chunk["text"],
        "chars": len(body),
        "returned": chunk["returned"],
        "next_offset": chunk["next_offset"],
        "truncated": chunk["truncated"],
    }


def _tokens(text: str) -> list[str]:
    return [t for t in _TOKEN.findall((text or "").lower())
            if t not in _STOP and len(t) > 1]


def _scoped_blocks(doc: Doc, ref: str | None) -> tuple[Block, ...]:
    if not ref:
        return doc.blocks
    index, error = _find_heading(doc, ref)
    if error:
        raise ViewError(error)
    assert index is not None
    start, end = _section_span(doc, index)
    return tuple(b for b in doc.blocks if b.start >= start and b.end <= end)


def _excerpt(text: str, position: int, length: int) -> str:
    lead = max(position - _EXCERPT_LEAD, 0)
    return text[lead:lead + _EXCERPT_CHARS + length].strip()


def focus(doc: Doc, query: str, *, limit: int = MAX_FOCUS_PASSAGES,
          section_ref: str | None = None, max_chars: int = DEFAULT_MAX_CHARS) -> dict:
    """Rank blocks against a query and return the best passages, best first.

    Scoring is lexical and deliberately simple: rarity of each query term
    within the document, plus a bonus for consecutive query terms and for a
    term appearing in the block's section path. No model, no download.
    """
    terms = _tokens(query)
    if not terms:
        raise ViewError("empty focus query")
    blocks = _scoped_blocks(doc, section_ref)
    if not blocks:
        return {"view": "focus", "passages": [], "returned": 0,
                "fallback": False, "hint": "no content blocks in scope"}

    lowered = [b.text.lower() for b in blocks]
    total = max(len(blocks), 1)
    doc_freq = {term: sum(1 for text in lowered if term in text)
                for term in set(terms)}

    def idf(term: str) -> float:
        found = doc_freq.get(term, 0)
        return math.log(1 + (total - found + 0.5) / (found + 0.5))

    phrase = " ".join(terms)
    scored = []
    for block, text in zip(blocks, lowered):
        present = {t for t in set(terms) if t in text}
        if not present:
            continue
        # Coverage first: a block that hits more of the question beats one
        # that hits a single term harder — on a page about tasks, "task" is
        # everywhere, so rarity alone ranks the wrong block first.
        score = 10.0 * len(present) + sum(idf(t) for t in present)
        if len(terms) > 1 and phrase in text:
            score += 5.0
        if block.path:
            in_path = sum(1 for t in present
                          if t in " ".join(block.path).lower())
            # Where a passage sits is evidence: a block under "Task
            # cancellation" answers a cancellation question better than one
            # that merely mentions both words in passing under "Awaitables".
            score += 2.0 * in_path
        scored.append((score, block))

    if not scored:
        outline = [
            {"id": h.sid, "level": h.level, "title": h.title}
            for h in doc.headings
        ]
        return {"view": "focus", "passages": [], "returned": 0, "fallback": True,
                "outline": outline,
                "hint": "no passage matched; outline returned instead — pick a "
                        "section with the section parameter or widen the query"}

    scored.sort(key=lambda pair: pair[0], reverse=True)
    # One budget for the whole response, not per passage: five passages at
    # max_chars each would return five times what was asked for.
    budget = max(int(max_chars), 200)
    passages: list[dict] = []
    spent = 0
    for score, block in scored[:max(int(limit), 1)]:
        room = budget - spent
        if passages and room < 120:
            break
        cap = min(max(budget // max(int(limit), 1), 120), room)
        body = block.text
        if len(body) > cap:
            body = body[:cap].rstrip() + " …"
        spent += len(body)
        passages.append({
            "id": block.sid,
            "section": list(block.path),
            "kind": block.kind,
            "score": round(score, 2),
            "text": body,
        })
    return {
        "view": "focus",
        "passages": passages,
        "returned": len(passages),
        "matched_blocks": len(scored),
        "fallback": False,
    }


def _needle_pattern(needle: str) -> tuple[str, re.Pattern[str]]:
    """A literal phrase (case/whitespace-insensitive) or ``/regex/flags``."""
    match = _REGEX_NEEDLE.match(needle)
    if match and match.group(1):
        flags = 0
        for flag in match.group(2):
            flags |= {"i": re.IGNORECASE, "m": re.MULTILINE,
                      "s": re.DOTALL, "x": re.VERBOSE}[flag]
        try:
            return needle, re.compile(match.group(1), flags)
        except re.error as exc:
            raise ViewError(f"invalid regex in needle {needle!r}: {exc}") from exc
    words = [re.escape(w) for w in needle.split() if w]
    if not words:
        raise ViewError("empty needle")
    return needle, re.compile(r"\s+".join(words), re.IGNORECASE)


def must_contain(doc: Doc, needles: list[str], *,
                 section_ref: str | None = None) -> dict:
    """Presence verdicts for up to eight phrases or ``/regex/flags``.

    ``partial`` means the needle exists on the page but not in the requested
    section — never report that as absent.
    """
    clean = [str(n).strip() for n in (needles or []) if str(n).strip()]
    if not clean:
        raise ViewError("empty must_contain list")
    if len(clean) > MAX_NEEDLES:
        raise ViewError(f"at most {MAX_NEEDLES} needles, got {len(clean)}")

    # Count over the page text itself, not over the extracted blocks: a
    # heading is content the agent asked about, and counting blocks here
    # made `count` disagree with `count_on_page` on the same page.
    scoped = _scoped_blocks(doc, section_ref)
    if section_ref:
        index, error = _find_heading(doc, section_ref)
        if error:
            raise ViewError(error)
        assert index is not None
        start, end = _section_span(doc, index)
        scope_text = doc.markdown[start:end]
    else:
        scope_text = doc.markdown

    verdicts = []
    for needle in clean:
        label, pattern = _needle_pattern(needle)
        in_scope = pattern.findall(scope_text) if scope_text else []
        everywhere = pattern.findall(doc.markdown)
        if in_scope:
            verdict = "match"
        elif everywhere:
            verdict = "partial"
        else:
            verdict = "no_match"

        hits = pattern.finditer(scope_text) if scope_text else iter(())
        excerpts, seen = [], 0
        for hit in hits:
            excerpts.append(_excerpt(scope_text, hit.start(),
                                     hit.end() - hit.start()))
            seen += 1
            if len(excerpts) == 2:
                break
        verdicts.append({
            "needle": label,
            "verdict": verdict,
            "count": len(in_scope),
            "count_on_page": len(everywhere),
            "sections": sorted({b.path[-1] for b in scoped
                                if b.path and pattern.search(b.text)}),
            "excerpts": excerpts,
        })

    matched = sum(1 for v in verdicts if v["verdict"] == "match")
    if matched == len(verdicts):
        overall = "match"
    elif matched or any(v["verdict"] == "partial" for v in verdicts):
        overall = "partial"
    else:
        overall = "no_match"
    return {"view": "must_contain", "verdicts": verdicts, "overall": overall}


# --- entry point ---------------------------------------------------------------

_CONTENT_KEYS = ("markdown", "html", "rawHtml")

def _requested(args: dict) -> dict:
    """Normalize view params out of the tool arguments."""
    requested = {
        "focus": (args.get("focus") or "").strip() or None,
        "toc": bool(args.get("toc")),
        "section": (args.get("section") or "").strip() or None,
        "must_contain": _needle_list(args.get("must_contain")),
    }
    exclusive = [name for name in ("focus", "toc", "must_contain")
                 if requested[name]]
    if len(exclusive) > 1:
        raise ViewError(
            f"{' and '.join(sorted(exclusive))} cannot be combined; "
            "section narrows focus or must_contain, toc stands alone")
    if requested["toc"] and requested["section"]:
        raise ViewError("toc and section cannot be combined; read the toc, "
                        "then ask for one section")
    return requested


def apply(page: dict, args: dict, *,
          default_max_chars: int = DEFAULT_MAX_CHARS) -> dict:
    """Apply the requested view to one scraped page.

    Returns a new payload: page facts (url, title, status_code, engine,
    warning) plus either bounded markdown with a continuation offset, or the
    requested view's result. The full-page markdown is never both returned
    and summarized.
    """
    if not isinstance(page, dict):
        return page
    key = next((k for k in _CONTENT_KEYS if isinstance(page.get(k), str)
                and page.get(k)), None)
    if key is None:
        return page

    requested = _requested(args)
    max_chars = _int_arg(args, "max_chars", default_max_chars)
    offset = _int_arg(args, "offset", 0)
    if max_chars <= 0:
        raise ViewError("max_chars must be positive")

    view_wanted = any((requested["toc"], requested["focus"],
                       requested["section"], requested["must_contain"]))
    if view_wanted and key != "markdown":
        raise ViewError(
            f"read views work on markdown, but this read returned {key}; "
            "drop the view or ask for markdown instead")

    doc = parse(page[key])

    out = {k: v for k, v in page.items() if k != key}

    if requested["toc"]:
        out.update(toc(doc, max_chars=max_chars))
        return out
    if requested["focus"]:
        out.update(focus(doc, requested["focus"],
                         section_ref=requested["section"],
                         max_chars=max_chars))
        return out
    if requested["must_contain"]:
        out.update(must_contain(doc, requested["must_contain"],
                                section_ref=requested["section"]))
        return out
    if requested["section"]:
        out.update(section(doc, requested["section"], max_chars, offset))
        return out

    chunk = truncate(page[key], max_chars, offset)
    out[key] = chunk["text"]
    out["chars"] = chunk["chars"]
    out["returned"] = chunk["returned"]
    out["next_offset"] = chunk["next_offset"]
    out["truncated"] = chunk["truncated"]
    return out


def apply_to_pages(pages: list, args: dict, *,
                   default_max_chars: int = DEFAULT_MAX_CHARS,
                   total_chars: int = DEFAULT_TOTAL_CHARS) -> list:
    """Apply the same view to every page in a crawl/batch result.

    ``max_chars`` is a per-page cap, but a crawl returns one payload: the
    per-page allowance is additionally bounded by the total budget divided
    across the pages, so a wide walk cannot fill the context. Pages stay
    individually resumable through their own ``next_offset``.
    """
    kept = [p for p in (pages or []) if isinstance(p, dict)]
    if not kept:
        return []
    requested = _int_arg(args, "max_chars", default_max_chars)
    share = max(total_chars // len(kept), _MINCAP)
    per_page = max(min(requested, share), 1)
    local = dict(args)
    local["max_chars"] = per_page
    return [apply(p, local, default_max_chars=per_page) for p in kept]
