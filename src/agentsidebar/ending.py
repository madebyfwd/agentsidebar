# Added for agentsidebar (madebyfwd), 2026-12-21: what each Claude Code session ends on.
"""What a Claude Code session waits on: its question, and the answers it suggests.

Read from the end of the session's own transcript on this Mac, never sent
anywhere. A session that needs the person can end its last message with one
line (a rule in the person's own ~/.claude/CLAUDE.md), such as

    » Quick yes: Yes, push it · Know: Pushing to main puts it live.

with `Pick one:` or `Needs reading:` in place of `Quick yes:`, and optional
`Only you:` steps. The panel turns its answers into buttons. Without the line,
a question in the last two paragraphs still shows, and a plain "Should I…"
gets a Yes button.

The same line answers "Is anything left?" (LEFT_QUESTION): `» Nothing left`,
or `» Left: first thing; second thing`.

The rules match a menu bar launcher's, so both read a session the same way.
"""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

TAIL_BYTES = 600_000
MAX_ANSWER = 300
LINE_MARK = "» "
KEYS = ("Quick yes", "Pick one", "Needs reading", "Know", "Only you", "New task", "Left")
KINDS = {"Quick yes": "yes", "Pick one": "pick", "Needs reading": "read"}
_SPLIT = re.compile(r"\s*·\s*(?=(?:" + "|".join(re.escape(k) for k in KEYS) + r"):)")
_SENTENCE = re.compile(r"([.!?][\"”)]?)\s+")
_LINK = re.compile(r"\[([^\]]+)\]\([^)]+\)")
_MARKS = re.compile(r"\*\*|`|^\s*(?:#+|[-*>]|\d+\.)\s+")
_SHOULD_I = re.compile(
    r"^(so,? |ok,? )?(should i|shall i|can i|may i|want me to|do you want me to|"
    r"would you like me to|ready for me to)\b"
)
_OPEN_CHOICE = re.compile(r"\b(or|which|what|who|how|when)\b")
_LIVE = re.compile(r"\b(push|deploys?|live|publish|merge|send|delete|release)\b")

# Typed into a session by "Ask": one line, under MAX_ANSWER, answered with the line above.
LEFT_QUESTION = (
    "Before I close this session: is anything left? A question I didn't answer, a step "
    "you said we should do, files not committed. Reply briefly and end with one line: "
    "» Nothing left, or » Left: first thing; second thing"
)


def plain(text: str) -> str:
    """Markdown to plain text, on one line."""
    return _MARKS.sub("", _LINK.sub(r"\1", text)).strip()


def sentences(paragraph: str) -> list[str]:
    """Split where a sentence ends and a space follows, so "1.2.1" stays whole."""
    return [s for s in _SENTENCE.sub(r"\1\n", paragraph).split("\n") if s]


def answer_problem(text: str) -> str | None:
    """Why this text can't be typed as an answer from the panel, or None."""
    if not text.strip():
        return "Type an answer first."
    if "\n" in text or "\r" in text or len(text) > MAX_ANSWER:
        return "That's long for here: use the terminal for more than 300 characters."
    if text[0] in "/!#?&":
        return (
            f"An answer can't start with “{text[0]}” from here: Claude Code reads it as a command."
        )
    if "@" in text:
        return "An answer with “@” has to be typed in the terminal: it opens a list of files."
    if any(ord(c) < 32 or ord(c) == 127 for c in text):
        return "That text has characters that can't be typed."
    return None


def read_line(line: str) -> dict[str, Any]:
    """The parts of a `» …` line."""
    brief: dict[str, Any] = {"kind": None, "answers": [], "know": None, "onlyYou": []}
    body = line[len(LINE_MARK) :].strip()
    if body.rstrip(".").lower() == "nothing left":
        brief["left"] = []
        return brief
    for part in _SPLIT.split(body):
        key, colon, value = part.partition(":")
        key, value = key.strip(), value.strip()
        if not colon:
            continue

        def items(separator: str, value: str = value) -> list[str]:
            return [v.strip() for v in value.split(separator) if v.strip()]

        if key in KINDS:
            brief["kind"] = KINDS[key]
            brief["answers"] = [a for a in items("|") if answer_problem(a) is None][:4]
        elif key == "Know":
            brief["know"] = value or None
        elif key == "Only you":
            brief["onlyYou"] = items(";")[:8]
        elif key == "Left":
            brief["left"] = items(";")[:8]
    return brief


def guess(ask: str) -> dict[str, Any]:
    """Without the line, a plain "Should I…" can be answered Yes; nothing else is guessed."""
    text = ask.lower()
    if not _SHOULD_I.search(text) or _OPEN_CHOICE.search(text):
        return {"kind": None, "answers": [], "know": None, "onlyYou": []}
    know = (
        "A yes can push, publish, send or delete something. Read the question first."
        if _LIVE.search(text)
        else None
    )
    return {"kind": "yes", "answers": ["Yes"], "know": know, "onlyYou": []}


