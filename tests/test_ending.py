# Added for agentsidebar (madebyfwd), 2026-12-21: what each session ends on.
from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from agentsidebar import ending

LATER = "2026-12-21T10:05:00Z"


def said(text: str, at: str = "2026-12-21T10:00:00Z", **extra: Any) -> str:
    content = [{"type": "text", "text": text}]
    entry = {"type": "assistant", "timestamp": at, "message": {"content": content}}
    return json.dumps({**entry, **extra}) + "\n"


def tool(tool_id: str, name: str, tool_input: dict[str, Any], at: str = LATER) -> str:
    block = {"type": "tool_use", "id": tool_id, "name": name, "input": tool_input}
    entry = {"type": "assistant", "timestamp": at, "message": {"content": [block]}}
    return json.dumps(entry) + "\n"


def result(tool_id: str) -> str:
    block = {"type": "tool_result", "tool_use_id": tool_id, "content": "ok"}
    return json.dumps({"type": "user", "message": {"content": [block]}}) + "\n"


def test_the_last_line_gives_the_answers_and_what_to_know() -> None:
    found = ending.ending_of(
        "Release notes are drafted.\n\nShould I push the **v0.4** tag?\n\n"
        "» Quick yes: Yes, push it | Not yet · Know: Pushing the tag starts the release."
    )
    assert found["ask"] == "Should I push the v0.4 tag?"
    assert found["kind"] == "yes"
    assert found["answers"] == ["Yes, push it", "Not yet"]
    assert found["know"] == "Pushing the tag starts the release."
    assert found["said"] == "Release notes are drafted."


def test_answers_that_cant_be_typed_are_dropped_and_steps_are_read() -> None:
    found = ending.ending_of(
        "Which plan?\n\n» Pick one: $5 a month | /model | @file | Both · "
        "Only you: Create a project; Add its keys"
    )
    assert found["answers"] == ["$5 a month", "Both"]
    assert found["onlyYou"] == ["Create a project", "Add its keys"]


def test_a_line_without_a_question_mark_still_asks() -> None:
    found = ending.ending_of("Pick the price for the yearly plan.\n\n» Pick one: $49 | $59")
    assert found["ask"] == "Pick the price for the yearly plan."


def test_a_plain_should_i_gets_yes_and_a_warning_when_it_ships() -> None:
    found = ending.ending_of("Done.\n\nShould I deploy it now?")
    assert found["answers"] == ["Yes"]
    assert found["know"]
    assert ending.ending_of("Should I use red or blue?")["answers"] == []
    assert ending.ending_of("All done, nothing to ask.")["ask"] is None


def test_the_left_line_answers_whats_left() -> None:
    assert ending.ending_of("All committed.\n\n» Nothing left")["left"] == []
    left = ending.ending_of("Two things.\n\n» Left: Update the README; Answer about the path")
    assert left["left"] == ["Update the README", "Answer about the path"]
    assert left["ask"] is None


def test_the_left_question_can_be_typed() -> None:
    assert ending.answer_problem(ending.LEFT_QUESTION) is None


def test_reads_the_last_message_and_its_time(tmp_path: Path) -> None:
    path = tmp_path / "s.jsonl"
    path.write_text(
        said("Old question?", at="2026-12-20T09:00:00Z")
        + said("Sub-agent question?", isSidechain=True)
        + said("Should I push it?\n\n» Quick yes: Yes, push it", at="2026-12-21T11:00:00Z")
    )
    found = ending.read(path)
    assert found is not None
    assert found["ask"] == "Should I push it?"
    assert found["at"] == "2026-12-21T11:00:00Z"
    assert found["menu"] is False


def test_a_tool_call_waiting_for_approval_is_a_menu(tmp_path: Path) -> None:
    path = tmp_path / "s.jsonl"
    path.write_text(
        said("I'll run the migration.")
        + tool("t1", "Bash", {"command": "ls"})
        + result("t1")
        + tool("t2", "Bash", {"description": "Run the migration", "command": "make migrate"})
    )
    found = ending.read(path)
    assert found is not None
    assert found["ask"] == "OK to run: Run the migration"
    assert found["menu"] is True
    assert found["answers"] == []
    assert found["at"] == "2026-12-21T10:05:00Z"


def test_cached_until_the_file_changes(tmp_path: Path) -> None:
    path = tmp_path / "s.jsonl"
    path.write_text(said("First?"))
    endings = ending.Endings()
    assert endings.of(path)["ask"] == "First?"  # type: ignore[index]
    with path.open("a") as file:
        file.write(said("Second?", at="2026-12-21T12:00:00Z"))
    assert endings.of(path)["ask"] == "Second?"  # type: ignore[index]
    assert endings.of(tmp_path / "missing.jsonl") is None
