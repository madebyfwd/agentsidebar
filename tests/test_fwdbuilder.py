# Added for agentsidebar (madebyfwd), 2026-12-02: tests for the optional fwdbuilder connection.
"""Connect to fwdbuilder, against a fake fwdbuilder server on this Mac."""

from __future__ import annotations

import asyncio
import hashlib
import json
import os
import stat
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest
from aiohttp import web
from aiohttp.test_utils import TestServer

import agentsidebar.server as server_module
from agentsidebar.fwdbuilder import (
    DEFAULT_URL,
    FwdbuilderConnection,
    Stored,
    clean_mac_name,
    installed_plugin_version,
    load_stored,
    normalize_remote,
    parse_apps,
    parse_sessions,
    restart_wont_update,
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


@pytest.fixture(autouse=True)
def no_real_plugins(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """Tests never read the plugins installed on this Mac."""
    path = tmp_path / "installed_plugins.json"
    monkeypatch.setattr(server_module, "INSTALLED_PLUGINS", path)
    return path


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
        "restartNoticeSeen": False,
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


PANE = "B6423612-DB73-417C-9880-E4017CE42464"


def session(**overrides: Any) -> dict[str, Any]:
    raw: dict[str, Any] = {
        "id": "s1",
        "itermSessionId": PANE,
        "appId": "app1",
        "status": "idle",
        "statusAt": "2026-12-02T15:04:05Z",
        "name": "Rename to agentsidebar",
        "workingOn": "Writing tests",
        "branch": "main",
        "item": {"id": "i1", "title": "Sidebar Connect", "url": "https://app.fwdbuilder.com/i/1"},
        "remote": "on",
        "remoteUrl": "https://claude.ai/code/session_abc",
        "url": None,
        "claudeSessionId": "0f8b2c1e-1234-4abc-9def-001122334455",
        "pluginVersion": "0.11.0",
        "pluginOutdated": False,
    }
    raw.update(overrides)
    return raw


def test_parse_sessions_keeps_only_well_formed_values() -> None:
    parsed = parse_sessions(
        {
            "sessions": [
                session(itermSessionId=PANE.lower()),
                session(id="s2", itermSessionId="w0t1p0:" + PANE, claudeSessionId="x; rm -rf ~"),
                session(id="s3", status="weird"),
                session(
                    id="s4", remoteUrl="javascript:alert(1)", item={"title": ""}, remote="maybe"
                ),
                "not a session",
            ]
        }
    )
    assert [s["id"] for s in parsed] == ["s1", "s2", "s4"]
    first, second, fourth = parsed
    assert first["pane"] == PANE  # upper-cased for comparison
    assert first["item"] == {"title": "Sidebar Connect", "url": "https://app.fwdbuilder.com/i/1"}
    assert second["pane"] is None  # only the bare UUID is accepted
    assert second["claudeSessionId"] is None  # never anything that isn't letters, digits, dashes
    assert fourth["remoteUrl"] is None and fourth["item"] is None and fourth["remote"] is None
    assert parse_sessions({"sessions": "nope"}) == [] and parse_sessions(None) == []
    assert first["pluginVersion"] == "0.11.0"
    odd = parse_sessions({"sessions": [session(pluginVersion="0.11; rm"), session(id="s5")]})
    assert odd[0]["pluginVersion"] is None


def test_installed_plugin_version_counts_only_the_users_install() -> None:
    def installs(*entries: dict[str, Any]) -> dict[str, Any]:
        return {
            "version": 2,
            "plugins": {
                "fwdbuilder@fwdbuilder": list(entries),
                # An older copy from a local folder: never this plugin's version.
                "fwdbuilder@fwdbuilder-local": [{"scope": "user", "version": "9.9.9"}],
            },
        }

    assert installed_plugin_version(installs({"scope": "user", "version": "0.12.3"})) == "0.12.3"
    both = installs(
        {"scope": "local", "version": "0.13.0", "projectPath": "/p"},
        {"scope": "user", "version": "0.12.10"},
        {"scope": "user", "version": "0.12.9"},
    )
    assert installed_plugin_version(both) == "0.12.10"
    assert installed_plugin_version(installs({"scope": "user", "version": "latest"})) is None
    assert installed_plugin_version({"plugins": {}}) is None
    assert installed_plugin_version("nope") is None


def test_restart_wont_update_only_when_the_mac_has_nothing_newer() -> None:
    old = {"pluginOutdated": True, "pluginVersion": "0.12.2"}
    assert restart_wont_update(old, "0.12.2")
    assert restart_wont_update(old, "0.12.1")
    assert not restart_wont_update(old, "0.12.3"), "the Mac has a newer one: restart helps"
    assert not restart_wont_update(old, None), "unknown install: keep offering Restart"
    assert not restart_wont_update({**old, "pluginVersion": None}, "0.12.2")
    assert not restart_wont_update({**old, "pluginOutdated": False}, "0.12.2")


def test_parse_apps() -> None:
    apps = parse_apps(
        {
            "apps": [
                {"id": "a", "name": "fwdsignal", "url": "https://x.example/a", "order": 2},
                {"id": "b", "name": "b", "url": "http://insecure", "order": True},
                {"name": "no id"},
            ]
        }
    )
    assert apps == {
        "a": {"name": "fwdsignal", "url": "https://x.example/a", "order": 2, "repos": []},
        "b": {"name": "b", "url": None, "order": 10_000, "repos": []},
    }


def test_only_fwdbuilder_and_claude_links_open() -> None:
    connection = FwdbuilderConnection(path=Path("/nonexistent"), url=DEFAULT_URL)
    assert connection.allowed_url("https://app.fwdbuilder.com/apps/1")
    assert connection.allowed_url("https://claude.ai/code/session_abc")
    for bad in (
        "https://evil.example/",
        "http://claude.ai/x",
        "https://claude.ai:8443/x",
        "https://u@claude.ai/x",
        "file:///etc/passwd",
        42,
        "https://app.fwdbuilder.com.evil/",
    ):
        assert not connection.allowed_url(bad), bad


class SessionsFake(FakeFwdbuilder):
    def __init__(self) -> None:
        super().__init__()
        self.sessions: list[dict[str, Any]] = [session()]
        self.sessions_status = 200
        self.retry_after = "30"
        self.etag_hits = 0

    def app(self) -> web.Application:
        app = super().app()
        app.router.add_get("/api/sidebar/sessions", self.list_sessions)
        app.router.add_get("/api/sidebar/apps", self.list_apps)
        return app

    async def list_sessions(self, request: web.Request) -> web.Response:
        await self.record(request)
        if self.revoked:
            return web.json_response({}, status=401)
        if self.sessions_status == 429:
            return web.json_response({}, status=429, headers={"Retry-After": self.retry_after})
        if self.sessions_status != 200:
            return web.json_response({}, status=self.sessions_status)
        tag = '"' + hashlib.sha256(json.dumps(self.sessions).encode()).hexdigest()[:16] + '"'
        if request.headers.get("If-None-Match") == tag:
            self.etag_hits += 1
            return web.Response(status=304)
        return web.json_response({"sessions": self.sessions}, headers={"ETag": tag})

    async def list_apps(self, request: web.Request) -> web.Response:
        await self.record(request)
        return web.json_response(
            {
                "apps": [
                    {
                        "id": "app1",
                        "name": "fwdsignal",
                        "url": "https://app.fwdbuilder.com/apps/app1",
                        "pinned": False,
                        "order": 0,
                        "repos": [],
                    }
                ]
            }
        )


@pytest.fixture
async def sessions_fake() -> Any:
    fake = SessionsFake()
    server = TestServer(fake.app())
    await server.start_server()
    fake.url = str(server.make_url("")).rstrip("/")  # type: ignore[attr-defined]
    yield fake
    await server.close()


def connected(fake: Any, tmp_path: Path) -> tuple[FwdbuilderConnection, list[str], list[str]]:
    save_stored(
        tmp_path / "agentsidebar/fwdbuilder.json",
        Stored(url=fake.url, key="fwd_sidebar_key", space_name="madebyfwd"),
    )
    return make_connection(fake, tmp_path)


async def test_refresh_reads_sessions_and_apps_with_etag(
    sessions_fake: Any, tmp_path: Path
) -> None:
    connection, _, changes = connected(sessions_fake, tmp_path)
    assert connection.sessions() == []  # nothing until a fetch succeeds
    await connection.refresh()
    assert [s["pane"] for s in connection.sessions()] == [PANE]
    assert connection.apps()["app1"]["name"] == "fwdsignal"
    assert changes == ["connected"]
    await connection.refresh()
    assert sessions_fake.etag_hits == 1
    assert changes == ["connected"], "an unchanged list does not redraw the panel"
    reads = [r for r in sessions_fake.requests if r["path"].startswith("/api/sidebar/")]
    assert all(r["method"] == "GET" and r["body"] is None and r["query"] == "" for r in reads)
    await connection.close()


async def test_refresh_after_key_removed(sessions_fake: Any, tmp_path: Path) -> None:
    connection, _, _ = connected(sessions_fake, tmp_path)
    await connection.refresh()
    sessions_fake.revoked = True
    connection._retry_at = 0
    await connection.refresh()
    assert connection.public_state()["state"] == "disconnected"
    assert connection.sessions() == [] and connection.apps() == {}
    await connection.close()


async def test_refresh_waits_when_asked(sessions_fake: Any, tmp_path: Path) -> None:
    connection, _, _ = connected(sessions_fake, tmp_path)
    sessions_fake.sessions_status = 429
    await connection.refresh()
    asked = len(sessions_fake.requests)
    await connection.refresh()
    assert len(sessions_fake.requests) == asked, "no request before Retry-After"
    await connection.close()


async def test_stale_data_falls_back_and_says_unreachable(
    sessions_fake: Any, tmp_path: Path
) -> None:
    connection, _, _ = connected(sessions_fake, tmp_path)
    await connection.refresh()
    assert connection.fresh()
    connection._last_success = -1e9  # long ago
    sessions_fake.sessions_status = 503
    await connection.refresh()
    assert connection.sessions() == []
    assert connection.public_state()["unreachable"] is True
    await connection.close()


async def test_server_puts_fwdbuilder_status_on_the_right_pane(
    sessions_fake: Any, tmp_path: Path
) -> None:
    from agentsidebar.server import AgentMonitorServer

    sessions_fake.sessions = [
        session(status="waiting"),
        session(
            id="s2",
            itermSessionId=None,
            status="idle",
            name="In VS Code",
            remote="off",
            appId="app1",
        ),
        session(
            id="s3",
            itermSessionId="11111111-2222-3333-4444-555555555555",
            status="running",
            name="Other Mac",
            appId=None,
            remote="off",
        ),
        session(id="s4", itermSessionId=None, status="ended", name="Done"),
    ]
    connection, _, _ = connected(sessions_fake, tmp_path)
    await connection.refresh()
    server = AgentMonitorServer(connection=None, fwdbuilder=connection)  # type: ignore[arg-type]
    base: dict[str, Any] = {
        "window_id": "w1",
        "name": "",
        "path": "/p",
        "repo": "r",
        "branch": "main",
        "root_repo": "/p",
        "agent_pid": 10,
        "pid": 9,
        "focused": False,
    }
    server._scan_cache = (
        1.0,
        [
            {**base, "id": PANE.lower(), "agent_type": "claude", "agent_state": "idle"},
            {
                **base,
                "id": "AAAAAAAA-0000-0000-0000-000000000000",
                "agent_type": "codex",
                "agent_state": "running",
            },
        ],
    )
    rows = json.loads(server._sessions_response(None, fresh=True).text or "[]")
    claude, codex = rows
    assert claude["agent_state"] == "waiting"
    assert claude["fwd"]["name"] == "Rename to agentsidebar"
    assert claude["fwd"]["workingOn"] == "Writing tests"
    # Shown in Restart's notice: the exact command it will type.
    assert claude["fwd"]["claudeSessionId"] == "0f8b2c1e-1234-4abc-9def-001122334455"
    assert "fwd" not in codex and codex["agent_state"] == "running"
    assert claude["fwd"]["updatePluginFirst"] is False

    elsewhere = server._elsewhere()
    assert [e["name"] for e in elsewhere] == ["In VS Code", "Other Mac"]
    assert elsewhere[0]["url"] == "https://app.fwdbuilder.com/apps/app1"
    assert elsewhere[0]["app"] == "fwdsignal"
    assert elsewhere[1]["url"] == sessions_fake.url + "/"  # no app: fwdbuilder home
    await connection.close()


async def test_idle_from_fwdbuilder_marks_done_after_running(
    sessions_fake: Any, tmp_path: Path
) -> None:
    from agentsidebar.server import AgentMonitorServer

    connection, _, _ = connected(sessions_fake, tmp_path)
    server = AgentMonitorServer(connection=None, fwdbuilder=connection)  # type: ignore[arg-type]
    row: dict[str, Any] = {
        "id": PANE,
        "window_id": "w1",
        "name": "",
        "path": "/p",
        "repo": "r",
        "branch": "main",
        "root_repo": "/p",
        "agent_type": "claude",
        "agent_pid": 10,
        "agent_state": "idle",
        "pid": 9,
        "focused": False,
    }
    server._scan_cache = (1.0, [row])
    for status, expected in (
        ("running", "running"),
        ("waiting", "waiting"),
        ("idle", "awaiting_user"),
    ):
        sessions_fake.sessions = [session(status=status)]
        connection._retry_at = 0
        await connection.refresh()
        rows = json.loads(server._sessions_response(None, fresh=True).text or "[]")
        assert rows[0]["agent_state"] == expected, status
    await connection.close()


async def test_restart_refuses_without_typing(sessions_fake: Any, tmp_path: Path) -> None:
    from agentsidebar.server import AgentMonitorServer

    sessions_fake.sessions = [session(status="running")]
    connection, _, _ = connected(sessions_fake, tmp_path)
    await connection.refresh()
    server = AgentMonitorServer(connection=None, fwdbuilder=connection)  # type: ignore[arg-type]

    class Pane:
        def __init__(self) -> None:
            self.typed: list[str] = []

        async def async_send_text(self, text: str) -> None:
            self.typed.append(text)

    pane = Pane()
    server._sessions_by_id = {PANE: pane}  # type: ignore[dict-item]
    row: dict[str, Any] = {"id": PANE, "agent_type": "claude", "agent_state": "running"}
    server._scan_cache = (1.0, [row])  # type: ignore[list-item]

    result = await server._restart_one(PANE)
    assert result["ok"] is False and "your turn" in result["message"]

    sessions_fake.sessions = [session(status="idle", claudeSessionId=None)]
    connection._retry_at = 0
    await connection.refresh()
    assert "no usable session id" in (await server._restart_one(PANE))["message"]

    sessions_fake.sessions = [session(status="idle")]
    connection._retry_at = 0
    await connection.refresh()
    result = await server._restart_one(PANE)
    # Its row has no Claude process here, so the folder check refuses before any typing.
    assert "folder" in result["message"]

    assert "no longer runs" in (await server._restart_one("OTHER"))["message"]
    assert pane.typed == [], "nothing is typed when a check fails"
    await connection.close()


async def test_restart_route_only_from_the_panel(sessions_fake: Any, tmp_path: Path) -> None:
    from aiohttp.test_utils import make_mocked_request

    from agentsidebar.server import AgentMonitorServer

    connection, _, _ = connected(sessions_fake, tmp_path)
    server = AgentMonitorServer(connection=None, fwdbuilder=connection)  # type: ignore[arg-type]
    request = make_mocked_request(
        "POST", "/api/restart", headers={"Origin": "https://evil.example"}
    )
    with pytest.raises(web.HTTPForbidden):
        await server._handle_restart(request)
    await connection.close()


def test_normalize_remote_matches_the_contract_examples() -> None:
    for raw in (
        "git@github.com:A/B.git",
        "https://github.com/a/b.git",
        "https://github.com/a/b",
        " https://user@github.com/a/b/ ",
        "ssh://git@github.com/A/B.GIT",
    ):
        assert normalize_remote(raw) == "github.com/a/b", raw


def apps_payload() -> dict[str, Any]:
    return {
        "apps": [
            {
                "id": "sig",
                "name": "fwdsignal",
                "url": "https://app.fwdbuilder.com/apps/sig",
                "order": 1,
                "repos": [{"remote": "github.com/madebyfwd/fwdsignal", "path": None}],
            },
            {
                "id": "dev",
                "name": "Dev folder",
                "url": None,
                "order": 2,
                "repos": [{"remote": None, "path": "~/Dev"}],
            },
            {
                "id": "notes",
                "name": "notes",
                "url": None,
                "order": 0,
                "repos": [
                    {"remote": None, "path": "~/Dev/notes"},
                    {"remote": "github.com/me/notes-api", "path": None},
                ],
            },
        ]
    }


async def test_sections_follow_apps_and_sort_once(sessions_fake: Any, tmp_path: Path) -> None:
    from agentsidebar.server import AgentMonitorServer

    connection, _, _ = connected(sessions_fake, tmp_path)
    connection._apps = parse_apps(apps_payload())
    sessions_fake.sessions = [
        session(status="idle", statusAt="2026-12-02T10:00:00Z"),
        session(
            id="s2",
            itermSessionId="22222222-0000-0000-0000-000000000000",
            status="waiting",
            statusAt="2026-12-02T09:00:00Z",
            appId="sig",
        ),
        session(
            id="s3",
            itermSessionId="33333333-0000-0000-0000-000000000000",
            status="idle",
            statusAt="2026-12-02T11:00:00Z",
            appId="sig",
        ),
    ]
    await connection.refresh()
    connection._apps = parse_apps(apps_payload())
    server = AgentMonitorServer(connection=None, fwdbuilder=connection)  # type: ignore[arg-type]
    base: dict[str, Any] = {
        "window_id": "w1",
        "name": "",
        "branch": "main",
        "agent_pid": 1,
        "pid": 1,
        "focused": False,
        "agent_type": "",
        "agent_state": "",
        "repo_remote": "",
    }
    server._scan_cache = (
        1.0,
        [
            {
                **base,
                "id": "R1",
                "repo": "fwdsignal",
                "path": "~/x",
                "root_repo": "~/x",
                "repo_remote": "git@github.com:madebyfwd/fwdsignal.git",
            },
            {
                **base,
                "id": "R2",
                "repo": "api",
                "path": "~/Dev/notes/api",
                "root_repo": "~/Dev/notes/api",
            },
            {
                **base,
                "id": "R3",
                "repo": "other",
                "path": "~/Dev/other",
                "root_repo": "~/Dev/other",
            },
            {**base, "id": "R4", "repo": "lost", "path": "/opt/lost", "root_repo": "/opt/lost"},
            {**base, "id": "R5", "path": "/tmp", "root_repo": "", "repo": ""},
            {
                **base,
                "id": PANE,
                "agent_type": "claude",
                "agent_state": "idle",
                "repo": "z",
                "path": "/opt/z",
                "root_repo": "/opt/z",
            },
            {
                **base,
                "id": "22222222-0000-0000-0000-000000000000",
                "agent_type": "claude",
                "agent_state": "running",
                "repo": "fwdsignal",
                "path": "~/x",
                "root_repo": "~/x",
            },
            {
                **base,
                "id": "33333333-0000-0000-0000-000000000000",
                "agent_type": "claude",
                "agent_state": "idle",
                "repo": "fwdsignal",
                "path": "~/x",
                "root_repo": "~/x",
            },
        ],
    )

    def rows() -> dict[str, Any]:
        data = json.loads(server._sessions_response(None, fresh=True).text or "[]")
        return {r["id"]: r for r in data}

    by_id = rows()
    assert by_id["R1"]["section"]["key"] == "app:sig"  # by remote
    assert by_id["R2"]["section"]["key"] == "app:notes"  # longest folder wins over ~/Dev
    assert by_id["R2"]["section"]["multiRepo"] is True
    assert by_id["R3"]["section"]["key"] == "app:dev"
    assert by_id["R4"]["section"]["key"] == "/opt/lost"  # no app: its repo
    assert by_id[PANE]["section"]["key"] == "/opt/z"  # its app isn't in the list
    order = sorted({(r["section"]["position"], r["section"]["key"]) for r in by_id.values()})
    assert [key for _, key in order][:3] == ["app:notes", "app:sig", "app:dev"]
    assert [key for _, key in order][-1] == "", "panes outside a repo come last"

    # Sort once: in fwdsignal, "needs OK" first, then the latest change.
    server._sort_like_fwdbuilder()
    by_id = rows()
    sig = sorted(
        (r["sidebar_position"], r["id"]) for r in by_id.values() if r["root_repo"] == "~/x"
    )
    assert [i for _, i in sig] == [
        "22222222-0000-0000-0000-000000000000",
        "33333333-0000-0000-0000-000000000000",
        "R1",
    ]
    await connection.close()


async def test_sections_route_only_from_the_panel(sessions_fake: Any, tmp_path: Path) -> None:
    from aiohttp.test_utils import make_mocked_request

    from agentsidebar.server import AgentMonitorServer

    connection, _, _ = connected(sessions_fake, tmp_path)
    server = AgentMonitorServer(connection=None, fwdbuilder=connection)  # type: ignore[arg-type]
    request = make_mocked_request("POST", "/api/sections", headers={"Origin": "https://x.example"})
    with pytest.raises(web.HTTPForbidden):
        await server._handle_sections(request)
    await connection.close()


class FakeTab:
    """An iTerm2 session as far as tab naming sees it."""

    def __init__(self, auto: str = "Chat", title: str | None = None) -> None:
        self.auto, self.title, self.names, self.profile = auto, title, [], "Chat"

    async def async_get_variable(self, name: str) -> str | None:
        return {"autoName": self.auto, "terminalTitle": self.title}.get(name)

    async def async_get_profile(self) -> Any:
        return SimpleNamespace(name=self.profile)

    async def async_set_name(self, name: str) -> None:
        self.names.append(name)
        # As in iTerm2: the tab's own profile copy and automatic name both change.
        self.auto = self.profile = name


async def test_tabs_take_their_session_name(sessions_fake: Any, tmp_path: Path) -> None:
    from agentsidebar.server import AgentMonitorServer

    renamed_pane = "44444444-0000-0000-0000-000000000000"
    sessions_fake.sessions = [
        session(name="Fix login"),
        session(id="s4", itermSessionId=renamed_pane, name="Fix login 2"),
    ]
    connection, _, _ = connected(sessions_fake, tmp_path)
    await connection.refresh()
    server = AgentMonitorServer(connection=None, fwdbuilder=connection)  # type: ignore[arg-type]
    server._tab_originals_path = tmp_path / "tab-names.json"
    tab, renamed = FakeTab(), FakeTab(auto="Security Checklist")  # renamed with /rename
    server._sessions_by_id = {PANE: tab, renamed_pane: renamed}  # type: ignore[dict-item]
    row: dict[str, Any] = {"id": PANE, "agent_type": "claude", "agent_state": "idle"}
    server._scan_cache = (1.0, [row, {**row, "id": renamed_pane}])  # type: ignore[list-item]

    await server._sync_tab_names()
    await server._sync_tab_names()
    assert tab.names == ["Fix login"], "named once, and the name doesn't flicker"
    # A restarted monitor still knows the tab's own name.
    server._tab_names, server._tab_originals = {}, None
    await server._sync_tab_names()
    assert tab.names == ["Fix login", "Fix login"]
    assert renamed.names == [], "a name Claude Code set is left alone"

    # Claude exits in the tab: the tab gets the profile's name back.
    server._scan_cache = (2.0, [{**row, "agent_type": ""}])  # type: ignore[list-item]
    await server._sync_tab_names()
    assert tab.names == ["Fix login", "Fix login", "Chat"]

    # Stale data from fwdbuilder changes nothing.
    server._scan_cache = (3.0, [row])  # type: ignore[list-item]
    connection._last_success = -1e9
    await server._sync_tab_names()
    assert tab.names == ["Fix login", "Fix login", "Chat"]
    await connection.close()


# Added 2026-12-03: turning on Remote Control from a card.
async def test_remote_control_types_one_command_on_your_turn(
    sessions_fake: Any, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from agentsidebar import restart
    from agentsidebar.server import AgentMonitorServer

    monkeypatch.setattr(restart, "REMOTE_CONTROL_TIMEOUT_SECONDS", 3.0)
    border = "─" * 40
    ready = "\n".join(["Earlier", border, f"{restart.PROMPT_MARK} ", border])
    turned_on = "\n".join(
        [
            f"{restart.PROMPT_MARK} /remote-control",
            "  /remote-control is active · Continue here, on your phone, or at",
            "  https://claude.ai/code/session_01CjwTy8KVCkQofi",
            border,
            f"{restart.PROMPT_MARK} ",
            border,
        ]
    )
    already_on = "\n".join(
        [
            f"{restart.PROMPT_MARK} /remote-control",
            "  Remote Control",
            "    Disconnect this session",
            f"  {restart.PROMPT_MARK} Continue",
        ]
    )

    sessions_fake.sessions = [session(status="running", remote="off", remoteUrl=None)]
    connection, _, _ = connected(sessions_fake, tmp_path)
    await connection.refresh()
    server = AgentMonitorServer(connection=None, fwdbuilder=connection)  # type: ignore[arg-type]

    class Pane:
        def __init__(self) -> None:
            self.typed: list[str] = []
            self.after = turned_on

        async def async_send_text(self, text: str) -> None:
            self.typed.append(text)

    pane = Pane()
    server._sessions_by_id = {PANE: pane}  # type: ignore[dict-item]
    server._scan_cache = (1.0, [{"id": PANE, "agent_type": "claude"}])  # type: ignore[list-item]

    async def screen_text(_session: Any) -> str:
        return pane.after if pane.typed else ready

    monkeypatch.setattr(server, "_screen_text", screen_text)
    monkeypatch.setattr(server, "_composer_screen_text", screen_text)

    async def reload(**overrides: Any) -> None:
        sessions_fake.sessions = [session(**overrides)]
        connection._retry_at = 0
        await connection.refresh()

    assert "your turn" in (await server._remote_control_one(PANE))["message"]
    await reload(status="idle", remote="on")
    assert (
        "doesn't show Remote Control as off" in (await server._remote_control_one(PANE))["message"]
    )
    await reload(status="idle", remote=None)
    assert (await server._remote_control_one(PANE))["ok"] is False
    assert pane.typed == [], "nothing is typed when a check fails"

    await reload(status="idle", remote="off", remoteUrl=None)
    result = await server._remote_control_one(PANE)
    assert result["ok"] is True and result["message"] == "Remote Control is on."
    assert result["remoteUrl"].startswith("https://claude.ai/code/session_"), "its link"
    assert pane.typed == ["/remote-control", "\r"]

    # fwdbuilder still says off until the session's next turn: the sidebar shows it on.
    row: dict[str, Any] = {"id": PANE, "agent_type": "claude"}
    server._apply_fwdbuilder([row])  # type: ignore[list-item]
    assert row["fwd"]["remote"] == "on"
    assert row["fwd"]["remoteUrl"] == "https://claude.ai/code/session_01CjwTy8KVCkQofi"
    # Once fwdbuilder reports something newer, its value counts again.
    await reload(status="idle", remote="off", remoteUrl=None, statusAt="2026-12-03T10:00:00Z")
    server._apply_fwdbuilder([row])  # type: ignore[list-item]
    assert row["fwd"]["remote"] == "off" and PANE not in server._remote_on
    await reload(status="idle", remote="off", remoteUrl=None)

    # fwdbuilder was behind and it was on: Claude's menu opens; Esc closes it unchanged.
    pane.typed.clear()
    pane.after = already_on
    result = await server._remote_control_one(PANE)
    assert result["ok"] is True and "already on" in result["message"]
    assert pane.typed == ["/remote-control", "\r", "\x1b"]
    await connection.close()


async def test_remote_control_route_only_from_the_panel(sessions_fake: Any, tmp_path: Path) -> None:
    from aiohttp.test_utils import make_mocked_request

    from agentsidebar.server import AgentMonitorServer

    connection, _, _ = connected(sessions_fake, tmp_path)
    server = AgentMonitorServer(connection=None, fwdbuilder=connection)  # type: ignore[arg-type]
    request = make_mocked_request(
        "POST", "/api/remote-control", headers={"Origin": "https://evil.example"}
    )
    with pytest.raises(web.HTTPForbidden):
        await server._handle_remote_control(request)
    await connection.close()


def test_update_the_plugin_first_when_this_mac_has_nothing_newer(
    no_real_plugins: Path,
) -> None:
    server = server_module.AgentMonitorServer(connection=None)  # type: ignore[arg-type]
    outdated = parse_sessions({"sessions": [session(pluginOutdated=True, pluginVersion="0.12.2")]})
    server.fwdbuilder.sessions = lambda: outdated  # type: ignore[method-assign]

    def card() -> Any:
        row = {"id": PANE, "agent_type": "claude", "agent_state": "idle"}
        server._apply_fwdbuilder([row])  # type: ignore[list-item]
        return row["fwd"]["updatePluginFirst"]

    assert card() is False, "no plugin file: keep offering Restart"
    no_real_plugins.write_text(
        json.dumps({"plugins": {"fwdbuilder@fwdbuilder": [{"scope": "user", "version": "0.12.2"}]}})
    )
    assert card() is True
    # After `claude plugin update`, the file changes and Restart comes back.
    no_real_plugins.write_text(
        json.dumps({"plugins": {"fwdbuilder@fwdbuilder": [{"scope": "user", "version": "0.12.3"}]}})
    )
    os.utime(no_real_plugins, (1, 1))
    assert card() is False


def test_no_restart_when_claude_started_after_this_macs_plugin_update(
    no_real_plugins: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from agentsidebar import sizes

    root = tmp_path / ".claude"
    (root / "sessions").mkdir(parents=True)
    monkeypatch.setattr(sizes, "claude_roots", lambda: [root])
    updated = "2026-12-08T17:52:01.748Z"  # epoch 1796752321.748
    no_real_plugins.write_text(
        json.dumps(
            {
                "plugins": {
                    "fwdbuilder@fwdbuilder": [
                        {"scope": "user", "version": "0.12.4", "lastUpdated": updated}
                    ]
                }
            }
        )
    )
    server = server_module.AgentMonitorServer(connection=None)  # type: ignore[arg-type]
    outdated = parse_sessions({"sessions": [session(pluginOutdated=True, pluginVersion="0.12.3")]})
    server.fwdbuilder.sessions = lambda: outdated  # type: ignore[method-assign]

    def card(started_ms: int | None) -> Any:
        data: dict[str, Any] = {"pid": 42, "sessionId": "abc-1", "cwd": "/p"}
        if started_ms is not None:
            data["startedAt"] = started_ms
        (root / "sessions" / "42.json").write_text(json.dumps(data))
        row = {"id": PANE, "agent_type": "claude", "agent_state": "idle", "agent_pid": 42}
        server._apply_fwdbuilder([row])  # type: ignore[list-item]
        return row["fwd"]

    after = card(1_796_752_383_051)  # restarted a minute after the update
    assert after["updatedHere"] is True and after["updatePluginFirst"] is False
    assert card(1_796_752_000_000)["updatedHere"] is False, "started before: Restart helps"
    assert card(None)["updatedHere"] is False, "can't tell: keep Restart"


def test_already_updated_needs_a_newer_plugin_than_fwdbuilder_saw() -> None:
    from agentsidebar.fwdbuilder import already_updated, installed_plugin_at

    old = {"pluginOutdated": True, "pluginVersion": "0.12.3"}
    assert already_updated(old, "0.12.4", 100.0, 160.0)
    assert not already_updated(old, "0.12.3", 100.0, 160.0), "same version: update first"
    assert not already_updated({**old, "pluginOutdated": False}, "0.12.4", 100.0, 160.0)
    assert already_updated({"pluginOutdated": True}, "0.12.4", 100.0, 160.0)
    assert not already_updated(old, "0.12.4", None, 160.0)
    entry = {"scope": "user", "version": "0.12.4", "lastUpdated": "1970-01-01T00:01:40Z"}
    data = {"plugins": {"fwdbuilder@fwdbuilder": [entry, {**entry, "scope": "project"}]}}
    assert installed_plugin_at(data, "0.12.4") == 100.0
    assert installed_plugin_at(data, "0.12.3") is None
    assert (
        installed_plugin_at(
            {"plugins": {"fwdbuilder@fwdbuilder": [{**entry, "lastUpdated": "x"}]}}, "0.12.4"
        )
        is None
    )


async def test_compact_types_one_command_only_at_an_empty_box_on_your_turn(
    sessions_fake: Any, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from agentsidebar import restart

    border = "─" * 40
    screens = {
        "ready": "\n".join(["Earlier", border, f"{restart.PROMPT_MARK} ", border]),
        "text": "\n".join(["Earlier", border, f"{restart.PROMPT_MARK} half-typed", border]),
    }
    sessions_fake.sessions = [session(status="running")]
    connection, _, _ = connected(sessions_fake, tmp_path)
    await connection.refresh()
    server = server_module.AgentMonitorServer(connection=None, fwdbuilder=connection)  # type: ignore[arg-type]

    class Pane:
        def __init__(self) -> None:
            self.typed: list[str] = []
            self.screen = "ready"

        async def async_send_text(self, text: str) -> None:
            self.typed.append(text)

    pane = Pane()
    server._sessions_by_id = {PANE: pane}  # type: ignore[dict-item]
    server._scan_cache = (1.0, [{"id": PANE, "agent_type": "claude"}])  # type: ignore[list-item]

    async def screen_text(_session: Any) -> str:
        return screens[pane.screen]

    monkeypatch.setattr(server, "_composer_screen_text", screen_text)

    assert "your turn" in (await server._compact_one(PANE))["message"]
    sessions_fake.sessions = [session(status="idle")]
    connection._retry_at = 0
    await connection.refresh()
    pane.screen = "text"
    assert "message box isn't empty" in (await server._compact_one(PANE))["message"]
    assert (await server._compact_one("OTHER"))["ok"] is False
    assert pane.typed == [], "nothing is typed when a check fails"

    pane.screen = "ready"
    assert (await server._compact_one(PANE))["ok"] is True
    assert pane.typed == ["/compact", "\r"]
    await connection.close()


async def test_compact_route_only_from_the_panel() -> None:
    from aiohttp.test_utils import make_mocked_request

    server = server_module.AgentMonitorServer(connection=None)  # type: ignore[arg-type]
    request = make_mocked_request(
        "POST", "/api/compact", headers={"Origin": "https://evil.example"}
    )
    with pytest.raises(web.HTTPForbidden):
        await server._handle_compact(request)


def test_asleep_marks_only_long_waits_and_says_what_is_left(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from agentsidebar import asleep

    server = server_module.AgentMonitorServer(connection=None)  # type: ignore[arg-type]
    monkeypatch.setattr(asleep, "wall_clock", lambda: 1_000_000.0)
    day = 24 * 3600
    server._asleep = {
        "a": {
            "since": 1_000_000.0 - 2 * day,
            "uncommitted": 0,
            "unpushed": 0,
            "running": 0,
            "unpushedElsewhere": 0,
        },
        "b": {"since": 1_000_000.0 - day - 60, "uncommitted": 0, "unpushed": 2, "running": 0},
        "c": {"since": 1_000_000.0 - 3600, "uncommitted": 0, "unpushed": 0, "running": 0},
        "d": {"since": 1_000_000.0 - 2 * day, "uncommitted": 0, "unpushed": 0, "running": 0},
    }
    rows: list[Any] = [
        {"id": "a", "agent_type": "claude"},
        {"id": "b", "agent_type": "claude", "fwd": {"status": "idle", "remote": "on"}},
        {"id": "c", "agent_type": "claude"},
        {"id": "d", "agent_type": "claude", "fwd": {"status": "waiting", "remote": "off"}},
    ]
    server._apply_asleep(rows)
    assert rows[0]["asleep"] == {"hours": 48, "left": [], "folder": []}
    assert rows[1]["asleep"] == {
        "hours": 24,
        "left": ["2 commits not pushed", "Remote Control on"],
        "folder": [],
    }
    assert "asleep" not in rows[2], "an hour isn't asleep"
    assert "asleep" not in rows[3], "needs OK is never asleep"


async def test_close_checks_before_typing_anything(
    sessions_fake: Any, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from agentsidebar import asleep, restart

    border = "─" * 40
    sessions_fake.sessions = [session(status="idle", remote="off")]
    connection, _, _ = connected(sessions_fake, tmp_path)
    await connection.refresh()
    server = server_module.AgentMonitorServer(connection=None, fwdbuilder=connection)  # type: ignore[arg-type]

    class Pane:
        def __init__(self) -> None:
            self.typed: list[str] = []

        async def async_send_text(self, text: str) -> None:
            self.typed.append(text)

    pane = Pane()
    server._sessions_by_id = {PANE: pane}  # type: ignore[dict-item]
    server._scan_cache = (1.0, [{"id": PANE, "agent_type": "claude", "agent_pid": 42}])  # type: ignore[list-item]
    left = {"since": 1.0, "uncommitted": 0, "unpushed": 3, "running": 0}
    waiting: dict[str, Any] = {"info": left}
    monkeypatch.setattr(asleep, "check", lambda *args, **kwargs: waiting["info"])
    monkeypatch.setattr(asleep, "process_table", lambda: [])

    async def screen_text(_session: Any) -> str:
        return "\n".join(["Earlier", border, f"{restart.PROMPT_MARK} half-typed", border])

    monkeypatch.setattr(server, "_composer_screen_text", screen_text)

    result = await server._close_one(PANE, only_nothing_left=True)
    assert result["message"] == "Not closed, it has 3 commits not pushed."
    waiting["info"] = None
    assert "isn't waiting for you" in (await server._close_one(PANE, False))["message"]
    waiting["info"] = {**left, "unpushed": 0}
    assert "message box isn't empty" in (await server._close_one(PANE, False))["message"]
    assert pane.typed == [], "nothing is typed when a check fails"
    await connection.close()


async def test_close_route_only_from_the_panel() -> None:
    from aiohttp.test_utils import make_mocked_request

    server = server_module.AgentMonitorServer(connection=None)  # type: ignore[arg-type]
    request = make_mocked_request(
        "POST", "/api/close-sessions", headers={"Origin": "https://evil.example"}
    )
    with pytest.raises(web.HTTPForbidden):
        await server._handle_close_sessions(request)


def test_another_sessions_commits_show_greyed_and_dont_block_closing(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from agentsidebar import asleep

    server = server_module.AgentMonitorServer(connection=None)  # type: ignore[arg-type]
    monkeypatch.setattr(asleep, "wall_clock", lambda: 1_000_000.0)
    server._asleep = {
        "a": {
            "since": 1_000_000.0 - 3 * 24 * 3600,
            "uncommitted": 0,
            "unpushed": 0,
            "running": 0,
            "unpushedElsewhere": 17,
        }
    }
    row: dict[str, Any] = {"id": "a", "agent_type": "claude"}
    server._apply_asleep([row])  # type: ignore[list-item]
    assert row["asleep"] == {
        "hours": 72,
        "left": [],
        "folder": ["17 commits not pushed in this folder"],
    }


async def test_answer_types_only_when_the_session_still_asks_and_the_box_is_empty(
    sessions_fake: Any, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from agentsidebar import restart, sizes

    border = "─" * 40
    transcript = tmp_path / "s.jsonl"
    content = [{"type": "text", "text": "Push it?\n\n» Quick yes: Yes, push it"}]
    entry = {"type": "assistant", "timestamp": "t1", "message": {"content": content}}
    transcript.write_text(json.dumps(entry) + "\n")
    monkeypatch.setattr(sizes, "running_session", lambda pid, roots: ("sid", "/w"))
    monkeypatch.setattr(sizes, "transcript_path", lambda sid, cwd, roots: transcript)
    sessions_fake.sessions = [session(status="idle")]
    connection, _, _ = connected(sessions_fake, tmp_path)
    await connection.refresh()
    server = server_module.AgentMonitorServer(connection=None, fwdbuilder=connection)  # type: ignore[arg-type]

    class Pane:
        def __init__(self) -> None:
            self.typed: list[str] = []
            self.draft = ""
            self.sent = False
            self.drop_returns = 0  # Returns Claude Code ignores
            self.slow_reads = 0  # reads before the typing shows (Claude busy)

        async def async_send_text(self, text: str) -> None:
            self.typed.append(text)
            if text == "\r":
                if self.drop_returns:
                    self.drop_returns -= 1
                else:
                    self.sent = True

        def box(self) -> str:
            if self.slow_reads and self.typed:
                self.slow_reads -= 1
                return f"{restart.PROMPT_MARK} "
            if self.sent:
                return f"{restart.PROMPT_MARK} "
            text = self.draft + "".join(t for t in self.typed if t not in ("\r",))
            text = text.replace("\x7f" * len("Yes, push it"), "")
            return f"{restart.PROMPT_MARK} {text}"

    pane = Pane()
    server._sessions_by_id = {PANE: pane}  # type: ignore[dict-item]
    server._scan_cache = (1.0, [{"id": PANE, "agent_type": "claude", "agent_pid": 7}])  # type: ignore[list-item]

    async def screen_text(_session: Any) -> str:
        return "\n".join(["Earlier", border, pane.box(), border])

    monkeypatch.setattr(server, "_composer_screen_text", screen_text)

    moved = await server._answer_one(PANE, "Yes, push it", "t0")
    assert "moved on" in moved["message"]
    assert "command" in (await server._answer_one(PANE, "/exit", "t1"))["message"]
    assert pane.typed == []

    pane.draft = "half"
    assert "isn't empty" in (await server._answer_one(PANE, "Yes, push it", "t1"))["message"]
    assert pane.typed == [], "nothing is typed over a draft"

    pane.draft = ""
    assert (await server._answer_one(PANE, "Yes, push it", "t1"))["ok"] is True
    assert pane.typed == ["Yes, push it", "\r"]

    # A dropped Return is pressed once more; two dropped, it says so.
    for dropped, ok, returns in ((1, True, 2), (2, False, 2)):
        pane.typed, pane.sent, pane.drop_returns = [], False, dropped
        answer = await server._answer_one(PANE, "Yes, push it", "t1")
        assert answer["ok"] is ok
        assert pane.typed.count("\r") == returns
    assert "Press Return in the tab" in answer["message"]

    # Typing that shows only seconds later (compacting while idle) is still sent.
    pane.typed, pane.sent, pane.drop_returns, pane.slow_reads = [], False, 0, 20
    assert (await server._answer_one(PANE, "Yes, push it", "t1"))["ok"] is True
    assert pane.typed == ["Yes, push it", "\r"]
    await connection.close()


async def test_answer_route_only_from_the_panel() -> None:
    from aiohttp.test_utils import make_mocked_request

    server = server_module.AgentMonitorServer(connection=None)  # type: ignore[arg-type]
    request = make_mocked_request("POST", "/api/answer", headers={"Origin": "https://evil.example"})
    with pytest.raises(web.HTTPForbidden):
        await server._handle_answer(request)


async def test_app_logos_come_from_logos_folder_by_name_only(tmp_path: Path) -> None:
    from aiohttp.test_utils import make_mocked_request

    (tmp_path / "recipebox.svg").write_text("<svg/>")
    (tmp_path / "trailmap.svg").write_text("<svg/>")
    (tmp_path / "Bad Name.svg").write_text("<svg/>")
    (tmp_path / "notes.txt").write_text("x")
    folder, names = server_module._read_logos(str(tmp_path))
    assert names == {"recipebox", "trailmap"}
    assert server_module._read_logos("") == ("", frozenset())
    assert server_module._read_logos(str(tmp_path / "missing")) == ("", frozenset())

    server = server_module.AgentMonitorServer(connection=None)  # type: ignore[arg-type]
    server._logos = (folder, names)
    assert server._logo_for("recipebox.app") == "recipebox"
    assert server._logo_for("RecipeBox") == "recipebox"
    assert server._logo_for("trail map") == "trailmap"
    assert server._logo_for("weather-cli") is None

    found = await server._handle_logo(
        make_mocked_request("GET", "/api/logo/recipebox", match_info={"name": "recipebox"})
    )
    assert found.content_type == "image/svg+xml"
    for name in ("notes", "../recipebox", "Bad Name"):
        with pytest.raises(web.HTTPNotFound):
            await server._handle_logo(
                make_mocked_request("GET", "/api/logo/x", match_info={"name": name})
            )
