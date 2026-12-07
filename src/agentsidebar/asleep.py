# Added for agentsidebar (madebyfwd), 2026-12-07: asleep sessions and what closing would leave.
"""Which Claude Code sessions have waited a long time, and what closing them would leave.

Everything is read on this Mac and never sent: Claude Code's own
`~/.claude/sessions/<pid>.json` (whether it waits for you, and since when),
git in the session's folder (files not committed, commits not pushed), and
the process list (commands Claude started that still run, like a dev server).

Several sessions can share a folder, and git only knows the folder. So the
session's own transcript decides whose leftovers they are: a commit whose id
Claude printed when committing (`[main 1a2b3c4] …`), or a file it changed with
its Edit or Write tools, is this session's. The rest are the folder's.
"""

from __future__ import annotations

import json
import re
import subprocess
import time
from pathlib import Path
from typing import Any

from agentsidebar.sizes import SESSION_ID, running_session, transcript_path

ASLEEP_HOURS = 24
GIT_TIMEOUT_SECONDS = 5
# Claude Code runs each Bash command through a shell that sources its snapshot.
CLAUDE_COMMAND_MARK = "shell-snapshots"


def wall_clock() -> float:
    return time.time()


def asleep_hours(settings: object) -> float:
    value = settings.get("asleepHours") if isinstance(settings, dict) else None
    if isinstance(value, (int, float)) and not isinstance(value, bool) and 0.1 <= value <= 8760:
        return float(value)
    return float(ASLEEP_HOURS)


def waiting_since(pid: int, roots: list[Path]) -> tuple[float, str] | None:
    """When Claude process `pid` started waiting for you (epoch seconds), and its folder."""
    for root in roots:
        try:
            data = json.loads((root / "sessions" / f"{pid}.json").read_text())
        except (OSError, ValueError):
            continue
        if not isinstance(data, dict) or data.get("pid") != pid or data.get("status") != "idle":
            continue
        since, cwd = data.get("statusUpdatedAt"), data.get("cwd")
        session_id = data.get("sessionId")
        if not (isinstance(session_id, str) and SESSION_ID.fullmatch(session_id)):
            continue
        if isinstance(since, (int, float)) and isinstance(cwd, str) and cwd.startswith("/"):
            return (since / 1000 if since > 1e11 else float(since)), cwd
    return None


def _git(folder: str, *args: str) -> str | None:
    try:
        result = subprocess.run(
            ["git", "-C", folder, *args],
            capture_output=True,
            text=True,
            timeout=GIT_TIMEOUT_SECONDS,
            check=False,
        )
    except (OSError, subprocess.SubprocessError):
        return None
    return result.stdout if result.returncode == 0 else None


def git_leftovers(folder: str) -> dict[str, list[str] | None]:
    """Files not committed (absolute paths) and commits on no remote (ids).

    None where git can't tell: not a repo, or no remote to push to.
    """
    status = _git(folder, "status", "--porcelain")
    top = (_git(folder, "rev-parse", "--show-toplevel") or "").strip()
    if status is None or not top:
        return {"files": None, "commits": None}
    files = []
    for line in status.splitlines()[:500]:
        name = line[3:].split(" -> ")[-1].strip('"')
        files.append(f"{top}/{name}")
    commits = None
    if (_git(folder, "remote") or "").strip():
        listed = _git(folder, "rev-list", "--max-count=500", "HEAD", "--not", "--remotes")
        commits = listed.split() if listed is not None else None
    return {"files": files, "commits": commits}


# What Claude Code prints after committing: `[main 1a2b3c4] Message`.
COMMIT_LINE = re.compile(rb"\[[^\]\n\\]{1,200} ([0-9a-f]{7,40})\]")
EDIT_TOOLS = ("Edit", "MultiEdit", "Write", "NotebookEdit")
_traces: dict[Path, tuple[int, set[str], set[str]]] = {}


def session_traces(path: Path) -> tuple[set[str], set[str]]:
    """Short ids of commits this transcript made, and files its edit tools changed."""
    try:
        size = path.stat().st_size
        cached = _traces.get(path)
        if cached is not None and cached[0] == size:
            return cached[1], cached[2]
        data = path.read_bytes()
    except OSError:
        return set(), set()
    commits = {match.group(1).decode()[:7] for match in COMMIT_LINE.finditer(data)}
    files: set[str] = set()
    for line in data.split(b"\n"):
        if b'"tool_use"' not in line or not any(t.encode() in line for t in EDIT_TOOLS):
            continue
        try:
            entry = json.loads(line)
            content = entry["message"]["content"]
        except (ValueError, KeyError, TypeError):
            continue
        for part in content if isinstance(content, list) else []:
            if isinstance(part, dict) and part.get("name") in EDIT_TOOLS:
                tool_input = part.get("input") or {}
                for key in ("file_path", "notebook_path"):
                    if isinstance(tool_input.get(key), str):
                        files.add(tool_input[key])
    _traces[path] = (size, commits, files)
    return commits, files


