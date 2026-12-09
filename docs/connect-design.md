# Design: Connect to fwdbuilder

Status: approved by Martin to start building, 2026-12-02. Matches fwdbuilder's final
`/api/sidebar/*` API (built, not deployed yet). Decision: D-033 in fwdbuilder.
API: [fwdbuilder-api.md](fwdbuilder-api.md).

## Goal

agentsidebar keeps working fully on its own. A person who uses fwdbuilder can
connect it, and the panel then:

- groups sessions by fwdbuilder app instead of by repo;
- shows fwdbuilder's status and details on Claude Code cards;
- lists their sessions in iTerm2 on their other Macs in one collapsed line;
- links to fwdbuilder.com (app headings, the connect link).

Not in scope: starting, stopping or sending anything to sessions; changing
anything in fwdbuilder (the key is read-only); teammates' sessions; any
terminal other than iTerm2.

## What leaves the Mac

Only requests to fwdbuilder, and only these:

- When connecting: the Mac's name (so it is recognizable in fwdbuilder's list
  of connected Macs), and the code and poll secret fwdbuilder handed out.
- After that: `GET` requests with the key. Nothing in their URLs or bodies
  comes from the Mac.

Screen text, processes, transcripts, folder paths and repo remotes never leave
the Mac. Matching repos and panes to apps happens locally. Not connected, the
sidebar makes no network requests at all, as today.

## Connecting and disconnecting

The panel's bottom line shows the connection, in one of four states:

| State | Bottom line | Actions |
| --- | --- | --- |
| Not connected | "Connect to fwdbuilder" | Click: start connecting. Right-click: Hide. |
| Connecting | "Approve in your browser… (code ABCD)" | Cancel |
| Connected | "fwdbuilder · <space name>" | Click: open fwdbuilder.com. Right-click: Disconnect |
| Disconnected by fwdbuilder | "Disconnected from fwdbuilder · Connect again" | Same as not connected |

Connecting follows the agreed flow: `connect/start` with `kind: "sidebar"`,
open `/connect?code=…` in the default browser, poll `connect/poll` every 2
seconds until approved or expired (10 minutes), then `GET /api/sidebar/me` to
read the space name. Expired or cancelled returns to "Not connected".

- **Hide** removes the line for good on this Mac; it comes back from the
  panel's menu (a "Connect to fwdbuilder" item) so it is never lost.
- **Disconnect** calls `DELETE /api/sidebar/me`, which removes the key in
  fwdbuilder, then forgets it on this Mac. If fwdbuilder can't be reached, the
  key is still forgotten here, and the panel says to remove it in fwdbuilder's
  settings.
- A `401` on any call means the key was removed in fwdbuilder: the sidebar
  forgets it and shows "Disconnected from fwdbuilder".

**Where the key is kept:** `~/.config/agentsidebar/fwdbuilder.json`,
readable only by the user (file 0600 in a 0700 folder), holding the server
address, key and space name. Never logged, never sent to the panel's web page.

**Server address:** `https://app.fwdbuilder.com`. The environment variable
`AGENTSIDEBAR_FWDBUILDER_URL` overrides it, for local testing (and staging once fwdbuilder has one).

**Opening links:** the panel runs inside iTerm2, so a plain link would open
inside the narrow panel. The panel asks the local monitor to open the link,
and the monitor runs macOS `open` with it. The monitor only opens `https`
addresses on fwdbuilder's server or claude.ai, and only for requests from the
panel itself (the same origin check the close action uses today).

## Fetching

The monitor (Python), not the panel's web page, talks to fwdbuilder:

- **Sessions:** every 5 seconds while at least one panel is open.
- **Apps:** every 5 minutes, right after connecting, and when a session
  names an `appId` the sidebar doesn't know yet.
- Both send `If-None-Match` and treat `304` as "unchanged".
- Network errors and `5xx`: retry with growing waits (5 s up to 2 minutes).
  `429`: wait for `Retry-After`.

