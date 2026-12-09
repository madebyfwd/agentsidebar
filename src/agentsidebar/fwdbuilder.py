# Added for agentsidebar (madebyfwd), 2026-12-02: optional connection to fwdbuilder.
# Changed 2026-12-07: tells when the plugin on this Mac needs updating before a restart helps.
# Changed 2026-12-08: tells when a session already restarted onto the plugin this Mac has.
"""Optional connection to fwdbuilder (docs/connect-design.md, docs/fwdbuilder-api.md).

Only this module talks to fwdbuilder. While connecting it sends the Mac's name
and the code and poll secret fwdbuilder handed out. After that it only sends
requests carrying the key: reads, and, on Disconnect, the removal of the key
itself. Nothing about sessions, screens, processes or folders is ever sent.
"""

from __future__ import annotations

import asyncio
import contextlib
import json
import os
import platform
import re
import subprocess
import time
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any, Literal
from urllib.parse import quote, urlsplit

from aiohttp import ClientError, ClientSession, ClientTimeout

from agentsidebar import __version__

DEFAULT_URL = "https://app.fwdbuilder.com"
URL_ENV = "AGENTSIDEBAR_FWDBUILDER_URL"

State = Literal["not_connected", "connecting", "connected", "disconnected"]

SESSIONS_PATH = "/api/sidebar/sessions"
APPS_PATH = "/api/sidebar/apps"
STATUSES = ("running", "waiting", "idle", "ended")
# The one value from fwdbuilder that Restart may type (D-034): checked again here.
CLAUDE_SESSION_ID = re.compile(r"[A-Za-z0-9-]{1,64}")
PANE_ID = re.compile(r"[0-9A-Fa-f]{8}-[0-9A-Fa-f]{4}-[0-9A-Fa-f]{4}-[0-9A-Fa-f]{4}-[0-9A-Fa-f]{12}")
PLUGIN_VERSION = re.compile(r"\d{1,4}(?:\.\d{1,4}){1,3}")
# Claude Code's list of installed plugins: read on this Mac only, never sent.
INSTALLED_PLUGINS = Path.home() / ".claude" / "plugins" / "installed_plugins.json"
PLUGIN_KEY = "fwdbuilder@fwdbuilder"


def _text(value: object, limit: int) -> str:
    return value.strip()[:limit] if isinstance(value, str) else ""


def _https(value: object) -> str | None:
    if not isinstance(value, str) or len(value) > 2000:
        return None
    parts = urlsplit(value)
    return value if parts.scheme == "https" and parts.hostname else None


def _plugin_version(value: object) -> str | None:
    return value if isinstance(value, str) and PLUGIN_VERSION.fullmatch(value) else None


def _version_key(version: str) -> tuple[int, ...]:
    return tuple(int(part) for part in version.split("."))


def installed_plugin_version(data: object) -> str | None:
    """The newest fwdbuilder plugin Claude Code has installed for this user.

    `data` is Claude Code's installed_plugins.json. Installs for a single
    folder (scope "local" or "project") don't count: a restart elsewhere
    wouldn't pick them up.
    """
    plugins = data.get("plugins") if isinstance(data, dict) else None
    entries = plugins.get(PLUGIN_KEY) if isinstance(plugins, dict) else None
    versions = [
        version
        for entry in (entries if isinstance(entries, list) else [])
        if isinstance(entry, dict) and entry.get("scope", "user") == "user"
        if (version := _plugin_version(entry.get("version")))
    ]
    return max(versions, key=_version_key, default=None)


def installed_plugin_at(data: object, version: str | None) -> float | None:
    """When the user install of `version` was last updated, in epoch seconds."""
    plugins = data.get("plugins") if isinstance(data, dict) else None
    entries = plugins.get(PLUGIN_KEY) if isinstance(plugins, dict) else None
    times = []
    for entry in entries if isinstance(entries, list) else []:
        if not isinstance(entry, dict) or entry.get("scope", "user") != "user":
            continue
        if version is None or entry.get("version") != version:
            continue
        stamp = entry.get("lastUpdated") or entry.get("installedAt")
        if isinstance(stamp, str) and len(stamp) <= 40:
            try:
                times.append(datetime.fromisoformat(stamp.replace("Z", "+00:00")).timestamp())
            except ValueError:
                continue
    return max(times, default=None)


