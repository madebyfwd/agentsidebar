# Added for agentsidebar (madebyfwd), 2026-12-07: asleep sessions.
from __future__ import annotations

import json
import subprocess
from pathlib import Path

from agentsidebar import asleep


def git(folder: Path, *args: str) -> None:
    subprocess.run(["git", "-C", str(folder), *args], check=True, capture_output=True)


def test_git_leftovers_lists_uncommitted_files_and_unpushed_commits(tmp_path: Path) -> None:
    remote, work = tmp_path / "remote.git", tmp_path / "work"
    subprocess.run(["git", "init", "--bare", "-q", str(remote)], check=True)
    subprocess.run(["git", "init", "-q", str(work)], check=True)
    git(work, "config", "user.email", "t@example.com")
    git(work, "config", "user.name", "T")
    git(work, "commit", "-q", "--allow-empty", "-m", "one")
    top = subprocess.run(
        ["git", "-C", str(work), "rev-parse", "--show-toplevel"],
        check=True,
        capture_output=True,
        text=True,
    ).stdout.strip()
    assert asleep.git_leftovers(str(work)) == {"files": [], "commits": None}, "no remote"
    git(work, "remote", "add", "origin", str(remote))
    git(work, "push", "-q", "origin", "HEAD:main")
    git(work, "fetch", "-q", "origin")
    assert asleep.git_leftovers(str(work)) == {"files": [], "commits": []}
    git(work, "commit", "-q", "--allow-empty", "-m", "two")
    (work / "notes.txt").write_text("draft")
    left = asleep.git_leftovers(str(work))
    assert left["files"] == [f"{top}/notes.txt"]
    assert left["commits"] is not None and len(left["commits"]) == 1
    assert asleep.git_leftovers(str(tmp_path / "nowhere")) == {"files": None, "commits": None}


def test_leftovers_belong_to_the_session_that_made_them(tmp_path: Path) -> None:
    mine, theirs = "1a2b3c4d5e6f" + "0" * 28, "9f8e7d6c5b4a" + "0" * 28
    lines = [
        {"type": "user", "message": {"content": "commit it"}},
        {
            "type": "user",
            "message": {"content": [{"type": "tool_result", "content": "[main 1a2b3c4] Fix"}]},
        },
        {
            "type": "assistant",
            "message": {
                "content": [
                    {"type": "tool_use", "name": "Edit", "input": {"file_path": "/r/a.py"}},
                    {"type": "tool_use", "name": "Read", "input": {"file_path": "/r/b.py"}},
                ]
            },
        },
    ]
    transcript = tmp_path / "s.jsonl"
    transcript.write_text("".join(json.dumps(line) + "\n" for line in lines))
    git = {"files": ["/r/a.py", "/r/b.py", "/r/c.py"], "commits": [mine, theirs]}
    split = asleep.split_by_session(git, transcript)
    assert split == {
        "uncommitted": 1,
        "unpushed": 1,
        "uncommittedElsewhere": 2,
        "unpushedElsewhere": 1,
    }, "a file it only read isn't its own"
    assert asleep.split_by_session(git, None)["unpushed"] == 2, "no transcript: all its own"
    assert asleep.split_by_session({"files": None, "commits": None}, transcript) == {
        "uncommitted": None,
        "unpushed": None,
        "uncommittedElsewhere": 0,
        "unpushedElsewhere": 0,
    }
    assert asleep.folder_leftovers_of(split) == [
        "1 commit not pushed in this folder",
        "2 files not committed in this folder",
    ]


def test_only_commands_claude_started_count_as_running() -> None:
    table = [
        (100, 1, "claude"),
        (101, 100, "node mcp-server.js"),  # an MCP server: part of Claude
        (102, 100, "/bin/zsh -c source ~/.claude/shell-snapshots/s.sh && npm run dev"),
        (103, 102, "node vite"),  # started by that command: the same one
        (104, 101, "/bin/zsh -c source ~/.claude/shell-snapshots/s.sh && sleep 9"),
        (200, 1, "/bin/zsh -c source ~/.claude/shell-snapshots/s.sh && other"),
    ]
    assert asleep.running_commands(100, table) == 2
    assert asleep.running_commands(999, table) == 0


def test_waiting_since_and_what_is_left(tmp_path: Path) -> None:
    root = tmp_path / ".claude"
    (root / "sessions").mkdir(parents=True)

    def write(pid: int, **fields: object) -> None:
        data = {"pid": pid, "sessionId": "abc-1", "cwd": str(tmp_path), "status": "idle"}
        (root / "sessions" / f"{pid}.json").write_text(json.dumps({**data, **fields}))

    write(1, statusUpdatedAt=1_796_000_000_000)
    write(2, status="busy", statusUpdatedAt=1_796_000_000_000)
    write(3, sessionId="../x", statusUpdatedAt=1_796_000_000_000)
    assert asleep.waiting_since(1, [root]) == (1_796_000_000.0, str(tmp_path))
    assert asleep.waiting_since(2, [root]) is None, "only while it waits for you"
    assert asleep.waiting_since(3, [root]) is None
    info = asleep.check(1, [root], [], {}, 0.0)
    assert info is not None and info["since"] == 1_796_000_000.0 and info["running"] == 0
    assert asleep.check(2, [root], []) is None

    assert asleep.leftovers_of({"uncommitted": 0, "unpushed": 0, "running": 0}) == []
    assert asleep.leftovers_of({"uncommitted": None, "unpushed": None, "running": 0}) == []
    assert asleep.leftovers_of({"uncommitted": 3, "unpushed": 1, "running": 2}) == [
        "1 commit not pushed",
        "3 files not committed",
        "2 commands still running",
    ]
    assert asleep.asleep_hours(None) == 24
    assert asleep.asleep_hours({"asleepHours": 6}) == 6
    assert asleep.asleep_hours({"asleepHours": True}) == 24
    assert asleep.asleep_hours({"asleepHours": -1}) == 24
