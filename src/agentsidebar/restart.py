# Added for agentsidebar (madebyfwd), 2026-12-02: Restart (D-034 and its amendment).
"""Checks for Restart: the only time Agent Sidebar types into a terminal.

Restart types exactly two lines, only on the person's click: `/exit` into
Claude Code, then `claude --resume <id>` once the shell prompt is back. Every
check here must pass at the moment of the click (docs/connect-design.md).
"""

from __future__ import annotations

import os
import re
from pathlib import Path
from typing import Literal

from agentsidebar.screen_signals import claude_screen_shows_active_turn

# Claude Code's own session id, the only value from fwdbuilder that is typed.
CLAUDE_SESSION_ID = re.compile(r"[A-Za-z0-9-]{1,64}")
EXIT_LINE = "/exit"
PROMPT_MARK = "\u276f"  # Claude Code's prompt mark
PROMPT_TIMEOUT_SECONDS = 15.0

Composer = Literal["ready", "busy", "text", "none"]


def resume_line(claude_session_id: str) -> str:
    """The second and last line Restart types. Refuses anything but a plain id."""
    if not CLAUDE_SESSION_ID.fullmatch(claude_session_id):
        raise ValueError("Not a Claude Code session id")
    return f"claude --resume {claude_session_id}"


def transcript_exists(claude_session_id: str, home: Path | None = None) -> bool:
    """Claude Code keeps each session's transcript as <id>.jsonl under its projects folder."""
    if not CLAUDE_SESSION_ID.fullmatch(claude_session_id):
        return False
    config = os.environ.get("CLAUDE_CONFIG_DIR")
    roots = [Path(config)] if config else []
    roots.append((home or Path.home()) / ".claude")
    for root in roots:
        projects = root / "projects"
        try:
            if any(projects.glob(f"*/{claude_session_id}.jsonl")):
                return True
        except OSError:
            continue
    return False


def claude_composer(screen_text: str) -> Composer:
    """Whether Claude Code waits at an empty message box.

    "ready": the composer (a border, the prompt-mark line, a border) is the
    latest one on screen, nothing follows the mark (U+276F), and no turn is
    running. "text": something is in the box (or a suggestion is shown);
    "busy": a turn is running; "none": no composer, e.g. a permission
    question or a menu.
    """
    lines = screen_text.rstrip("\n").splitlines()
    for index in range(len(lines) - 1, max(len(lines) - 14, 0), -1):
        stripped = lines[index].lstrip()
        if not stripped.startswith(PROMPT_MARK):
            continue
        above = lines[index - 1].lstrip()
        below = lines[index + 1].lstrip() if index + 1 < len(lines) else ""
        if not (above.startswith("──") and below.startswith("──")):
            continue
        if claude_screen_shows_active_turn(screen_text):
            return "busy"
        return "ready" if not stripped[1:].strip() else "text"
    return "none"


REFUSALS = {
    "busy": "Claude is working. Restart only works on your turn.",
    "text": "The message box isn't empty. Clear it and try again.",
    "none": "Claude isn't at its prompt (a question or menu may be open).",
}
