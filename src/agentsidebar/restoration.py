# Added for agentsidebar (madebyfwd), 2026-12-02: the "tabs won't come back" check.
# Changed 2026-12-21: saving one setting keeps the others.
"""Whether iTerm2 will reopen its tabs after it quits. Read-only.

iTerm2's default "Window restoration policy" follows macOS's "Close windows
when quitting an application" (System Settings > Desktop & Dock), which is on
by default: then every tab is lost when iTerm2 quits or updates. This module
only reads the settings, as `defaults read` shows them; it never changes one.
"""

from __future__ import annotations

import contextlib
import json
import os
import subprocess
from collections.abc import Callable
from pathlib import Path

ITERM_DOMAIN = "com.googlecode.iterm2"
# What iTerm2's own warning opens: System Settings > Desktop & Dock.
DESKTOP_AND_DOCK = "/System/Library/PreferencePanes/Dock.prefPane"

Reader = Callable[[str, str], str | None]


def read_default(domain: str, key: str) -> str | None:
    """`defaults read <domain> <key>`, or None when the key isn't set."""
    try:
        result = subprocess.run(
            ["/usr/bin/defaults", "read", domain, key],
            capture_output=True,
            text=True,
            timeout=5,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired):
        return None
    return result.stdout.strip() if result.returncode == 0 else None


def tabs_come_back(read: Reader = read_default) -> tuple[bool, str, str]:
    """(comes back, why not, where to fix it: "iterm", "macos" or "")."""
    if read(ITERM_DOMAIN, "OpenArrangementAtStartup") == "1":
        return False, "iTerm2 opens a saved window arrangement at startup instead.", "iterm"
    if read(ITERM_DOMAIN, "OpenNoWindowsAtStartup") == "1":
        return False, "iTerm2 is set to open no windows at startup.", "iterm"
    # A setting for iTerm2 alone wins over the one for all apps. (iTerm2's own
    # NoSyncIgnoreSystemWindowRestoration is internal bookkeeping, not a choice.)
    keeps = read(ITERM_DOMAIN, "NSQuitAlwaysKeepsWindows")
    if keeps is None:
        keeps = read("-g", "NSQuitAlwaysKeepsWindows")
    if keeps != "1":
        return False, "macOS closes windows when an app quits.", "macos"
    return True, "", ""


def settings_path() -> Path:
    return Path.home() / ".config" / "agentsidebar" / "panel.json"


def load_hidden(path: Path) -> bool:
    try:
        data = json.loads(path.read_text())
    except (OSError, ValueError):
        return False
    return isinstance(data, dict) and data.get("restoreNoteHidden") is True


def save_json(path: Path, data: object) -> None:
    """Write a private settings file (0600 in a 0700 folder), atomically."""
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    temporary = path.with_suffix(".tmp")
    descriptor = os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(descriptor, "w") as file:
        json.dump(data, file)
    os.replace(temporary, path)
    with contextlib.suppress(OSError):
        os.chmod(path, 0o600)


def save_setting(path: Path, key: str, value: object) -> None:
    """Change one setting in panel.json and keep the others."""
    try:
        data = json.loads(path.read_text())
    except (OSError, ValueError):
        data = {}
    if not isinstance(data, dict):
        data = {}
    data[key] = value
    save_json(path, data)


def save_hidden(path: Path) -> None:
    """Remember "Don't show again"."""
    save_setting(path, "restoreNoteHidden", True)
