# What agentsidebar needs from fwdbuilder's API

Approved by Martin on 2026-12-02. Built on fwdbuilder's side (not deployed
yet); this document matches the final API.

Wish list for the fwdbuilder side (D-033). agentsidebar talks to fwdbuilder
only over this API; no code is shared between the two.

The sidebar only **downloads**. It never sends screen text, processes,
transcripts, folder paths or repo remotes. It matches sessions and repos to
apps on the Mac, using the lists below.

## 1. Connecting (agreed, being built on fwdbuilder's side)

1. `POST /api/plugin/connect/start` with `{"macName": "<Mac name>", "kind": "sidebar"}`
   answers `{code, pollSecret, expiresAt}`.
2. The sidebar opens `/connect?code=CODE` in the person's browser to approve.
3. `POST /api/plugin/connect/poll` with `{code, pollSecret}`, as the plugin
   does, until `approved` (with the key, once) or `expired`.
4. `GET /api/sidebar/me` with `Authorization: Bearer KEY` answers
   `{"spaceName"}`, or 401 once disconnected.

5. `DELETE /api/sidebar/me` with the key removes that key in fwdbuilder
   (`204`; a bare request, no body needed); after that every call with that key
   answers `401`. A plugin key gets `403`, a sign-in cookie `401`. The sidebar's Disconnect
   calls it, then forgets the key on the Mac. Approved by Martin on
   2026-12-02.

The key works only on `/api/sidebar/*` routes and only reads, except that it
can remove itself.

## 2. Plugin change (agreed)

On every session update, the plugin also sends the iTerm2 pane id: the part of
`ITERM_SESSION_ID` **after the colon** (a UUID, for example
`B6423612-DB73-417C-9880-E4017CE42464`). The `w0t1p0` part before it changes
when tabs move, so it is not sent. `null` outside iTerm2. This goes on
fwdbuilder's What we send page.

The sidebar already knows each pane by this same UUID (iTerm2's session id).

## 3. `GET /api/sidebar/apps`

The space's apps and the repos linked to each, so the sidebar can put any
agent's session (Claude Code, Codex, Cursor and the rest) under its app.

```json
{
  "apps": [
    {
      "id": "uuid",
      "name": "fwdsignal",
      "url": "https://app.fwdbuilder.com/apps/<id>",
      "pinned": true,
      "order": 0,
      "repos": [
        { "remote": "github.com/madebyfwd/fwdsignal", "path": null },
        { "remote": null, "path": "/Users/me/Dev/notes-app" }
      ]
    }
  ]
}
```

- `url`: the app's page, opened in the browser from the app's heading.
- `order`: the app's place on the person's fwdbuilder home (0 = first),
  computed by fwdbuilder; the list comes in that order. It can change as work
  moves, so the sidebar re-sorts on every fetch.
- `pinned`: whether the person pinned the app; the sidebar doesn't need it.
- `repos`: one entry per code link of the app.
  - `remote`: already normalized (rule below). `null` for a folder link.
  - `path`: the folder of a folder link (no remote), else `null`. It may come
    as `~/…` or `/Users/…`; the sidebar accepts both.

**How the sidebar matches a pane to an app**, the same order fwdbuilder uses
to place sessions:

1. Read the pane's repo `origin` remote locally, normalize it, and look for
   an equal `remote`.
2. Otherwise, the app whose `path` contains the pane's repo root (or folder,
   outside a repo), comparing whole folder names and choosing the longest
   `path`. A `~/` path is expanded to the home folder first.
3. Otherwise the pane stays under its repo, as today.

**Remote normalization** (the same rule as fwdbuilder's; the sidebar
implements it from this description, no code is shared):

1. Trim spaces.
2. `user@host:owner/repo` (scp style, no `://`) becomes `host/owner/repo`.
   Otherwise remove a leading `scheme://` and then a leading `user@`.
3. Remove trailing `/`, then a trailing `.git` (any case), and lowercase.

So `git@github.com:A/B.git`, `https://github.com/a/b.git` and
`https://github.com/a/b` all become `github.com/a/b`. If fwdbuilder ever
changes this rule, the sidebar has to change with it.

Not needed: feature folders, hosting, icons, descriptions.

## 4. `GET /api/sidebar/sessions`

Claude Code sessions of **the person who approved the key**, on any of their
Macs. Sessions with a pane id come one per pane (the one started last in it).
Sessions with no pane id are listed too, with `itermSessionId: null`: another
terminal, the cloud, or an older plugin. Ended sessions stay for 10 minutes.
Teammates' sessions are not included.

