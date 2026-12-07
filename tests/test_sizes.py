# Added for agentsidebar (madebyfwd), 2026-12-07: session size and model.
from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from agentsidebar import sizes


def reply(message_id: str, context: int, model: str = "claude-opus-5-5", **extra: Any) -> str:
    usage = {
        "input_tokens": 2,
        "cache_read_input_tokens": context - 102,
        "cache_creation_input_tokens": 100,
        "output_tokens": 50,
    }
    entry = {"type": "assistant", "message": {"id": message_id, "model": model, "usage": usage}}
    return json.dumps({**entry, **extra}) + "\n"


def test_context_is_the_last_replys_whole_input(tmp_path: Path) -> None:
    path = tmp_path / "s.jsonl"
    path.write_text(
        json.dumps({"type": "user", "message": {"content": '"type":"assistant" in a prompt'}})
        + "\n"
        + reply("m1", 40_000)
        + reply("m1", 41_000)  # the same reply's second part
        + reply("m2", 190_000)
        + reply("sub", 900_000, isSidechain=True)
        + reply("err", 0, model="<synthetic>")
    )
    reader = sizes.TranscriptSizes()
    assert reader.read(path) == {"context": 190_000, "model": "opus", "replies": 2}


def test_only_new_lines_are_read_and_a_compact_shrinks_it(tmp_path: Path) -> None:
    path = tmp_path / "s.jsonl"
    path.write_text(reply("m1", 316_000) + reply("m2", 1)[:20])  # second line half written
    reader = sizes.TranscriptSizes()
    assert reader.read(path) == {"context": 316_000, "model": "opus", "replies": 1}
    boundary = {
        "type": "system",
        "subtype": "compact_boundary",
        "compactMetadata": {"preTokens": 316_000, "postTokens": 29_852},
    }
    with path.open("a") as file:
        file.write(reply("m2", 316_500)[20:] + json.dumps(boundary) + "\n")
    assert reader.read(path) == {"context": 29_852, "model": "opus", "replies": 2}
    with path.open("a") as file:
        file.write(reply("m3", 31_000, model="claude-sonnet-5-5"))
    assert reader.read(path) == {"context": 31_000, "model": "sonnet", "replies": 3}
    # A transcript rewritten from scratch is read again from the start.
    path.unlink()
    path.write_text(reply("x", 5_000))
    assert reader.read(path) == {"context": 5_000, "model": "opus", "replies": 1}
    assert reader.read(tmp_path / "missing.jsonl") is None


def test_a_running_claude_is_found_by_its_process(tmp_path: Path) -> None:
    root = tmp_path / ".claude"
    (root / "sessions").mkdir(parents=True)
    folder = "/Users/me/Dev/my app"
    (root / "sessions" / "123.json").write_text(
        json.dumps({"pid": 123, "sessionId": "abc-1", "cwd": folder})
    )
    (root / "sessions" / "124.json").write_text(
        json.dumps({"pid": 124, "sessionId": "../../etc", "cwd": folder})
    )
    transcript = root / "projects" / "-Users-me-Dev-my-app" / "abc-1.jsonl"
    transcript.parent.mkdir(parents=True)
    transcript.write_text(reply("m1", 260_000))
    assert sizes.running_session(123, [root]) == ("abc-1", folder)
    assert sizes.running_session(124, [root]) is None, "only plain session ids"
    assert sizes.running_session(999, [root]) is None
    found = sizes.TranscriptSizes().for_processes({"pane1": 123, "pane2": 124}, [root])
    assert found == {"pane1": {"context": 260_000, "model": "opus", "replies": 1}}


def test_levels_and_settings() -> None:
    assert sizes.thresholds(None) == (150_000, 250_000)
    assert sizes.thresholds({"bigSessionTokens": 100_000, "compactSessionTokens": 200_000}) == (
        100_000,
        200_000,
    )
    assert sizes.thresholds({"bigSessionTokens": "lots", "compactSessionTokens": 5}) == (
        150_000,
        250_000,
    )
    assert sizes.thresholds({"bigSessionTokens": 300_000}) == (300_000, 300_000)
    assert sizes.level(None, 150_000, 250_000) == "ok"
    assert sizes.level(149_999, 150_000, 250_000) == "ok"
    assert sizes.level(190_000, 150_000, 250_000) == "big"
    assert sizes.level(250_000, 150_000, 250_000) == "compact"
    assert sizes.model_family("claude-opus-5-5") == "opus"
    assert sizes.model_family("claude-haiku-5-5") == "haiku"
    assert sizes.model_family("gpt-5") is None
