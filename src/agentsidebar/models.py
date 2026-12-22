# Changed for agentsidebar (madebyfwd), 2026-12-02: renamed from iterm-agents to agentsidebar;
# added fwdbuilder's details to SessionRow; 2026-12-07: session size, asleep;
# 2026-12-21: what each session ends on, and linked sessions.
"""Shared agent, process, Git, and session payload types.

This module has no OS or iTerm2 dependencies so signal parsers and display
state can use the same vocabulary without importing the detector.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
from typing import Any, TypedDict


class AgentType(Enum):
    """The coding agents this monitor recognizes."""

    AGY = "agy"
    CLAUDE = "claude"
    CODEX = "codex"
    CURSOR = "cursor"
    DEVIN = "devin"
    KIMI = "kimi"
    QODERCN = "qodercn"


class AgentState(Enum):
    """Whether an agent is mid-turn, waiting, or could not be observed."""

    RUNNING = "running"
    IDLE = "idle"
    UNKNOWN = "unknown"


@dataclass
class ProcessInfo:
    """A process row: pid, parent pid, and command line or fallback name."""

    pid: int
    ppid: int
    command: str


@dataclass
class AgentInfo:
    """A detected agent process and the iTerm2 session shell it belongs to."""

    agent_type: AgentType
    state: AgentState
    pid: int
    session_pid: int | None = None


@dataclass
class GitInfo:
    """Repo display info: name, checked-out branch, and main repo path."""

    repo: str
    branch: str
    root_repo: str
    remote: str = ""  # the origin remote, as configured; never leaves the Mac


class _SessionMetadata(TypedDict):
    id: str
    window_id: str
    name: str
    path: str
    repo: str
    branch: str
    root_repo: str
    agent_type: str
    agent_pid: int
    agent_state: str
    pid: int
    focused: bool


class SessionGroup(TypedDict):
    id: str
    root_repo: str
    name: str
    color: str


class SessionRow(_SessionMetadata, total=False):
    """JSON row shared by scans, display-state tracking, and the panel.

    Scans fill the metadata fields. SessionStateTracker adds the optional
    display fields to a copy; it may replace agent_state with awaiting_user.
    Path fields are abbreviated for display rather than filesystem access.
    """

    label: str
    awaiting_user: bool
    group: SessionGroup
    sidebar_position: int
    group_position: int
    # fwdbuilder's details for a Claude Code pane it knows (docs/connect-design.md).
    fwd: dict[str, Any]
    # The repo's origin remote, kept in the monitor to match fwdbuilder apps.
    repo_remote: str
    # The panel section: a fwdbuilder app, else the repo (docs/connect-design.md).
    section: dict[str, Any]
    # A Claude Code pane's context size, model and replies, from its transcript.
    size: dict[str, Any]
    # Waiting for you longer than asleepHours: hours, and what closing would leave.
    asleep: dict[str, Any]
    # What it ends on: its question, suggested answers and steps (ending.py).
    ending: dict[str, Any]
    # Panes this one sent work to, and the pane that asked it (agentclone's links.json).
    sent_to: list[str]
    asked_by: str
