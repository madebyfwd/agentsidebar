# Added for agentsidebar (madebyfwd), 2026-12-02: the "tabs won't come back" check.
from __future__ import annotations

import stat
from pathlib import Path

import pytest
from aiohttp import web
from aiohttp.test_utils import make_mocked_request

from agentsidebar import restoration
from agentsidebar.server import AgentMonitorServer


def reader(values: dict[tuple[str, str], str]) -> restoration.Reader:
    return lambda domain, key: values.get((domain, key))


ITERM = restoration.ITERM_DOMAIN


def test_macos_default_closes_windows() -> None:
    # Nothing set: macOS's "Close windows when quitting an application" is on.
    comes_back, reason, fix = restoration.tabs_come_back(reader({}))
    assert not comes_back and fix == "macos" and "macOS" in reason
    assert (
        restoration.tabs_come_back(reader({("-g", "NSQuitAlwaysKeepsWindows"): "0"}))[2] == "macos"
    )


def test_unticked_box_brings_tabs_back() -> None:
    assert restoration.tabs_come_back(reader({("-g", "NSQuitAlwaysKeepsWindows"): "1"})) == (
        True,
        "",
        "",
    )


def test_iterm_setting_wins_over_the_global_one() -> None:
    values = {("-g", "NSQuitAlwaysKeepsWindows"): "0", (ITERM, "NSQuitAlwaysKeepsWindows"): "1"}
    assert restoration.tabs_come_back(reader(values))[0]
    values = {("-g", "NSQuitAlwaysKeepsWindows"): "1", (ITERM, "NSQuitAlwaysKeepsWindows"): "0"}
    assert not restoration.tabs_come_back(reader(values))[0]


@pytest.mark.parametrize("key", ["OpenArrangementAtStartup", "OpenNoWindowsAtStartup"])
def test_iterm_startup_policy_stops_restoration(key: str) -> None:
    values = {("-g", "NSQuitAlwaysKeepsWindows"): "1", (ITERM, key): "1"}
    comes_back, _, fix = restoration.tabs_come_back(reader(values))
    assert not comes_back and fix == "iterm"
    values[(ITERM, key)] = "0"
    assert restoration.tabs_come_back(reader(values))[0]


def test_hidden_is_remembered_privately(tmp_path: Path) -> None:
    path = tmp_path / "agentsidebar" / "panel.json"
    assert not restoration.load_hidden(path)
    restoration.save_hidden(path)
    assert restoration.load_hidden(path)
    assert stat.S_IMODE(path.stat().st_mode) == 0o600
    assert stat.S_IMODE(path.parent.stat().st_mode) == 0o700


async def test_actions_only_from_the_panel() -> None:
    server = AgentMonitorServer(connection=None)  # type: ignore[arg-type]
    request = make_mocked_request(
        "POST", "/api/restoration", headers={"Origin": "https://x.example"}
    )
    with pytest.raises(web.HTTPForbidden):
        await server._handle_restoration_action(request)
    await server.fwdbuilder.close()