def already_updated(
    session: dict[str, Any],
    installed: str | None,
    installed_at: float | None,
    started_at: float | None,
) -> bool:
    """fwdbuilder still says "old plugin", but Claude in this tab started after
    this Mac's plugin was updated, so it already runs the new one. fwdbuilder
    hears so on the session's next report (a missed report after a restart)."""
    running = session.get("pluginVersion")
    return bool(
        session.get("pluginOutdated")
        and installed
        and installed_at is not None
        and started_at is not None
        and started_at >= installed_at
        and (not running or _version_key(installed) > _version_key(running))
    )


def restart_wont_update(session: dict[str, Any], installed: str | None) -> bool:
    """An outdated session already runs the plugin this Mac has: restarting
    would start it on the same version, so the plugin needs updating first."""
    running = session.get("pluginVersion")
    return bool(
        session.get("pluginOutdated")
        and running
        and installed
        and _version_key(installed) <= _version_key(running)
    )


def parse_sessions(data: object) -> list[dict[str, Any]]:
    """fwdbuilder's /api/sidebar/sessions, keeping only well-formed values."""
    items = data.get("sessions") if isinstance(data, dict) else None
    sessions: list[dict[str, Any]] = []
    for raw in items[:500] if isinstance(items, list) else []:
        if not isinstance(raw, dict) or raw.get("status") not in STATUSES:
            continue
        pane = raw.get("itermSessionId")
        claude = raw.get("claudeSessionId")
        item = raw.get("item")
        link = None
        if isinstance(item, dict) and _text(item.get("title"), 120):
            link = {"title": _text(item.get("title"), 120), "url": _https(item.get("url"))}
        sessions.append(
            {
                "id": _text(raw.get("id"), 64),
                "pane": pane.upper() if isinstance(pane, str) and PANE_ID.fullmatch(pane) else None,
                "appId": _text(raw.get("appId"), 64) or None,
                "status": raw["status"],
                # ISO 8601 time of the last status change; only compared, never shown.
                "statusAt": _text(raw.get("statusAt"), 40),
                "name": _text(raw.get("name"), 80),
                "workingOn": _text(raw.get("workingOn"), 80),
                "branch": _text(raw.get("branch"), 200),
                "item": link,
                "remote": raw.get("remote") if raw.get("remote") in ("on", "off") else None,
                "remoteUrl": _https(raw.get("remoteUrl")),
                "claudeSessionId": claude
                if isinstance(claude, str) and CLAUDE_SESSION_ID.fullmatch(claude)
                else None,
                "pluginOutdated": raw.get("pluginOutdated") is True,
                "pluginVersion": _plugin_version(raw.get("pluginVersion")),
            }
        )
    return sessions


def normalize_remote(raw: str) -> str:
    """fwdbuilder's remote normalization, from docs/fwdbuilder-api.md (no shared code).

    `git@github.com:A/B.git`, `https://github.com/a/b.git` and
    `https://github.com/a/b` all become `github.com/a/b`.
    """
    text = raw.strip()
    scp = re.fullmatch(r"[^/@:\s]+@([^/:\s]+):(.+)", text)
    if scp and "://" not in text:
        text = f"{scp.group(1)}/{scp.group(2)}"
    else:
        text = re.sub(r"^[A-Za-z][A-Za-z0-9+.-]*://", "", text)
        text = re.sub(r"^[^/@]*@", "", text)
    text = text.rstrip("/")
    if text.lower().endswith(".git"):
        text = text[:-4]
    return text.lower()


def _folder(raw: object) -> str | None:
    """An app's folder as an absolute path: `~/…` is expanded, others must be absolute."""
    text = _text(raw, 1024)
    if text.startswith("~/") or text == "~":
        text = str(Path.home()) + text[1:]
    if not text.startswith("/"):
        return None
    return os.path.normpath(text)


