# Added for agentsidebar (madebyfwd), 2026-12-02: Restart's safety checks.
from __future__ import annotations

from pathlib import Path

import pytest

from agentsidebar import restart

BORDER = "─" * 40
MARK = restart.PROMPT_MARK


def screen(box: str, above: str = "") -> str:
    return "\n".join(
        ["Earlier output", above, BORDER, f"{MARK} {box}", BORDER, "  ? for shortcuts"]
    )


def test_resume_line_only_takes_a_plain_id() -> None:
    assert restart.resume_line("0f8b2c1e-1234") == "claude --resume 0f8b2c1e-1234"
    for bad in ("", "a b", "x; rm -rf ~", "$(whoami)", "a" * 65, "id\n", "../x"):
        with pytest.raises(ValueError):
            restart.resume_line(bad)


def test_transcript_must_exist_on_this_mac(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("CLAUDE_CONFIG_DIR", raising=False)
    folder = tmp_path / ".claude/projects/-Users-me-app"
    folder.mkdir(parents=True)
    (folder / "abc-123.jsonl").write_text("{}")
    assert restart.transcript_exists("abc-123", home=tmp_path)
    assert not restart.transcript_exists("abc-999", home=tmp_path)
    assert not restart.transcript_exists("*", home=tmp_path), "no glob patterns"


def test_composer_states() -> None:
    assert restart.claude_composer(screen("")) == "ready"
    assert restart.claude_composer(screen("half-typed message")) == "text"
    assert (
        restart.claude_composer(screen("", above="✻ Thinking… (12s · esc to interrupt)")) == "busy"
    )
    assert restart.claude_composer(f"Do you want to proceed?\n{MARK} 1. Yes\n  2. No") == "none"
    assert restart.claude_composer("user@mac ~ % ") == "none"
    assert set(restart.REFUSALS) == {"busy", "text", "none"}


def test_shell_job_names() -> None:
    for name in ("zsh", "-zsh", "bash", " fish "):
        assert restart.is_shell(name), name
    for name in ("2.1.334", "claude", "node", None, ""):
        assert not restart.is_shell(name), name


async def test_wait_for_shell_without_shell_integration() -> None:
    import asyncio
    import subprocess

    from agentsidebar.server import AgentMonitorServer

    server = AgentMonitorServer(connection=None)  # type: ignore[arg-type]

    class Pane:
        def __init__(self, job: str) -> None:
            self.job = job

        async def async_get_variable(self, name: str) -> str:
            return self.job

    # Claude has exited (its process is gone) and the shell is back: no prompt report needed.
    finished = subprocess.Popen(["true"])
    finished.wait()
    never: asyncio.Future[None] = asyncio.get_running_loop().create_future()
    assert await server._wait_for_shell(Pane("zsh"), finished.pid, never) == "back"

    # A prompt report alone is enough too.
    reported: asyncio.Future[None] = asyncio.get_running_loop().create_future()
    reported.set_result(None)
    assert await server._wait_for_shell(Pane("2.1.334"), 0, reported) == "back"
    await server.fwdbuilder.close()


def test_project_folder_name_matches_claude_code() -> None:
    assert restart.project_folder_name("/Users/me/Dev/fwdbooks.com") == "-Users-me-Dev-fwdbooks-com"
    assert restart.project_folder_name("/Users/me/Dev/tools/agentsidebar") == (
        "-Users-me-Dev-tools-agentsidebar"
    )


def test_resume_needs_the_transcript_in_claudes_own_folder(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv("CLAUDE_CONFIG_DIR", raising=False)
    folder = tmp_path / ".claude/projects/-Users-me-Dev-app-com"
    folder.mkdir(parents=True)
    (folder / "abc-123.jsonl").write_text("{}")
    assert restart.transcript_in_folder("abc-123", "/Users/me/Dev/app.com", home=tmp_path)
    assert not restart.transcript_in_folder("abc-123", "/Users/me/Dev/other", home=tmp_path)
    assert not restart.transcript_in_folder("abc-123", "relative/path", home=tmp_path)


def test_process_folder_and_parent() -> None:
    import os

    assert restart.process_cwd(os.getpid()) == os.path.realpath(os.getcwd())
    assert restart.parent_pid(os.getpid()) == os.getppid()
    assert restart.process_cwd(0) is None and restart.parent_pid(0) is None


EXIT_QUESTION = """
shell · Run fwdbuilder dev server on port 3110

\u276f 1. Exit and stop tasks
  2. Move to background and exit
  3. Stay
"""


def test_exit_question_is_recognized() -> None:
    assert restart.exit_question(EXIT_QUESTION)
    assert not restart.exit_question(screen(""))
    assert not restart.exit_question("Stay tuned\nnothing else")


async def test_restart_waits_for_the_answer_and_stops_on_stay() -> None:
    import asyncio

    from agentsidebar.server import AgentMonitorServer

    server = AgentMonitorServer(connection=None)  # type: ignore[arg-type]
    screens = [EXIT_QUESTION, EXIT_QUESTION, screen("")]  # asked, then the person chose Stay
    events: list[tuple[str, object]] = []

    async def screen_text(session: object) -> str:
        return screens.pop(0) if len(screens) > 1 else screens[0]

    async def broadcast(event: str, data: object = None) -> None:
        events.append((event, data))

    server._screen_text = screen_text  # type: ignore[method-assign]
    server._broadcast_sse = broadcast  # type: ignore[method-assign]
    never: asyncio.Future[None] = asyncio.get_running_loop().create_future()
    sleeping = await asyncio.create_subprocess_exec("sleep", "30")  # Claude, still running
    try:
        outcome = await server._wait_for_shell(object(), sleeping.pid, never, "P1")
    finally:
        sleeping.kill()
        await sleeping.wait()
    assert outcome == "stayed"
    assert events == [("restart-progress", {"session": "P1", "message": restart.QUESTION_NOTICE})]
    await server.fwdbuilder.close()