**When fwdbuilder can't be reached** for more than 30 seconds, the panel goes
back to its own detection and repo sections, and the bottom line says
"fwdbuilder unreachable". It switches back by itself.

## Grouping by app

When connected and the app list is loaded, sections are apps, in fwdbuilder's
`order` when they first appear. After that nothing moves on its own (Martin,
2026-12-02): a "Sort like fwdbuilder" button (⇅, also in an app heading's
right-click menu) puts the apps back in fwdbuilder's order and, once, sorts
the sessions in each app: "needs OK" first, then the latest status change.
Sessions otherwise stay where the person drags them; headings move with
Move up / Move down. Each pane's app:

1. For a Claude Code pane fwdbuilder knows: the session's `appId`.
2. Otherwise, its repo matched locally: the repo's `origin` remote
   normalized and compared with each app's remotes, else the longest app
   folder that contains the repo.
3. Otherwise no app: the pane stays in a plain repo section, listed after the
   app sections.

- The app heading shows the app's name and opens its page on fwdbuilder.com.
- A card shows its repo name only when its app has more than one repo.
- Worktrees still join their main repo, so they land in the same app.
- Custom groups keep working inside app sections. A group still holds
  sessions of one repo only, as today.
- Collapse, reorder and search work on app sections as they do on repo
  sections; search also matches the app name.

## Claude Code cards

When a pane matches a fwdbuilder session (same iTerm2 session UUID, compared
without regard to case), fwdbuilder's details replace or add to the sidebar's
own:

- **Status**, from fwdbuilder instead of the sidebar's detection:
  - `running` → running.
  - `waiting` → a new "needs OK" mark, in a color of its own.
  - `idle` → idle; a change from running to idle shows **done** until you click
    the card, as today.
  - `ended` → ended (usually the pane closes soon after).
- **Title:** the session `name` when there is one.
- **Second line:** `workingOn`.
- **Roadmap item:** its title, small; click opens it on fwdbuilder.com.
- **Remote Control:** a small "RC" mark when on; click opens the session on
  claude.ai.

Panes fwdbuilder doesn't know keep the sidebar's own detection, as today,
whatever the agent. Until the fwdbuilder plugin's next version is installed,
no session carries a pane id: every pane keeps its own detection, grouping by
app still works, and all sessions show under Elsewhere.

## Elsewhere

Sessions whose pane id matches no pane in this Mac's iTerm2 (the person's
other Mac), and sessions with no pane id (another terminal, the cloud, or an
older plugin), go in one line at the bottom, collapsed by default:
"2 sessions elsewhere · 1 needs OK". Until the plugin's next version is
installed every session has no pane id, so panes on this Mac also show here;
accepted, since only Martin has the plugin today. Opened,
it lists each with its app, name and status. Clicking one opens it on
claude.ai when Remote Control is on, else its app's page on fwdbuilder.com
(the fwdbuilder home when the session has no app).
Ended sessions are not listed. The line is hidden when there are none.

## Remote Control from a Slack reply (D-034 amendment; Martin, 2026-12-09)

Rule 1 ("only on the person's click") gets one exception, for Remote Control
only. agentclone pings Martin in Slack about waiting sessions; when he replies
"rc 2" in that thread, his reply stands in for the click on session 2's RC.
agentclone only reads replies from Martin's own Slack user in its direct
messages with him (scripts/slack.py and scripts/remotectl.py in agentclone).

- At each start the monitor writes `~/.agentsidebar/agent.json` (folder 0700,
  file 0600): `{"url": "http://127.0.0.1:<port>", "token": <new random key>}`
  (src/agentsidebar/agent_api.py).
- `POST /api/agent/remote-control`, `Authorization: Bearer <key>` (compared in
  constant time), body `{"claudeSessionId": "<id>"}`. Any request carrying an
  Origin header is refused (403), so a web page can't use it; a wrong or
  missing key gets 401. The monitor still listens on 127.0.0.1 only.
