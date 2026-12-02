<!-- Changed for agentsidebar (madebyfwd), 2026-12-02: renamed from iterm-agents to agentsidebar. -->

# Applying changes to the running panel

After editing `src/agentsidebar/`, the Agent Sidebar panel keeps running the old code until the monitor is reinstalled and restarted. Do both yourself; the user does not need to quit iTerm2.

1. Run the tests: `uv run pytest -q`
2. Reinstall from this checkout: `bash install.sh --source .` (installs to `~/.local/share/agentsidebar`; keeps the existing AutoLaunch wrapper)
3. Restart the monitor:
   ```
   pkill -f 'bin/agentsidebar$'
   nohup ~/.local/share/agentsidebar/venv/bin/agentsidebar >/tmp/agentsidebar.log 2>&1 &
   ```
   Check with `ps -axo pid,command | grep '[a]gentsidebar'`. The old process may run from the repo's `.venv` instead of the installed copy; the `pkill` pattern covers both.
