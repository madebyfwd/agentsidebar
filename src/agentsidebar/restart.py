# Added for agentsidebar (madebyfwd), 2026-12-02: Restart (D-034 and its amendment).
# Changed 2026-12-03: turning on Remote Control from the card;
# a suggested message doesn't count as typed text; 2026-12-07: /compact;
# 2026-12-21: reading back what's typed in the message box, for answers.
"""Checks for the times Agent Sidebar types into a terminal.

Restart types exactly two lines, only on the person's click: `/exit` into
Claude Code, then `claude --resume <id>` once the shell prompt is back.
Turning on Remote Control types one line, `/remote-control`, and Compact
types `/compact`, each also only on a click. Every check here must pass at
the moment of the click (docs/connect-design.md).
"""

from __future__ import annotations

import os
import re
import subprocess
from pathlib import Path
from typing import Literal

from agentsidebar.screen_signals import claude_screen_shows_active_turn

# Claude Code's own session id, the only value from fwdbuilder that is typed.
CLAUDE_SESSION_ID = re.compile(r"[A-Za-z0-9-]{1,64}")
EXIT_LINE = "/exit"
PROMPT_MARK = "\u276f"  # Claude Code's prompt mark
PROMPT_TIMEOUT_SECONDS = 15.0
# /exit with tasks running asks what to do with them; the person answers.
QUESTION_TIMEOUT_SECONDS = 120.0
QUESTION_NOTICE = (
    "Claude is asking what to do with tasks still running. "
    "Answer in the tab, and Restart will continue."
)

Composer = Literal["ready", "busy", "text", "none"]


SHELLS = {"zsh", "bash", "fish", "sh", "ksh", "tcsh", "dash", "nu"}


def process_alive(pid: int) -> bool:
    """Whether a process still exists (signal 0 checks without sending anything)."""
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    return True


def is_shell(job_name: object) -> bool:
    """iTerm2's jobName for a pane whose foreground job is a shell (`-zsh` for login shells)."""
    return isinstance(job_name, str) and job_name.strip().lstrip("-") in SHELLS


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


def project_folder_name(folder: str) -> str:
    """Claude Code's name for a folder's transcripts: every non-alphanumeric becomes `-`."""
    return re.sub(r"[^A-Za-z0-9]", "-", folder)


def transcript_in_folder(claude_session_id: str, folder: str, home: Path | None = None) -> bool:
    """`claude --resume <id>` only finds a session from the folder it was started in."""
    if not CLAUDE_SESSION_ID.fullmatch(claude_session_id) or not folder.startswith("/"):
        return False
    config = os.environ.get("CLAUDE_CONFIG_DIR")
    roots = [Path(config)] if config else []
    roots.append((home or Path.home()) / ".claude")
    name = project_folder_name(folder)
    return any(
        (root / "projects" / name / f"{claude_session_id}.jsonl").is_file() for root in roots
    )


def process_cwd(pid: int) -> str | None:
    """A process's current folder, read locally with lsof; None when unknown."""
    if pid <= 0:
        return None
    try:
        result = subprocess.run(
            ["/usr/sbin/lsof", "-a", "-p", str(pid), "-d", "cwd", "-Fn"],
            capture_output=True,
            text=True,
            timeout=5,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired):
        return None
    for line in result.stdout.splitlines():
        if line.startswith("n/"):
            return line[1:]
    return None


def parent_pid(pid: int) -> int | None:
    """The parent process: for Claude Code, the tab's shell."""
    if pid <= 0:
        return None
    try:
        result = subprocess.run(
            ["/bin/ps", "-o", "ppid=", "-p", str(pid)],
            capture_output=True,
            text=True,
            timeout=5,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired):
        return None
    text = result.stdout.strip()
    return int(text) if text.isdigit() else None


def exit_question(screen_text: str) -> bool:
    """Claude Code's question on /exit while background tasks run."""
    lines = [line.strip() for line in screen_text.splitlines() if line.strip()][-15:]
    return any("Exit and stop tasks" in line for line in lines) and any(
        "Stay" in line for line in lines
    )


