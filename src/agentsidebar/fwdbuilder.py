# Added for agentsidebar (madebyfwd), 2026-12-02: optional connection to fwdbuilder.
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


def load_stored(path: Path, url: str) -> Stored:
    """A key saved for another fwdbuilder address does not count."""
    try:
        data = json.loads(path.read_text())
    except (OSError, ValueError):
        return Stored(url=url)
    if not isinstance(data, dict):
        return Stored(url=url)
    hidden = data.get("hidden") is True
    key = data.get("key")
    if data.get("url") != url or not isinstance(key, str) or not key:
        return Stored(url=url, hidden=hidden)
    space = data.get("spaceName")
    return Stored(
        url=url, key=key, space_name=space if isinstance(space, str) else "", hidden=hidden
    )


def save_stored(path: Path, stored: Stored) -> None:
    """Write atomically: file 0600 in a 0700 folder."""
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    os.chmod(path.parent, 0o700)
    data: dict[str, Any] = {"url": stored.url, "hidden": stored.hidden}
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
        """Check the saved key now and every few minutes while connected."""
        while True:
            if self.stored.key:
                await self.check()
            await asyncio.sleep(self.CHECK_SECONDS)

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

    async def set_hidden(self, hidden: bool) -> None:
        self.stored.hidden = hidden
        self._save()
        await self._changed()

    async def open_home(self) -> None:
        await self._opener(self.url + "/")
