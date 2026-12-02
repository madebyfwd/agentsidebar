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