- The id is looked up in fwdbuilder's sessions to find the pane, then
  `_remote_control_one` runs with every check of the click: Claude Code in the
  tab, fwdbuilder knows it, Remote Control off, Martin's turn, an empty message
  box, not busy. Answer: `{"ok", "message", "remoteUrl"}`, 200 even when
  refused.
- The key allows nothing else: no other text, no Restart, Compact or Close.
- Nothing new leaves the Mac: agentclone reads the file and calls 127.0.0.1.

## Restart (D-034 and its amendment; rules approved by Martin, 2026-12-02)

A Restart button per session and a "Restart all idle sessions" button. This is
the first thing the sidebar types into a terminal. fwdbuilder access stays
read-only; the typing happens on the Mac, in the person's own terminal.

Safety rules (D-034 amendment, 2026-12-02):

1. Only on the person's click. Nothing from fwdbuilder can make the sidebar
   type. `claudeSessionId` is the only value from fwdbuilder that is typed:
   it must match `^[A-Za-z0-9-]{1,64}$`, and a transcript with that id should
   exist in Claude Code's projects folder on this Mac.
2. The pane is checked at the moment of the click, not only fwdbuilder's
   status (which can be seconds old): Claude must be at its prompt with an
   empty composer. Otherwise nothing is typed and the panel says why.
3. Always exactly two lines: `/exit`, then `claude --resume <id>` once the
   shell prompt is back. Nothing else, ever.
4. The first Restart shows the exact text it will type, with "Don't show this
   again".
5. "Restart all idle sessions" always confirms, listing the sessions.
6. README: a short "What Agent Sidebar types into your terminal" section.

Settled: "Restart all idle sessions" restarts only idle sessions with
`pluginOutdated` (Martin, 2026-12-02). It reads "Restart N sessions for the
update" and only appears when there are some; those cards get a small
"update" mark.

Settled: each card's Restart is a "Restart session" item in its right-click
menu (also `Shift+F10`), greyed out with the reason when the session isn't
idle; on outdated cards the "update" mark also restarts (Martin, 2026-12-02).

