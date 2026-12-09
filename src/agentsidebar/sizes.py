# Added for agentsidebar (madebyfwd), 2026-12-07: session size and model on Claude Code cards.
# Changed 2026-12-08: when a Claude Code process started.
"""How big each Claude Code conversation is, and which model it uses.

Read from Claude Code's own files on this Mac, never sent anywhere:
`~/.claude/sessions/<pid>.json` names a running Claude's session and folder,
and that session's transcript (`~/.claude/projects/<folder>/<id>.jsonl`)
records each reply's token usage. The context size is the last reply's whole
input (new, cached and cache-written tokens): what the next reply sends again.
After `/compact`, Claude Code records the smaller size it compacted to.

Transcripts only grow, so each is read once and then only its new lines.
"""

from __future__ import annotations

import json
import os
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from agentsidebar.restart import project_folder_name

SESSION_ID = re.compile(r"[A-Za-z0-9-]{1,64}")
MODEL_FAMILIES = ("opus", "sonnet", "haiku", "fable")
# Martin's first guess (2026-12-07); panel.json's bigSessionTokens and
# compactSessionTokens change them.
BIG_TOKENS = 150_000
COMPACT_TOKENS = 250_000


def claude_roots(home: Path | None = None) -> list[Path]:
    config = os.environ.get("CLAUDE_CONFIG_DIR")
    roots = [Path(config)] if config else []
    roots.append((home or Path.home()) / ".claude")
    return roots


def running_session(pid: int, roots: list[Path]) -> tuple[str, str] | None:
    """The session id and folder of the Claude Code process `pid`."""
    for root in roots:
        try:
            data = json.loads((root / "sessions" / f"{pid}.json").read_text())
        except (OSError, ValueError):
            continue
        if not isinstance(data, dict) or data.get("pid") != pid:
            continue
        session_id, cwd = data.get("sessionId"), data.get("cwd")
        if (
            isinstance(session_id, str)
            and SESSION_ID.fullmatch(session_id)
            and isinstance(cwd, str)
            and cwd.startswith("/")
        ):
            return session_id, cwd
    return None


def started_at(pid: int, roots: list[Path]) -> float | None:
    """When the Claude Code process `pid` started, in epoch seconds."""
    for root in roots:
        try:
            data = json.loads((root / "sessions" / f"{pid}.json").read_text())
        except (OSError, ValueError):
            continue
        if isinstance(data, dict) and data.get("pid") == pid:
            value = data.get("startedAt")
            if isinstance(value, int | float) and not isinstance(value, bool) and value > 0:
                return value / 1000
    return None


def transcript_path(session_id: str, cwd: str, roots: list[Path]) -> Path | None:
    name = project_folder_name(cwd)
    for root in roots:
        path = root / "projects" / name / f"{session_id}.jsonl"
        if path.is_file():
            return path
    return None


def model_family(model: object) -> str | None:
    """`claude-opus-5-5` → `opus`; None when it names no family we know."""
    if not isinstance(model, str):
        return None
    return next((family for family in MODEL_FAMILIES if family in model.lower()), None)


def thresholds(settings: object) -> tuple[int, int]:
    """(big, compact) token counts, from panel.json when it sets sane ones."""
    big, compact = BIG_TOKENS, COMPACT_TOKENS
    if isinstance(settings, dict):
        value = settings.get("bigSessionTokens")
        if isinstance(value, int) and 1_000 <= value <= 10_000_000:
            big = value
        value = settings.get("compactSessionTokens")
        if isinstance(value, int) and 1_000 <= value <= 10_000_000:
            compact = value
    return big, max(big, compact)


def level(context: int | None, big: int, compact: int) -> str:
    """ "ok" (grey, no number), "big" (amber, number) or "compact" (coral, Compact button)."""
    if context is None or context < big:
        return "ok"
    return "big" if context < compact else "compact"


@dataclass
class _Progress:
    inode: int
    offset: int = 0
    tail: bytes = b""
    replies: int = 0
    last_message: str = ""
    context: int | None = None
    model: str | None = None


def _int(value: object) -> int:
    return value if isinstance(value, int) and value >= 0 else 0


class TranscriptSizes:
    """Reads transcripts as they grow; one instance lives as long as the monitor."""

    def __init__(self) -> None:
        self._files: dict[Path, _Progress] = {}

    def read(self, path: Path) -> dict[str, Any] | None:
        try:
            stat = path.stat()
            progress = self._files.get(path)
            if progress is None or progress.inode != stat.st_ino or stat.st_size < progress.offset:
                progress = _Progress(inode=stat.st_ino)
            if stat.st_size > progress.offset:
                with path.open("rb") as file:
                    file.seek(progress.offset)
                    data = progress.tail + file.read(stat.st_size - progress.offset)
                progress.offset = stat.st_size
                lines = data.split(b"\n")
                progress.tail = lines.pop()  # a line still being written
                for line in lines:
                    self._line(progress, line)
        except OSError:
            return None
        self._files[path] = progress
        return {"context": progress.context, "model": progress.model, "replies": progress.replies}

    def forget_except(self, paths: set[Path]) -> None:
        self._files = {path: p for path, p in self._files.items() if path in paths}

    @staticmethod
    def _line(progress: _Progress, line: bytes) -> None:
        # Cheap tests first: most lines are neither replies nor compactions.
        if b'"assistant"' not in line and b'"compact_boundary"' not in line:
            return
        try:
            entry = json.loads(line)
        except ValueError:
            return
        if not isinstance(entry, dict) or entry.get("isSidechain") is True:
            return
        if entry.get("type") == "assistant":
            message = entry.get("message")
            if not isinstance(message, dict) or message.get("model") == "<synthetic>":
                return
            usage = message.get("usage")
            if not isinstance(usage, dict):
                return
            # A reply with several parts is written as several lines with one id.
            message_id = message.get("id")
            if not isinstance(message_id, str) or message_id != progress.last_message:
                progress.replies += 1
                progress.last_message = message_id if isinstance(message_id, str) else ""
            progress.context = (
                _int(usage.get("input_tokens"))
                + _int(usage.get("cache_read_input_tokens"))
                + _int(usage.get("cache_creation_input_tokens"))
            )
            progress.model = model_family(message.get("model")) or progress.model
        elif entry.get("type") == "system" and entry.get("subtype") == "compact_boundary":
            metadata = entry.get("compactMetadata")
            after = metadata.get("postTokens") if isinstance(metadata, dict) else None
            progress.context = after if isinstance(after, int) and after >= 0 else None

    def for_processes(self, pids: dict[str, int], roots: list[Path]) -> dict[str, dict[str, Any]]:
        """Each pane's size, keyed by pane id, from its Claude process id."""
        sizes: dict[str, dict[str, Any]] = {}
        seen: set[Path] = set()
        for pane, pid in pids.items():
            running = running_session(pid, roots)
            path = transcript_path(*running, roots) if running else None
            if path is None:
                continue
            seen.add(path)
            size = self.read(path)
            if size is not None:
                sizes[pane] = size
        self.forget_except(seen)
        return sizes