def parse_apps(data: object) -> dict[str, dict[str, Any]]:
    """fwdbuilder's /api/sidebar/apps by id: name, page, home order and code links."""
    items = data.get("apps") if isinstance(data, dict) else None
    apps: dict[str, dict[str, Any]] = {}
    for raw in items[:500] if isinstance(items, list) else []:
        if not isinstance(raw, dict) or not _text(raw.get("id"), 64):
            continue
        order = raw.get("order")
        repos = []
        for link in raw.get("repos", [])[:50] if isinstance(raw.get("repos"), list) else []:
            if not isinstance(link, dict):
                continue
            remote = _text(link.get("remote"), 300)
            repos.append(
                {
                    "remote": normalize_remote(remote) if remote else None,
                    "path": _folder(link.get("path")),
                }
            )
        apps[_text(raw["id"], 64)] = {
            "name": _text(raw.get("name"), 80),
            "url": _https(raw.get("url")),
            "order": order if isinstance(order, int) and not isinstance(order, bool) else 10_000,
            "repos": repos,
        }
    return apps


class _KeyRemoved(Exception):
    """fwdbuilder answered 401: the key was removed there."""


class _RetryLater(Exception):
    def __init__(self, seconds: float) -> None:
        super().__init__(seconds)
        self.seconds = seconds


def config_path() -> Path:
    """Where the key is kept: readable only by the user."""
    return Path.home() / ".config/agentsidebar/fwdbuilder.json"


def server_url(env: dict[str, str] | None = None) -> str:
    """fwdbuilder's address: https, or plain http only on this Mac (local testing)."""
    value = (env if env is not None else os.environ).get(URL_ENV, "").strip().rstrip("/")
    if not value:
        return DEFAULT_URL
    parts = urlsplit(value)
    local = parts.hostname in ("localhost", "127.0.0.1")
    if (
        (parts.scheme == "https" or (parts.scheme == "http" and local))
        and parts.hostname
        and not parts.path
        and not parts.query
        and parts.username is None
    ):
        return value
    print(f"agentsidebar: ignoring {URL_ENV} (expected https://host); using {DEFAULT_URL}")
    return DEFAULT_URL


def clean_mac_name(raw: str) -> str:
    """What fwdbuilder accepts: 1 to 60 characters after trimming, none of them
    control or invisible. fwdbuilder counts the way JavaScript does, so a
    character outside the Basic Multilingual Plane (most emoji) counts as two."""
    name = "".join(ch for ch in raw.strip() if ch.isprintable()).strip()
    kept, length = [], 0
    for ch in name:
        length += 2 if ord(ch) > 0xFFFF else 1
        if length > 60:
            break
        kept.append(ch)
    return "".join(kept).strip() or "Mac"


def mac_name() -> str:
    """The Mac's name as people know it, so it is recognizable in fwdbuilder's list."""
    name = ""
    with contextlib.suppress(OSError, subprocess.SubprocessError):
        name = subprocess.run(
            ["/usr/sbin/scutil", "--get", "ComputerName"],
            capture_output=True,
            text=True,
            timeout=3,
            check=False,
        ).stdout
    return clean_mac_name(name.strip() or platform.node())


@dataclass
class Stored:
    """What is kept on disk. The key never leaves this file and the requests."""

    url: str
    key: str | None = None
    space_name: str = ""
    hidden: bool = False
    restart_notice_seen: bool = False


def load_stored(path: Path, url: str) -> Stored:
    """A key saved for another fwdbuilder address does not count."""
    try:
        data = json.loads(path.read_text())
    except (OSError, ValueError):
        return Stored(url=url)
    if not isinstance(data, dict):
        return Stored(url=url)
    hidden = data.get("hidden") is True
    seen = data.get("restartNoticeSeen") is True
    key = data.get("key")
    if data.get("url") != url or not isinstance(key, str) or not key:
        return Stored(url=url, hidden=hidden, restart_notice_seen=seen)
    space = data.get("spaceName")
    return Stored(
        url=url,
        key=key,
        space_name=space if isinstance(space, str) else "",
        hidden=hidden,
        restart_notice_seen=seen,
    )


def save_stored(path: Path, stored: Stored) -> None:
    """Write atomically: file 0600 in a 0700 folder."""
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    os.chmod(path.parent, 0o700)
    data: dict[str, Any] = {
        "url": stored.url,
        "hidden": stored.hidden,
        "restartNoticeSeen": stored.restart_notice_seen,
    }
    if stored.key:
        data.update(key=stored.key, spaceName=stored.space_name)
    temporary = path.with_suffix(".tmp")
    fd = os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w") as stream:
        json.dump(data, stream)
    temporary.replace(path)


