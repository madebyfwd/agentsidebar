# Added for agentsidebar (madebyfwd), 2026-12-02: tests for the optional fwdbuilder connection.
"""Connect to fwdbuilder, against a fake fwdbuilder server on this Mac."""

from __future__ import annotations

import asyncio
import json
import stat
from pathlib import Path
from typing import Any

import pytest
from aiohttp import web
from aiohttp.test_utils import TestServer

from agentsidebar.fwdbuilder import (
    DEFAULT_URL,
    FwdbuilderConnection,
    Stored,
    clean_mac_name,
    load_stored,
    save_stored,
    server_url,
)


class FakeFwdbuilder:
    """Answers like fwdbuilder's connect and /api/sidebar/me routes, and records requests."""

    def __init__(self) -> None:
        self.requests: list[dict[str, Any]] = []
        self.polls_before_approval = 1
        self.poll_status = "approved"
        self.me_status = 200
        self.delete_status = 204
        self.start_status = 200
        self.revoked = False

    def app(self) -> web.Application:
        app = web.Application()
        app.router.add_post("/api/plugin/connect/start", self.start)
        app.router.add_post("/api/plugin/connect/poll", self.poll)
        app.router.add_get("/api/sidebar/me", self.me)
        app.router.add_delete("/api/sidebar/me", self.delete)
        return app

    async def record(self, request: web.Request) -> None:
        body = await request.text()
        self.requests.append(
            {
                "method": request.method,
                "path": request.path,
                "query": request.query_string,
                "auth": request.headers.get("Authorization"),
                "body": json.loads(body) if body else None,
            }
        )

    async def start(self, request: web.Request) -> web.Response:
        await self.record(request)
        if self.start_status != 200:
            return web.json_response({"error": "nope"}, status=self.start_status)
        return web.json_response(
            {"code": "ABCD-1234", "pollSecret": "secret", "expiresAt": "2099-01-01T00:00:00.000Z"}
        )

    async def poll(self, request: web.Request) -> web.Response:
        await self.record(request)
        if self.polls_before_approval > 0:
            self.polls_before_approval -= 1
            return web.json_response({"status": "waiting"})
        if self.poll_status == "approved":
            return web.json_response(
                {"status": "approved", "token": "fwd_sidebar_key", "spaceName": "madebyfwd"}
            )
        return web.json_response({"status": self.poll_status})

    async def me(self, request: web.Request) -> web.Response:
        await self.record(request)
        if self.revoked or request.headers.get("Authorization") != "Bearer fwd_sidebar_key":
            return web.json_response({"error": "Unauthorized"}, status=401)
        if self.me_status != 200:
            return web.json_response({}, status=self.me_status)
        return web.json_response({"spaceName": "madebyfwd"})

    async def delete(self, request: web.Request) -> web.Response:
        await self.record(request)
        self.revoked = True
        return web.Response(status=self.delete_status)


@pytest.fixture
async def fake() -> Any:
    fake = FakeFwdbuilder()
    server = TestServer(fake.app())
    await server.start_server()
    fake.url = str(server.make_url("")).rstrip("/")  # type: ignore[attr-defined]
    yield fake
    await server.close()


def make_connection(
    fake: Any, tmp_path: Path, **kwargs: Any
) -> tuple[FwdbuilderConnection, list[str], list[str]]:
    opened: list[str] = []
    changes: list[str] = []

    async def opener(url: str) -> None:
        opened.append(url)

    connection: FwdbuilderConnection

    async def on_change() -> None:
        changes.append(connection.public_state()["state"])

    connection = FwdbuilderConnection(
        on_change=on_change,
        path=tmp_path / "agentsidebar/fwdbuilder.json",
        url=fake.url,
        opener=opener,
        name=lambda: "Martin's MacBook",
        **kwargs,
    )
    connection.POLL_SECONDS = 0.01  # type: ignore[misc]
    return connection, opened, changes


async def wait_for(predicate: Any, timeout: float = 2.0) -> None:
    deadline = asyncio.get_running_loop().time() + timeout
    while not predicate():
        if asyncio.get_running_loop().time() > deadline:
            raise AssertionError("condition not reached")
        await asyncio.sleep(0.01)


