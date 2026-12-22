# Changed for agentsidebar (madebyfwd), 2026-12-02: renamed from iterm-agents to agentsidebar;
# added Connect to fwdbuilder, its session details, and Restart; fixed lint.
# 2026-12-03: turn on Remote Control from a card; Restart ignores a suggested message.
# 2026-12-07: says to update the fwdbuilder plugin when a restart wouldn't; session size,
# model and Compact on Claude Code cards; asleep sessions and closing them.
# 2026-12-08: no Restart for a session already restarted onto this Mac's plugin.
# 2026-12-09: agentclone can turn on Remote Control with a local key (D-034 amendment).
# 2026-12-21: the question each session ends on, answers typed from the panel, "Ask"
# what's left, linked sessions, and the Terminal or macOS style; app logos (logosFolder).
"""Web server and iTerm2 integration for the agent monitor."""

from __future__ import annotations

import asyncio
import contextlib
import json
import os
import re
import subprocess
import time
import weakref
from collections.abc import Callable, Coroutine
from pathlib import Path
from typing import Any
from uuid import uuid4

import iterm2
import iterm2.api_pb2
import iterm2.app
import iterm2.connection
import iterm2.focus
import iterm2.keyboard
import iterm2.mainmenu
import iterm2.prompt
import iterm2.rpc
import iterm2.session
import iterm2.tool
from aiohttp import web

from agentsidebar import agent_api, asleep, ending, restart, restoration, sizes
from agentsidebar.detector import detect_agents
from agentsidebar.fwdbuilder import (
    INSTALLED_PLUGINS,
    FwdbuilderConnection,
    already_updated,
    installed_plugin_at,
    installed_plugin_version,
    normalize_remote,
    restart_wont_update,
)
from agentsidebar.git_info import get_git_info
from agentsidebar.models import AgentInfo, AgentState, AgentType, GitInfo, SessionGroup, SessionRow
from agentsidebar.recovery import register_panel
from agentsidebar.screen_signals import (
    cursor_activity_signature,
    cursor_turn_is_live,
    screen_shows_active_turn,
)
from agentsidebar.session_state import SessionStateTracker
from agentsidebar.ui import AGENT_MONITOR_HTML


def _read_logos(folder: object) -> tuple[str, frozenset[str]]:
    """The logos in logosFolder: its path and the names of its .svg files."""
    if not isinstance(folder, str) or not folder.strip():
        return ("", frozenset())
    path = os.path.expanduser(folder.strip())
    try:
        names = frozenset(
            entry.name[:-4]
            for entry in os.scandir(path)
            if entry.name.endswith(".svg") and re.fullmatch(r"[a-z0-9-]+\.svg", entry.name)
        )
    except OSError:
        return ("", frozenset())
    return (path, names)


def _answer_log(pane_id: str, what: str) -> None:
    """One line per answer typed from the panel, without its text."""
    print(f"agentsidebar: answer {pane_id[:12]}: {what}", flush=True)


DEFAULT_HOST = "127.0.0.1"
DEFAULT_PORT = 0

_SHOW_TOOLBELT_ID = iterm2.mainmenu.MainMenu.Toolbelt.SHOW_TOOLBELT.value.identifier
_HOME_DIR = os.path.expanduser("~")


def _resolve_bound_port(addresses: list[object]) -> int:
    """The single port the site bound to; rejects ambiguous runner state."""
    ports = {
        address[1]
        for address in addresses
        if isinstance(address, tuple) and len(address) >= 2 and isinstance(address[1], int)
    }
    if not ports:
        raise RuntimeError("agentsidebar: failed to determine bound port")
    if len(ports) != 1:
        raise RuntimeError(f"agentsidebar: multiple bound ports detected: {sorted(ports)}")
    return ports.pop()


async def _session_variable(session: iterm2.session.Session, name: str) -> object:
    """Fetch one session variable, or None when the read fails."""
    try:
        return await session.async_get_variable(name)
    except Exception:
        return None