async def open_in_browser(url: str) -> None:
    """Open in the person's default browser, not inside the narrow panel."""
    process = await asyncio.create_subprocess_exec("/usr/bin/open", url)
    await process.wait()


class FwdbuilderConnection:
    """The sidebar's connection state, shown on the panel's bottom line."""

    POLL_SECONDS = 2.0
    CHECK_SECONDS = 300.0
    TIMEOUT_SECONDS = 10.0
    SESSIONS_SECONDS = 5.0
    APPS_SECONDS = 300.0
    STALE_SECONDS = 30.0

    def __init__(
        self,
        *,
        on_change: Callable[[], Awaitable[None]] | None = None,
        path: Path | None = None,
        url: str | None = None,
        opener: Callable[[str], Awaitable[None]] = open_in_browser,
        name: Callable[[], str] = mac_name,
    ) -> None:
        # Nothing touches the disk or the network until start() or an action.
        self._on_change = on_change
        self._path = path
        self._url = url
        self._opener = opener
        self._name = name
        self._stored: Stored | None = None
        self._state: State = "not_connected"
        self._code = ""
        self._notice = ""
        self._unreachable = False
        self._poll_task: asyncio.Task[None] | None = None
        self._lock = asyncio.Lock()
        self._http: ClientSession | None = None
        # The server sets this so polling pauses while no panel is open.
        self.wanted: Callable[[], bool] = lambda: True
        self._reset_data()

    def _reset_data(self) -> None:
        self._sessions: list[dict[str, Any]] = []
        self._apps: dict[str, dict[str, Any]] = {}
        self._etags: dict[str, str] = {}
        self._apps_at = -float("inf")
        self._last_success: float | None = None
        self._retry_at = 0.0
        self._failures = 0

    # -- state -------------------------------------------------------------

    @property
    def url(self) -> str:
        if self._url is None:
            self._url = server_url()
        return self._url

    @property
    def stored(self) -> Stored:
        if self._stored is None:
            self._stored = load_stored(self._path or config_path(), self.url)
            if self._stored.key:
                self._state = "connected"
        return self._stored

    def public_state(self) -> dict[str, Any]:
        """For the panel: never the key or the poll secret."""
        stored = self.stored
        return {
            "state": self._state,
            "code": self._code,
            "spaceName": stored.space_name if self._state == "connected" else "",
            "hidden": stored.hidden,
            "restartNoticeSeen": stored.restart_notice_seen,
            "unreachable": self._unreachable,
            "notice": self._notice,
        }

    async def _changed(self) -> None:
        if self._on_change is not None:
            await self._on_change()

    def _save(self) -> None:
        save_stored(self._path or config_path(), self.stored)

    def _forget_key(self) -> None:
        stored = self.stored
        stored.key = None
        stored.space_name = ""
        self._save()
        self._reset_data()

    def fresh(self) -> bool:
        """Whether fwdbuilder's data is recent enough to replace the sidebar's own."""
        return (
            self.stored.key is not None
            and self._state == "connected"
            and self._last_success is not None
            and time.monotonic() - self._last_success < self.STALE_SECONDS
        )

    def sessions(self) -> list[dict[str, Any]]:
        """The person's sessions, or none while fwdbuilder's data is stale."""
        return list(self._sessions) if self.fresh() else []

    def apps(self) -> dict[str, dict[str, Any]]:
        return dict(self._apps) if self.stored.key and self._state == "connected" else {}

    def allowed_url(self, url: object) -> bool:
        """Only fwdbuilder's own pages and claude.ai are opened."""
        if not isinstance(url, str) or len(url) > 2000:
            return False
        parts, home = urlsplit(url), urlsplit(self.url)
        if parts.username is not None or parts.password is not None:
            return False
        if (parts.scheme, parts.netloc) == (home.scheme, home.netloc):
            return True
        return parts.scheme == "https" and parts.hostname == "claude.ai" and parts.port is None

    # -- HTTP --------------------------------------------------------------

    def _client(self) -> ClientSession:
        if self._http is None or self._http.closed:
            self._http = ClientSession(
                timeout=ClientTimeout(total=self.TIMEOUT_SECONDS),
                headers={"User-Agent": f"agentsidebar/{__version__}"},
            )
        return self._http

    def _auth(self) -> dict[str, str]:
        return {"Authorization": f"Bearer {self.stored.key}"}

    async def close(self) -> None:
        if self._poll_task is not None:
            self._poll_task.cancel()
            await asyncio.gather(self._poll_task, return_exceptions=True)
            self._poll_task = None
        if self._http is not None:
            await self._http.close()
            self._http = None

    # -- running -----------------------------------------------------------

    async def run(self) -> None:
        """Check the key, then poll sessions (and now and then apps) while a panel is open."""
        if self.stored.key:
            await self.check()
        checked_at = time.monotonic()
        while True:
            if self.stored.key and self._state == "connected" and self.wanted():
                await self.refresh()
            await asyncio.sleep(self.SESSIONS_SECONDS)
            if self.stored.key and time.monotonic() - checked_at > self.CHECK_SECONDS:
                await self.check()
                checked_at = time.monotonic()

    async def _get(self, path: str) -> object | None:
        """GET with the key and ETag: None means unchanged since the last answer."""
        headers = self._auth()
        if path in self._etags:
            headers["If-None-Match"] = self._etags[path]
        async with self._client().get(self.url + path, headers=headers) as r:
            if r.status == 304:
                return None
            if r.status == 401:
                raise _KeyRemoved
            if r.status == 429:
                try:
                    wait = float(r.headers.get("Retry-After", "60"))
                except ValueError:
                    wait = 60.0
                raise _RetryLater(wait)
            if r.status != 200:
                raise ClientError(f"HTTP {r.status}")
            data: object = await r.json()
            if r.headers.get("ETag"):
                self._etags[path] = r.headers["ETag"]
            return data

    async def refresh(self) -> None:
        """Fetch sessions, and apps every few minutes or when a session names a new one."""
        if not self.stored.key or self._state != "connected":
            return
        now = time.monotonic()
        if now < self._retry_at:
            return
        changed = not self.fresh()
        try:
            data = await self._get(SESSIONS_PATH)
            if data is not None:
                sessions = parse_sessions(data)
                changed = changed or sessions != self._sessions
                self._sessions = sessions
            unknown = any(s["appId"] and s["appId"] not in self._apps for s in self._sessions)
            if unknown or now - self._apps_at > self.APPS_SECONDS:
                self._apps_at = now
                apps_data = await self._get(APPS_PATH)
                if apps_data is not None:
                    apps = parse_apps(apps_data)
                    changed = changed or apps != self._apps
                    self._apps = apps
        except _KeyRemoved:
            await self._key_removed()
            return
        except _RetryLater as later:
            self._retry_at = now + min(max(later.seconds, 1.0), 600.0)
            return
        except (ClientError, asyncio.TimeoutError, ValueError):
            self._failures += 1
            self._retry_at = now + min(5.0 * 2 ** (self._failures - 1), 120.0)
            if not self.fresh() and not self._unreachable:
                self._unreachable = True
                await self._changed()
            return
        self._failures = 0
        self._last_success = time.monotonic()
        if self._unreachable:
            self._unreachable = False
            changed = True
        if changed:
            await self._changed()

    async def check(self) -> None:
        """Ask fwdbuilder whether the key still works: 401 means it was removed there."""
        if not self.stored.key:
            return
        try:
            async with self._client().get(f"{self.url}/api/sidebar/me", headers=self._auth()) as r:
                if r.status == 401:
                    await self._key_removed()
                    return
                if r.status != 200:
                    raise ClientError(f"HTTP {r.status}")
                data = await r.json()
        except (ClientError, asyncio.TimeoutError, ValueError):
            if not self._unreachable:
                self._unreachable = True
                await self._changed()
            return
        space = data.get("spaceName") if isinstance(data, dict) else None
        changed = self._unreachable or self._state != "connected"
        self._unreachable = False
        self._state = "connected"
        if isinstance(space, str) and space != self.stored.space_name:
            self.stored.space_name = space
            self._save()
            changed = True
        if changed:
            await self._changed()

    async def _key_removed(self) -> None:
        self._forget_key()
        self._state = "disconnected"
        self._unreachable = False
        self._notice = ""
        await self._changed()

    # -- actions from the panel --------------------------------------------

    async def connect(self) -> None:
        """Ask fwdbuilder for a code, open the approval page, and wait for it."""
        async with self._lock:
            if self._state in ("connecting", "connected"):
                return
            name = await asyncio.to_thread(self._name)
            try:
                async with self._client().post(
                    f"{self.url}/api/plugin/connect/start",
                    json={"macName": name, "kind": "sidebar"},
                ) as r:
                    if r.status != 200:
                        raise ClientError(f"HTTP {r.status}")
                    data = await r.json()
                code, secret = data["code"], data["pollSecret"]
                expires = datetime.fromisoformat(str(data["expiresAt"]).replace("Z", "+00:00"))
                if not isinstance(code, str) or not isinstance(secret, str):
                    raise ValueError("Unexpected reply")
            except (ClientError, asyncio.TimeoutError, ValueError, KeyError, TypeError):
                self._notice = "Couldn't reach fwdbuilder. Try again."
                await self._changed()
                return
            self._state = "connecting"
            self._code = code
            self._notice = ""
            deadline = time.monotonic() + max(0.0, expires.timestamp() - time.time())
            self._poll_task = asyncio.create_task(self._poll(code, secret, deadline))
        await self._changed()
        await self._opener(f"{self.url}/connect?code={quote(code, safe='')}")

    async def _poll(self, code: str, secret: str, deadline: float) -> None:
        while time.monotonic() < deadline:
            await asyncio.sleep(self.POLL_SECONDS)
            try:
                async with self._client().post(
                    f"{self.url}/api/plugin/connect/poll",
                    json={"code": code, "pollSecret": secret},
                ) as r:
                    if r.status != 200:
                        continue
                    data = await r.json()
            except (ClientError, asyncio.TimeoutError, ValueError):
                continue  # keep trying until the code expires
            status = data.get("status") if isinstance(data, dict) else None
            if status == "approved" and isinstance(data.get("token"), str) and data["token"]:
                space = data.get("spaceName")
                stored = self.stored
                stored.key = data["token"]
                stored.space_name = space if isinstance(space, str) else ""
                self._save()
                self._finish("connected")
                self._reset_data()
                await self._changed()
                return
            if status == "expired":
                break
        self._finish("not_connected", "The code expired. Connect again to get a new one.")
        await self._changed()

    def _finish(self, state: State, notice: str = "") -> None:
        self._state = state
        self._code = ""
        self._notice = notice
        self._unreachable = False
        self._poll_task = None

    async def cancel(self) -> None:
        """Stop waiting for approval; the code simply expires in fwdbuilder."""
        task = self._poll_task
        if self._state != "connecting" or task is None:
            return
        task.cancel()
        await asyncio.gather(task, return_exceptions=True)
        self._finish("not_connected")
        await self._changed()

    async def disconnect(self) -> None:
        """Remove the key in fwdbuilder, then forget it here."""
        async with self._lock:
            if not self.stored.key:
                return
            notice = ""
            try:
                async with self._client().delete(
                    f"{self.url}/api/sidebar/me", headers=self._auth()
                ) as r:
                    if r.status not in (204, 401):
                        raise ClientError(f"HTTP {r.status}")
            except (ClientError, asyncio.TimeoutError):
                notice = (
                    "Forgotten on this Mac, but fwdbuilder couldn't be reached: remove this "
                    "Mac in fwdbuilder's settings."
                )
            self._forget_key()
            self._finish("not_connected", notice)
        await self._changed()

    async def dismiss_notice(self) -> None:
        """The person closed the bottom line's notice."""
        self._notice = ""
        await self._changed()

    async def restart_notice_seen(self) -> None:
        """The person ticked "Don't show this again" on Restart's first-use notice."""
        self.stored.restart_notice_seen = True
        self._save()
        await self._changed()

    async def set_hidden(self, hidden: bool) -> None:
        self.stored.hidden = hidden
        self._save()
        await self._changed()

    async def open_home(self) -> None:
        await self._opener(self.url + "/")

    async def open_url(self, url: object) -> bool:
        """Open a link from fwdbuilder's data, if it is fwdbuilder's or claude.ai's."""
        if not self.allowed_url(url):
            return False
        await self._opener(str(url))
        return True