def ending_of(text: str) -> dict[str, Any]:
    """What one of Claude's messages asks, and the answers it offers."""
    paragraphs = [p for p in (plain(line) for line in text.split("\n")) if p]
    line = None
    if paragraphs and paragraphs[-1].startswith(LINE_MARK):
        line = read_line(paragraphs.pop())
    ask = None
    if paragraphs and paragraphs[-1].startswith("API Error"):
        ask = "Stopped by an error. Tell it to continue."
    if ask is None:
        # Claude puts its question at the end, so one higher up was rhetorical or answered.
        found = [s for p in paragraphs[-2:] for s in sentences(p) if s.endswith("?")]
        if found:
            ask = re.sub(r"^(Question|Next): ", "", found[-1])
    if ask is None and line is not None and line["kind"] is not None and paragraphs:
        ask = sentences(paragraphs[-1])[-1]
    if line is not None:
        brief = line
    elif ask is not None and ask.startswith("Stopped by an error"):
        brief = {"kind": "yes", "answers": ["Continue"], "know": None, "onlyYou": []}
    else:
        brief = guess(ask) if ask else {"kind": None, "answers": [], "know": None, "onlyYou": []}
    said = sentences(paragraphs[0])[0] if paragraphs else None
    return {"ask": ask, "said": said, **brief}


def _tail_lines(path: Path) -> list[bytes]:
    """Only the end of the file: some are over 100 MB."""
    with path.open("rb") as file:
        size = file.seek(0, 2)
        file.seek(max(0, size - TAIL_BYTES))
        lines = file.read().split(b"\n")
    if size > TAIL_BYTES and lines:
        lines.pop(0)  # cut in the middle
    return lines


def _request(block: dict[str, Any]) -> str:
    """What a tool call that hasn't run yet asks for."""
    given = block.get("input")
    tool_input: dict[str, Any] = given if isinstance(given, dict) else {}
    questions = tool_input.get("questions")
    if isinstance(questions, list) and questions and isinstance(questions[0], dict):
        question = questions[0].get("question")
        if isinstance(question, str):
            return plain(question)
    keys = ("description", "file_path", "command")
    what = next(
        (tool_input[k] for k in keys if isinstance(tool_input.get(k), str)),
        block.get("name") if isinstance(block.get("name"), str) else "a tool",
    )
    return "OK to run: " + plain(str(what))[:200]


def read(path: Path) -> dict[str, Any] | None:
    """The message the session ends on: Claude's last text, or a tool call still waiting.

    `at` names that message (its timestamp as written), so an answer can be
    refused when the session has moved on. `menu` is a tool call to approve or a
    question menu: a typed answer doesn't fit those.
    """
    try:
        lines = _tail_lines(path)
    except OSError:
        return None
    answered: set[str] = set()
    pending: str | None = None
    pending_at: str | None = None
    for raw in reversed(lines):
        if b'"assistant"' not in raw and b'"tool_result"' not in raw:
            continue
        try:
            entry = json.loads(raw)
        except ValueError:
            continue
        if not isinstance(entry, dict) or entry.get("isSidechain") is True:
            continue
        message = entry.get("message")
        content = message.get("content") if isinstance(message, dict) else None
        if not isinstance(content, list):
            continue
        is_reply = entry.get("type") == "assistant"
        at = entry.get("timestamp") if isinstance(entry.get("timestamp"), str) else None
        for block in reversed(content):
            if not isinstance(block, dict):
                continue
            kind = block.get("type")
            if kind == "tool_result" and isinstance(block.get("tool_use_id"), str):
                answered.add(block["tool_use_id"])
            elif kind == "tool_use" and is_reply and pending is None:
                if isinstance(block.get("id"), str) and block["id"] not in answered:
                    pending, pending_at = _request(block), at
            elif kind == "text" and is_reply:
                text = block.get("text")
                if isinstance(text, str) and text.strip():
                    found = ending_of(text)
                    if pending is not None:
                        found.update(ask=pending, kind=None, answers=[], menu=True)
                    else:
                        found["menu"] = False
                    found["at"] = pending_at or at
                    return found
    if pending is None:
        return None
    return {
        "ask": pending,
        "said": None,
        "kind": None,
        "answers": [],
        "know": None,
        "onlyYou": [],
        "menu": True,
        "at": pending_at,
    }


class Endings:
    """Each transcript's ending, read again only when the file changes."""

    def __init__(self) -> None:
        self._cache: dict[Path, tuple[int, int, dict[str, Any] | None]] = {}

    def of(self, path: Path) -> dict[str, Any] | None:
        try:
            stat = path.stat()
        except OSError:
            return None
        cached = self._cache.get(path)
        if cached is not None and cached[:2] == (stat.st_size, stat.st_mtime_ns):
            return cached[2]
        found = read(path)
        self._cache[path] = (stat.st_size, stat.st_mtime_ns, found)
        return found

    def forget_except(self, paths: set[Path]) -> None:
        self._cache = {p: c for p, c in self._cache.items() if p in paths}
