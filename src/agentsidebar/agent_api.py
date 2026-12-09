# Added for agentsidebar (madebyfwd), 2026-12-09: a key for agentclone to turn on Remote Control.
"""The key a local helper (agentclone) uses to ask for one thing: Remote Control.

Martin approved this on 2026-12-09, amending D-034: his own Slack reply
("rc 2"), read by agentclone from its direct messages with him, stands in for
the click on the RC button. The key allows nothing else: no other typing, no
Restart, Compact or Close.

At each start the monitor writes `~/.agentsidebar/agent.json` (folder 0700,
file 0600) with its local address and a new random key. Nothing is sent
anywhere: agentclone reads the file on this Mac and calls the monitor on
127.0.0.1.
"""

from __future__ import annotations

import hmac
import json
import os
import secrets
from pathlib import Path

AGENT_FILE = Path.home() / ".agentsidebar" / "agent.json"


def write_agent_file(url: str, path: Path | None = None) -> str:
    """Write a new key and the monitor's address; return the key."""
    path = path or AGENT_FILE
    token = secrets.token_urlsafe(32)
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    os.chmod(path.parent, 0o700)
    temporary = path.with_name(f".{path.name}.{os.getpid()}.tmp")
    descriptor = os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(descriptor, "w") as file:
        json.dump({"url": url.rstrip("/"), "token": token}, file)
    os.replace(temporary, path)
    os.chmod(path, 0o600)
    return token


def authorized(header: str | None, token: str | None) -> bool:
    """`Authorization: Bearer <key>`, compared in constant time."""
    if not token or not header or not header.startswith("Bearer "):
        return False
    return hmac.compare_digest(header[len("Bearer ") :].encode(), token.encode())
