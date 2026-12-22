<!-- Changed for agentsidebar (madebyfwd), 2026-12-02: renamed from iterm-agents to agentsidebar;
     added the fwdbuilder sections; now the only README (the Chinese one was dropped);
     new screenshots with made-up sessions; "your turn" wording;
     2026-12-03: turning on Remote Control from a card;
     2026-12-07: "update the plugin first"; session size, model and Compact; asleep
     sessions; 2026-12-08: "updated · fwdbuilder will catch up"; a link to subscribe to the
     madebyfwd newsletter; 2026-12-09: Remote Control from a Slack reply (agentclone); a link to
     the website at madebyfwd.com/agentsidebar; made for Claude Code, the other agents "also detected";
     2026-12-21: the macOS style, needs-you-first order, answers, what's left and Ask, linked sessions. -->

# agentsidebar

An iTerm2 toolbelt panel that watches your terminal sessions and shows your
Claude Code sessions: which turn is still working and which just finished, then
click through to that pane. It also detects Codex, Cursor Agent, Devin, Kimi
Code, Qoder CN, and Antigravity CLI.

**Website: [madebyfwd.com/agentsidebar](https://madebyfwd.com/agentsidebar/)**, a quick tour with the
three install steps.

Based on [iterm-agents](https://github.com/faithk7/iterm-agents) by faithk7
(GPL-2.0); see [Acknowledgements](#acknowledgements) and [NOTICE](NOTICE).

![The full iTerm2 window with terminal panes and the Agent Sidebar toolbelt on the right](docs/iterm-window.png)

> **📬 Get new features as they ship.** Agent Sidebar is made by
> [madebyfwd](https://madebyfwd.com). Our free Weekly Build Notes say what we
> shipped each week, including new Agent Sidebar releases.
> [Subscribe at madebyfwd.com](https://madebyfwd.com/#signup), it's free.

## Supported agents

Agent Sidebar is made for **Claude Code**, and its extras (session size and model,
Compact, asleep sessions, Restart, Remote Control, fwdbuilder) are for Claude Code
only. The other agents' detection comes from iterm-agents and hasn't been tried
with Agent Sidebar yet.

| Agent        | Detected process                                     |
| ------------ | ---------------------------------------------------- |
| Claude Code  | `claude`, native `claude/versions/<version>`, or Node on `@anthropic-ai/claude-code/cli.js` |
| Codex        | `codex`                                              |
| Cursor Agent | `cursor-agent` (or `node`/`agent` on its `index.js`) |
| Devin CLI    | `devin`                                              |
| Kimi Code    | `kimi` / `kimi-code`                                 |
| Qoder CN CLI | `qodercn` / `qoderclicn`                             |
| Antigravity CLI | `agy`                                             |

## What you get

- **Multiple windows** — an Agent Sidebar panel in every iTerm2 window.
- **Live status** — `running` (working), or `your turn` (waiting for you). A filled
  dot (●) means it finished and you haven't looked yet; an empty dot (○) means you have.
- **Repo grouping** — worktrees share their main repo's section. Create named, colored groups inside it.
- **Click to jump** — focus a session's terminal pane.
- **Search** — find sessions by name, repo, group, branch, or agent.
- **Works with [fwdbuilder](https://fwdbuilder.com)** — optional: group sessions
  by app and see fwdbuilder's status. See [Optional: connect to fwdbuilder](#optional-connect-to-fwdbuilder).

Everything stays on your Mac. The monitor reads local processes, git
repositories, and the visible text of your iTerm2 sessions; it serves the panel
only on `127.0.0.1` and sends nothing over the network. Connecting to
fwdbuilder is optional and only downloads (see below).

## Requirements

- **macOS with [iTerm2](https://iterm2.com/)**, open while the monitor runs.
- iTerm2's **Python API** and **Shell Integration** enabled
  ([steps below](#set-up-iterm2)).
- **Git** for repo information and manual cloning. If `git --version` fails,
  run `xcode-select --install`, finish Apple's Command Line Tools installation,
  then retry.
- Python ≥ 3.10. The quick installer sets up Python and
  **[uv](https://docs.astral.sh/uv/getting-started/installation/)** for you.
- At least one supported agent CLI, installed and signed in separately.
  agentsidebar monitors your existing CLIs; it does not install or launch them.

## Quick start

Set up iTerm2, run the installer, and reopen iTerm2 to get started.

### Set up iTerm2

Open iTerm2. If you have not installed it yet, download it from
[iterm2.com](https://iterm2.com/) and move it into **Applications**.

1. **Enable the Python API** — press `Cmd+,`, open **General → Magic**, and
   tick **Enable Python API**. Restart iTerm2 if it asks.
2. **Enable Shell Integration** — choose **iTerm2 → Install Shell
   Integration**, follow the prompts, and open a new tab with `Cmd+T`. It
   lets the panel show repo and branch information. See
   [iTerm2's Shell Integration guide](https://iterm2.com/documentation-shell-integration.html).

### Install

Paste this command into an iTerm2 tab:

```bash
curl -fsSL https://raw.githubusercontent.com/madebyfwd/agentsidebar/main/install.sh | bash
```

The [installer](install.sh) sets up uv, Python, dependencies, and automatic
startup with iTerm2. It installs under
`~/.local/share/agentsidebar` and requires no Homebrew or `sudo`. It installs the latest
release; add `--main` (`... | bash -s -- --main`) for the newest code.

### Start using it

1. When installation finishes, press `Cmd+Q` to quit iTerm2, then reopen it.
2. The **Agent Sidebar** panel should appear on the right. If it is hidden, choose
   **View → Show Toolbelt**.
   iTerm2's own **Profiles** tool also shows there by default. To give the
   sidebar the whole toolbelt, open the **Toolbelt** menu in the menu bar and
   untick **Profiles**. Drag the toolbelt's left edge to resize it.
3. In a terminal, enter your project and run an installed agent such as
   `claude` or `codex`. Its session status appears in the panel; click to jump
   to its pane.

## Installation options

### Manual startup and updates

To start the installed monitor manually:

```bash
"$HOME/.local/share/agentsidebar/venv/bin/agentsidebar"
```

Rerun the installer command to update, then restart the monitor to load the
new version. Keep its installation folder in place for AutoLaunch to work.

If you already have a checkout, you can install your local version with:

```bash
bash install.sh --source .
```

Use `--no-autolaunch` for manual startup only. If an existing wrapper differs,
the installer will stop rather than overwrite it; use `--force-autolaunch`
when you intend to replace it. For example:

```bash
bash install.sh --source . --no-autolaunch
bash install.sh --source . --force-autolaunch
```

Run `bash install.sh --help` for all options, including a custom install folder.

### Manual setup with uv

Finish [Set up iTerm2](#set-up-iterm2) first. Keep the checkout in a location
you plan to keep if you want automatic startup later. Run the terminal commands
below inside iTerm2.

1. **Install uv** if you do not already have it. With Homebrew:

   ```bash
   brew install uv
   ```

   Without Homebrew, follow the
   [uv installation guide](https://docs.astral.sh/uv/getting-started/installation/).

2. **Clone, install, and start the monitor:**

   ```bash
   git clone https://github.com/madebyfwd/agentsidebar.git
   cd agentsidebar
   uv sync
   uv run agentsidebar
   ```

   Keep this command running in its tab or pane. Press `Ctrl+C` there to stop
   the monitor. To start it again, run `uv run agentsidebar` from the checkout.

The **Agent Sidebar** panel opens in each window's toolbelt. If it is hidden, use
**View → Show Toolbelt**.

## Check that it works

1. If you started the monitor in a terminal, it should print something like:

   ```text
   agentsidebar: running (http://127.0.0.1:50123/)
   agentsidebar: Ctrl+C to stop
   ```

   The port is chosen automatically and may differ from this example. With
   automatic startup there is no terminal to watch: the **Agent Sidebar** panel
   appearing is the check, and `pgrep -fl agentsidebar` lists the running
   monitor.

2. Press `Cmd+T` to open another tab, change into a git repository, and launch
   a supported CLI you already use, such as `claude` or `codex`.

3. Find that session in **Agent Sidebar**. You should see its agent badge and, with
   Shell Integration active, its repo/branch information.

4. Submit a prompt and watch the status change to **running**, then **● your
   turn** when the monitor observes the turn ending. Click its row to focus that
   pane; the dot turns empty (○). Detection depends on the signals described below.

## Automatic startup

The macOS installer sets up AutoLaunch by default. The commands below are for
manual installations; installer users can replace `uv run agentsidebar` with
`"$HOME/.local/share/agentsidebar/venv/bin/agentsidebar"`.

After checking that manual startup works, press `Ctrl+C` in the monitor's
terminal, then install the AutoLaunch wrapper from the checkout:

```bash
uv run agentsidebar --install-autolaunch
```

Then quit and reopen iTerm2. You can now use the panel without keeping a
dedicated monitor tab open.

The wrapper is written to
`~/Library/Application Support/iTerm2/Scripts/AutoLaunch/agentsidebar.py`,
separate from it2ag's autolaunch script. Only one monitor instance runs at a
time; starting another prints `agentsidebar: already running` and exits.

Manual uv installations record the checkout's absolute path; keep the checkout
and `.venv` in place. The installer records the installed executable's absolute
path; keep its installation folder in place. If you move a manual checkout,
recreate its virtual environment at the new location and reinstall the wrapper with:

```bash
uv run agentsidebar --install-autolaunch --force
```

Use `--force` only when you intend to replace the existing wrapper. The same
command updates an older wrapper to use the current installation.

### Disable automatic startup

Remove this project's wrapper:

```bash
rm "$HOME/Library/Application Support/iTerm2/Scripts/AutoLaunch/agentsidebar.py"
```

Removing it prevents future automatic launches; it does not stop an already
running monitor. Quit and reopen iTerm2 after removing it. You can still start
the monitor manually with the command under
[Installation options](#installation-options).

## Uninstall

Remove the AutoLaunch wrapper as shown above, stop the monitor, then delete the
installation:

```bash
pkill -f 'bin/agentsidebar'
rm -rf "$HOME/.local/share/agentsidebar"
```

Use your own folder if you installed with `--install-dir`; for a manual setup,
delete the checkout instead. uv may also keep a downloaded Python and a cache
under `~/.local/share/uv` and `~/.cache/uv`; remove those only if nothing else
uses uv.

## Usage

- **your turn** means the agent stopped and is waiting for you, not that the task
  succeeded. A filled dot (●) means you haven't looked yet; clicking the session
  empties it (○).
- Right-click a session to add a label or mark it read. Labels disappear when
  the session or monitor exits.
- Drag a session card or group header to reorder it within its repo or group.
  You can also right-click it and choose **Move up** or **Move down**.
- Choose **Add to group…** from a session's menu or drop its card onto a group's
  center to join it. Drop a loose card near the top or bottom of a group header
  to place it beside the group. Drop a grouped card onto the repo header to
  ungroup it.
- A new group starts at its session card's position. Click its name to collapse
  it. Right-click the group header to rename, recolor, or ungroup it.
- Claude Code cards show the session's model (**opus**, **sonnet**) and a small
  ring for how big the conversation is. Every reply sends the whole
  conversation again, so big ones use your Claude limits fastest. Under 150k
  tokens the ring is grey; from 150k it turns amber and shows the size; from
  250k it turns coral, the card gets a **Compact** button, and the header counts
  it as a big session. Agent Sidebar reads this from Claude Code's own files on
  your Mac (`~/.claude/sessions` and the session's transcript); nothing is
  sent. To change the limits, put `"bigSessionTokens": 150000` and
  `"compactSessionTokens": 250000` in `~/.config/agentsidebar/panel.json`.
- A Claude Code session that has waited for you for more than a day is
  **asleep**. Its card says how long, and whether closing it would leave
  anything behind: **nothing left**, or commits not pushed, files not
  committed, a command still running (like a dev server), or Remote Control
  on. When several sessions share a folder, each session's transcript tells
  which commits and edited files are its own; the rest show in grey as "in
  this folder" and don't stop it from closing. The header shows "N asleep ·
  Close M…": the link closes only the ones
  with nothing left, after you confirm. Close any other asleep session from its
  right-click menu. The conversation stays on your Mac; `claude --resume`
  brings it back. Change the limit with `"asleepHours": 24` in
  `~/.config/agentsidebar/panel.json`.
- **Two styles.** The switch at the bottom of the panel picks **Terminal** (the
  cards above, always dark) or **macOS**, which looks like a Mac app and follows
  the Mac's light or dark mode. Every window shows the one you pick; it's kept
  as `"style"` in `~/.config/agentsidebar/panel.json`.
- **What needs you comes first.** In the Terminal style, repos with a session
  that needs you come first, and so do those sessions inside each repo. The
  macOS style lists sessions under **Needs you**, **Working** and **Asleep or
  finished**. While the pointer is over the panel the order holds still, so a
  session never moves out from under a click.
- **Answer from the panel (macOS style).** A Claude Code session that ends on a
  question shows it in a box, with the answers Claude suggests as buttons.
  They come from a last line Claude can add when it needs you, such as
  `» Quick yes: Yes, push it · Know: Pushing to main puts it live.` (or
  `Pick one:` and `Needs reading:`, with `|` between answers). A rule in your
  own `~/.claude/CLAUDE.md` asks Claude to write it. Without the line, a plain
  "Should I…?" gets a **Yes** button. The terminal icon opens the tab. A
  permission prompt or a menu is answered in the tab.
- **What's left in an asleep session (macOS style).** Its box says **Safe to
  close**, **Left in this session** or **Left for you**, with the list: files
  not committed, commits not pushed, a question it asked that you didn't
  answer, and its `Only you:` steps. **Ask · 220k** asks the session itself
  what's left and shows its answer in the box. Every message makes Claude
  re-read the whole conversation, so for a big session the panel says how big
  first and asks before sending.
- **Linked sessions (optional).** When one session's text was pasted into
  another, the first shows where its work went, indented under it, and the
  second says "asked by". The links come from a file that names them, such as
  agentclone's `links.json`: set `"linksFile": "~/path/to/links.json"` in
  `~/.config/agentsidebar/panel.json`.
- **Today's apps.** Under the header, a tile for each app or repo with a
  session that worked or ended today; a dot marks one that needs you. Click a
  tile to see only its sessions, and click it again to see them all. For an app
  in fwdbuilder, right-click its tile to open what's next or its roadmap there.
  Tiles show
  a letter, or a logo when `"logosFolder": "~/path/to/logos"` in `panel.json`
  names a folder of SVG files named like the apps (`my-app.svg`).
- **Close group…** closes the group's terminal sessions after you confirm.
  Choose **Ungroup sessions** to dissolve the group and keep the sessions open.
- `Cmd`-, `Ctrl`-, or `Shift`-click cards to select several, and `Esc`
  to clear. Right-click a selected card to add the selection to a group (same repo only),
  remove it from groups, or close it after you confirm.
- Groups and custom order are shared by open panels while the monitor runs.
  A group disappears when its last member leaves.
- `Cmd+Shift+M` opens the toolbelt in the current window and focuses search.

With the panel focused, use `↑` / `↓` to select a session and `Enter` to jump
to its pane. `Shift+F10` opens the action menu for the selected session or
focused group header. `Escape` closes a menu or returns to search.

## Optional: connect to fwdbuilder

agentsidebar works fully on its own. If you use [fwdbuilder](https://fwdbuilder.com),
you can connect the sidebar to it to:

- group sessions by app, using the apps in your fwdbuilder space;
- show fwdbuilder's status for Claude Code sessions: waiting for your OK, your
  turn, what it's working on, its roadmap item, and Remote Control on or off
  (this needs the fwdbuilder plugin in Claude Code); click a struck-through
  RC to turn Remote Control on;
- open an app's page on fwdbuilder.com from its heading.
- name each Claude Code tab after its session (unless you renamed it with
  `/rename`); the tab gets its usual name back when Claude exits.
- sort like fwdbuilder (⇅): apps in fwdbuilder's order, and in each app the
  sessions waiting for your OK first, then the latest. Nothing moves on its own
  after that; right-click an app heading to move it.
- see your sessions elsewhere (other terminals, the cloud, another Mac) in one
  line at the bottom.

<img src="docs/agents-panel.png" width="245" alt="The Agent Sidebar panel connected to fwdbuilder, with sessions grouped by app">

To connect, click **Connect to fwdbuilder** at the bottom of the panel. A
fwdbuilder page opens in your browser so you can approve this Mac. The sidebar
gets its own read-only key: it can read your apps and sessions but cannot change
anything. It is listed with your connected Macs in fwdbuilder's settings, where
you can disconnect it. Don't use fwdbuilder? Hide the link from the panel.

The sidebar only downloads from fwdbuilder. Screen text, processes, and
transcripts never leave your Mac.

### What Agent Sidebar types into your terminal

When you click an answer, **Ask it to commit and push** or **Ask** in the
macOS style, it types that one line into the session's tab and presses Return.
**Ask** types: "Before I close this session: is anything left? …", asking
Claude to end with `» Nothing left` or `» Left: …`. Before typing it checks
that Claude Code waits at an empty message box and, for an answer, that the
session still ends on the same message. It reads the box back before pressing
Return; if a message was half typed there, it takes its own text out and
sends nothing.

The rest happens only when you connect fwdbuilder, and only when you click **Restart session**
(in a card's right-click menu), the "update" mark on a card, or **Restart N
sessions for the update**. It then types exactly two lines into that tab:

```
/exit
claude --resume <the session's id>
```

A restart only picks up a newer fwdbuilder plugin if this Mac has one. When
a session already runs the plugin installed here, its card says **update the
plugin first** instead, and the bottom of the panel shows the two update
commands with Copy buttons. The sidebar learns the installed version from
Claude Code's `~/.claude/plugins/installed_plugins.json`, read on your Mac
only.

fwdbuilder only learns a session's plugin version when the session reports, so
it can miss a restart for a while. When Claude in a tab started after the plugin
on this Mac was updated, the card says **updated · fwdbuilder will catch up**
instead of offering Restart again. It clears the next time that session sends a
message.

Before typing, it checks the tab at that moment: Claude Code must be waiting
at an empty message box. If it's working, a question is open, or you've
typed something, nothing is typed and the panel says why. It also checks
that the session's transcript belongs to the folder Claude runs in, since
`claude --resume` only finds a session from that folder. The second line is
typed only once Claude has exited and your shell is back in that same folder;
if that doesn't happen within 15 seconds, nothing more is typed. If Claude asks
what to do with tasks still running (such as a dev server), the sidebar never
answers for you: it asks you to answer in the tab and waits up to 2 minutes.
Choosing "Stay" ends the restart.
Nothing from fwdbuilder can make the sidebar type, and the first restart shows
you the exact text before it types.

**Turning on Remote Control.** When fwdbuilder shows Remote Control as off, the
card shows a struck-through **RC**. Clicking it, on your turn only, types one
line into that tab:

```
/remote-control
```

The same checks apply first: Claude Code must be waiting at an empty message
box. The panel then reads Claude's answer and tells you whether Remote Control
is on; the card's RC links to the session on claude.ai right away, even
before fwdbuilder notices. If Claude replies with a message instead (for example, that Remote
Control needs a claude.ai subscription), the panel shows it. If Claude asks
a question, you answer it in the tab. If Remote Control turns out to be on
already, Claude shows its menu; the sidebar presses Esc to close it, which
changes nothing.

**From a Slack reply (with agentclone).** If you use agentclone, replying
"rc 2" to its Slack ping turns on Remote Control in session 2, with the same
checks as the click. At each start the sidebar writes a private key to
`~/.agentsidebar/agent.json` (only your user can read it); agentclone shows
that key to ask, on this Mac only. The key can turn on Remote Control and
nothing else, and web pages can't use it.

**Compacting a big session.** Clicking **Compact** on a card (or **Compact
session** in its right-click menu) types one line into that tab, on your turn
only and at an empty message box:

```
/compact
```

This one works without fwdbuilder too. While Claude is working, the button is
greyed out ("after it finishes").

**Closing an asleep session.** After you confirm, it types `/exit` (as Restart
does, with the same checks first), waits for Claude to quit, then closes the
tab. "Close M…" in the header also re-checks, at that moment, that nothing is
left in each session, and skips any that changed.

## Troubleshooting

**The panel is blank after updating iTerm2.** iTerm2 may ask to install its
Python runtime again. Accept, and wait for it to finish: the panel appears
once it's done.

**Tabs are gone after iTerm2 quits or updates.** By default iTerm2 follows
macOS's "Close windows when quitting an application" (System Settings >
Desktop & Dock), which is on by default. Untick it, and in iTerm2 Settings >
General > Startup keep "Use System Window Restoration Setting". The panel shows
a note while this would lose your tabs; it only reads the settings, never
changes them.

If the Agent Sidebar panel is blank or frozen while the monitor is running, rebuild
its panels without restarting your terminal sessions:

```bash
uv run agentsidebar --reload-panel
```

For installer users, use
`"$HOME/.local/share/agentsidebar/venv/bin/agentsidebar" --reload-panel`.
This resets panel searches and collapse state, while keeping the monitor's
groups, labels, and completion marks. The monitor must have started with this version
for the recovery command to discover its address.

Requests have an eight-second deadline and failed refreshes retry with backoff.
The panel keeps its last good cards and shows **Updates paused** when data is
stale. A lightweight JavaScript health check runs every 15 seconds; a confirmed
visible, active panel that stops acknowledging it can be rebuilt after 60
seconds, with a five-minute cooldown. Hidden panels, active searches/edits, and
sleep/wake grace periods suppress automatic recovery. JavaScript health cannot
detect every GPU rendering failure; use `--reload-panel` if the sidebar remains
blank. Local `/api/diagnostics` reports scan freshness, monitor state, and panel
responsiveness without terminal text.

| Symptom | What to check |
| --- | --- |
| Panel missing or failing to load | Press `Cmd+Shift+M`; if it still fails, check the [Python API settings](#set-up-iterm2) and try [manual startup](#manual-startup-and-updates). |
| Repo or branch missing | Enable Shell Integration, open a new tab, and enter a git repository. |
| Agent not detected | Run a supported CLI in a local iTerm2 pane. Remote agents over SSH and desktop apps are not supported. |
| Incorrect status | Detection uses processes and English screen hints, which can change between CLI versions. See [How detection works](#how-detection-works). |
| `already running` | The monitor is already active; use its existing panel. |
| Automatic startup fails | Check that the installation folder still exists, try manual startup, then reinstall the wrapper using [Automatic startup](#automatic-startup). |

To inspect the available commands or report your version:

```bash
uv run agentsidebar --help
uv run agentsidebar --version
```

The local server selects an available port by default. If you need a fixed
port, use `uv run agentsidebar --port 50123`; choose an unused port.

## How detection works

Local CLI processes identify agent sessions. Child processes, system activity
signals, and terminal screen hints indicate whether a turn is running. A
transition from running to idle marks the session **● your turn** until you look.

Claude uses its `caffeinate` child as running evidence. When a known running
turn loses that signal, the live spinner and elapsed timer above its input box
can keep it running. Settled idle sessions need no screen polling; turns that
never spawn `caffeinate` are not detected by this fallback. Failed screen reads
keep the previous state rather than marking a turn done.

Screen hints currently match English text only and may change between CLI
versions. Remote agents over SSH and desktop apps are not supported. See
[process detection](src/agentsidebar/detector.py) and
[screen signals](src/agentsidebar/screen_signals.py) for implementation details.

## Development

```bash
uv run pytest            # tests
uv run ruff check src/   # lint
uv run mypy src/         # typecheck (src/ only; tests use fakes)
```

`uv sync` installs the project editable, so code in `src/` is picked up after
restarting the monitor.

See [Python architecture](docs/architecture.md) for module responsibilities,
the observation-to-display flow, and cache/focus state rules.

## Acknowledgements

agentsidebar is a fork of
[iterm-agents](https://github.com/faithk7/iterm-agents), changed by madebyfwd
(renamed so it can run beside the original). iterm-agents in turn builds on
[it2ag](https://github.com/mkusaka/it2ag) by
[@mkusaka](https://github.com/mkusaka) — the project iterm-agents is derived from.
Its process scan, toolbelt panel, session list, git and worktree grouping,
click-to-focus, and the Claude Code and Codex activity signals are reused
here; the Cursor Agent, Devin, Kimi Code, and Qoder CN detection is new. See
[NOTICE](NOTICE).

## License

GPL-2.0. See [LICENSE](LICENSE) and [NOTICE](NOTICE).