def split_by_session(
    git: dict[str, list[str] | None], transcript: Path | None
) -> dict[str, int | None]:
    """Counts for this session's own leftovers and for the rest of its folder."""
    files, commits = git["files"], git["commits"]
    if transcript is None:  # can't tell whose: count them all as its own
        own_commits, own_files = set(commits or []), set(files or [])
    else:
        made, edited = session_traces(transcript)
        own_commits = {c for c in commits or [] if c[:7] in made}
        own_files = {f for f in files or [] if f in edited}
    return {
        "uncommitted": None if files is None else len(own_files),
        "unpushed": None if commits is None else len(own_commits),
        "uncommittedElsewhere": len(files or []) - len(own_files),
        "unpushedElsewhere": len(commits or []) - len(own_commits),
    }


def process_table() -> list[tuple[int, int, str]]:
    """(pid, parent pid, command) for every process, from ps."""
    try:
        output = subprocess.run(
            ["ps", "-axo", "pid=,ppid=,command="],
            capture_output=True,
            text=True,
            timeout=5,
            check=False,
        ).stdout
    except (OSError, subprocess.SubprocessError):
        return []
    rows = []
    for line in output.splitlines():
        parts = line.split(None, 2)
        if len(parts) >= 2 and parts[0].isdigit() and parts[1].isdigit():
            rows.append((int(parts[0]), int(parts[1]), parts[2] if len(parts) > 2 else ""))
    return rows


def running_commands(claude_pid: int, table: list[tuple[int, int, str]]) -> int:
    """Commands Claude started that still run (it waits for you, so they're in the background)."""
    children: dict[int, list[tuple[int, str]]] = {}
    for pid, parent, command in table:
        children.setdefault(parent, []).append((pid, command))
    count, stack = 0, [claude_pid]
    while stack:
        for pid, command in children.get(stack.pop(), []):
            if CLAUDE_COMMAND_MARK in command:
                count += 1  # one command; what it started belongs to it
            else:
                stack.append(pid)
    return count


def leftovers_of(info: dict[str, Any]) -> list[str]:
    """What closing would leave or stop, in words; empty when nothing."""
    words = []
    if info.get("unpushed"):
        n = info["unpushed"]
        words.append(f"{n} commit{'s' if n != 1 else ''} not pushed")
    if info.get("uncommitted"):
        n = info["uncommitted"]
        words.append(f"{n} file{'s' if n != 1 else ''} not committed")
    if info.get("running"):
        n = info["running"]
        words.append("a command still running" if n == 1 else f"{n} commands still running")
    return words


def folder_leftovers_of(info: dict[str, Any]) -> list[str]:
    """What's pending in the folder but not from this session: shown, never blocking."""
    words = []
    if info.get("unpushedElsewhere"):
        n = info["unpushedElsewhere"]
        words.append(f"{n} commit{'s' if n != 1 else ''} not pushed in this folder")
    if info.get("uncommittedElsewhere"):
        n = info["uncommittedElsewhere"]
        words.append(f"{n} file{'s' if n != 1 else ''} not committed in this folder")
    return words


def check(
    pid: int,
    roots: list[Path],
    table: list[tuple[int, int, str]],
    git_cache: dict[str, tuple[float, dict[str, list[str] | None]]] | None = None,
    now: float = 0.0,
) -> dict[str, Any] | None:
    """One Claude process: None unless it waits for you; else since when and what's left."""
    waiting = waiting_since(pid, roots)
    if waiting is None:
        return None
    since, folder = waiting
    cached = git_cache.get(folder) if git_cache is not None else None
    if cached is not None and now - cached[0] < 60:
        git = cached[1]
    else:
        git = git_leftovers(folder)
        if git_cache is not None:
            git_cache[folder] = (now, git)
    transcript = None
    if git["files"] or git["commits"]:  # only read the transcript when there's something
        running = running_session(pid, roots)
        transcript = transcript_path(*running, roots) if running else None
    return {
        "since": since,
        **split_by_session(git, transcript),
        "running": running_commands(pid, table),
    }
