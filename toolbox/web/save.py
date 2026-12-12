"""Saving research output: verbatim bytes at a resolved path.

Pure filesystem — no HTTP, no Hermes, stdlib only, so this module is
unit-testable on its own and importable by any application. The plugin
layer (:mod:`tool`) adds the config resolution and the JSON envelope;
everything here takes plain arguments and raises :class:`SaveError` with a
message fit for the agent.

Three rules, all deliberate:

- **The content is written verbatim.** No view, no truncation, no header,
  no wrapper: the file is the caller's own bytes. Truncation is a read-view
  behaviour and stops at this boundary — a silently shortened research file
  is worse than a failed call.
- **An existing file is never replaced** unless ``overwrite`` is set, so a
  mistyped path cannot destroy earlier work.
- **The path is not fenced to one directory.** A research task may target a
  project folder; the guard against accidents is the overwrite rule, not a
  sandbox.
"""
from __future__ import annotations

import os
import time
from pathlib import Path

DEFAULT_EXTENSION = "md"
EXTENSIONS = ("md", "txt", "json", "html")
# The ceiling sits at the crawl/batch payload budget: a file larger than a
# payload the agent can read in one call was not gathered from one.
MAX_CONTENT_CHARS = 48000

_ALIASES = {"markdown": "md", "text": "txt"}
_NAME_PREFIX = "research"


class SaveError(RuntimeError):
    """Save failed (bad target, existing file, or over the size guard)."""


def _fail(message: str) -> "SaveError":
    return SaveError(message)


def _extension(fmt: str) -> str:
    """A known extension, without the dot, or a :class:`SaveError`."""
    value = str(fmt or DEFAULT_EXTENSION).strip().lower().lstrip(".")
    value = _ALIASES.get(value, value)
    if value not in EXTENSIONS:
        raise _fail(f"unknown format {fmt!r}. Valid: {', '.join(EXTENSIONS)}")
    return value


def _derived_name(extension: str, now: float | None = None) -> str:
    """``research-<timestamp>.<ext>`` — one file per save, no collisions."""
    stamp = time.strftime("%Y%m%d-%H%M%S", time.localtime(now or time.time()))
    return f"{_NAME_PREFIX}-{stamp}.{extension}"


def resolve(target: str | None, *, default_dir: str = "",
            extension: str = DEFAULT_EXTENSION,
            now: float | None = None) -> Path:
    """The file a save goes to.

    An absolute filename is used as given; a relative one resolves inside
    ``default_dir``, so a name the caller picks never lands in whatever the
    process working directory happens to be. A directory — an existing one,
    or a string ending in a separator — gets a derived name inside it; an
    empty target lands in ``default_dir``, also with a derived name.
    """
    extension = _extension(extension)
    base = Path(default_dir).expanduser() if default_dir else None
    raw = str(target or "").strip()
    if not raw:
        if base is None:
            raise _fail("no path given and no default directory configured")
        return base / _derived_name(extension, now)
    path = _anchored(Path(raw).expanduser(), base)
    if raw.endswith(("/", os.sep)) or path.is_dir():
        return path / _derived_name(extension, now)
    return path


def _anchored(path: Path, base: Path | None) -> Path:
    """A relative target resolves inside *base*; an absolute one stands."""
    if path.is_absolute() or base is None:
        return path
    return base / path


def write(target: str | None, content: str, *, default_dir: str = "",
          extension: str = DEFAULT_EXTENSION, overwrite: bool = False,
          max_chars: int = MAX_CONTENT_CHARS,
          now: float | None = None) -> dict:
    """Write *content* verbatim, creating parent directories as needed.

    Returns ``{"path", "bytes", "chars"}``: the facts about the file stay in
    the payload, never in the file, so a saved JSON document still parses.
    """
    if not isinstance(content, str):
        raise _fail("content must be a string")
    if not content.strip():
        raise _fail("content is empty: nothing to save")
    if len(content) > max_chars:
        raise _fail(f"content is {len(content)} characters, past the "
                    f"{max_chars} limit; write it in parts instead")
    path = resolve(target, default_dir=default_dir, extension=extension, now=now)
    if path.exists() and not overwrite:
        raise _fail(f"{path} already exists; pass overwrite to replace it")
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("w", encoding="utf-8", newline="\n") as handle:
            handle.write(content)
    except OSError as exc:
        raise _fail(f"could not write {path}: {exc}") from exc
    return {"path": str(path), "bytes": len(content.encode("utf-8")),
            "chars": len(content)}