async def test_connect_approved_saves_a_private_key(fake: Any, tmp_path: Path) -> None:
    connection, opened, _ = make_connection(fake, tmp_path)
    await connection.connect()
    assert connection.public_state()["state"] == "connecting"
    assert connection.public_state()["code"] == "ABCD-1234"
    assert opened == [f"{fake.url}/connect?code=ABCD-1234"]

    await wait_for(lambda: connection.public_state()["state"] == "connected")
    state = connection.public_state()
    assert state["spaceName"] == "madebyfwd"
    assert "fwd_sidebar_key" not in json.dumps(state)

    path = tmp_path / "agentsidebar/fwdbuilder.json"
    assert json.loads(path.read_text())["key"] == "fwd_sidebar_key"
    assert stat.S_IMODE(path.stat().st_mode) == 0o600
    assert stat.S_IMODE(path.parent.stat().st_mode) == 0o700
    await connection.close()


async def test_only_the_agreed_data_leaves_the_mac(fake: Any, tmp_path: Path) -> None:
    connection, _, _ = make_connection(fake, tmp_path)
    await connection.connect()
    await wait_for(lambda: connection.public_state()["state"] == "connected")
    await connection.check()
    await connection.disconnect()

    start, *polls = [r for r in fake.requests if r["path"].startswith("/api/plugin")]
    assert start["body"] == {"macName": "Martin's MacBook", "kind": "sidebar"}
    assert all(p["body"] == {"code": "ABCD-1234", "pollSecret": "secret"} for p in polls)
    sidebar = [r for r in fake.requests if r["path"] == "/api/sidebar/me"]
    assert [r["method"] for r in sidebar] == ["GET", "DELETE"]
    assert all(r["body"] is None and r["query"] == "" for r in sidebar)
    assert all(r["auth"] == "Bearer fwd_sidebar_key" for r in sidebar)
    await connection.close()


async def test_expired_code_returns_to_not_connected(fake: Any, tmp_path: Path) -> None:
    fake.poll_status = "expired"
    connection, _, _ = make_connection(fake, tmp_path)
    await connection.connect()
    await wait_for(lambda: connection.public_state()["state"] == "not_connected")
    assert "expired" in connection.public_state()["notice"]
    await connection.close()


async def test_cancel_stops_waiting(fake: Any, tmp_path: Path) -> None:
    fake.polls_before_approval = 10_000
    connection, _, _ = make_connection(fake, tmp_path)
    await connection.connect()
    await connection.cancel()
    assert connection.public_state() | {"hidden": False} == {
        "state": "not_connected",
        "code": "",
        "spaceName": "",
        "hidden": False,
        "unreachable": False,
        "notice": "",
    }
    await connection.close()


async def test_start_failure_says_so(fake: Any, tmp_path: Path) -> None:
    fake.start_status = 500
    connection, opened, _ = make_connection(fake, tmp_path)
    await connection.connect()
    state = connection.public_state()
    assert state["state"] == "not_connected"
    assert state["notice"] == "Couldn't reach fwdbuilder. Try again."
    assert opened == []
    await connection.close()


async def test_disconnect_removes_the_key_in_fwdbuilder_too(fake: Any, tmp_path: Path) -> None:
    path = tmp_path / "agentsidebar/fwdbuilder.json"
    save_stored(path, Stored(url=fake.url, key="fwd_sidebar_key", space_name="madebyfwd"))
    connection, _, changes = make_connection(fake, tmp_path)
    assert connection.public_state()["state"] == "connected"
    await connection.disconnect()
    assert fake.revoked
    assert connection.public_state()["state"] == "not_connected"
    assert connection.public_state()["notice"] == ""
    assert "key" not in json.loads(path.read_text())
    assert changes == ["not_connected"]
    await connection.close()


async def test_disconnect_while_unreachable_forgets_and_says_so(tmp_path: Path) -> None:
    path = tmp_path / "agentsidebar/fwdbuilder.json"
    url = "http://127.0.0.1:9"  # nothing listens here
    save_stored(path, Stored(url=url, key="fwd_sidebar_key"))
    connection = FwdbuilderConnection(path=path, url=url)
    connection.TIMEOUT_SECONDS = 2  # type: ignore[misc]
    await connection.disconnect()
    assert "key" not in json.loads(path.read_text())
    assert "remove this Mac in fwdbuilder's settings" in connection.public_state()["notice"]
    await connection.close()