Settled: after `/exit`, wait up to 15 seconds for the shell prompt (from
iTerm2's Shell Integration). If it isn't back, type nothing more and say so on
the card: "Claude didn't exit within 15 seconds. Nothing else was typed; check
the tab." (Martin, 2026-12-02.)

Learned on first real use (2026-12-02):
- Shells started before Shell Integration was installed never report their
  prompt, so Restart also accepts "Claude's process ended and the tab's
  foreground job is a shell again".
- `claude --resume <id>` only finds a session from the folder it started in.
  At the click, Restart reads Claude's real folder (lsof on its process) and
  requires the transcript there; after `/exit` it types only if the shell is
  in that same folder.
- The outdated mark is a "↻ Restart to update" button, and every notice can be
  dismissed.
- Restarting doesn't help when the plugin on this Mac wasn't updated yet
  (Martin, 2026-12-07, option "replace the button"). The sidebar compares the
  session's `pluginVersion` with the user-scope `fwdbuilder@fwdbuilder` version
  in `~/.claude/plugins/installed_plugins.json` (read locally, never sent).
  When the Mac has nothing newer, the card says "update the plugin first", the
  session leaves "Restart N sessions for the update", and the bottom line shows
  fwdbuilder's two update commands with Copy buttons. The Restart buttons come
  back once the file shows a newer version.
- fwdbuilder can miss a restart (Martin, 2026-12-08): a session restarted
  inside the plugin's minute of back-off after a timed-out post never sent its
  SessionStart, so fwdbuilder kept "old plugin" and the card kept Restart. When
  Claude Code's `~/.claude/sessions/<pid>.json` `startedAt` is at or after the
  installed plugin's `lastUpdated`, and that version is newer than the one
  fwdbuilder saw, the card says "updated · fwdbuilder will catch up" (grey)
  instead of Restart, and the session leaves "Restart N sessions".
- With tasks running in the background, `/exit` asks what to do with them.
  Restart never answers: it says to answer in the tab and waits up to 2
  minutes; "Stay" ends the restart (Martin, 2026-12-02).
- Claude Code tabs are named after their fwdbuilder session through iTerm2's
  API (the tab's own profile copy; shared profiles are untouched), unless
  Claude Code named the tab itself (`/rename` changes its automatic name). The
  tab's own name is kept in `~/.config/agentsidebar/tab-names.json` and given
  back when Claude exits.

## Turning on Remote Control (Martin, 2026-12-03)

When fwdbuilder says `remote: "off"`, the card shows a struck-through RC.
Clicking it types `/remote-control` and Enter, under the same rules as
Restart: only on the person's click, only on their turn (fwdbuilder `idle`),
and only at an empty message box. Martin chose "only on your turn" (option A)
over typing while Claude works. No button when `remote` is unknown.

Checked on Claude Code 2.1.335: turning it on prints one line
("/remote-control is active · …") and returns to the box. When it's already on,
the command opens a menu with Continue selected (it does not disconnect); the
sidebar presses Esc, which closes it unchanged. A reply such as "requires a
claude.ai subscription" is shown in the panel; any other question is left to
the person.

fwdbuilder's plugin reads Remote Control from the transcript only on hook
events, so it keeps saying "off" until the session's next turn. The sidebar
therefore keeps the claude.ai link Claude printed and shows RC as on until
fwdbuilder reports a newer `statusAt` for that session (in memory only; a
monitor restart forgets it).

## Session size, model and Compact (Martin, 2026-12-07)

Martin hit 81% of his weekly Claude limit; big contexts cost the most, since
every reply resends the whole conversation. Design approved from a mockup
(agentclone relayed it, 2026-12-07).

- Data: `~/.claude/sessions/<pid>.json` gives the Claude process's session id
  and folder; the transcript `~/.claude/projects/<folder>/<id>.jsonl` gives
  each reply's usage. Context = the last reply's `input_tokens +
  cache_read_input_tokens + cache_creation_input_tokens`; after a
  `compact_boundary`, its `postTokens`. Model = the family in `message.model`.
  Read on this Mac only, incrementally, in a thread after each scan. Works
  without fwdbuilder.
- Card: the "claude" badge says the model (opus clay, sonnet sand). A 12px
  ring left of it fills toward 300k: grey under 150k, amber with the number
  from 150k, coral with the number from 250k. Limits: `bigSessionTokens` and
  `compactSessionTokens` in `~/.config/agentsidebar/panel.json`.
- Compact (D-034 amendment: a third typed command): from 250k the card's row
  gets a Compact button (icon only next to "Restart to update"), greyed with
  "after it finishes" while Claude works. Also "Compact session (/compact)" in
  the right-click menu, with "Context 316k · Opus · 1,959 replies". It types
  `/compact` and Enter under Restart's rules: only on the person's click, on
  their turn (fwdbuilder `idle` when known), at an empty message box, checked
  at the click.
- Header: "N big sessions" (over the compact limit). No pop-ups.

## Asleep sessions (Martin, 2026-12-07)

Approved from a mockup. A Claude Code session is asleep when Claude Code's
`~/.claude/sessions/<pid>.json` says `status: "idle"` and its
`statusUpdatedAt` is older than `asleepHours` (24 by default, in panel.json),
and fwdbuilder (when connected) also says `idle`. What closing would leave,
checked on this Mac only: `git status --porcelain` and `git rev-list --count
HEAD --not --remotes` in its folder (when it has a remote), commands Claude
started that still run (its descendants run through `shell-snapshots`), and
Remote Control on. Rechecked every 30 s; git results kept 60 s.

Several sessions often share a folder (Martin, 2026-12-07: 17 commits showed on
the wrong one of two). Git only knows the folder, so the session's own
transcript decides: a commit whose short id Claude printed when committing
(`[main 1a2b3c4] …`), or a file its Edit, MultiEdit, Write or NotebookEdit
tools changed, is its own. The rest show in grey ("17 commits not pushed in
this folder") and don't block "nothing left", since closing the session
leaves them as they are. No transcript found: everything counts as its own.

The card says "asleep 2d · nothing left" (teal) or lists what's left (amber).
The header says "N asleep · Close M…"; that link closes only the M with
nothing left, re-checked at the click. Any asleep card's menu has "Close
session…", naming what's left. Closing types `/exit` under Restart's rules
(your turn, empty box, checked at the click), waits for the shell like Restart,
then closes the tab through iTerm2 (not forced). `/exit` lets Claude Code end
the session properly, so fwdbuilder sees it end.

## Reopen my sessions (D-036 in fwdbuilder; Martin, 2026-12-02)

Moved later (D-036, 2026-12-02): with macOS's "Close windows when quitting
an application" off, quitting or updating iTerm2 brought back every tab and
split with Claude Code still running (Martin's test). Reopen now only matters
after a full Mac restart. The restore-setting check stays: it is what makes
this work.

After iTerm2 or the Mac restarts and sessions are gone, "Reopen my sessions"
lists recent sessions from `GET /api/sidebar/sessions/recent` with checkboxes.
It offers only sessions whose `claudeSessionId` isn't running in a pane on
this Mac. Nothing opens until the person clicks Reopen, so that click is the
confirmation.

- **Layout:** one iTerm2 tab per app, with that app's chosen sessions split
  side by side. Sessions with no app share one "Unsorted" tab. Restoring the
  exact previous layout is not planned for now.
- **Checks, all local, before a session can be reopened:** the id matches
  `^[A-Za-z0-9-]{1,64}$`; the folder exists and is under the home folder; and
  Claude Code's projects folder for it (the folder with `/` and `.` turned
  into `-`) holds `<id>.jsonl`. If any check fails, the session is listed
  greyed out with the reason.
- **Typing:** each pane starts in its folder through iTerm2's API (the folder
  is never typed), then gets only `claude --resume <id>` once the shell
  prompt appears.
- **First use:** a line says exactly what it types, as with Restart.

iTerm2's own window restoration also covers an iTerm2 restart when macOS's
"Close windows when quitting an application" is off.

## Testing

- Unit tests with a fake fwdbuilder server (aiohttp test server): the connect
  flow (approved, expired, cancelled), `401`, `429`, `304`, unreachable
  server, and that no request carries data from the Mac.
- Remote normalization against the examples in the API document.
- App matching: remote, folder (`~/…` and `/Users/…`), longest folder,
  worktrees, no match.
- Panel tests (the existing JavaScript tests): the four bottom-line states,
  app sections, repo name only for multi-repo apps, the Elsewhere line.
- By hand against app.fwdbuilder.com once the `/api/sidebar/*` routes are
  live (fwdbuilder has no staging yet, D-030; a push to its main deploys to
  production).

## Build order

1. Connect and disconnect (bottom line, key file, `/api/sidebar/me`).
2. Apps: fetch, local matching, app sections.
3. Sessions: fetch, card details, Elsewhere.
4. README: drop "coming soon".

Steps 1 and 2 need only the connect routes and `/api/sidebar/apps`.

## Settled

- Disconnect removes the key in fwdbuilder too (`DELETE /api/sidebar/me`),
  approved by Martin on 2026-12-02.
- fwdbuilder records a status only when it changes, so an idle session can
  keep an old `statusAt` for hours. The sidebar trusts fwdbuilder's status as
  long as its last fetch succeeded, not by the age of `statusAt`.