**Which sessions go where in the sidebar:**

- `itermSessionId` matches a pane on this Mac: shown on that pane's card.
- `itermSessionId` matches no pane here (the person's other Mac), or is
  `null`: listed under **Elsewhere**.

```json
{
  "sessions": [
    {
      "id": "uuid",
      "itermSessionId": "B6423612-DB73-417C-9880-E4017CE42464",
      "claudeSessionId": "0f8b2c1e-… or null",
      "pluginVersion": "0.11.0 or null",
      "pluginOutdated": false,
      "appId": "uuid or null",
      "status": "running | waiting | idle | ended",
      "statusAt": "2026-12-02T15:04:05Z",
      "name": "Rename to agentsidebar",
      "workingOn": "Writing the API wish list",
      "branch": "main",
      "item": { "id": "uuid", "title": "Sidebar Connect", "url": "https://app.fwdbuilder.com/…" },
      "remote": "on | off | null",
      "remoteUrl": "https://claude.ai/… or null",
      "url": "https://app.fwdbuilder.com/… or null"
    }
  ]
}
```

- `itermSessionId`: from the plugin change above, an upper-case UUID, or
  `null`. The sidebar compares it without regard to case. Sessions only carry
  one once the plugin's next version is installed; until then every session
  is `null`, so sessions in panes on this Mac also show under Elsewhere. That
  is accepted: only Martin has the plugin today, and it ends once he updates
  it.
- `claudeSessionId`: Claude Code's own session id, for the Restart button
  (D-034). Given only when it is letters, digits and dashes, since it is typed
  into a terminal; `null` means no Restart. The sidebar checks the same
  pattern again before typing it. Live on production.
- `pluginVersion`: the fwdbuilder plugin version the session runs; `null` if
  it never said. `pluginOutdated`: `true` when that is older than the latest
  release (the same test as fwdbuilder's home banner and Restart sessions
  page), never for an ended session. For showing which sessions need a
  restart. Live on production.
- `appId`: as fwdbuilder placed it; `null` means Unsorted. Wins over the
  sidebar's own repo match for that pane. In Elsewhere, a session with an
  `appId` links to that app's page; with `null` it links to the fwdbuilder
  home.
- `status`: `running` (working), `waiting` (needs an OK), `idle` (your
  turn) or `ended`. Shown instead of the sidebar's own detection while the
  sidebar's last fetch succeeded. `statusAt` is not used for freshness:
  fwdbuilder records a status only when it changes, so an idle session can
  keep an old `statusAt` for hours.
- `name`, `workingOn`, `branch`: as fwdbuilder already stores them.
- `item`: the most recently linked roadmap item, or `null`.
- `remote`: Remote Control on, off, or unknown; `remoteUrl` is the Open link
  while on.
- `url`: always `null` for now.

Not needed: transcript path, worktree path, start and end times.

## 4b. `GET /api/sidebar/sessions/recent` (live on production, 2026-12-02)

For "Reopen my sessions". Fetched only when the person opens the Reopen list;
nothing from the Mac in the URL. Same ETag/304 and rate limit as the other
sidebar routes.

```json
{ "sessions": [ { "id": "…", "appId": "… or null", "name": "…", "workingOn": "… or null",
  "branch": "…", "claudeSessionId": "… or null", "folder": "/Users/… or ~/… or null",
  "status": "running | waiting | idle | ended", "lastActivityAt": "ISO 8601",
  "endedAt": "ISO 8601 or null" } ] }
```

- The key holder's sessions on their Macs (cloud sessions left out) with
  activity in the last 7 days, newest first, at most 100, one per
  `claudeSessionId`. It lists recent sessions, not only ended ones, because a
  crash or a Mac restart never records an end.
- `claudeSessionId` is null when it isn't safe to type; `folder` is null when
  unknown.
- The sidebar never types `folder`: it checks it locally and opens the pane
  there through iTerm2's API (docs/connect-design.md).

## 5. How often, and errors

- Sessions: every 5 seconds while the panel is open, apps: every 5 minutes
  (and right after connecting). Both support `ETag` / `If-None-Match` with
  `304 Not Modified`, so most polls are tiny.
- Limit: 120 reads a minute per key, then `429` with `Retry-After`. The
  sidebar uses about 13 a minute: one monitor per Mac polls for all its
  panels.
- `401`: the key was disconnected; the sidebar shows "Connect to fwdbuilder"
  again and stops polling.
- `429` with `Retry-After`: the sidebar waits that long.
- Network errors: the sidebar keeps working with its own detection and retries
  with back-off.