async def test_key_removed_in_fwdbuilder_shows_disconnected(fake: Any, tmp_path: Path) -> None:
    path = tmp_path / "agentsidebar/fwdbuilder.json"
    save_stored(path, Stored(url=fake.url, key="fwd_sidebar_key"))
    fake.revoked = True
    connection, _, _ = make_connection(fake, tmp_path)
    await connection.check()
    assert connection.public_state()["state"] == "disconnected"
    assert "key" not in json.loads(path.read_text())
    await connection.close()


async def test_check_marks_unreachable_and_recovers(fake: Any, tmp_path: Path) -> None:
    path = tmp_path / "agentsidebar/fwdbuilder.json"
    save_stored(path, Stored(url=fake.url, key="fwd_sidebar_key", space_name="old name"))
    fake.me_status = 503
    connection, _, _ = make_connection(fake, tmp_path)
    await connection.check()
    assert connection.public_state()["unreachable"] is True
    assert connection.public_state()["state"] == "connected"
    fake.me_status = 200
    await connection.check()
    state = connection.public_state()
    assert state["unreachable"] is False
    assert state["spaceName"] == "madebyfwd"
    await connection.close()


async def test_hide_is_remembered(tmp_path: Path) -> None:
    path = tmp_path / "agentsidebar/fwdbuilder.json"
    connection = FwdbuilderConnection(path=path, url=DEFAULT_URL)
    await connection.set_hidden(True)
    assert FwdbuilderConnection(path=path, url=DEFAULT_URL).public_state()["hidden"] is True


def test_key_for_another_address_does_not_count(tmp_path: Path) -> None:
    path = tmp_path / "fwdbuilder.json"
    save_stored(path, Stored(url="https://other.example", key="k", hidden=True))
    stored = load_stored(path, DEFAULT_URL)
    assert stored.key is None
    assert stored.hidden is True


def test_server_url() -> None:
    assert server_url({}) == DEFAULT_URL
    assert server_url({"AGENTSIDEBAR_FWDBUILDER_URL": "https://staging.example/"}) == (
        "https://staging.example"
    )
    assert server_url({"AGENTSIDEBAR_FWDBUILDER_URL": "http://localhost:3000"}) == (
        "http://localhost:3000"
    )
    for bad in ("http://evil.example", "https://x.example/path", "ftp://x", "https://u@x.example"):
        assert server_url({"AGENTSIDEBAR_FWDBUILDER_URL": bad}) == DEFAULT_URL


async def test_panel_routes_refuse_other_origins(tmp_path: Path) -> None:
    from aiohttp import ClientSession

    from agentsidebar.server import AgentMonitorServer

    connection = FwdbuilderConnection(path=tmp_path / "fwdbuilder.json", url=DEFAULT_URL)
    server = AgentMonitorServer(connection=None, fwdbuilder=connection)  # type: ignore[arg-type]
    app = web.Application()
    app.router.add_get("/api/fwdbuilder", server._handle_fwdbuilder_state)
    app.router.add_post("/api/fwdbuilder", server._handle_fwdbuilder_action)
    async with TestServer(app) as site, ClientSession() as http:
        server.port = site.port  # type: ignore[assignment]
        origin = server.url.rstrip("/")
        url = str(site.make_url("/api/fwdbuilder"))
        async with http.get(url) as r:
            assert (await r.json())["state"] == "not_connected"
        async with http.post(url, json={"action": "hide"}) as r:
            assert r.status == 403
        async with http.post(
            url, json={"action": "hide"}, headers={"Origin": "https://evil.example"}
        ) as r:
            assert r.status == 403
        async with http.post(url, json={"action": "nope"}, headers={"Origin": origin}) as r:
            assert r.status == 400
        async with http.post(url, json={"action": "hide"}, headers={"Origin": origin}) as r:
            assert r.status == 200
            assert (await r.json())["hidden"] is True


def test_mac_name_is_what_fwdbuilder_accepts() -> None:
    assert clean_mac_name("  Martin's MacBook Pro \n") == "Martin's MacBook Pro"
    assert clean_mac_name("") == "Mac"
    assert clean_mac_name("\u200b\x07 ") == "Mac"
    assert clean_mac_name("a\u200bb\x00c") == "abc"
    assert clean_mac_name("x" * 80) == "x" * 60
    # JavaScript counts an emoji as two characters.
    name = clean_mac_name("\U0001f680" * 40)
    assert name == "\U0001f680" * 30
    assert len(name.encode("utf-16-le")) // 2 == 60
    assert clean_mac_name("x" * 59 + "\U0001f680") == "x" * 59