class AgentMonitorServer:
    """Coordinate panel requests, session scans, and iTerm2 focus events.

    Shared state belongs to the iTerm2 event loop. Blocking process and Git
    reads run in worker threads and return values without mutating it.
    Scans are serialized, but focus events can patch the layout while a
    scan awaits RPCs; the focus epoch prevents older snapshots winning.
    """

    _SCAN_CACHE_TTL = 0.9
    _SCAN_RPC_CONCURRENCY = 4
    _GIT_CACHE_TTL = 5.0
    _SCAN_TIMEOUT = 6.0
    _MONITOR_RETRY_DELAY = 1.0
    _STALE_AFTER = 15.0
    _HEALTH_INTERVAL = 15.0
    _PANEL_TIMEOUT = 60.0
    _RECOVERY_COOLDOWN = 300.0

    def __init__(
        self,
        connection: iterm2.connection.Connection,
        port: int = DEFAULT_PORT,
        host: str = DEFAULT_HOST,
        fwdbuilder: FwdbuilderConnection | None = None,
    ) -> None:
        """Store config and scan state; nothing connects until start()."""
        self.connection = connection
        self.host = host
        self.port = port
        # Optional; touches neither disk nor network until start() or a panel action.
        self.fwdbuilder = fwdbuilder or FwdbuilderConnection(on_change=self._fwdbuilder_changed)
        # Poll fwdbuilder only while at least one panel is open.
        self.fwdbuilder.wanted = lambda: bool(self._sse_clients)
        # SSE and WebSocket panels share routing and window ownership.
        self._sse_clients: weakref.WeakSet[web.StreamResponse] = weakref.WeakSet()
        self._sse_window_ids: weakref.WeakKeyDictionary[web.StreamResponse, str] = (
            weakref.WeakKeyDictionary()
        )
        self._sse_focus_ids: weakref.WeakKeyDictionary[web.StreamResponse, str] = (
            weakref.WeakKeyDictionary()
        )
        # Cached rows contain observations; completion and labels are added
        # to response copies so acknowledgements also affect cached polls.
        self._session_state = SessionStateTracker()
        self._groups: dict[str, SessionGroup] = {}
        self._session_group_ids: dict[str, str] = {}
        self._item_order: dict[tuple[str, str], list[str]] = {}
        self._closing_sessions: set[str] = set()
        self._cursor_footer: dict[str, tuple[str, float]] = {}
        self._scan_lock = asyncio.Lock()
        self._scan_rpc_gate = asyncio.Semaphore(self._SCAN_RPC_CONCURRENCY)
        self._scan_cache: tuple[float, list[SessionRow]] = (0.0, [])
        self._scan_refresh_task: asyncio.Task[None] | None = None
        # None means the window layout has not yet been observed.
        self._window_ids: set[str] | None = None
        self._toolbelt_ready_windows: set[str] = set()
        self._git_cache: dict[str, tuple[float, GitInfo]] = {}
        self._keystroke_task: asyncio.Task[None] | None = None
        self._focus_task: asyncio.Task[None] | None = None
        self._focus_worker_task: asyncio.Task[None] | None = None
        self._focus_refresh_task: asyncio.Task[None] | None = None
        self._focus_refresh_pending = False
        self._focus_epoch = 0
        self._pending_focus_id: str | None = None
        # Remember selected tabs and panes even in inactive windows.
        self._iterm_app: iterm2.app.App | None = None
        self._focused_by_window: dict[str, str] = {}
        self._active_sessions_by_tab: dict[str, str] = {}
        self._selected_tabs_by_window: dict[str, str] = {}
        self._tab_window_ids: dict[str, str] = {}
        self._session_tab_ids: dict[str, str] = {}
        self._session_window_ids: dict[str, str] = {}
        self._sessions_by_id: dict[str, iterm2.session.Session] = {}
        self._detached_tasks: set[asyncio.Task[None]] = set()
        self._scan_error: str | None = None
        self._scan_started_at: float | None = None
        self._monitor_states: dict[str, str] = {}
        self._health_task: asyncio.Task[None] | None = None
        self._fwdbuilder_task: asyncio.Task[None] | None = None
        self._tab_names_task: asyncio.Task[None] | None = None
        # Tabs this monitor named after their fwdbuilder session: pane id -> name given.
        self._tab_names: dict[str, str] = {}
        # Each named tab's own name before that, kept on disk across restarts.
        self._tab_originals_path = restoration.settings_path().with_name("tab-names.json")
        self._tab_originals: dict[str, str] | None = None
        self._restarting: set[str] = set()
        # Remote Control this sidebar just turned on, until fwdbuilder reports something
        # newer for that session: pane id -> (fwdbuilder's statusAt then, claude.ai link).
        self._remote_on: dict[str, tuple[str, str]] = {}
        # The fwdbuilder plugin installed on this Mac, read again when its file changes.
        self._installed_plugin: tuple[float, str | None, float | None] = (-1.0, None, None)
        # Each Claude Code pane's context size and model, from its transcript on this Mac.
        self._transcripts = sizes.TranscriptSizes()
        self._sizes: dict[str, dict[str, Any]] = {}
        self._size_limits = (sizes.BIG_TOKENS, sizes.COMPACT_TOKENS)
        self._sizes_task: asyncio.Task[None] | None = None
        # What each Claude Code pane ends on (its question and answers), and its session id.
        self._endings = ending.Endings()
        self._ending_by_pane: dict[str, dict[str, Any]] = {}
        self._claude_by_pane: dict[str, str] = {}
        # Which session sent work to which (agentclone's links.json, when panel.json names it).
        self._links: tuple[float, str, list[tuple[str, str]]] = (0.0, "", [])
        # logosFolder: the folder and the logo names in it (name.svg).
        self._logos: tuple[str, frozenset[str]] = ("", frozenset())
        # Sessions waiting for you, and what closing them would leave (checked every 30 s).
        self._asleep: dict[str, dict[str, Any]] = {}
        self._asleep_hours = float(asleep.ASLEEP_HOURS)
        self._asleep_checked = 0.0
        self._leftover_git: dict[str, tuple[float, dict[str, list[str] | None]]] = {}
        # Section keys in the person's order; empty means fwdbuilder's order.
        self._section_order: list[str] = []
        # The "tabs won't come back" check: read-only, cached briefly.
        self._restoration_path = restoration.settings_path()
        self._restoration: tuple[float, bool, str, str] = (0.0, True, "", "")
        self._panel_health: weakref.WeakKeyDictionary[web.StreamResponse, dict[str, Any]] = (
            weakref.WeakKeyDictionary()
        )
        self._last_panel_recovery = -float("inf")
        self._panel_recoveries = 0
        self._panel_recovery_candidate: tuple[str, float] | None = None
        self._runner: web.AppRunner | None = None
        self._git_tasks: dict[str, asyncio.Task[GitInfo]] = {}
        # agentclone's key for Remote Control only (agent_api.py); None until start.
        self._agent_token: str | None = None

    @property
    def url(self) -> str:
        """Base URL the panel WebView loads."""
        return f"http://{self.host}:{self.port}/"

    async def start(self) -> None:
        """Start HTTP, register the Agent Sidebar tool, and open every toolbelt."""
        app = web.Application()
        app.router.add_get("/", self._handle_index)
        app.router.add_get("/api/sessions", self._handle_sessions)
        app.router.add_get("/api/panel-window", self._handle_panel_window)
        app.router.add_get("/api/focus", self._handle_focus)
        app.router.add_get("/api/clear", self._handle_clear)
        app.router.add_get("/api/label", self._handle_label)
        app.router.add_post("/api/groups", self._handle_group)
        app.router.add_get("/api/events", self._handle_sse)
        app.router.add_get("/api/ws", self._handle_ws)
        app.router.add_get("/api/diagnostics", self._handle_diagnostics)
        app.router.add_get("/api/fwdbuilder", self._handle_fwdbuilder_state)
        app.router.add_post("/api/fwdbuilder", self._handle_fwdbuilder_action)
        app.router.add_post("/api/restart", self._handle_restart)
        app.router.add_post("/api/remote-control", self._handle_remote_control)
        app.router.add_post("/api/agent/remote-control", self._handle_agent_remote_control)
        app.router.add_post("/api/compact", self._handle_compact)
        app.router.add_post("/api/answer", self._handle_answer)
        app.router.add_get("/api/style", self._handle_style)
        app.router.add_post("/api/style", self._handle_style)
        app.router.add_post("/api/close-sessions", self._handle_close_sessions)
        app.router.add_post("/api/sections", self._handle_sections)
        app.router.add_get("/api/logo/{name}", self._handle_logo)
        app.router.add_get("/api/restoration", self._handle_restoration_state)
        app.router.add_post("/api/restoration", self._handle_restoration_action)

        runner = web.AppRunner(app)
        self._runner = runner
        await runner.setup()
        site = web.TCPSite(runner, self.host, self.port)
        await site.start()
        self.port = _resolve_bound_port(runner.addresses)
        try:
            self._agent_token = agent_api.write_agent_file(self.url)
        except OSError as error:
            print(f"agentsidebar: no agent key ({type(error).__name__}); Slack's rc is off")

        await register_panel(self.connection, self.url)

        self._toolbelt_ready_windows.update(await self._ensure_toolbelts_visible(None))
        self._keystroke_task = asyncio.create_task(
            self._supervise_monitor("keyboard", self._monitor_keystroke)
        )
        self._focus_task = asyncio.create_task(
            self._supervise_monitor("focus", self._monitor_focus_changes)
        )
        self._health_task = asyncio.create_task(
            self._supervise_monitor("panels", self._monitor_panel_health)
        )
        self._fwdbuilder_task = asyncio.create_task(
            self._supervise_monitor("fwdbuilder", self.fwdbuilder.run)
        )
        self._tab_names_task = asyncio.create_task(
            self._supervise_monitor("tab names", self._monitor_tab_names)
        )

    async def stop(self) -> None:
        """Cancel workers and close clients before releasing the listening port."""
        tasks = set(self._detached_tasks)
        # A timed-out scan must not launch another thread for a Git read that
        # is still blocked on disk. Keep these jobs shared until completion.
        for git_task in self._git_tasks.values():
            git_task.cancel()
        await asyncio.gather(*self._git_tasks.values(), return_exceptions=True)
        tasks.update(
            task
            for task in (
                self._keystroke_task,
                self._focus_task,
                self._health_task,
                self._focus_worker_task,
                self._focus_refresh_task,
                self._scan_refresh_task,
                self._fwdbuilder_task,
                self._tab_names_task,
            )
            if task is not None
        )
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)
        await self.fwdbuilder.close()
        for client in list(self._sse_clients):
            if isinstance(client, web.WebSocketResponse):
                await client.close()
        if self._runner is not None:
            await self._runner.cleanup()
            self._runner = None

    async def _supervise_monitor(
        self, name: str, monitor: Callable[[], Coroutine[Any, Any, None]]
    ) -> None:
        """Transient monitor failures must not silently disable a feature."""
        delay = self._MONITOR_RETRY_DELAY
        while True:
            self._monitor_states[name] = "running"
            started = time.monotonic()
            try:
                await monitor()
            except asyncio.CancelledError:
                self._monitor_states[name] = "stopped"
                raise
            except Exception as error:
                print(f"agentsidebar: {name} monitor restarting ({type(error).__name__})")
            self._monitor_states[name] = "retrying"
            if time.monotonic() - started > 60:
                delay = self._MONITOR_RETRY_DELAY
            await asyncio.sleep(delay)
            delay = min(30, delay * 2)

    async def _ensure_toolbelt_visible(self) -> None:
        """Show the Toolbelt in the key window if it's not already visible.

        The Show Toolbelt item is disabled while iTerm2 is in the background.
        Selecting it then raises MenuItemException and used to take the whole
        monitor down. A failed open leaves the registered Agent Sidebar panel in place.
        """
        if _SHOW_TOOLBELT_ID is None:
            return
        try:
            state = await iterm2.mainmenu.MainMenu.async_get_menu_item_state(
                self.connection,
                _SHOW_TOOLBELT_ID,
            )
            if not state.checked:
                await iterm2.mainmenu.MainMenu.async_select_menu_item(
                    self.connection,
                    _SHOW_TOOLBELT_ID,
                )
        except iterm2.mainmenu.MenuItemException:
            return

    async def _ensure_toolbelts_visible(
        self, window_ids: set[str] | None, *, activate_windows: bool = True
    ) -> set[str]:
        """Show the Toolbelt in each window; returns ids confirmed showing it.

        Toolbelt visibility is per window and Show Toolbelt only toggles the
        key window's, so each other target is briefly made key first, then the
        original key window is restored. `None` means every window. While
        iTerm2 is in the background the item is disabled; bail before
        activating anything and let the caller retry unconfirmed ids later.
        Background scans use activate_windows=False and wait for the user
        to activate a new window instead of stealing and restoring focus.
        """
        ensured: set[str] = set()
        if _SHOW_TOOLBELT_ID is None:
            return ensured
        try:
            iterm2_app = await iterm2.app.async_get_app(self.connection)
        except Exception:
            return ensured
        if iterm2_app is None:
            return ensured
        self._iterm_app = iterm2_app

        try:
            gate = await iterm2.mainmenu.MainMenu.async_get_menu_item_state(
                self.connection,
                _SHOW_TOOLBELT_ID,
            )
        except iterm2.mainmenu.MenuItemException:
            return ensured
        if not gate.enabled:
            return ensured

        key_id = (
            iterm2_app.current_window.window_id if iterm2_app.current_window is not None else None
        )
        targets = [
            w
            for w in iterm2_app.terminal_windows
            if (window_ids is None or w.window_id in window_ids)
            and (activate_windows or w.window_id == key_id)
        ]
        targets.sort(key=lambda w: w.window_id != key_id)
        activated_other = False
        try:
            for window in targets:
                try:
                    if window.window_id != key_id:
                        await window.async_activate()
                        activated_other = True
                        await iterm2_app.async_refresh_focus()
                        if iterm2_app.current_terminal_window_id != window.window_id:
                            # Another space, a hotkey window, or closed: the
                            # menu item would hit the wrong window.
                            continue
                    state = (
                        gate
                        if window.window_id == key_id
                        else await iterm2.mainmenu.MainMenu.async_get_menu_item_state(
                            self.connection,
                            _SHOW_TOOLBELT_ID,
                        )
                    )
                    if not state.checked:
                        await iterm2.mainmenu.MainMenu.async_select_menu_item(
                            self.connection,
                            _SHOW_TOOLBELT_ID,
                        )
                    ensured.add(window.window_id)
                except Exception:
                    continue
        finally:
            if activated_other and key_id is not None:
                key_window = iterm2_app.get_window_by_id(key_id)
                if key_window is not None:
                    with contextlib.suppress(Exception):
                        await key_window.async_activate()
        return ensured

    async def _monitor_keystroke(self) -> None:
        """Monitor for Cmd+Shift+M to send focus event to WebView via SSE."""
        pattern = iterm2.keyboard.KeystrokePattern()  # type: ignore[no-untyped-call]
        pattern.required_modifiers = [
            iterm2.keyboard.Modifier.COMMAND,
            iterm2.keyboard.Modifier.SHIFT,
        ]
        pattern.characters = ["m"]

        try:
            async with iterm2.keyboard.KeystrokeMonitor(self.connection) as monitor:
                while True:
                    keystroke = await monitor.async_get()
                    if (
                        keystroke.characters == "m"
                        and iterm2.keyboard.Modifier.COMMAND in keystroke.modifiers
                        and iterm2.keyboard.Modifier.SHIFT in keystroke.modifiers
                    ):
                        await self._ensure_toolbelt_visible()
                        window_id = await self._current_window_id()
                        if window_id:
                            await self._broadcast_sse("focus-search", window_id=window_id)
        except Exception as e:
            print(f"agentsidebar: keystroke monitor error: {e}")

    async def _monitor_focus_changes(self) -> None:
        """Push focus-marker updates; RPC-heavy paths run detached so neither
        the monitor loop nor the pane-switch flow ever waits on them."""
        try:
            async with iterm2.focus.FocusMonitor(self.connection) as monitor:
                while True:
                    update = await monitor.async_get_next_update()
                    if update.active_session_changed:
                        if self._patch_focused_session(update.active_session_changed.session_id):
                            await self._broadcast_focus()
                        else:
                            self._focus_epoch += 1
                            self._queue_focus_refresh()
                    elif update.selected_tab_changed:
                        if self._patch_selected_tab(update.selected_tab_changed.tab_id):
                            await self._broadcast_focus()
                        else:
                            self._focus_epoch += 1
                            self._queue_focus_refresh()
                    elif update.window_changed:
                        # Switching key windows does not change either one's
                        # selected tab or pane. Keep their markers untouched.
                        window_id = update.window_changed.window_id
                        if self._window_ids is None or window_id not in self._window_ids:
                            self._queue_focus_refresh()
        except Exception as e:
            print(f"agentsidebar: focus monitor error: {e}")

    def _queue_focus_refresh(self) -> None:
        """One snapshot worker, with one trailing refresh for newer events."""
        self._focus_refresh_pending = True
        if self._focus_refresh_task is None or self._focus_refresh_task.done():
            self._focus_refresh_task = asyncio.create_task(self._drain_focus_refreshes())
            self._detached_tasks.add(self._focus_refresh_task)
            self._focus_refresh_task.add_done_callback(self._detached_tasks.discard)

    async def _drain_focus_refreshes(self) -> None:
        try:
            while self._focus_refresh_pending:
                self._focus_refresh_pending = False
                await self._refresh_focused_rows()
        except Exception as error:
            # A disconnected API or closing window must not stop the focus
            # monitor; another event can retry once iTerm becomes available.
            print(f"agentsidebar: focus refresh error: {error}")
        finally:
            self._focus_refresh_task = None

    def _spawn_detached(self, coro: Coroutine[Any, Any, None]) -> None:
        """Run a coroutine detached, keeping a reference until it completes."""
        task = asyncio.create_task(coro)
        self._detached_tasks.add(task)
        task.add_done_callback(self._detached_done)

    def _detached_done(self, task: asyncio.Task[None]) -> None:
        self._detached_tasks.discard(task)
        if not task.cancelled() and (error := task.exception()) is not None:
            print(f"agentsidebar: background task failed ({type(error).__name__})")

    def _patch_focused_session(self, session_id: str, *, select_tab: bool = False) -> bool:
        """Move the marker to a newly active session without any RPC.

        Uses the session map from the last scan; returns False for a session
        the map does not know so the caller can rescan instead.
        """
        if session_id not in self._sessions_by_id:
            return False
        window_id = self._session_window_ids.get(session_id)
        if window_id is None:
            return False
        self._focus_epoch += 1
        tab_id = self._session_tab_ids.get(session_id)
        if tab_id is not None:
            self._active_sessions_by_tab[tab_id] = session_id
            if select_tab:
                self._selected_tabs_by_window[window_id] = tab_id
            if self._selected_tabs_by_window.get(window_id) != tab_id:
                # A hidden tab can change its active pane without changing
                # the window's visible pane. Remember it for the next switch.
                return True
        self._focused_by_window[window_id] = session_id
        self._apply_focused_cache()
        return True

    def _patch_selected_tab(self, tab_id: str) -> bool:
        """Select a known tab using its remembered pane, with no iTerm RPC."""
        window_id = self._tab_window_ids.get(tab_id)
        if window_id is None:
            return False
        self._focus_epoch += 1
        self._selected_tabs_by_window[window_id] = tab_id
        session_id = self._active_sessions_by_tab.get(tab_id, "")
        if session_id:
            self._focused_by_window[window_id] = session_id
        else:
            self._focused_by_window.pop(window_id, None)
        self._apply_focused_cache()
        return True

    def _index_layout(self, app: iterm2.app.App, *, preserve_focus: bool = False) -> None:
        """Keep topology and every tab's focus warm, including inactive windows."""
        self._iterm_app = app
        self._window_ids = {w.window_id for w in app.terminal_windows}
        tabs = [(window.window_id, tab) for window in app.terminal_windows for tab in window.tabs]
        self._tab_window_ids = {tab.tab_id: window_id for window_id, tab in tabs}
        self._session_tab_ids = {
            session.session_id: tab.tab_id for _, tab in tabs for session in tab.sessions
        }
        self._session_window_ids = {
            session.session_id: window_id for window_id, tab in tabs for session in tab.sessions
        }
        self._sessions_by_id = {
            session.session_id: session for _, tab in tabs for session in tab.sessions
        }
        active = {tab.tab_id: tab.active_session_id or "" for _, tab in tabs}
        selected = {
            window.window_id: window.current_tab.tab_id
            for window in app.terminal_windows
            if window.current_tab is not None
        }
        if preserve_focus:
            # An event arrived while the layout RPC was running. Its focus
            # wins, provided the referenced tabs and panes still exist.
            active.update(
                (tab_id, session_id)
                for tab_id, session_id in self._active_sessions_by_tab.items()
                if self._session_tab_ids.get(session_id) == tab_id
            )
            selected.update(
                (window_id, tab_id)
                for window_id, tab_id in self._selected_tabs_by_window.items()
                if self._tab_window_ids.get(tab_id) == window_id
            )
        self._active_sessions_by_tab = active
        self._selected_tabs_by_window = selected
        self._focused_by_window = {
            window_id: active[tab_id]
            for window_id, tab_id in selected.items()
            if active.get(tab_id)
        }
        self._apply_focused_cache()

    async def _refresh_focused_rows(self) -> None:
        """Recompute focused ids from a fresh snapshot and push them out."""
        epoch = self._focus_epoch
        iterm2_app = await iterm2.app.async_get_app(self.connection)
        if iterm2_app is None:
            return
        if epoch != self._focus_epoch:
            # A newer pane event already patched the cache while this RPC
            # was in flight. A trailing snapshot resolves the latest tab.
            self._focus_refresh_pending = True
            return
        self._index_layout(iterm2_app)
        await self._broadcast_focus()

    def _apply_focused_cache(self) -> None:
        """Update the focused flags on the cached scan in place."""
        for row in self._scan_cache[1]:
            session_id = str(row["id"])
            window_id = self._session_window_ids.get(session_id)
            row["focused"] = self._focused_by_window.get(window_id or "") == session_id

    async def _broadcast_focus(self) -> None:
        """Send only changed markers, scoped to each connected panel."""
        for client in list(self._sse_clients):
            window_id = self._sse_window_ids.get(client, "")
            if not window_id:
                continue
            session_id = self._focused_by_window.get(window_id, "")
            if self._sse_focus_ids.get(client) == session_id:
                continue
            try:
                await self._send_panel_event(
                    client,
                    "focus-changed",
                    {"window_id": window_id, "focused": [session_id] if session_id else []},
                )
            except Exception:
                self._sse_clients.discard(client)
                self._sse_window_ids.pop(client, None)
                self._sse_focus_ids.pop(client, None)
            else:
                self._sse_focus_ids[client] = session_id

    async def _broadcast_sse(
        self, event: str, data: object = None, *, window_id: str | None = None
    ) -> None:
        """Send an event, optionally restricted to panels bound to one window."""
        dead: list[web.StreamResponse] = []
        for client in list(self._sse_clients):
            if window_id is not None and self._sse_window_ids.get(client) != window_id:
                continue
            try:
                await self._send_panel_event(client, event, data)
            except Exception:
                dead.append(client)
        for d in dead:
            self._sse_clients.discard(d)
            self._sse_window_ids.pop(d, None)
            self._sse_focus_ids.pop(d, None)

    async def _send_panel_event(
        self, client: web.StreamResponse, event: str, data: object = None
    ) -> None:
        payload = {} if data is None else data
        if isinstance(client, web.WebSocketResponse):
            await asyncio.wait_for(client.send_json({"event": event, "data": payload}), timeout=2)
        else:
            # Older pages may reconnect before iTerm reloads their HTML.
            await asyncio.wait_for(
                client.write(f"event: {event}\ndata: {json.dumps(payload)}\n\n".encode()), timeout=2
            )

    async def _handle_ws(self, request: web.Request) -> web.WebSocketResponse:
        """Push events without occupying WebKit's finite HTTP request slots."""
        response = web.WebSocketResponse(heartbeat=30, max_msg_size=1024)
        await response.prepare(request)
        self._sse_clients.add(response)
        self._sse_window_ids[response] = request.query.get("window", "")
        self._panel_health[response] = {
            "seen": time.monotonic(),
            "visible": False,
            "busy": False,
            "data_age_ms": None,
        }
        try:
            await self._broadcast_focus()
            async for message in response:
                if message.type != web.WSMsgType.TEXT:
                    continue
                try:
                    data = message.json()
                except (ValueError, TypeError):
                    continue
                if isinstance(data, dict) and data.get("event") == "panel-health":
                    age = data.get("data_age_ms")
                    self._panel_health[response] = {
                        "seen": time.monotonic(),
                        "visible": data.get("visible") is True,
                        "busy": data.get("busy") is True,
                        "data_age_ms": age if isinstance(age, (int, float)) and age >= 0 else None,
                    }
        finally:
            self._sse_clients.discard(response)
            self._sse_window_ids.pop(response, None)
            self._sse_focus_ids.pop(response, None)
            self._panel_health.pop(response, None)
        return response

    async def _monitor_panel_health(self) -> None:
        """Probe JS at low frequency; a live socket alone proves no UI health."""
        previous_tick = time.monotonic()
        while True:
            await asyncio.sleep(self._HEALTH_INTERVAL)
            now = time.monotonic()
            await self._check_panel_health(now, previous_tick)
            previous_tick = now
            await self._broadcast_sse("health-check")

    async def _check_panel_health(self, now: float, previous_tick: float) -> None:
        # Sleep/wake or a suspended event loop must get a new grace period.
        if now - previous_tick > self._HEALTH_INTERVAL * 3:
            self._panel_recovery_candidate = None
            for health in self._panel_health.values():
                health["seen"] = now
            return
        if now - self._last_panel_recovery < self._RECOVERY_COOLDOWN:
            return
        panels = [
            (self._sse_window_ids.get(client, ""), health)
            for client, health in list(self._panel_health.items())
            if client in self._sse_clients
        ]
        # Registration can rebuild all panels. Never discard an active edit,
        # search, or a panel known to be hidden; only repair a confirmed owner.
        if any(health["busy"] for _, health in panels):
            self._panel_recovery_candidate = None
            return
        stalled = {
            owner
            for owner, health in panels
            if owner and health["visible"] and now - health["seen"] > self._PANEL_TIMEOUT
        }
        if not stalled:
            self._panel_recovery_candidate = None
            return
        owner = await asyncio.wait_for(self._current_window_id(), timeout=3)
        if owner not in stalled:
            self._panel_recovery_candidate = None
            return
        if _SHOW_TOOLBELT_ID is None:
            return
        state = await asyncio.wait_for(
            iterm2.mainmenu.MainMenu.async_get_menu_item_state(self.connection, _SHOW_TOOLBELT_ID),
            timeout=3,
        )
        if not state.enabled or not state.checked:
            self._panel_recovery_candidate = None
            return
        # Give a newly foregrounded WebView a complete probe/ack round trip
        # before repairing it, even if its old visibility report was stale.
        candidate = self._panel_recovery_candidate
        if candidate is None or candidate[0] != owner:
            self._panel_recovery_candidate = (owner, now)
            return
        if now - candidate[1] < self._HEALTH_INTERVAL:
            return
        self._panel_recovery_candidate = None
        # Reserve the cooldown before calling iTerm so failures cannot loop.
        self._last_panel_recovery = now
        await register_panel(self.connection, self.url, rebuild=True)
        self._panel_recoveries += 1
        print("agentsidebar: rebuilt unresponsive Agent Sidebar panels")

    async def _handle_sse(self, request: web.Request) -> web.StreamResponse:
        """SSE endpoint for pushing events to the WebView."""
        response = web.StreamResponse()
        response.content_type = "text/event-stream"
        response.headers["Cache-Control"] = "no-cache"
        response.headers["X-Accel-Buffering"] = "no"
        await response.prepare(request)
        self._sse_clients.add(response)
        self._sse_window_ids[response] = request.query.get("window", "")
        # A reconnect needs its current marker even if no pane has changed.
        await self._broadcast_focus()

        # Keep connection alive
        try:
            while True:
                await asyncio.sleep(30)
                await response.write(b": keepalive\n\n")
        except (asyncio.CancelledError, ConnectionResetError):
            pass
        finally:
            self._sse_clients.discard(response)
            self._sse_window_ids.pop(response, None)
            self._sse_focus_ids.pop(response, None)
        return response

    async def _current_window_id(self) -> str:
        """Resolve the key window once the panel has seen its own window is key."""
        # App receives layout notifications itself. Ownership validation only
        # needs fresh focus, not another full session hierarchy per activation.
        app = self._iterm_app or await iterm2.app.async_get_app(self.connection)
        if app is None:
            return ""
        self._iterm_app = app
        await app.async_refresh_focus()
        self._window_ids = {w.window_id for w in app.terminal_windows}
        return app.current_window.window_id if app.current_window is not None else ""

    async def _handle_panel_window(self, request: web.Request) -> web.Response:
        """Binding handshake; the page keeps this id for its lifetime."""
        window_id = await self._current_window_id()
        if not window_id:
            raise web.HTTPServiceUnavailable(text="No current terminal window")
        print(f"agentsidebar: panel focus binding resolved to {window_id}", flush=True)
        return web.json_response({"window_id": window_id})

    async def _handle_index(self, request: web.Request) -> web.Response:
        """Serve the single-page panel UI."""
        return web.Response(
            text=AGENT_MONITOR_HTML, content_type="text/html", headers={"Cache-Control": "no-store"}
        )

    def _apply_fwdbuilder(self, rows: list[SessionRow]) -> set[str]:
        """Put fwdbuilder's status and details on the Claude Code panes it knows.

        Returns the panes waiting for an OK. Panes it doesn't know, and every
        pane while its data is stale, keep the sidebar's own detection.
        """
        by_pane = {s["pane"]: s for s in self.fwdbuilder.sessions() if s["pane"]}
        installed = self._installed_plugin_version()
        roots = sizes.claude_roots()
        waiting: set[str] = set()
        for row in rows:
            session = by_pane.get(str(row["id"]).upper())
            if session is None or row.get("agent_type") != AgentType.CLAUDE.value:
                continue
            status = session["status"]
            if status in ("running", "waiting", "idle"):
                row["agent_state"] = "idle" if status == "idle" else "running"
            if status == "waiting":
                waiting.add(row["id"])
            row["fwd"] = {
                key: session[key]
                for key in (
                    "status",
                    "statusAt",
                    "appId",
                    "name",
                    "workingOn",
                    "item",
                    "remote",
                    "remoteUrl",
                    "pluginOutdated",
                    "claudeSessionId",
                )
            }
            pid = row.get("agent_pid")
            started = sizes.started_at(pid, roots) if isinstance(pid, int) else None
            updated = already_updated(session, installed, self._installed_plugin[2], started)
            row["fwd"]["updatedHere"] = updated
            row["fwd"]["updatePluginFirst"] = not updated and restart_wont_update(
                session, installed
            )
            # fwdbuilder only rechecks Remote Control on the session's next turn.
            turned_on = self._remote_on.get(row["id"])
            if turned_on and (session["remote"] == "on" or session["statusAt"] != turned_on[0]):
                del self._remote_on[row["id"]]
            elif turned_on:
                row["fwd"]["remote"] = "on"
                row["fwd"]["remoteUrl"] = turned_on[1] or None
        return waiting

    def _refresh_sizes(self, rows: list[SessionRow]) -> None:
        """Read new transcript lines in a thread; tell panels only when a size changes."""
        if self._sizes_task is not None and not self._sizes_task.done():
            return
        pids = {
            str(row["id"]): int(row.get("agent_pid") or 0)
            for row in rows
            if row.get("agent_type") == AgentType.CLAUDE.value and row.get("agent_pid")
        }

        async def refresh() -> None:
            try:
                settings = json.loads(restoration.settings_path().read_text())
            except (OSError, ValueError):
                settings = None
            limits = sizes.thresholds(settings)
            found = await asyncio.to_thread(
                self._transcripts.for_processes, pids, sizes.claude_roots()
            )
            changed = found != self._sizes or limits != self._size_limits
            self._sizes, self._size_limits = found, limits
            endings, claude_ids = await asyncio.to_thread(self._read_endings, pids)
            links_file = settings.get("linksFile") if isinstance(settings, dict) else None
            before = self._links[2]
            links = await asyncio.to_thread(self._read_links, links_file)
            changed = (
                changed
                or endings != self._ending_by_pane
                or claude_ids != self._claude_by_pane
                or links != before
            )
            logos_folder = settings.get("logosFolder") if isinstance(settings, dict) else None
            logos = await asyncio.to_thread(_read_logos, logos_folder)
            changed = changed or logos != self._logos
            self._logos = logos
            self._ending_by_pane, self._claude_by_pane = endings, claude_ids
            hours = asleep.asleep_hours(settings)
            if time.monotonic() - self._asleep_checked > 30 or hours != self._asleep_hours:
                self._asleep_checked = time.monotonic()
                waiting = await asyncio.to_thread(self._check_asleep, pids)
                changed = changed or waiting != self._asleep or hours != self._asleep_hours
                self._asleep, self._asleep_hours = waiting, hours
            if changed:
                await self._broadcast_sse("sessions-changed")

        self._sizes_task = asyncio.create_task(refresh())
        self._detached_tasks.add(self._sizes_task)
        self._sizes_task.add_done_callback(self._detached_done)

    def _read_endings(
        self, pids: dict[str, int]
    ) -> tuple[dict[str, dict[str, Any]], dict[str, str]]:
        """Each pane's ending and Claude session id, from its transcript."""
        roots = sizes.claude_roots()
        endings: dict[str, dict[str, Any]] = {}
        claude_ids: dict[str, str] = {}
        seen = set()
        for pane, pid in pids.items():
            running = sizes.running_session(pid, roots)
            if running is None:
                continue
            claude_ids[pane] = running[0]
            path = sizes.transcript_path(*running, roots)
            if path is None:
                continue
            seen.add(path)
            found = self._endings.of(path)
            if found is not None:
                endings[pane] = found
        self._endings.forget_except(seen)
        return endings, claude_ids

    def _read_links(self, links_file: object) -> list[tuple[str, str]]:
        """(from, to) Claude session ids: which session's text was pasted into which."""
        if not isinstance(links_file, str) or not links_file.strip():
            self._links = (0.0, "", [])
            return []
        path = os.path.expanduser(links_file.strip())
        try:
            mtime = os.stat(path).st_mtime
        except OSError:
            self._links = (0.0, path, [])
            return []
        if (mtime, path) == self._links[:2]:
            return self._links[2]
        found: list[tuple[str, str]] = []
        try:
            with open(path) as file:
                data = json.load(file)
        except (OSError, ValueError):
            data = None
        for link in data.get("links", []) if isinstance(data, dict) else []:
            if isinstance(link, dict):
                source, target = link.get("from"), link.get("to")
                if isinstance(source, str) and isinstance(target, str) and source != target:
                    found.append((source, target))
        self._links = (mtime, path, found)
        return found

    def _apply_endings(self, rows: list[SessionRow]) -> None:
        """The question each Claude pane ends on, and the panes it sent work to."""
        pane_of = {claude: pane for pane, claude in self._claude_by_pane.items()}
        sent: dict[str, list[str]] = {}
        asked_by: dict[str, str] = {}
        for source, target in self._links[2]:
            a, b = pane_of.get(source), pane_of.get(target)
            if a and b and b not in asked_by and b not in sent.get(a, []):
                sent.setdefault(a, []).append(b)
                asked_by[b] = a
        for row in rows:
            if row.get("agent_type") != AgentType.CLAUDE.value:
                continue
            pane = str(row["id"])
            found = self._ending_by_pane.get(pane)
            if found is not None:
                row["ending"] = found
            if pane in sent:
                row["sent_to"] = sent[pane]
            if pane in asked_by:
                row["asked_by"] = asked_by[pane]

    def _check_asleep(self, pids: dict[str, int]) -> dict[str, dict[str, Any]]:
        table = asleep.process_table()
        roots = sizes.claude_roots()
        now = asleep.wall_clock()
        found = {}
        for pane, pid in pids.items():
            info = asleep.check(pid, roots, table, self._leftover_git, now)
            if info is not None:
                found[pane] = info
        self._leftover_git = {k: v for k, v in self._leftover_git.items() if now - v[0] < 600}
        return found

    def _apply_asleep(self, rows: list[SessionRow]) -> None:
        """Mark Claude panes that have waited for you longer than asleepHours."""
        limit = self._asleep_hours * 3600
        now = asleep.wall_clock()
        for row in rows:
            info = self._asleep.get(str(row["id"]))
            fwd = row.get("fwd")
            if info is None or row.get("agent_type") != AgentType.CLAUDE.value:
                continue
            if fwd is not None and fwd.get("status") != "idle":
                continue
            if now - info["since"] < limit:
                continue
            left = asleep.leftovers_of(info)
            if fwd is not None and fwd.get("remote") == "on":
                left.append("Remote Control on")
            row["asleep"] = {
                "hours": int((now - info["since"]) // 3600),
                "left": left,
                "folder": asleep.folder_leftovers_of(info),
            }

    def _apply_sizes(self, rows: list[SessionRow]) -> None:
        big, compact = self._size_limits
        for row in rows:
            size = self._sizes.get(str(row["id"]))
            if size is not None and row.get("agent_type") == AgentType.CLAUDE.value:
                row["size"] = {**size, "level": sizes.level(size["context"], big, compact)}

    def _installed_plugin_version(self) -> str | None:
        path = INSTALLED_PLUGINS
        try:
            mtime = path.stat().st_mtime
            if mtime != self._installed_plugin[0]:
                data = json.loads(path.read_text())
                version = installed_plugin_version(data)
                self._installed_plugin = (mtime, version, installed_plugin_at(data, version))
        except (OSError, ValueError):
            self._installed_plugin = (-1.0, None, None)
        return self._installed_plugin[1]

    def _app_for_row(self, row: SessionRow, apps: dict[str, dict[str, Any]]) -> str | None:
        """The fwdbuilder app a pane belongs to (docs/fwdbuilder-api.md, matching)."""
        app_id = (row.get("fwd") or {}).get("appId")
        if app_id in apps:
            return str(app_id)
        remote = row.get("repo_remote") or ""
        if remote:
            wanted = normalize_remote(remote)
            for candidate, app in apps.items():
                if any(link["remote"] == wanted for link in app["repos"]):
                    return candidate
        folder = row.get("root_repo") or row.get("path") or ""
        if folder.startswith("~"):
            folder = _HOME_DIR + folder[1:]
        if not folder.startswith("/"):
            return None
        best, best_length = None, -1
        for candidate, app in apps.items():
            for link in app["repos"]:
                path = link["path"]
                inside = path and (folder == path or folder.startswith(path.rstrip("/") + "/"))
                if inside and len(path) > best_length:
                    best, best_length = candidate, len(path)
        return best

    def _default_section_order(self, sections: dict[str, dict[str, Any]]) -> list[str]:
        """Apps in fwdbuilder's home order, then repos by name, then panes outside a repo."""
        apps = self.fwdbuilder.apps()

        def rank(key: str) -> tuple[int, int, str]:
            if key.startswith("app:"):
                return (0, apps.get(key[4:], {}).get("order", 10_000), sections[key]["name"])
            return (1 if key else 2, 0, key)

        return sorted(sections, key=rank)

    def _apply_sections(self, rows: list[SessionRow]) -> None:
        """Put each pane in its section: its fwdbuilder app when connected, else its repo."""
        apps = self.fwdbuilder.apps()
        sections: dict[str, dict[str, Any]] = {}
        for row in rows:
            app_id = self._app_for_row(row, apps) if apps else None
            if app_id is not None:
                app = apps[app_id]
                key = f"app:{app_id}"
                section = {
                    "key": key,
                    "name": app["name"] or "App",
                    "url": app["url"],
                    "multiRepo": len(app["repos"]) > 1,
                }
            else:
                key = row.get("root_repo", "")
                name = row.get("repo") or key.split("/")[-1] or key if key else "(no repo)"
                section = {"key": key, "name": name, "url": None, "multiRepo": False}
            logo = self._logo_for(section["name"]) if key else None
            if logo:
                section["logo"] = logo
            row["section"] = sections.setdefault(key, section)
        order = self._section_order_for(sections)
        for position, key in enumerate(order):
            sections[key]["position"] = position

    def _logo_for(self, name: str) -> str | None:
        """The logo named like the app: "recipebox.app" and "RecipeBox" both find recipebox.svg."""
        names = self._logos[1]
        base = name.lower().split(".")[0]
        for candidate in (re.sub(r"[^a-z0-9-]", "", base), re.sub(r"[^a-z0-9]", "", base)):
            if candidate in names:
                return candidate
        return None

    async def _handle_logo(self, request: web.Request) -> web.StreamResponse:
        """One SVG from logosFolder, only by a name the folder listed."""
        folder, names = self._logos
        name = request.match_info["name"]
        if not folder or name not in names:
            raise web.HTTPNotFound()
        try:
            body = await asyncio.to_thread(Path(folder, f"{name}.svg").read_bytes)
        except OSError as exc:
            raise web.HTTPNotFound() from exc
        return web.Response(
            body=body,
            content_type="image/svg+xml",
            headers={
                "Cache-Control": "max-age=3600",
                "Content-Security-Policy": "default-src 'none'; style-src 'unsafe-inline'",
            },
        )

    def _section_order_for(self, sections: dict[str, dict[str, Any]]) -> list[str]:
        default = self._default_section_order(sections)
        saved = [key for key in self._section_order if key in sections]
        return list(dict.fromkeys([*saved, *default]))

    def _current_sections(self) -> dict[str, dict[str, Any]]:
        copies = [row.copy() for row in self._scan_cache[1]]
        self._apply_fwdbuilder(copies)
        self._apply_sections(copies)
        return {row["section"]["key"]: row["section"] for row in copies}

    def _sort_like_fwdbuilder(self) -> None:
        """Once: apps back in fwdbuilder's order; in each, "needs OK" first, then latest change."""
        self._section_order = []
        rows = [row.copy() for row in self._scan_cache[1]]
        self._apply_fwdbuilder(rows)

        def tier(row: SessionRow) -> int:
            status = (row.get("fwd") or {}).get("status")
            return 0 if status == "waiting" else 1 if status else 2

        by_key: dict[str, list[SessionRow]] = {}
        for row in rows:
            group = self._group_for_row(row)
            by_key.setdefault(self._sidebar_key(row, None), []).append(row)
            if group is not None:
                by_key.setdefault(self._sidebar_key(row, group), []).append(row)
        for scope, items in self._sidebar_order().items():
            # A group sorts by its most pressing, most recent member.
            latest = {
                key: max(((r.get("fwd") or {}).get("statusAt") or "") for r in by_key.get(key, []))
                if by_key.get(key)
                else ""
                for key in items
            }
            tiers = {key: min((tier(r) for r in by_key.get(key, [])), default=2) for key in items}
            ordered = sorted(items, key=lambda key: latest[key], reverse=True)
            ordered.sort(key=lambda key: tiers[key])
            self._item_order[scope] = ordered

    async def _handle_sections(self, request: web.Request) -> web.Response:
        """Move a section, or sort like fwdbuilder (Martin, 2026-12-02)."""
        if request.headers.get("Origin") != self.url.rstrip("/"):
            raise web.HTTPForbidden(text="Requests must come from Agent Sidebar")
        if request.content_type != "application/json":
            raise web.HTTPUnsupportedMediaType()
        try:
            data = await request.json()
        except ValueError as error:
            raise web.HTTPBadRequest(text="Invalid JSON") from error
        action = data.get("action") if isinstance(data, dict) else None
        if action == "sort":
            self._sort_like_fwdbuilder()
        elif action == "move":
            section, target, before = data.get("section"), data.get("target"), data.get("before")
            order = self._section_order_for(self._current_sections())
            if section not in order or target not in order or not isinstance(before, bool):
                raise web.HTTPConflict(text="That section is no longer there")
            if section != target:
                order.remove(section)
                order.insert(order.index(target) + (0 if before else 1), section)
            self._section_order = order
        else:
            raise web.HTTPBadRequest(text="Unknown section action")
        self._spawn_detached(self._broadcast_sse("sessions-changed"))
        return web.Response(status=204)

    async def _restoration_state(self) -> dict[str, Any]:
        checked_at, comes_back, reason, fix = self._restoration
        # Cached briefly so several panels opening together read the settings once.
        if time.monotonic() - checked_at > 5 or not checked_at:
            comes_back, reason, fix = await asyncio.to_thread(restoration.tabs_come_back)
            self._restoration = (time.monotonic(), comes_back, reason, fix)
        hidden = await asyncio.to_thread(restoration.load_hidden, self._restoration_path)
        return {"tabsComeBack": comes_back, "reason": reason, "fix": fix, "hidden": hidden}

    async def _handle_restoration_state(self, request: web.Request) -> web.Response:
        """Whether iTerm2 will reopen its tabs after it quits (docs/connect-design.md)."""
        return web.json_response(await self._restoration_state())

    async def _handle_restoration_action(self, request: web.Request) -> web.Response:
        """Open Desktop & Dock settings, or hide the note. Never changes a setting."""
        if request.headers.get("Origin") != self.url.rstrip("/"):
            raise web.HTTPForbidden(text="Requests must come from Agent Sidebar")
        if request.content_type != "application/json":
            raise web.HTTPUnsupportedMediaType()
        try:
            data = await request.json()
        except ValueError as error:
            raise web.HTTPBadRequest(text="Invalid JSON") from error
        action = data.get("action") if isinstance(data, dict) else None
        if action == "open-settings":
            await asyncio.to_thread(
                subprocess.run,
                ["/usr/bin/open", restoration.DESKTOP_AND_DOCK],
                check=False,
                timeout=10,
            )
            # Check again soon after the person changes the setting.
            self._restoration = (0.0, *self._restoration[1:])
        elif action == "hide":
            await asyncio.to_thread(restoration.save_hidden, self._restoration_path)
        else:
            raise web.HTTPBadRequest(text="Unknown action")
        return web.json_response(await self._restoration_state())

    async def _handle_restart(self, request: web.Request) -> web.Response:
        """Restart Claude Code sessions the person clicked (D-034 and its amendment)."""
        # Only the panel itself, and only on a click there: nothing else can make us type.
        if request.headers.get("Origin") != self.url.rstrip("/"):
            raise web.HTTPForbidden(text="Requests must come from Agent Sidebar")
        if request.content_type != "application/json":
            raise web.HTTPUnsupportedMediaType()
        try:
            data = await request.json()
        except ValueError as error:
            raise web.HTTPBadRequest(text="Invalid JSON") from error
        ids = data.get("sessions") if isinstance(data, dict) else None
        if not isinstance(ids, list) or not 1 <= len(ids) <= 50:
            raise web.HTTPBadRequest(text="Expected 1 to 50 session ids")
        if not all(isinstance(i, str) for i in ids):
            raise web.HTTPBadRequest(text="Expected session ids")
        results = await asyncio.gather(*(self._restart_one(i) for i in dict.fromkeys(ids)))
        self._spawn_detached(self._broadcast_sse("sessions-changed"))
        return web.json_response({"results": results})

    async def _restart_one(self, pane_id: str) -> dict[str, Any]:
        """Check everything at the moment of the click, then type exactly two lines."""

        def refuse(message: str) -> dict[str, Any]:
            return {"session": pane_id, "ok": False, "message": message}

        if pane_id in self._restarting:
            return refuse("Already restarting.")
        row = next((r for r in self._scan_cache[1] if r["id"] == pane_id), None)
        session = self._sessions_by_id.get(pane_id)
        if row is None or session is None or row.get("agent_type") != AgentType.CLAUDE.value:
            return refuse("This tab no longer runs Claude Code.")
        match = next((s for s in self.fwdbuilder.sessions() if s["pane"] == pane_id.upper()), None)
        if match is None:
            return refuse("fwdbuilder doesn't know this session right now.")
        if match["status"] != "idle":
            return refuse("Restart only works on your turn.")
        claude_id = match["claudeSessionId"]
        if not isinstance(claude_id, str) or not restart.CLAUDE_SESSION_ID.fullmatch(claude_id):
            return refuse("fwdbuilder has no usable session id for it.")
        # `claude --resume` only finds a session from the folder it was started in:
        # check that now, before /exit, so Restart never stops what it can't bring back.
        claude_pid = int(row.get("agent_pid") or 0)
        folder = await asyncio.to_thread(restart.process_cwd, claude_pid)
        if not folder:
            return refuse("Couldn't tell which folder Claude runs in.")
        if not await asyncio.to_thread(restart.transcript_in_folder, claude_id, folder):
            return refuse("This session's transcript isn't in the folder Claude runs in.")
        shell_pid = await asyncio.to_thread(restart.parent_pid, claude_pid)
        if not shell_pid:
            return refuse("Couldn't find the tab's shell.")
        screen = await self._composer_screen_text(session)
        state = restart.claude_composer(screen or "")
        if state != "ready":
            return refuse(restart.REFUSALS[state])

        self._restarting.add(pane_id)
        try:
            # Watch for the shell prompt before typing, so its arrival can't be missed.
            async with iterm2.prompt.PromptMonitor(
                self.connection, pane_id, modes=[iterm2.prompt.PromptMonitor.Mode.PROMPT]
            ) as prompts:
                await session.async_send_text(restart.EXIT_LINE)
                # Separate Enter, so Claude reads a key press, not pasted text.
                await asyncio.sleep(0.3)
                await session.async_send_text("\r")
                prompt = asyncio.ensure_future(prompts.async_get())
                try:
                    outcome = await self._wait_for_shell(session, claude_pid, prompt, pane_id)
                finally:
                    prompt.cancel()
                if outcome == "stayed":
                    return refuse(
                        "You chose to stay, so Claude kept running. Nothing else was typed."
                    )
                if outcome != "back":
                    return refuse(
                        "Claude didn't exit in time. Nothing else was typed; check the tab."
                    )
            shell_folder = await asyncio.to_thread(restart.process_cwd, shell_pid)
            if shell_folder is None or os.path.realpath(shell_folder) != os.path.realpath(folder):
                return refuse(
                    "Claude exited, but the tab's shell isn't in the session's folder. "
                    "Nothing else was typed."
                )
            await session.async_send_text(restart.resume_line(claude_id) + "\r")
        except Exception as error:
            print(f"agentsidebar: restart failed ({type(error).__name__})")
            return refuse("iTerm2 didn't accept the typing; check the tab.")
        finally:
            self._restarting.discard(pane_id)
        return {"session": pane_id, "ok": True, "message": "Restarted."}

    async def _handle_remote_control(self, request: web.Request) -> web.Response:
        """Turn on Remote Control in one Claude Code session the person clicked."""
        # Same rule as Restart: only the panel itself, on a click there, can make us type.
        if request.headers.get("Origin") != self.url.rstrip("/"):
            raise web.HTTPForbidden(text="Requests must come from Agent Sidebar")
        if request.content_type != "application/json":
            raise web.HTTPUnsupportedMediaType()
        try:
            data = await request.json()
        except ValueError as error:
            raise web.HTTPBadRequest(text="Invalid JSON") from error
        pane_id = data.get("session") if isinstance(data, dict) else None
        if not isinstance(pane_id, str) or not pane_id:
            raise web.HTTPBadRequest(text="Expected a session id")
        result = await self._remote_control_one(pane_id)
        self._spawn_detached(self._broadcast_sse("sessions-changed"))
        return web.json_response(result)

    async def _handle_agent_remote_control(self, request: web.Request) -> web.Response:
        """agentclone turns on Remote Control for Martin's Slack reply (D-034 amendment).

        Only with the key in ~/.agentsidebar/agent.json, never from a web page,
        and only this one action, under the same checks as the click.
        """
        if "Origin" in request.headers:
            raise web.HTTPForbidden(text="Not from a web page")
        if not agent_api.authorized(request.headers.get("Authorization"), self._agent_token):
            raise web.HTTPUnauthorized(text="Wrong or missing key")
        if request.content_type != "application/json":
            raise web.HTTPUnsupportedMediaType()
        try:
            data = await request.json()
        except ValueError as error:
            raise web.HTTPBadRequest(text="Invalid JSON") from error
        wanted = data.get("claudeSessionId") if isinstance(data, dict) else None
        if not isinstance(wanted, str) or not restart.CLAUDE_SESSION_ID.fullmatch(wanted):
            raise web.HTTPBadRequest(text="Expected a claudeSessionId")
        match = next(
            (s for s in self.fwdbuilder.sessions() if s["claudeSessionId"] == wanted and s["pane"]),
            None,
        )
        row = next(
            (r for r in self._scan_cache[1] if match and str(r["id"]).upper() == match["pane"]),
            None,
        )
        if match is None or row is None:
            return web.json_response(
                {
                    "ok": False,
                    "message": "Agent Sidebar can't find this session in an iTerm2 tab.",
                    "remoteUrl": None,
                }
            )
        result = await self._remote_control_one(str(row["id"]))
        self._spawn_detached(self._broadcast_sse("sessions-changed"))
        return web.json_response(
            {
                "ok": result["ok"],
                "message": result["message"],
                "remoteUrl": result.get("remoteUrl"),
            }
        )

    async def _handle_compact(self, request: web.Request) -> web.Response:
        """Compact one Claude Code session the person clicked (D-034's amendment)."""
        # Same rule as Restart: only the panel itself, on a click there, can make us type.
        if request.headers.get("Origin") != self.url.rstrip("/"):
            raise web.HTTPForbidden(text="Requests must come from Agent Sidebar")
        if request.content_type != "application/json":
            raise web.HTTPUnsupportedMediaType()
        try:
            data = await request.json()
        except ValueError as error:
            raise web.HTTPBadRequest(text="Invalid JSON") from error
        pane_id = data.get("session") if isinstance(data, dict) else None
        if not isinstance(pane_id, str) or not pane_id:
            raise web.HTTPBadRequest(text="Expected a session id")
        result = await self._compact_one(pane_id)
        self._spawn_detached(self._broadcast_sse("sessions-changed"))
        return web.json_response(result)

    async def _compact_one(self, pane_id: str) -> dict[str, Any]:
        """Check at the moment of the click, then type `/compact` and Enter, nothing else."""

        def result(ok: bool, message: str) -> dict[str, Any]:
            return {"session": pane_id, "ok": ok, "message": message}

        if pane_id in self._restarting:
            return result(False, "Busy with this tab already.")
        row = next((r for r in self._scan_cache[1] if r["id"] == pane_id), None)
        session = self._sessions_by_id.get(pane_id)
        if row is None or session is None or row.get("agent_type") != AgentType.CLAUDE.value:
            return result(False, "This tab no longer runs Claude Code.")
        match = next((s for s in self.fwdbuilder.sessions() if s["pane"] == pane_id.upper()), None)
        if match is not None and match["status"] != "idle":
            return result(False, "This only works on your turn.")
        state = restart.claude_composer(await self._composer_screen_text(session) or "")
        if state != "ready":
            return result(False, restart.REFUSALS[state].replace("Restart", "Compact"))

        self._restarting.add(pane_id)
        try:
            await session.async_send_text(restart.COMPACT_LINE)
            # Separate Enter, so Claude reads a key press, not pasted text.
            await asyncio.sleep(0.3)
            await session.async_send_text("\r")
        finally:
            self._restarting.discard(pane_id)
        return result(True, "Compacting. The size drops when Claude finishes.")

    async def _handle_style(self, request: web.Request) -> web.Response:
        """The panel's look: "terminal" (the default) or "macos", kept in panel.json."""
        path = restoration.settings_path()
        if request.method == "POST":
            if request.headers.get("Origin") != self.url.rstrip("/"):
                raise web.HTTPForbidden(text="Requests must come from Agent Sidebar")
            try:
                data = await request.json()
            except ValueError as error:
                raise web.HTTPBadRequest(text="Invalid JSON") from error
            style = data.get("style") if isinstance(data, dict) else None
            if style not in ("terminal", "macos"):
                raise web.HTTPBadRequest(text="Expected terminal or macos")
            await asyncio.to_thread(restoration.save_setting, path, "style", style)
            await self._broadcast_sse("style-changed")
            return web.json_response({"style": style})
        try:
            settings = json.loads(path.read_text())
        except (OSError, ValueError):
            settings = None
        style = settings.get("style") if isinstance(settings, dict) else None
        return web.json_response({"style": style if style == "macos" else "terminal"})

    async def _handle_answer(self, request: web.Request) -> web.Response:
        """Type an answer the person clicked, or "Ask" (what's left), into one Claude session."""
        # Same rule as Restart: only the panel itself, on a click there, can make us type.
        if request.headers.get("Origin") != self.url.rstrip("/"):
            raise web.HTTPForbidden(text="Requests must come from Agent Sidebar")
        if request.content_type != "application/json":
            raise web.HTTPUnsupportedMediaType()
        try:
            data = await request.json()
        except ValueError as error:
            raise web.HTTPBadRequest(text="Invalid JSON") from error
        if not isinstance(data, dict):
            raise web.HTTPBadRequest(text="Expected an object")
        pane_id, text, at = data.get("session"), data.get("text"), data.get("at")
        ask_left = data.get("askLeft") is True
        if not isinstance(pane_id, str) or not pane_id:
            raise web.HTTPBadRequest(text="Expected a session id")
        if ask_left:
            text = ending.LEFT_QUESTION
        if not isinstance(text, str) or not (at is None or isinstance(at, str)):
            raise web.HTTPBadRequest(text="Expected the answer's text")
        result = await self._answer_one(pane_id, text, None if ask_left else at)
        self._spawn_detached(self._refresh_sessions(force=True))
        return web.json_response(result)

    async def _answer_one(self, pane_id: str, text: str, at: str | None) -> dict[str, Any]:
        """Check at the click, type the text, and press Return only when it's alone in the box.

        With `at`, the session must still wait on that very message. If the box
        doesn't end up holding exactly the text (a half-typed message was
        there), the text is taken out again and nothing is sent.
        """

        def result(ok: bool, message: str) -> dict[str, Any]:
            return {"session": pane_id, "ok": ok, "message": message}

        problem = ending.answer_problem(text)
        if problem is not None:
            return result(False, problem)
        if pane_id in self._restarting:
            return result(False, "Busy with this tab already.")
        row = next((r for r in self._scan_cache[1] if r["id"] == pane_id), None)
        session = self._sessions_by_id.get(pane_id)
        if row is None or session is None or row.get("agent_type") != AgentType.CLAUDE.value:
            return result(False, "This tab no longer runs Claude Code.")
        match = next((s for s in self.fwdbuilder.sessions() if s["pane"] == pane_id.upper()), None)
        if match is not None and match["status"] != "idle":
            return result(False, "This only works on your turn.")
        roots = sizes.claude_roots()
        claude_pid = int(row.get("agent_pid") or 0)
        running = await asyncio.to_thread(sizes.running_session, claude_pid, roots)
        path = sizes.transcript_path(*running, roots) if running else None
        now = await asyncio.to_thread(ending.read, path) if path else None
        if at is not None and (now is None or now.get("at") != at):
            return result(False, "The session has moved on since. Nothing sent.")
        if now is not None and now.get("menu"):
            return result(False, "It waits on a menu or an OK. Answer it in the tab.")
        state = restart.claude_composer(await self._composer_screen_text(session) or "")
        if state != "ready":
            return result(False, restart.REFUSALS[state].replace("Restart", "Sending"))

        squeezed = "".join(text.split())
        self._restarting.add(pane_id)
        try:
            await session.async_send_text(text)
            # Claude Code can be busy for seconds (compacting while idle, say) before
            # the typing shows: while the box is still empty, keep waiting.
            box = None
            for tick in range(48):
                await asyncio.sleep(0.25)
                box = restart.composer_text(await self._composer_screen_text(session) or "")
                if box == squeezed or (tick >= 7 and box != ""):
                    break
            if box != squeezed:
                if box is not None and box.endswith(squeezed):
                    # Take out only what was typed here; a draft before it stays.
                    await session.async_send_text("\x7f" * len(text))
                    _answer_log(pane_id, "a draft was there; typed text taken out")
                    return result(False, "A message was half typed there, so nothing was sent.")
                seen = "no message box" if box is None else f"box holds {len(box)} characters"
                _answer_log(pane_id, f"read-back failed ({seen}, typed {len(squeezed)})")
                if box == "":
                    return result(
                        False, "Claude hasn't shown the typing yet. Check the tab before sending."
                    )
                return result(False, "Couldn't check what was typed. Look at the tab first.")
            # Separate Enter, so Claude reads a key press, not pasted text. Claude Code
            # sometimes drops a Return that comes right after typing: while the box
            # still holds exactly this text, press it once more.
            for attempt in range(2):
                await session.async_send_text("\r")
                for _ in range(6):
                    await asyncio.sleep(0.25)
                    box = restart.composer_text(await self._composer_screen_text(session) or "")
                    if box != squeezed:
                        break
                if box != squeezed:
                    break
                _answer_log(pane_id, f"Return {attempt + 1} left the text in the box")
            if box == squeezed:
                return result(
                    False, "Typed, but Claude didn't take Return. Press Return in the tab."
                )
        except Exception as error:
            print(f"agentsidebar: answer failed ({type(error).__name__})")
            return result(False, "iTerm2 didn't accept the typing; check the tab.")
        finally:
            self._restarting.discard(pane_id)
        _answer_log(pane_id, "sent")
        return result(True, "Sent.")

    async def _handle_close_sessions(self, request: web.Request) -> web.Response:
        """Close Claude Code sessions the person chose: `/exit`, then close the tab."""
        if request.headers.get("Origin") != self.url.rstrip("/"):
            raise web.HTTPForbidden(text="Requests must come from Agent Sidebar")
        if request.content_type != "application/json":
            raise web.HTTPUnsupportedMediaType()
        try:
            data = await request.json()
        except ValueError as error:
            raise web.HTTPBadRequest(text="Invalid JSON") from error
        ids = data.get("sessions") if isinstance(data, dict) else None
        if not isinstance(ids, list) or not ids or not all(isinstance(i, str) for i in ids):
            raise web.HTTPBadRequest(text="Expected session ids")
        only_clean = data.get("onlyNothingLeft") is True
        results = [await self._close_one(pane, only_clean) for pane in dict.fromkeys(ids)]
        self._asleep_checked = 0.0
        self._spawn_detached(self._refresh_sessions(force=True))
        return web.json_response({"results": results})

    async def _close_one(self, pane_id: str, only_nothing_left: bool) -> dict[str, Any]:
        """Check at the click; type `/exit` like Restart; once the shell is back, close the tab."""

        def refuse(message: str) -> dict[str, Any]:
            return {"session": pane_id, "ok": False, "message": message}

        if pane_id in self._restarting or pane_id in self._closing_sessions:
            return refuse("Busy with this tab already.")
        row = next((r for r in self._scan_cache[1] if r["id"] == pane_id), None)
        session = self._sessions_by_id.get(pane_id)
        if row is None or session is None or row.get("agent_type") != AgentType.CLAUDE.value:
            return refuse("This tab no longer runs Claude Code.")
        match = next((s for s in self.fwdbuilder.sessions() if s["pane"] == pane_id.upper()), None)
        if match is not None and match["status"] != "idle":
            return refuse("This only works on your turn.")
        claude_pid = int(row.get("agent_pid") or 0)
        info = await asyncio.to_thread(
            asleep.check,
            claude_pid,
            sizes.claude_roots(),
            await asyncio.to_thread(asleep.process_table),
        )
        if info is None:
            return refuse("Claude isn't waiting for you in this tab.")
        left = asleep.leftovers_of(info)
        if match is not None and match["remote"] == "on":
            left.append("Remote Control on")
        if only_nothing_left and left:
            return refuse("Not closed, it has " + ", ".join(left) + ".")
        state = restart.claude_composer(await self._composer_screen_text(session) or "")
        if state != "ready":
            return refuse(restart.REFUSALS[state].replace("Restart", "Close"))

        self._restarting.add(pane_id)
        try:
            async with iterm2.prompt.PromptMonitor(
                self.connection, pane_id, modes=[iterm2.prompt.PromptMonitor.Mode.PROMPT]
            ) as prompts:
                await session.async_send_text(restart.EXIT_LINE)
                # Separate Enter, so Claude reads a key press, not pasted text.
                await asyncio.sleep(0.3)
                await session.async_send_text("\r")
                prompt = asyncio.ensure_future(prompts.async_get())
                try:
                    outcome = await self._wait_for_shell(session, claude_pid, prompt, pane_id)
                finally:
                    prompt.cancel()
            if outcome == "stayed":
                return refuse("You chose to stay, so Claude kept running and the tab is open.")
            if outcome != "back":
                return refuse("Claude didn't exit in time. The tab is open; check it.")
            self._closing_sessions.add(pane_id)
            try:
                result = await iterm2.rpc.async_close(  # type: ignore[no-untyped-call]
                    self.connection, sessions=[pane_id], force=False
                )
            finally:
                self._closing_sessions.discard(pane_id)
            statuses = result.close_response.statuses
            if not statuses or statuses[0] != iterm2.api_pb2.CloseResponse.OK:
                return refuse("Claude exited, but iTerm2 didn't close the tab.")
        except Exception as error:
            print(f"agentsidebar: close failed ({type(error).__name__})")
            return refuse("iTerm2 didn't accept it; check the tab.")
        finally:
            self._restarting.discard(pane_id)
        return {"session": pane_id, "ok": True, "message": "Closed."}

    async def _remote_control_one(self, pane_id: str) -> dict[str, Any]:
        """Check at the moment of the click, type `/remote-control`, then read the answer."""

        def result(ok: bool, message: str) -> dict[str, Any]:
            return {"session": pane_id, "ok": ok, "message": message}

        if pane_id in self._restarting:
            return result(False, "Busy with this tab already.")
        row = next((r for r in self._scan_cache[1] if r["id"] == pane_id), None)
        session = self._sessions_by_id.get(pane_id)
        if row is None or session is None or row.get("agent_type") != AgentType.CLAUDE.value:
            return result(False, "This tab no longer runs Claude Code.")
        match = next((s for s in self.fwdbuilder.sessions() if s["pane"] == pane_id.upper()), None)
        if match is None:
            return result(False, "fwdbuilder doesn't know this session right now.")
        if match["remote"] != "off":
            return result(False, "fwdbuilder doesn't show Remote Control as off.")
        if match["status"] != "idle":
            return result(False, "This only works on your turn.")
        state = restart.claude_composer(await self._composer_screen_text(session) or "")
        if state != "ready":
            return result(False, restart.REFUSALS[state].replace("Restart", "This"))

        self._restarting.add(pane_id)
        try:
            await session.async_send_text(restart.REMOTE_CONTROL_LINE)
            # Separate Enter, so Claude reads a key press, not pasted text.
            await asyncio.sleep(0.3)
            await session.async_send_text("\r")
            deadline = time.monotonic() + restart.REMOTE_CONTROL_TIMEOUT_SECONDS
            outcome: restart.RemoteControlOutcome = "waiting"
            message = ""
            asking = 0
            linkless = 0
            while time.monotonic() < deadline:
                await asyncio.sleep(0.5)
                outcome, message = restart.remote_control_outcome(
                    await self._screen_text(session) or ""
                )
                # A question only counts once it stays up, not while Claude redraws.
                asking = asking + 1 if outcome == "question" else 0
                # "is active" can show a moment before its link line.
                linkless = linkless + 1 if outcome == "on" and not message else 0
                if (
                    (outcome == "on" and (message or linkless >= 4))
                    or outcome == "already_on"
                    or asking >= 4
                    or (outcome == "message" and message)
                ):
                    break
        except Exception as error:
            print(f"agentsidebar: remote control failed ({type(error).__name__})")
            return result(False, "iTerm2 didn't accept the typing; check the tab.")
        finally:
            self._restarting.discard(pane_id)
        if outcome == "on":
            self._remote_on[pane_id] = (match["statusAt"] or "", message)
            return {**result(True, "Remote Control is on."), "remoteUrl": message or None}
        if outcome == "already_on":
            # Claude's menu for a session already on: Esc closes it and changes nothing.
            with contextlib.suppress(Exception):
                await session.async_send_text("\x1b")
            return {
                **result(True, "Remote Control was already on. Nothing changed."),
                "remoteUrl": match["remoteUrl"],
            }
        if outcome == "question":
            return result(
                False, "Claude is asking something about Remote Control. Answer in the tab."
            )
        if message:
            return result(False, f"Remote Control didn't turn on: {message}")
        return result(False, "Remote Control didn't turn on in time; check the tab.")

    async def _wait_for_shell(
        self, session: Any, claude_pid: int, prompt: asyncio.Future[Any], pane_id: str = ""
    ) -> str:
        """Wait for Claude to exit and the shell to be back: "back", "stayed" or "timeout".

        Shell Integration reports the prompt, but shells started before it was
        installed never do. So also accept: Claude's process has ended and the
        tab's foreground job is a shell again.

        With tasks running in the background, /exit asks what to do with them.
        Restart never answers: it tells the person to answer in the tab and
        waits up to 2 minutes. Choosing "Stay" ends the restart.
        """
        deadline = time.monotonic() + restart.PROMPT_TIMEOUT_SECONDS
        asked = False
        next_look = 0.0
        while time.monotonic() < deadline:
            if prompt.done():
                return "back"
            if claude_pid and not restart.process_alive(claude_pid):
                try:
                    job = await session.async_get_variable("jobName")
                except Exception:
                    job = None
                if restart.is_shell(job):
                    # Let the shell draw its prompt; typed text would wait for it anyway.
                    await asyncio.sleep(0.3)
                    return "back"
            elif time.monotonic() >= next_look:
                next_look = time.monotonic() + 0.5
                screen = await self._screen_text(session) or ""
                if restart.exit_question(screen):
                    if not asked:
                        asked = True
                        deadline = time.monotonic() + restart.QUESTION_TIMEOUT_SECONDS
                        await self._broadcast_sse(
                            "restart-progress",
                            {"session": pane_id, "message": restart.QUESTION_NOTICE},
                        )
                elif asked and restart.claude_composer(screen) != "none":
                    return "stayed"
            await asyncio.wait({prompt}, timeout=0.25)
        return "back" if prompt.done() else "timeout"

    async def _monitor_tab_names(self) -> None:
        while True:
            await asyncio.sleep(5)
            await self._sync_tab_names()

    async def _sync_tab_names(self) -> None:
        """Name each Claude Code tab after its fwdbuilder session (only the label).

        Leaves a tab alone when Claude Code set its own title (/rename), and
        gives the tab back its profile's name when Claude exits there. Does
        nothing while fwdbuilder's data is stale.
        """
        if not self.fwdbuilder.fresh():
            return
        rows = [row.copy() for row in self._scan_cache[1]]
        self._apply_fwdbuilder(rows)
        wanted = {
            row["id"]: str(row["fwd"]["name"])
            for row in rows
            if row.get("agent_type") == AgentType.CLAUDE.value
            and (row.get("fwd") or {}).get("name")
        }
        for pane in list(self._tab_names):
            session = self._sessions_by_id.get(pane)
            if session is None:
                del self._tab_names[pane]
                continue
            name = wanted.get(pane)
            if name is None or await self._has_own_title(session, self._tab_names[pane]):
                await self._restore_tab_name(pane, session)
                del self._tab_names[pane]
            elif name != self._tab_names[pane]:
                await self._name_tab(pane, session, name)
        for pane, name in wanted.items():
            session = self._sessions_by_id.get(pane)
            if pane in self._tab_names or session is None:
                continue
            # After a restart, a tab this monitor named still carries that name.
            given = name if pane in self._originals() else ""
            if await self._has_own_title(session, given):
                continue
            await self._name_tab(pane, session, name)

    @staticmethod
    async def _has_own_title(session: Any, given: str = "") -> bool:
        """Whether the program in the tab named it itself.

        Claude Code's /rename changes the tab's automatic name (autoName), so a
        name other than the profile's, or the one this monitor gave, is its own.
        A title set by the program (terminalTitle) counts too.
        """
        try:
            title = await session.async_get_variable("terminalTitle")
            auto = await session.async_get_variable("autoName")
            profile = await session.async_get_profile()
        except Exception:
            return True  # unsure: leave the tab alone
        return bool(title) or bool(auto and auto not in (profile.name, given))

    def _originals(self) -> dict[str, str]:
        if self._tab_originals is None:
            try:
                data = json.loads(self._tab_originals_path.read_text())
            except (OSError, ValueError):
                data = {}
            self._tab_originals = {
                str(k): str(v) for k, v in (data.items() if isinstance(data, dict) else [])
            }
        return self._tab_originals

    def _save_originals(self) -> None:
        originals = self._originals()
        live = set(self._sessions_by_id)
        if live:  # forget tabs that are gone
            for pane in [p for p in originals if p not in live]:
                del originals[pane]
        with contextlib.suppress(OSError):
            restoration.save_json(self._tab_originals_path, originals)

    async def _name_tab(self, pane: str, session: Any, name: str) -> None:
        """Name a tab, remembering its own name the first time."""
        originals = self._originals()
        if pane not in originals:
            try:
                profile = await session.async_get_profile()
                originals[pane] = profile.name or ""
            except Exception:
                return
            self._save_originals()
        await session.async_set_name(name)
        self._tab_names[pane] = name

    async def _restore_tab_name(self, pane: str, session: Any) -> None:
        """Give a tab back the name it had before this monitor named it."""
        original = self._originals().pop(pane, None)
        self._save_originals()
        if original is None:
            return
        with contextlib.suppress(Exception):
            await session.async_set_name(original)

    def _elsewhere(self) -> list[dict[str, Any]]:
        """The person's sessions with no pane in this Mac's iTerm2 (docs/connect-design.md)."""
        panes = {str(row["id"]).upper() for row in self._scan_cache[1]}
        apps = self.fwdbuilder.apps()
        home = self.fwdbuilder.url + "/"
        result = []
        for session in self.fwdbuilder.sessions():
            if session["status"] == "ended" or (session["pane"] and session["pane"] in panes):
                continue
            app = apps.get(session["appId"] or "")
            if session["remote"] == "on" and session["remoteUrl"]:
                url = session["remoteUrl"]
            else:
                url = (app or {}).get("url") or home
            result.append(
                {
                    "name": session["name"] or session["workingOn"] or "Claude Code session",
                    "app": (app or {}).get("name", ""),
                    "status": session["status"],
                    "url": url,
                }
            )
        return result

    def _fwdbuilder_state(self) -> dict[str, Any]:
        return {**self.fwdbuilder.public_state(), "elsewhere": self._elsewhere()}

    async def _fwdbuilder_changed(self) -> None:
        await self._broadcast_sse("fwdbuilder-changed", self._fwdbuilder_state())

    async def _handle_fwdbuilder_state(self, request: web.Request) -> web.Response:
        """The bottom line's state and the Elsewhere list: never the key."""
        return web.json_response(self._fwdbuilder_state())

    async def _handle_fwdbuilder_action(self, request: web.Request) -> web.Response:
        """Connect, cancel, disconnect, hide, show or open; only from the panel itself."""
        # JSON plus the origin check keeps other local pages from driving this.
        if request.headers.get("Origin") != self.url.rstrip("/"):
            raise web.HTTPForbidden(text="Requests must come from Agent Sidebar")
        if request.content_type != "application/json":
            raise web.HTTPUnsupportedMediaType()
        try:
            data = await request.json()
        except ValueError as error:
            raise web.HTTPBadRequest(text="Invalid JSON") from error
        action = data.get("action") if isinstance(data, dict) else None
        connection = self.fwdbuilder
        if action == "open-url":
            if not await connection.open_url(data.get("url")):
                raise web.HTTPBadRequest(text="Only fwdbuilder and claude.ai links open")
            return web.json_response(self._fwdbuilder_state())
        actions: dict[str, Callable[[], Coroutine[Any, Any, None]]] = {
            "connect": connection.connect,
            "cancel": connection.cancel,
            "disconnect": connection.disconnect,
            "dismiss-notice": connection.dismiss_notice,
            "hide": lambda: connection.set_hidden(True),
            "show": lambda: connection.set_hidden(False),
            "open": connection.open_home,
            "restart-notice-seen": connection.restart_notice_seen,
        }
        if not isinstance(action, str) or action not in actions:
            raise web.HTTPBadRequest(text="Unknown action")
        await actions[action]()
        return web.json_response(self._fwdbuilder_state())

    async def _handle_diagnostics(self, request: web.Request) -> web.Response:
        """Local transport counts, without session names or terminal content."""
        sockets = sum(isinstance(client, web.WebSocketResponse) for client in self._sse_clients)
        now = time.monotonic()
        return web.json_response(
            {
                "service": "agentsidebar",
                "event_streams": len(self._sse_clients) - sockets,
                "websocket_panels": sockets,
                "scan_age_seconds": now - self._scan_cache[0] if self._scan_cache[0] else None,
                "scan_in_progress_seconds": (
                    now - self._scan_started_at if self._scan_started_at is not None else None
                ),
                "scan_error": self._scan_error,
                "monitors": dict(self._monitor_states),
                "panel_recoveries": self._panel_recoveries,
                "panels": [
                    {
                        "js_age_seconds": now - health["seen"],
                        "visible": health["visible"],
                        "data_age_ms": health["data_age_ms"],
                    }
                    for client, health in list(self._panel_health.items())
                    if client in self._sse_clients
                ],
            }
        )

    async def _handle_sessions(
        self, request: web.Request | None, *, force: bool = False
    ) -> web.Response:
        """Serve the latest scan; concurrent or rapid polls share one scan.

        Clicking a session row refetches immediately, so without this cache a
        burst of clicks runs a full iTerm/git/screen scan per click and the
        RPC pipe backs up. The cache holds the raw scan; SessionStateTracker
        runs per request on copies so acknowledged flags clear correctly.
        """
        # A newly opened panel can display the last complete snapshot without
        # joining a slow scan or waiting for new-window Toolbelt setup.
        if request is not None and request.query.get("cached") == "1" and self._scan_cache[0]:
            self._refresh_sessions_in_background()
            return self._sessions_response(request)

        async with self._scan_lock:
            timestamp, raw = self._scan_cache
            fresh = False
            if force or timestamp == 0.0 or time.monotonic() - timestamp > self._SCAN_CACHE_TTL:
                try:
                    self._scan_started_at = time.monotonic()
                    raw = await asyncio.wait_for(self._scan_sessions(), timeout=self._SCAN_TIMEOUT)
                except Exception as error:
                    failure = type(error).__name__
                    if self._scan_error != failure:
                        print(f"agentsidebar: session scan unavailable ({failure})")
                    self._scan_error = failure
                    self._session_state.invalidate_observations()
                    if timestamp == 0.0:
                        raise web.HTTPServiceUnavailable(text="Session scan unavailable") from error
                    # Serve the previous display state; retry on the next poll.
                else:
                    self._scan_error = None
                    timestamp = time.monotonic()
                    self._scan_cache = (timestamp, raw)
                    fresh = True
                finally:
                    self._scan_started_at = None
            response = self._sessions_response(request, fresh=fresh)
            if fresh:
                self._spawn_detached(self._broadcast_sse("sessions-changed"))
                self._refresh_sizes(raw)
            return response

    def _refresh_sessions_in_background(self) -> None:
        """At most one refresh; callers keep reading the completed snapshot."""
        if time.monotonic() - self._scan_cache[0] <= self._SCAN_CACHE_TTL:
            return
        if self._scan_lock.locked():
            return
        if self._scan_refresh_task is not None and not self._scan_refresh_task.done():
            return
        self._scan_refresh_task = asyncio.create_task(self._refresh_sessions())
        self._detached_tasks.add(self._scan_refresh_task)
        self._scan_refresh_task.add_done_callback(self._detached_done)

    async def _refresh_sessions(self, *, force: bool = False) -> None:
        await self._handle_sessions(None, force=force)

    def _sessions_response(
        self, request: web.Request | None, *, fresh: bool = False
    ) -> web.Response:
        """Decorate a completed snapshot without advancing cached observations."""
        timestamp, raw = self._scan_cache
        copies = [s.copy() for s in raw]
        waiting = self._apply_fwdbuilder(copies)
        self._apply_sizes(copies)
        self._apply_asleep(copies)
        self._apply_endings(copies)
        sessions = self._session_state.apply(copies, fresh=fresh, observed_at=timestamp)
        for row in sessions:
            # Shown as "needs OK"; the tracker saw it as running, so it never marks done.
            if row["id"] in waiting and row.get("agent_state") == "running":
                row["agent_state"] = "waiting"
        self._apply_sections(sessions)
        window_id = request.query.get("window", "") if request is not None else ""
        focused_id = self._focused_by_window.get(window_id)
        sidebar_items = self._sidebar_order()
        positions = {key: i for items in sidebar_items.values() for i, key in enumerate(items)}
        live_memberships = {}
        for row in sessions:
            row["focused"] = bool(window_id and row["id"] == focused_id)
            group = self._group_for_row(row)
            if group is not None:
                row["group"] = group
                live_memberships[row["id"]] = group["id"]
                if (group["root_repo"], group["id"]) in self._item_order:
                    row["group_position"] = positions[self._sidebar_key(row, None)]
            if (row.get("root_repo", ""), "") in self._item_order:
                row["sidebar_position"] = positions[self._sidebar_key(row, group)]
        if fresh:
            self._session_group_ids = live_memberships
            self._prune_groups()
            self._item_order = {
                scope: items for scope, items in sidebar_items.items() if scope in self._item_order
            }
        # Cached rows can predate a new window. Their absence is not evidence
        # that its confirmed binding is invalid; use the native window snapshot.
        owner = "unknown"
        if window_id and self._window_ids is not None:
            owner = "present" if window_id in self._window_ids else "missing"
        return web.json_response(
            sessions,
            headers={
                "X-Agents-Window": owner,
                "X-Agents-Stale": "1"
                if (self._scan_error or time.monotonic() - timestamp > self._STALE_AFTER)
                else "0",
                "Cache-Control": "no-store",
            },
        )

    async def _scan_sessions(self) -> list[SessionRow]:
        """Snapshot every session: variables, agent state, git, screen hints."""
        focus_epoch = self._focus_epoch
        iterm2_app = await iterm2.app.async_get_app(self.connection)
        if iterm2_app is None:
            raise RuntimeError("agentsidebar: session scan unavailable")
        self._index_layout(iterm2_app, preserve_focus=focus_epoch != self._focus_epoch)

        # A window opened after startup hides its toolbelt; open it once.
        # A window the user hides by hand stays marked and is not reopened.
        window_ids = {w.window_id for w in iterm2_app.terminal_windows}
        self._window_ids = window_ids
        self._toolbelt_ready_windows.intersection_update(window_ids)
        new_window_ids = window_ids - self._toolbelt_ready_windows
        if iterm2_app.current_terminal_window_id in new_window_ids:
            self._toolbelt_ready_windows.update(
                await self._ensure_toolbelts_visible(new_window_ids, activate_windows=False)
            )

        # Collect session PIDs for agent-session mapping. Fetching pid and
        # path per session serially costs two RPC round trips per session. The
        # gather is bounded by _scan_rpc_gate so a focus request can enter the
        # shared iTerm connection between small batches. The id map then lets
        # focus clicks and focus-change updates skip a full app snapshot.
        all_sessions = list(self._sessions_by_id.values())
        pids, paths = await asyncio.gather(
            asyncio.gather(*(self._scan_session_variable(s, "pid") for s in all_sessions)),
            asyncio.gather(*(self._scan_session_variable(s, "path") for s in all_sessions)),
        )
        session_map: dict[int, iterm2.session.Session] = {}
        session_paths: dict[int, str] = {}
        for session, pid, path in zip(all_sessions, pids, paths, strict=True):
            if isinstance(pid, int):
                session_map[pid] = session
                session_paths[pid] = path if isinstance(path, str) else ""

        # Native process reads and fallback subprocesses are blocking, so
        # keep detection off the event loop to let focus requests proceed.
        session_pids = set(session_map.keys())
        agents = await asyncio.to_thread(detect_agents, session_pids) if session_pids else []
        agent_by_session_pid: dict[int, AgentInfo] = {}
        for detected in agents:
            if detected.session_pid is not None:
                agent_by_session_pid[detected.session_pid] = detected

        # Focus events update these maps during the scan. Do not reapply the
        # earlier layout snapshot after variables and process reads finish.
        focused_ids = set(self._focused_by_window.values())

        # Resolve each directory once before rows share its cached Git info.
        git_paths = set(session_paths.values()) - {""}
        git_by_path = dict(
            zip(
                git_paths,
                await asyncio.gather(*(self._git_for(path) for path in git_paths)),
                strict=True,
            )
        )
        sessions_info = await asyncio.gather(
            *(
                self._session_row(
                    pid,
                    session,
                    session_paths[pid],
                    agent_by_session_pid.get(pid),
                    session.session_id in focused_ids,
                    git_by_path.get(session_paths[pid]),
                    self._session_window_ids.get(session.session_id, ""),
                )
                for pid, session in session_map.items()
            )
        )

        # Drop tracking state for sessions that closed and expired cache
        # entries; both dicts would otherwise grow for the process lifetime.
        live_session_ids = {session.session_id for session in session_map.values()}
        self._cursor_footer = {
            session_id: entry
            for session_id, entry in self._cursor_footer.items()
            if session_id in live_session_ids
        }
        now = time.monotonic()
        self._git_cache = {
            path: entry
            for path, entry in self._git_cache.items()
            if now - entry[0] < self._GIT_CACHE_TTL
        }

        # Rows keep pane order (window, tab, session) so a status change
        # never moves a card out from under the cursor.
        return sessions_info

    async def _scan_session_variable(self, session: iterm2.session.Session, name: str) -> object:
        """Read scan metadata without flooding iTerm's focus RPC queue."""
        async with self._scan_rpc_gate:
            if name == "pid":
                # Failed reads are different from a valid session with no PID.
                return await session.async_get_variable(name)
            return await _session_variable(session, name)

    async def _git_for(self, path: str) -> GitInfo | None:
        """Repo info for a path, cached briefly; sessions rarely move."""
        now = time.monotonic()
        cached = self._git_cache.get(path)
        if cached is not None and now - cached[0] < self._GIT_CACHE_TTL:
            return cached[1]
        task = self._git_tasks.get(path)
        if task is None:
            task = asyncio.create_task(asyncio.to_thread(get_git_info, path))
            self._git_tasks[path] = task
        try:
            info = await asyncio.shield(task)
        finally:
            if task.done():
                self._git_tasks.pop(path, None)
        self._git_cache[path] = (now, info)
        return info

    async def _session_row(
        self,
        pid: int,
        session: iterm2.session.Session,
        path: str,
        agent: AgentInfo | None,
        focused: bool,
        git: GitInfo | None,
        window_id: str = "",
    ) -> SessionRow:
        """Build one session's API row, upgrading idle agents via the screen."""
        agent_state = agent.state.value if agent else ""
        if agent is not None and agent.state in (AgentState.IDLE, AgentState.UNKNOWN):
            if agent.agent_type is AgentType.CURSOR:
                agent_state = await self._cursor_state_from_screen(session, agent_state)
            # shortcut: Claude screens confirm known turns; never-started turns need events.
            elif agent.agent_type is not AgentType.CLAUDE or self._session_state.was_running(
                session.session_id, agent.agent_type.value, agent.pid
            ):
                agent_state = await self._screen_hint_state(session, agent.agent_type, agent_state)

        return {
            "id": session.session_id,
            "window_id": window_id,
            "name": session.name or "",
            "path": path.replace(_HOME_DIR, "~") if path else "",
            "repo": git.repo if git else "",
            "branch": git.branch if git else "",
            "root_repo": git.root_repo.replace(_HOME_DIR, "~") if git else "",
            "repo_remote": git.remote if git else "",
            "agent_type": agent.agent_type.value if agent else "",
            "agent_pid": agent.pid if agent else 0,
            "agent_state": agent_state,
            "pid": pid,
            "focused": focused,
        }

    async def _handle_focus(self, request: web.Request) -> web.Response:
        """Queue a pane focus and clear its done mark without blocking the UI."""
        session_id = request.query.get("session", "")
        if not session_id:
            return web.Response(text="no session id", status=400)
        self._session_state.acknowledge(session_id)

        # iTerm serializes activation work internally. Letting every HTTP click
        # issue its own RPC makes fast cross-window clicks pile up and sometimes
        # complete out of order. One worker owns that RPC stream; while it is
        # busy, only the most recent requested destination matters.
        self._pending_focus_id = session_id
        if self._focus_worker_task is None or self._focus_worker_task.done():
            self._focus_worker_task = asyncio.create_task(self._drain_focus_requests())
        return web.Response(text="ok")

    async def _drain_focus_requests(self) -> None:
        """Activate the current target, coalescing queued clicks to the latest."""
        try:
            while self._pending_focus_id is not None:
                session_id = self._pending_focus_id
                self._pending_focus_id = None
                try:
                    await self._activate_session(session_id)
                except Exception:
                    # A pane can close between the click and activation. Keep
                    # draining so a newer click cannot be stranded behind it.
                    continue
        finally:
            self._focus_worker_task = None

    async def _activate_session(self, session_id: str) -> None:
        """Activate one session, using the cached object before a full lookup."""

        # Fast path: the session object from the last scan activates in a
        # single RPC — a fresh app snapshot costs hundreds of ms.
        session = self._sessions_by_id.get(session_id)
        if session is not None:
            try:
                await session.async_activate()
            except Exception:
                pass  # closed between scan and click; fall through to lookup
            else:
                if self._patch_focused_session(session_id, select_tab=True):
                    self._spawn_detached(self._broadcast_focus())
                return

        iterm2_app = await iterm2.app.async_get_app(self.connection)
        if iterm2_app is None:
            return
        self._index_layout(iterm2_app)

        for window in iterm2_app.terminal_windows:
            for tab in window.tabs:
                for session in tab.sessions:
                    if session.session_id == session_id:
                        await session.async_activate()
                        if self._patch_focused_session(session_id, select_tab=True):
                            self._spawn_detached(self._broadcast_focus())
                        return

    async def _handle_clear(self, request: web.Request) -> web.Response:
        """Mark done agents as read without focusing; one session, or all when omitted."""
        session_id = request.query.get("session", "")
        if session_id:
            self._session_state.acknowledge(session_id)
        else:
            self._session_state.acknowledge_all()
        return web.Response(text="ok")

    async def _handle_label(self, request: web.Request) -> web.Response:
        """Set or clear a session's custom label."""
        session_id = request.query.get("session", "")
        if not session_id:
            return web.Response(text="no session id", status=400)
        self._session_state.set_label(session_id, request.query.get("label", ""))
        return web.Response(text="ok")

    def _prune_groups(self) -> None:
        used = set(self._session_group_ids.values())
        self._groups = {key: group for key, group in self._groups.items() if key in used}

    def _group_for_row(self, row: SessionRow) -> SessionGroup | None:
        group = self._groups.get(self._session_group_ids.get(row["id"], ""))
        if group is not None and group["root_repo"] == row.get("root_repo", ""):
            return group
        return None

    @staticmethod
    def _sidebar_key(row: SessionRow, group: SessionGroup | None) -> str:
        return f"group:{group['id']}" if group else f"session:{row['id']}"

    def _sidebar_order(self) -> dict[tuple[str, str], list[str]]:
        """List the top-level items in each repo and the sessions inside each group."""
        items_by_scope: dict[tuple[str, str], dict[str, None]] = {}
        for row in self._scan_cache[1]:
            repo = row.get("root_repo", "")
            group = self._group_for_row(row)
            items_by_scope.setdefault((repo, ""), {})[self._sidebar_key(row, group)] = None
            if group is not None:
                members = items_by_scope.setdefault((repo, group["id"]), {})
                members[self._sidebar_key(row, None)] = None
        order = {}
        for scope, items in items_by_scope.items():
            saved = [key for key in self._item_order.get(scope, []) if key in items]
            order[scope] = list(dict.fromkeys([*saved, *items]))
        return order

    async def _close_group(self, group_id: str, confirmed: object) -> web.Response:
        if (
            not isinstance(confirmed, list)
            or not confirmed
            or not all(isinstance(session, str) for session in confirmed)
        ):
            raise web.HTTPBadRequest(text="Expected confirmed session IDs")
        if group_id:
            members = [
                row["id"]
                for row in self._scan_cache[1]
                if (group := self._group_for_row(row)) is not None and group["id"] == group_id
            ]
        else:
            members = list(dict.fromkeys(confirmed))
            if not set(members) <= {row["id"] for row in self._scan_cache[1]}:
                raise web.HTTPConflict(text="Selected sessions changed")
        if sorted(confirmed) != sorted(members):
            raise web.HTTPConflict(text="Group membership changed")
        if self._closing_sessions.intersection(members):
            raise web.HTTPConflict(text="Some sessions are already being closed")

        self._closing_sessions.update(members)
        try:
            result = await iterm2.rpc.async_close(  # type: ignore[no-untyped-call]
                self.connection, sessions=members, force=False
            )
            statuses = result.close_response.statuses
            if len(statuses) != len(members):
                raise web.HTTPBadGateway(text="iTerm2 did not confirm the close result")
            closed = sum(status == iterm2.api_pb2.CloseResponse.OK for status in statuses)
        finally:
            self._closing_sessions.difference_update(members)
        self._spawn_detached(self._refresh_sessions(force=True))
        return web.json_response({"closed": closed, "total": len(members)})

    async def _handle_group(self, request: web.Request) -> web.Response:
        """Edit repo-scoped groups of live session cards."""
        if request.content_type != "application/json":
            raise web.HTTPUnsupportedMediaType()
        try:
            data = await request.json()
        except ValueError as error:
            raise web.HTTPBadRequest(text="Invalid JSON") from error
        if not isinstance(data, dict):
            raise web.HTTPBadRequest(text="Expected an object")

        action = data.get("action")
        session_id = data.get("session", "")
        group_id = data.get("group", "")
        name = data.get("name", "")
        color = data.get("color", "")
        if not all(isinstance(value, str) for value in (action, session_id, group_id, name, color)):
            raise web.HTTPBadRequest(text="Expected text fields")
        name = name.strip()
        if action in ("create", "rename") and not 1 <= len(name) <= 40:
            raise web.HTTPBadRequest(text="Group names must be 1 to 40 characters")
        if action in ("create", "recolor") and not re.fullmatch(r"#[0-9a-f]{6}", color):
            raise web.HTTPBadRequest(text="Invalid group color")

        group = self._groups.get(group_id) if group_id else None
        if action == "close":
            if request.headers.get("Origin") != self.url.rstrip("/"):
                raise web.HTTPForbidden(text="Close requests must come from Agent Sidebar")
            return await self._close_group(group_id, data.get("sessions"))

        if action in ("create", "move"):
            ids = data.get("sessions", [session_id])
            if not isinstance(ids, list) or not ids or not all(isinstance(i, str) for i in ids):
                raise web.HTTPBadRequest(text="Expected session IDs")
            by_id = {r["id"]: r for r in self._scan_cache[1]}
            if not all(i in by_id for i in ids):
                raise web.HTTPNotFound(text="Session is no longer available")
            rows = [by_id[i] for i in ids]
            row = rows[0]
            repo = row.get("root_repo", "")
            if any(r.get("root_repo", "") != repo for r in rows):
                raise web.HTTPConflict(text="Sessions must share a repo")
            if action == "create":
                group_id = uuid4().hex
                scope = (repo, "")
                items = self._sidebar_order()[scope]
                anchor = self._sidebar_key(row, self._group_for_row(row))
                items.insert(items.index(anchor) + 1, f"group:{group_id}")
                self._item_order[scope] = items
                self._groups[group_id] = {
                    "id": group_id,
                    "root_repo": repo,
                    "name": name,
                    "color": color,
                }
            elif group_id and (group is None or group["root_repo"] != repo):
                raise web.HTTPConflict(text="That group is no longer in this repo")
            for moved in ids:
                if group_id:
                    self._session_group_ids[moved] = group_id
                else:
                    self._session_group_ids.pop(moved, None)
        elif action == "reorder":
            target, before = data.get("target"), data.get("before")
            if not isinstance(target, str) or not isinstance(before, bool):
                raise web.HTTPBadRequest(text="Expected a target item and a before flag")
            if not session_id and group is None:
                raise web.HTTPNotFound(text="Group is no longer available")
            source = f"session:{session_id}" if session_id else f"group:{group_id}"
            for scope, items in self._sidebar_order().items():
                if source in items and target in items:
                    if source != target:
                        items.remove(source)
                        items.insert(items.index(target) + (0 if before else 1), source)
                        self._item_order[scope] = items
                    break
            else:
                raise web.HTTPConflict(text="Items must be available in the same repo or group")
        elif action in ("rename", "recolor", "ungroup"):
            if group is None:
                raise web.HTTPNotFound(text="Group is no longer available")
            if action == "rename":
                group["name"] = name
            elif action == "recolor":
                group["color"] = color
            else:
                self._session_group_ids = {
                    session: key
                    for session, key in self._session_group_ids.items()
                    if key != group_id
                }
        else:
            raise web.HTTPBadRequest(text="Unknown group action")

        self._prune_groups()
        self._spawn_detached(self._broadcast_sse("sessions-changed"))
        return web.Response(status=204)

    async def _screen_text(self, session: iterm2.session.Session) -> str | None:
        """The session's visible screen as text, or None when the read fails."""
        async with self._scan_rpc_gate:
            try:
                screen = await session.async_get_screen_contents()
                # iTerm uses NULs for blank terminal cells.
                return "\n".join(
                    screen.line(index).string.replace("\0", " ")
                    for index in range(screen.number_of_lines)
                )
            except Exception:
                return None

    async def _composer_screen_text(self, session: iterm2.session.Session) -> str | None:
        """Like _screen_text, but Claude Code's dimmed suggestion on a prompt line is blanked,
        so a suggested message doesn't read as text the person typed."""
        async with self._scan_rpc_gate:
            try:
                screen = await session.async_get_screen_contents()
                lines = []
                for index in range(screen.number_of_lines):
                    line = screen.line(index)
                    text = line.string.replace("\0", " ")
                    if text.lstrip().startswith(restart.PROMPT_MARK):
                        cells = []
                        for x in range(len(text) + 1):
                            try:
                                cell = line.string_at(x)
                            except IndexError:
                                break
                            style = line.style_at(x)
                            cells.append((cell.replace("\0", " "), bool(style and style.faint)))
                        text = restart.typed_text(cells)
                    lines.append(text)
                return "\n".join(lines)
            except Exception:
                return None

    async def _screen_hint_state(
        self,
        session: iterm2.session.Session,
        agent_type: AgentType,
        agent_state: str,
    ) -> str:
        """Upgrade an idle session while its live-turn hint is on screen."""
        text = await self._screen_text(session)
        if text is None and agent_type in (
            AgentType.AGY,
            AgentType.CLAUDE,
            AgentType.CODEX,
            AgentType.QODERCN,
        ):
            return AgentState.UNKNOWN.value
        if text is not None and screen_shows_active_turn(agent_type, text):
            return AgentState.RUNNING.value
        return agent_state

    async def _cursor_state_from_screen(
        self, session: iterm2.session.Session, agent_state: str
    ) -> str:
        """Upgrade an idle Cursor session only while its footer is still moving."""
        text = await self._screen_text(session)
        if text is None:
            return agent_state
        signature = cursor_activity_signature(text)
        session_id = session.session_id
        now = time.monotonic()
        if signature is None:
            self._cursor_footer.pop(session_id, None)
            return agent_state
        previous = self._cursor_footer.get(session_id)
        if previous is None or previous[0] != signature:
            self._cursor_footer[session_id] = (signature, now)
            previous_signature = None
            age = 0.0
        else:
            previous_signature = previous[0]
            age = now - previous[1]
        if cursor_turn_is_live(signature, previous_signature, age):
            return AgentState.RUNNING.value
        return agent_state
