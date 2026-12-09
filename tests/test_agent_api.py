# Added for agentsidebar (madebyfwd), 2026-12-09: agentclone's Remote Control key.
from __future__ import annotations

import json
import stat
from pathlib import Path
from typing import Any

import pytest
from aiohttp import web
from aiohttp.test_utils import make_mocked_request

from agentsidebar import agent_api
from agentsidebar import server as server_module
from agentsidebar.fwdbuilder import parse_sessions

PANE = "B6423612-DB73-417C-9880-E4017CE42464"
CLAUDE_ID = "0f8b2c1e-1234-4abc-9def-001122334455"


def test_the_key_file_is_private_and_new_each_start(tmp_path: Path) -> None:
    path = tmp_path / ".agentsidebar" / "agent.json"
    first = agent_api.write_agent_file("http://127.0.0.1:5000/", path)
    assert json.loads(path.read_text()) == {"url": "http://127.0.0.1:5000", "token": first}
    assert stat.S_IMODE(path.stat().st_mode) == 0o600
    assert stat.S_IMODE(path.parent.stat().st_mode) == 0o700
    assert len(first) >= 40
    assert agent_api.write_agent_file("http://127.0.0.1:5000/", path) != first
    assert agent_api.authorized(f"Bearer {first}", first)
    assert not agent_api.authorized(f"Bearer {first}x", first)
    assert not agent_api.authorized(first, first), "needs Bearer"
    assert not agent_api.authorized(None, first)
    assert not agent_api.authorized("Bearer ", None), "no key yet: nothing passes"


def make_server(remote: str = "off") -> Any:
    server = server_module.AgentMonitorServer(connection=None)  # type: ignore[arg-type]
    server._agent_token = "secret-key"
    sessions = parse_sessions(
        {
            "sessions": [
                {
                    "id": "s1",
                    "itermSessionId": PANE,
                    "appId": "app1",
                    "status": "idle",
                    "statusAt": "2026-12-09T15:04:05Z",
                    "name": "x",
                    "remote": remote,
                    "remoteUrl": None,
                    "claudeSessionId": CLAUDE_ID,
                }
            ]
        }
    )
    server.fwdbuilder.sessions = lambda: sessions  # type: ignore[method-assign]
    server._scan_cache = (1.0, [{"id": PANE, "agent_type": "claude"}])
    return server


def request(body: Any, **headers: str) -> Any:
    raw = json.dumps(body).encode()
    req = make_mocked_request(
        "POST",
        "/api/agent/remote-control",
        headers={"Content-Type": "application/json", **headers},
    )

    async def read_json() -> Any:
        return json.loads(raw)

    req.json = read_json  # type: ignore[method-assign]
    return req


async def test_only_with_the_key_and_never_from_a_web_page() -> None:
    server = make_server()
    good = {"Authorization": "Bearer secret-key"}
    with pytest.raises(web.HTTPForbidden):
        await server._handle_agent_remote_control(
            request({"claudeSessionId": CLAUDE_ID}, Origin="https://evil.example", **good)
        )
    with pytest.raises(web.HTTPUnauthorized):
        await server._handle_agent_remote_control(
            request({"claudeSessionId": CLAUDE_ID}, Authorization="Bearer wrong")
        )
    with pytest.raises(web.HTTPBadRequest):
        await server._handle_agent_remote_control(request({"claudeSessionId": "../x"}, **good))


async def test_it_turns_on_remote_control_in_that_sessions_tab_and_nothing_else() -> None:
    server = make_server()
    asked: list[str] = []

    async def remote_control_one(pane_id: str) -> dict[str, Any]:
        asked.append(pane_id)
        return {
            "session": pane_id,
            "ok": True,
            "message": "Remote Control is on.",
            "remoteUrl": "https://claude.ai/code/session_x",
        }

    server._remote_control_one = remote_control_one
    server._spawn_detached = lambda coro: coro.close()
    good = {"Authorization": "Bearer secret-key"}
    response = await server._handle_agent_remote_control(
        request({"claudeSessionId": CLAUDE_ID}, **good)
    )
    assert asked == [PANE]
    assert json.loads(response.text) == {
        "ok": True,
        "message": "Remote Control is on.",
        "remoteUrl": "https://claude.ai/code/session_x",
    }
    unknown = await server._handle_agent_remote_control(
        request({"claudeSessionId": "11111111-1234-4abc-9def-001122334455"}, **good)
    )
    assert json.loads(unknown.text)["ok"] is False and asked == [PANE]