def typed_text(cells: list[tuple[str, bool]]) -> str:
    """A prompt line's text with Claude Code's suggestion blanked out.

    Claude Code shows a suggested next message dimmed (faint) in the box; text
    the person typed is drawn normally. Each cell is (its text, whether faint).
    """
    return "".join(" " * len(text) if faint else text for text, faint in cells)


def claude_composer(screen_text: str) -> Composer:
    """Whether Claude Code waits at an empty message box.

    "ready": the composer (a border, the prompt-mark line, a border) is the
    latest one on screen, nothing follows the mark (U+276F), and no turn is
    running. "text": something is typed in the box (pass the screen through
    typed_text so a dimmed suggestion doesn't count);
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


def composer_text(screen_text: str) -> str | None:
    """What's typed in Claude Code's message box, without spaces (the box wraps anywhere).

    The box sits between the last two borders and starts with the prompt
    mark. None when there's no such box, as when a menu is open.
    """
    lines = screen_text.rstrip("\n").splitlines()
    # A border: dashes, perhaps with the session's title in it ("─── my task ─"); in a
    # narrow tab only three dashes come before the title.
    rules = [
        i
        for i, line in enumerate(lines)
        if line.strip().startswith("───") and line.strip().endswith("─")
    ]
    if len(rules) < 2 or rules[-1] <= rules[-2] + 1:
        return None
    inside = "".join(lines[rules[-2] + 1 : rules[-1]])
    if not inside.lstrip().startswith(PROMPT_MARK) or inside.count(PROMPT_MARK) != 1:
        return None
    return "".join(inside.replace(PROMPT_MARK, "").split())


REFUSALS = {
    "busy": "Claude is working. Restart only works on your turn.",
    "text": "The message box isn't empty. Clear it and try again.",
    "none": "Claude isn't at its prompt (a question or menu may be open).",
}


REMOTE_CONTROL_LINE = "/remote-control"
# The third command (D-034 amendment, Martin 2026-12-07): on a click, on your turn only.
COMPACT_LINE = "/compact"
REMOTE_CONTROL_TIMEOUT_SECONDS = 15.0
REMOTE_CONTROL_URL = re.compile(r"https://claude\.ai/code/session_[A-Za-z0-9]{8,64}")
RemoteControlOutcome = Literal["on", "already_on", "message", "question", "waiting"]


def remote_control_outcome(screen_text: str) -> tuple[RemoteControlOutcome, str]:
    """What Claude Code shows after `/remote-control` was typed.

    Only the lines after the latest echoed command count, so an older result
    higher up the screen is never mistaken for this one. "on" comes with the
    session's claude.ai link when the screen shows it. "already_on": the
    menu Claude shows when Remote Control was on (Esc closes it, changing
    nothing). "message": the box is back with a reply, such as "requires a
    claude.ai subscription", returned as the second value. "question": some
    other menu or question is open; the person answers it in the tab.
    """
    lines = screen_text.rstrip("\n").splitlines()
    start = next(
        (
            index
            for index in range(len(lines) - 1, -1, -1)
            if lines[index].strip() == f"{PROMPT_MARK} {REMOTE_CONTROL_LINE}"
        ),
        None,
    )
    if start is None:
        return "waiting", ""
    after = [line.strip() for line in lines[start + 1 :] if line.strip()]
    text = " ".join(after)
    if "Disconnect this session" in text and "Continue" in text:
        return "already_on", ""
    if "remote-control is active" in text.lower() or "remote control is active" in text.lower():
        # Its claude.ai link, joined back together if the pane wrapped it.
        link = REMOTE_CONTROL_URL.search("".join(after))
        return "on", link.group(0) if link else ""
    state = claude_composer(screen_text)
    if state == "ready":
        # The reply sits between the command and the message box's top border.
        reply = []
        for line in after:
            if line.startswith("─"):
                break
            reply.append(line.lstrip("⎿ ").strip())
        return "message", " ".join(line for line in reply[:2] if line)[:200]
    if state == "none" and after:
        return "question", ""
    return "waiting", ""
