# Changed for agentsidebar (madebyfwd), 2026-12-02: renamed from iterm-agents to agentsidebar;
# added Connect to fwdbuilder, its session details, and Restart; fixed lint; waiting cards
# say "your turn" (a filled dot until you look), like fwdbuilder; 2026-12-03: a struck-through
# RC turns on Remote Control; the bottom line keeps its buttons between redraws;
# 2026-12-07: says to update the fwdbuilder plugin first when a restart wouldn't; session
# size, model and Compact on Claude Code cards; asleep sessions and closing them.
# 2026-12-08: "updated · fwdbuilder will catch up" instead of Restart for a session already
# restarted onto this Mac's plugin.
# 2026-12-21: sessions that need you first; a macOS style (a menu bar app's look) beside the
# Terminal one, with answer buttons, what's left in asleep sessions, Ask, and linked sessions.
"""HTML UI template for the Toolbelt WebView."""

from __future__ import annotations

AGENT_MONITOR_HTML = """<!DOCTYPE html>
<html>
<head>
<meta charset="utf-8">
<style>
  * { box-sizing: border-box; margin: 0; padding: 0; }
  body {
    font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", sans-serif;
    font-size: 12px;
    padding: 8px;
    background: #1e1e1e;
    color: #d4d4d4;
    -webkit-user-select: none;
    user-select: none;
  }
  input { -webkit-user-select: text; user-select: text; }
  .header {
    display: flex;
    align-items: center;
    justify-content: space-between;
    margin-bottom: 8px;
  }
  .title { font-size: 13px; font-weight: 600; color: #569cd6; }
  .refresh-btn {
    background: none; border: 1px solid #555; color: #888;
    border-radius: 3px; padding: 2px 6px; cursor: pointer; font-size: 11px;
  }
  .refresh-btn:hover { color: #d4d4d4; border-color: #888; }
  .refresh-btn:disabled { opacity: 0.4; cursor: default; }
  .refresh-btn:disabled:hover { color: #888; border-color: #555; }
  #toggle-repositories svg { vertical-align: -2px; }
  #toggle-repositories[data-expand="true"] .repo-toggle-chevron {
    transform: rotate(90deg);
    transform-origin: 7.5px 10px;
  }
  .search-box {
    width: 100%;
    padding: 5px 8px;
    margin-bottom: 8px;
    background: #2d2d2d;
    border: 1px solid #444;
    border-radius: 4px;
    color: #d4d4d4;
    font-size: 12px;
    outline: none;
  }
  .search-box:focus { border-color: #569cd6; }
  .search-box::placeholder { color: #666; }
  .focus-hint {
    display: block;
    width: 100%;
    margin-bottom: 8px;
    padding: 5px 8px;
    border: 1px solid #444;
    border-radius: 4px;
    background: transparent;
    color: #569cd6;
    font: inherit;
    font-size: 11px;
    text-align: left;
    cursor: pointer;
  }
  .focus-hint[hidden] { display: none; }
  .connection-status { color: #d7ba7d; margin-bottom: 8px; font-size: 11px; white-space: pre-line; }
  .connection-status[hidden], #group-status:empty { display: none; }
  /* Optional fwdbuilder connection: one quiet line under the session count. */
  #fwdbuilder {
    display: flex; flex-wrap: wrap; gap: 4px 6px; align-items: baseline;
    margin-top: 6px; font-size: 11px; color: #808080;
  }
  #fwdbuilder:empty { display: none; }
  .fwd-link {
    background: none; border: none; padding: 0; cursor: pointer;
    font: inherit; color: #569cd6; text-align: left;
  }
  .fwd-link:hover { text-decoration: underline; }
  .fwd-warn { color: #d7ba7d; }
  .fwd-notice { flex: 1; color: #d7ba7d; }
  /* Every notice can be closed. */
  .status-row { display: flex; align-items: flex-start; gap: 6px; }
  .status-row #group-status { flex: 1; }
  #group-status:empty + .status-close { display: none; }
  .status-close {
    border: none; background: transparent; color: #9d9d9d; cursor: pointer;
    font-size: 13px; line-height: 1; padding: 0 2px; border-radius: 3px;
  }
  .status-close:hover { color: #d4d4d4; background: #3c3c3c; }
  /* WebKit resolves :window-inactive from this WebView's own NSWindow, so the
     probe's scrollbar width reveals whether the panel's window is key. */
  #owner-probe {
    position: fixed; left: -100px; top: 0;
    width: 50px; height: 50px; overflow: scroll;
    contain: strict;
  }
  #owner-probe::-webkit-scrollbar { width: 1px; }
  #owner-probe::-webkit-scrollbar:window-inactive { width: 2px; }

  /* Hand is scoped to card groups: a stale hit-test after click resolves to
     the group, keeping the pointer a hand over cards only, not page margins. */
  .repo-group { margin-bottom: 10px; cursor: pointer; }
  .repo-header {
    position: sticky;
    top: 0;
    z-index: 1;
    background: #1e1e1e;
    font-size: 11px;
    font-weight: 600;
    color: #dcdcaa;
    padding: 4px 0 6px 0;
    border-bottom: 1px solid #333;
    cursor: pointer;
    display: flex;
    align-items: center;
    gap: 5px;
  }
  .repo-header .chevron {
    color: #808080;
    font-size: 13px;
    line-height: 1;
  }
  .repo-header:hover .chevron { color: #d4d4d4; }
  .custom-group {
    margin: 5px 0 5px 2px;
    padding-left: 2px;
    border-left: 1px solid var(--group-color);
  }
  .custom-group-header {
    position: relative;
    display: flex;
    align-items: center;
    gap: 3px;
    margin-bottom: 3px;
    padding: 0 6px;
    border-radius: 6px;
    background: color-mix(in srgb, var(--group-color) 85%, #1e1e1e);
    color: #1e1e1e;
  }
  .group-toggle {
    border: 0;
    background: transparent;
    color: inherit;
    font: inherit;
    display: flex;
    flex: 1;
    align-items: center;
    gap: 4px;
    min-width: 0;
    padding: 5px 2px;
    text-align: left;
    font-size: 11px;
    font-weight: 600;
    cursor: inherit;
  }
  .group-name {
    min-width: 0;
    overflow: hidden;
    text-overflow: ellipsis;
    white-space: nowrap;
  }
  .group-summary {
    margin-left: auto;
    opacity: 0.7;
    font-size: 10px;
    font-weight: 400;
    white-space: nowrap;
  }
  .custom-group-header { cursor: pointer; -webkit-user-drag: element; }
  .drop-target { outline: 1px solid #569cd6; outline-offset: 1px; }
  .drop-before { box-shadow: 0 -2px #569cd6; }
  .drop-after { box-shadow: 0 2px #569cd6; }
  .agent {
    position: relative;
    min-height: 39px;
    padding: 5px 8px;
    margin: 3px 0;
    border-radius: 4px;
    background: #2d2d2d;
    border-left: 3px solid #808080;
    cursor: pointer;
    -webkit-user-drag: element;
    transition: background 0.15s;
    outline: none;
  }
  .agent:hover, .agent.focused { background: #383838; }
  .agent.focused { outline: 1px solid #569cd6; }
  /* The session shown in a window's current tab gets a bar just left of the
     card, so it stays visible under the state's border color. */
  .agent.current::before {
    content: '';
    position: absolute;
    left: -6px;
    top: 4px;
    bottom: 4px;
    width: 3px;
    border-radius: 50% / 3px;
    background: #8b5cf6;
  }
  .agent.running {
    border-left-color: #d7ba7d; background: linear-gradient(to bottom, #3a321a, #2d2d2d);
  }
  .agent.running:hover, .agent.running.focused {
    background: linear-gradient(to bottom, #473d1f, #383838);
  }
  /* A highlight sweeps down the running card's left bar. */
  .agent.running::after {
    content: '';
    position: absolute;
    left: -3px;
    top: 0;
    bottom: 0;
    width: 3px;
    border-radius: 4px 0 0 4px;
    background: linear-gradient(to bottom,
      #b8860b 0%, #ffe680 25%, #b8860b 50%, #ffe680 75%, #b8860b 100%) 0 0 / 100% 200%;
    animation: bar-shine 1.6s linear infinite;
    animation-delay: var(--shine-delay, 0s);
    pointer-events: none;
  }
  /* Two peaks per 200% tile: one highlight is always on the bar, wrapping top to bottom. */
  @keyframes bar-shine { from { background-position: 0 100%; } to { background-position: 0 0; } }
  .agent.awaiting-user {
    border-left-color: #4ec9b0; background: linear-gradient(to bottom, #1f3a33, #2d2d2d);
  }
  .agent.awaiting-user:hover, .agent.awaiting-user.focused {
    background: linear-gradient(to bottom, #25463d, #383838);
  }
  .agent.idle { border-left-color: #555; }
  /* fwdbuilder: a Claude Code session waiting for an OK. */
  .agent.waiting {
    border-left-color: #f48771; background: linear-gradient(to bottom, #3d2622, #2d2d2d);
  }
  .agent.waiting:hover, .agent.waiting.focused {
    background: linear-gradient(to bottom, #4a2d28, #383838);
  }
  .waiting .status { color: #f48771; font-weight: 600; }
  .agent.selected, .agent.selected:hover { background: #094771; }
  .agent-top {
    display: flex;
    align-items: center;
    justify-content: space-between;
  }
  .agent-top-right { display: flex; align-items: center; gap: 4px; }
  /* Opens the same menu as a right-click. */
  .card-menu {
    border: none; background: transparent; color: #9d9d9d; cursor: pointer;
    font-size: 13px; line-height: 1; padding: 0 3px; border-radius: 3px; opacity: 0;
  }
  .agent:hover .card-menu, .agent.focused .card-menu, .card-menu:focus-visible { opacity: 1; }
  .card-menu:hover { color: #d4d4d4; background: #3c3c3c; }
  .status { font-weight: bold; font-size: 11px; }
  .running .status {
    color: #d7ba7d;
    background: linear-gradient(to right,
      #c8a24a 0%, #fff0a8 25%, #c8a24a 50%, #fff0a8 75%, #c8a24a 100%) 0 0 / 200% 100%;
    -webkit-background-clip: text;
    background-clip: text;
    -webkit-text-fill-color: transparent;
    animation: text-shine 1.6s linear infinite;
    animation-delay: var(--shine-delay, 0s);
  }
  @keyframes text-shine { from { background-position: 100% 0; } to { background-position: 0 0; } }
  .awaiting-user .status { color: #6fd3bf; }
  /* One-time flash when a session finishes. */
  .agent.just-done { animation: done-glow 0.6s ease-out var(--flash-delay, 0s); }
  .just-done .status { animation: done-text 0.6s ease-out var(--flash-delay, 0s); }
  @keyframes done-glow {
    from { box-shadow: 0 0 10px 1px #4ec9b0; }
    to { box-shadow: 0 0 0 0 transparent; }
  }
  @keyframes done-text { from { color: #d2fff6; } to { color: #6fd3bf; } }
  @media (prefers-reduced-motion: reduce) {
    .agent.running::after, .running .status, .agent.just-done, .just-done .status {
      animation: none;
    }
  }
  .idle .status { color: #808080; }
  .agent-type {
    font-size: 10px;
    padding: 1px 5px;
    border-radius: 3px;
    background: #3c3c3c;
    color: #aaa;
  }
  .agent-type.agy { background: linear-gradient(to right, #234f85, #8d3043); color: #fff3f4; }
  .agent-type.claude { background: #452c22; color: #e08a63; }
  .agent-type.claude.sonnet { background: #3a3326; color: #d9b98a; }
  .ctx { display: inline-flex; align-items: center; gap: 3px; font-size: 10px; color: #9d9d9d; }
  .big-sessions { font-size: 10px; font-weight: normal; color: #9d9d9d; }
  .big-sessions:not(:empty) + .big-sessions:not(:empty)::before { content: " · "; }
  .header-notes { margin: -4px 0 8px; font-size: 10px; }
  .app-bar { display: flex; flex-wrap: wrap; gap: 4px; margin: -2px 0 10px; }
  .app-bar button {
    position: relative; padding: 3px; border: 0; border-radius: 7px; background: none;
    cursor: pointer; line-height: 0;
  }
  .app-bar button:hover { background: rgba(127, 127, 127, 0.18); }
  .app-bar button.picked { background: rgba(127, 127, 127, 0.28); }
  .app-bar.one button:not(.picked):not(:hover) { opacity: 0.4; }
  .app-bar .m-tile { width: 30px; height: 30px; margin: 0; font-size: 15px; border-radius: 7px; }
  .app-bar button i {
    position: absolute; right: 1px; bottom: 1px; width: 9px; height: 9px; border-radius: 50%;
    background: #a3e635; box-shadow: 0 0 0 1.5px var(--bg, #000);
  }
  img.m-tile { background: none; object-fit: contain; }
  body.macos .header-notes, body.macos .big-sessions { font-size: 12px; color: var(--soft); }
  body.macos .asleep-close { font-size: 12px; }
  .fwd-compact {
    display: inline-flex; align-items: center; gap: 3px; font: inherit; font-size: 10px;
    color: #f0a58f; background: transparent; border: 1px solid #7a4a3f; border-radius: 3px;
    padding: 0 5px; flex: none; cursor: pointer;
  }
  .fwd-compact:hover { background: #3d2622; }
  .fwd-compact[aria-disabled="true"] {
    color: #8a8a8a; border-color: #4a4a4a; background: transparent; cursor: default;
  }
  .fwd-after { color: #8a8a8a; white-space: nowrap; }
  .sleep { display: flex; flex-wrap: wrap; align-items: center; column-gap: 5px;
    margin-top: 3px; font-size: 11px; color: #9d9d9d; }
  .sleep-clean { color: #4ec9b0; }
  .sleep-folder { color: #8a8a8a; min-width: 0; overflow: hidden; text-overflow: ellipsis;
    white-space: nowrap; }
  .sleep-left { color: #d7ba7d; min-width: 0; overflow: hidden; text-overflow: ellipsis;
    white-space: nowrap; }
  .asleep-close { font-size: 10px; }
  .agent-type.codex { background: #1a3a5c; color: #61afef; }
  .agent-type.cursor { background: #2a2a4a; color: #b4b4f0; }
  .agent-type.devin { background: #3a2a4a; color: #d4a4e8; }
  .agent-type.kimi { background: #12233d; color: #5b87c9; }
  .agent-type.qodercn { background: #14351e; color: #4ade80; }
  .label {
    font-size: 10px;
    padding: 1px 5px;
    border-radius: 3px;
    background: #3a3a28;
    color: #dcdcaa;
    max-width: 90px;
    overflow: hidden;
    text-overflow: ellipsis;
    white-space: nowrap;
  }
  .label-editor {
    position: absolute;
    top: 3px;
    left: 6px;
    right: 6px;
    z-index: 10;
  }
  .label-editor input {
    width: 100%;
    background: #252526;
    border: 1px solid #569cd6;
    border-radius: 4px;
    color: #d4d4d4;
    font-size: 11px;
    padding: 4px 6px;
    outline: none;
    box-shadow: 0 2px 8px rgba(0,0,0,0.5);
  }
  .ctx-menu {
    position: fixed;
    z-index: 20;
    min-width: 110px;
    max-width: calc(100vw - 8px);
    padding: 3px 0;
    background: #252526;
    border: 1px solid #454545;
    border-radius: 4px;
    box-shadow: 0 4px 12px rgba(0,0,0,0.5);
    outline: none;
    max-width: calc(100vw - 8px);
    max-height: calc(100vh - 8px);
    overflow: auto;
  }
  .ctx-item {
    display: block;
    width: 100%;
    white-space: nowrap;
    border: none;
    background: transparent;
    text-align: left;
    padding: 4px 12px;
    font-size: 11px;
    color: #d4d4d4;
    cursor: pointer;
    overflow-wrap: anywhere;
  }
  .ctx-item:hover, .ctx-item:focus-visible { background: #094771; }
  .ctx-item[data-icon]::before, .ctx-menu:has([data-icon]) .ctx-item:not([data-icon])::before {
    content: attr(data-icon);
    display: inline-block;
    width: 16px;
    color: #9da5b4;
  }
  .ctx-item:hover::before, .ctx-item:focus-visible::before { color: #fff; }
  .ctx-message {
    white-space: pre-line;
    max-width: 215px;
    padding: 6px 12px;
    font-size: 11px;
    overflow-wrap: anywhere;
  }
  .session-name { color: #d4d4d4; font-size: 11px; margin-top: 2px; }
  .fwd-working {
    color: #9d9d9d; font-size: 11px; margin-top: 2px;
    overflow: hidden; text-overflow: ellipsis; white-space: nowrap;
  }
  .fwd-row { display: flex; gap: 6px; align-items: baseline; margin-top: 2px; font-size: 11px; }
  .fwd-item {
    color: #9cdcfe; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; min-width: 0;
  }
  .fwd-rc {
    color: #4ec9b0; border: 1px solid #2f6f62; border-radius: 3px;
    padding: 0 3px; font-size: 10px; flex: none;
  }
  [data-open-url] { cursor: pointer; }
  /* Remote Control off: click to turn it on (only on your turn). */
  .fwd-rc-off {
    color: #808080; background: transparent; border: 1px solid #555; border-radius: 3px;
    padding: 0 3px; font-size: 10px; flex: none; cursor: pointer; text-decoration: line-through;
    font-family: inherit; line-height: inherit;
  }
  .fwd-rc-off:hover:not([aria-disabled="true"]) {
    color: #4ec9b0; border-color: #2f6f62; text-decoration: none;
  }
  .fwd-rc-off[aria-disabled="true"] { cursor: default; opacity: 0.6; }
  /* iTerm2 won't reopen its tabs after it quits (docs/connect-design.md). */
  #restore-note {
    margin-bottom: 8px; padding: 6px 8px; font-size: 11px; color: #d4d4d4;
    background: #3a321a; border-left: 3px solid #d7ba7d; border-radius: 3px;
  }
  #restore-note .restore-why { color: #9d9d9d; margin-top: 2px; }
  #restore-note .restore-actions { display: flex; gap: 10px; margin-top: 5px; flex-wrap: wrap; }
  .app-link { margin-left: 5px; color: #808080; font-weight: normal; }
  .app-link:hover { color: #9cdcfe; text-decoration: none; }
  .card-repo { color: #9d9d9d; margin-right: 6px; }
  .fwd-update {
    color: #1e1e1e; background: #d7ba7d; border: none; border-radius: 3px;
    padding: 1px 6px; font-size: 10px; font-weight: 600; flex: none; cursor: pointer;
  }
  .fwd-update:hover { background: #e8cc8f; }
  .fwd-update-first { color: #d7ba7d; font-size: 10px; flex: none; cursor: help; }
  .fwd-updated { color: #8a8a8a; font-size: 10px; flex: none; cursor: help; }
  .fwd-update-box {
    flex-basis: 100%; display: flex; flex-direction: column; gap: 3px; color: #d7ba7d;
  }
  .fwd-command { display: flex; align-items: center; gap: 6px; }
  .fwd-command code {
    flex: 1; min-width: 0; overflow-wrap: anywhere; color: #d4d4d4;
    font: 10px ui-monospace, Menlo, monospace;
  }
  .fwd-copy {
    flex: none; border: 1px solid #454545; border-radius: 3px; background: transparent;
    color: #d4d4d4; font-size: 10px; padding: 0 5px; cursor: pointer;
  }
  .fwd-copy:hover { background: #3c3c3c; }
  .ctx-item:disabled { color: #6b6b6b; cursor: default; }
  [data-open-url]:hover { text-decoration: underline; }
  .fwd-elsewhere { flex-basis: 100%; }
  .fwd-elsewhere-list { flex-basis: 100%; display: flex; flex-direction: column; gap: 3px; }
  .fwd-elsewhere-item { color: #d4d4d4; }
  .fwd-elsewhere-item .fwd-meta { color: #808080; }
  .branch-row {
    display: flex;
    justify-content: space-between;
    align-items: center;
    margin-top: 2px;
  }
  .branch {
    color: #ce9178;
    font-size: 11px;
    overflow: hidden;
    text-overflow: ellipsis;
    white-space: nowrap;
  }
  .count {
    font-size: 11px;
    color: #808080;
    margin-top: 8px;
    padding-top: 8px;
    border-top: 1px solid #333;
  }
  .no-results {
    color: #666;
    font-style: italic;
    padding: 16px 0;
    text-align: center;
  }
  /* macOS style: a menu bar app's look, following the Mac's light or dark mode. */
  .style-switch {
    display: flex; align-items: center; gap: 8px; margin-top: 10px;
    font-size: 11px; color: #808080;
  }
  .style-switch .seg {
    display: flex; flex: 1; padding: 2px; border-radius: 7px; background: #2d2d2d;
  }
  .style-switch button {
    flex: 1; min-height: 26px; border: 0; border-radius: 5px; background: transparent;
    color: #9d9d9d; font: inherit; font-size: 12px; cursor: pointer;
  }
  .style-switch button[aria-pressed="true"] { background: #4a4a4a; color: #fff; }
  body.macos {
    --bg: #1e1e1e; --ink: #ececec; --soft: rgba(255,255,255,.68); --line: rgba(255,255,255,.1);
    --line2: rgba(255,255,255,.3); --field: rgba(255,255,255,.08); --hover: rgba(255,255,255,.06);
    --on: #4a4a4a; --on-ink: #fff; --lime: #a3e635; --lime-edge: #a3e635;
    --need: #f4a08c; --run: #e5c07b; --ok: #5fd3b8; --left: #e5c07b;
    background: var(--bg); color: var(--ink); font-size: 13px; padding: 10px;
  }
  @media (prefers-color-scheme: light) {
    body.macos {
      --bg: #ffffff; --ink: #1d1d1f; --soft: rgba(0,0,0,.68); --line: rgba(0,0,0,.1);
      --line2: rgba(0,0,0,.3); --field: rgba(0,0,0,.05); --hover: rgba(0,0,0,.05);
      --on: #ffffff; --on-ink: #1d1d1f; --lime: #c5f07a; --lime-edge: #8cc63f;
      --need: #b8341a; --run: #8a5d00; --ok: #0a7560; --left: #8a5d00;
    }
  }
  body.macos .title { color: var(--ink); font-size: 15px; }
  body.macos .refresh-btn { border-color: transparent; color: var(--soft); font-size: 12px; }
  body.macos .refresh-btn:hover {
    color: var(--ink); background: var(--hover); border-color: transparent;
  }
  body.macos .search-box {
    background: var(--field); border: 1px solid transparent; border-radius: 8px;
    color: var(--ink); font-size: 14px; padding: 8px 10px;
  }
  body.macos .search-box::placeholder { color: var(--soft); }
  body.macos .count { border-top-color: var(--line); color: var(--soft); }
  body.macos .style-switch { color: var(--soft); }
  body.macos .style-switch .seg { background: var(--field); }
  body.macos .style-switch button { color: var(--soft); }
  body.macos .style-switch button[aria-pressed="true"] {
    background: var(--on); color: var(--on-ink);
  }
  .m-section {
    display: flex; align-items: center; gap: 8px; padding: 12px 6px 4px;
    border-top: 1px solid var(--line); font-size: 13px; font-weight: 600; color: var(--soft);
  }
  .m-section:first-child { border-top: 0; padding-top: 4px; }
  .m-section span { flex: 1; }
  body.macos .agent.m-row {
    display: flex; flex-direction: column; gap: 8px; min-height: 0;
    margin: 0; padding: 8px 6px; border: 0; border-radius: 8px; background: transparent;
  }
  body.macos .agent.m-row:hover { background: var(--hover); }
  body.macos .agent.m-row.current { background: var(--field); }
  body.macos .agent.m-row.selected { outline: 1px solid var(--line2); }
  .m-top { display: flex; gap: 9px; }
  .m-rail { flex: none; width: 20px; display: flex; flex-direction: column; align-items: center; }
  .m-rail i { flex: 1; width: 1px; margin-top: 4px; margin-bottom: -3px; background: var(--line2); }
  .m-tile {
    flex: none; width: 20px; height: 20px; margin-top: 1px; border-radius: 5px; color: #fff;
    font-size: 11px; font-weight: 700; display: flex; align-items: center; justify-content: center;
  }
  .m-text { flex: 1; min-width: 0; display: flex; flex-direction: column; gap: 2px; }
  .m-title { display: flex; gap: 6px; align-items: baseline; }
  .m-title b {
    flex: 1; min-width: 0; font-size: 14px; font-weight: 500;
    white-space: nowrap; overflow: hidden; text-overflow: ellipsis;
  }
  .m-title small, .m-where, .m-line.soft { color: var(--soft); }
  .m-title small { font-size: 12px; }
  .m-line { font-size: 13px; line-height: 1.35; }
  .m-line.need { color: var(--need); }
  .m-line.run { color: var(--run); }
  .m-where { font-size: 12px; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
  .m-links { display: flex; flex-direction: column; gap: 3px; margin-top: 5px; }
  .m-link { display: flex; align-items: center; gap: 6px; font-size: 12px; }
  .m-link .m-elbow {
    flex: none; width: 9px; height: 9px; margin-top: -6px; border-left: 1px solid var(--line2);
    border-bottom: 1px solid var(--line2); border-bottom-left-radius: 3px;
  }
  .m-link .m-tile { width: 16px; height: 16px; margin: 0; font-size: 9px; border-radius: 4px; }
  .m-link b {
    flex: 1 1 auto; min-width: 0; font-weight: 400;
    white-space: nowrap; overflow: hidden; text-overflow: ellipsis;
  }
  .m-link span { flex: none; color: var(--soft); }
  .m-link span.need { color: var(--need); }
  .m-box {
    padding: 10px; border-radius: 10px; background: var(--field);
    display: flex; flex-direction: column; gap: 8px; cursor: default;
  }
  .m-ask { font-size: 14px; font-weight: 600; line-height: 1.3; }
  .m-ask.ok { color: var(--ok); }
  .m-ask.left { color: var(--left); }
  .m-items {
    display: flex; flex-direction: column; gap: 2px; margin-top: -4px;
    font-size: 13px; line-height: 1.35;
  }
  .m-items .soft { color: var(--soft); }
  .m-buttons { display: flex; flex-wrap: wrap; align-items: center; gap: 6px; }
  .m-buttons button {
    min-height: 32px; padding: 0 12px; border: 1px solid var(--line2); border-radius: 8px;
    background: transparent; color: var(--ink); font: inherit; font-size: 13px; font-weight: 600;
    cursor: pointer;
  }
  .m-buttons button.go { background: var(--lime); border-color: var(--lime-edge); color: #1d2a05; }
  .m-buttons button.m-open {
    margin-left: auto; width: 34px; padding: 0;
    display: flex; align-items: center; justify-content: center;
  }
  .m-buttons button:focus-visible { outline: 2px solid var(--line2); outline-offset: 1px; }
  .m-know { font-size: 12px; line-height: 1.35; color: var(--soft); }
  .m-confirm {
    display: flex; flex-direction: column; gap: 8px; padding-top: 8px;
    border-top: 1px solid var(--line); font-size: 13px;
  }
  .m-sent { font-size: 13px; color: var(--ok); }
</style>
</head>
<body>
  <div class="header">
    <span class="title">Agent Sidebar</span>
    <span>
      <button class="refresh-btn" id="collapse-groups" title="Collapse all custom groups"
              aria-label="Collapse all custom groups" onclick="collapseAllGroups()">&#8648;</button>
      <button class="refresh-btn" id="clear-all" title="Mark all as seen"
              onclick="clearAllDone()">&#10003;</button>
      <button class="refresh-btn" id="toggle-repositories" title="Collapse all repositories"
              aria-label="Collapse all repositories" onclick="toggleCollapseAll()" disabled>
        <svg width="13" height="13" viewBox="0 0 16 16" fill="none" stroke="currentColor"
             stroke-width="1.3" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">
          <path d="M4 4V2h4l1 1h5v2M2 5h4l1 1h6v8H2z"/>
          <path class="repo-toggle-chevron" d="m6.5 8 2 2-2 2"/>
        </svg>
      </button>
      <button class="refresh-btn" id="sort-fwdbuilder" hidden
              title="Sort like fwdbuilder: apps in its order, needs OK and latest first"
              aria-label="Sort like fwdbuilder" onclick="sortLikeFwdbuilder()">&#8645;</button>
      <button class="refresh-btn" onclick="loadSessions()">&#8635;</button>
      <button class="refresh-btn" id="style-toggle" title="Switch to the macOS style"
              aria-label="Switch to the macOS style">&#9680;</button>
    </span>
  </div>
  <div class="header-notes" id="header-notes" hidden><span id="big-sessions"
      class="big-sessions"></span><span id="asleep-sessions" class="big-sessions"></span><button
      type="button" id="asleep-close" class="fwd-link asleep-close"
      title="Close the asleep sessions with nothing left" hidden></button></div>
  <div class="app-bar" id="app-bar" role="group" aria-label="Show one app's sessions" hidden></div>
  <div id="restore-note" role="status" hidden></div>
  <input type="text" class="search-box" id="search"
         placeholder="Search sessions and groups…"
         oninput="searchSessions()">
  <button class="focus-hint" id="focus-hint" onclick="bindPanelWindow()"
          aria-live="polite">Click here to enable the blue focus marker</button>
  <div id="owner-probe" aria-hidden="true"><div style="height: 100px"></div></div>
  <div class="connection-status" id="connection-status" role="status" hidden></div>
  <div class="status-row">
    <div class="connection-status" id="group-status" role="status"></div>
    <button type="button" class="status-close" title="Dismiss" aria-label="Dismiss"
            onclick="document.getElementById('group-status').textContent = ''">&times;</button>
  </div>
  <div id="sessions"><div class="no-results">Loading sessions…</div></div>
  <div class="count" id="count"></div>
  <div id="fwdbuilder" role="status"></div>
  <div class="style-switch">
    <div class="seg" role="group" aria-label="Panel style">
      <button type="button" data-style="terminal" aria-pressed="true">Terminal</button>
      <button type="button" data-style="macos" aria-pressed="false">macOS</button>
    </div>
  </div>

  <script>
    // The panel's look: "terminal" (the cards) or "macos" (menu bar rows), kept in
    // panel.json so every window shows the same.
    let panelStyle = 'terminal';
    async function loadStyle() {
      try {
        const {data} = await panelRequest('/api/style', true);
        setStyle(data.style === 'macos' ? 'macos' : 'terminal');
      } catch (error) {}
    }
    function setStyle(style) {
      panelStyle = style;
      document.body?.classList.toggle('macos', style === 'macos');
      document.querySelectorAll('.style-switch button').forEach(b =>
        b.setAttribute('aria-pressed', String(b.dataset.style === style)));
      const toggle = document.getElementById('style-toggle');
      const other = `Switch to the ${style === 'macos' ? 'Terminal' : 'macOS'} style`;
      toggle.title = other;
      toggle.setAttribute('aria-label', other);
      filterSessions(true);
    }
    async function chooseStyle(style) {
      setStyle(style);
      try {
        await panelRequest('/api/style', true, {
          method: 'POST',
          headers: {'Content-Type': 'application/json'},
          body: JSON.stringify({style}),
        });
      } catch (error) {}
    }
    document.querySelectorAll('.style-switch button').forEach(b =>
      b.addEventListener('click', () => chooseStyle(b.dataset.style)));
    document.getElementById('style-toggle').addEventListener('click', () =>
      chooseStyle(panelStyle === 'macos' ? 'terminal' : 'macos'));

    // Sessions that need you come first. While the pointer is over the panel the order
    // holds still, so a row never moves out from under a click.
    let pointerInPanel = false;
    const heldRanks = new Map();
    document.documentElement?.addEventListener('mouseenter', () => { pointerInPanel = true; });
    document.documentElement?.addEventListener('mouseleave', () => {
      pointerInPanel = false;
      filterSessions();
    });
    function needsYou(s) {
      if (s.agent_state === 'waiting') return true;
      if (s.agent_type !== 'claude' || !yourTurn(s) || s.asleep) return false;
      const e = s.ending;
      return Boolean(e && e.ask && sentAnswers.get(s.id)?.at !== e.at);
    }
    function rank(s) {
      const now = needsYou(s) ? 0 : s.agent_state === 'running' ? 1 : s.agent_type ? 2 : 3;
      if (pointerInPanel && heldRanks.has(s.id)) return heldRanks.get(s.id);
      heldRanks.set(s.id, now);
      return now;
    }

    // What was sent from the panel, until the session moves on: id → {at, text}.
    const sentAnswers = new Map();
    // "Ask" (what's left): id → {stage: 'confirm' | 'asking', at}.
    const asking = new Map();
    function panelUiKey() {
      return JSON.stringify([panelStyle, [...sentAnswers], [...asking]]);
    }

    const TILE_COLORS = ['#c2410c', '#15803d', '#2563eb', '#7c3aed', '#be185d', '#0f766e',
      '#a16207', '#4f46e5'];
    function tileOf(name) {
      const clean = (name || '?').replace(/^fwd ?/i, '').trim() || name || '?';
      let hash = 0;
      for (const c of name || '?') hash = (hash * 31 + c.charCodeAt(0)) >>> 0;
      return {letter: clean[0].toUpperCase(), color: TILE_COLORS[hash % TILE_COLORS.length]};
    }
    function rowName(s) {
      const name = (s.name || '').split(' | ')[0].split(' — ')[0];
      return s.fwd?.name || s.label || (name && name !== s.path ? name : '') || s.repo || 'Session';
    }
    function placeName(s) {
      return s.section?.name || s.repo || (s.root_repo || '').split('/').pop() || '';
    }
    function ago(at) {
      const t = Date.parse(at || '');
      if (!t) return '';
      const minutes = Math.max(0, Math.round((Date.now() - t) / 60000));
      if (minutes < 1) return 'now';
      if (minutes < 60) return `${minutes}m`;
      if (minutes < 1440) return `${Math.floor(minutes / 60)}h`;
      return `${Math.floor(minutes / 1440)}d`;
    }
    const TERMINAL_ICON = '<svg width="18" height="18" viewBox="0 0 24 24" fill="none" ' +
      'stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" ' +
      'aria-hidden="true"><rect x="3" y="4" width="18" height="16" rx="3"/>' +
      '<path d="m7 9 3 3-3 3"/><path d="M12 15h5"/></svg>';
    function openButton(s) {
      return `<button type="button" class="m-open" data-open-tab="${escAttr(s.id)}"
        title="Open its tab" aria-label="Open its tab">${TERMINAL_ICON}</button>`;
    }
    function answerButtons(s, answers) {
      return answers.map(a => `<button type="button" class="go" data-answer="${escAttr(s.id)}"
        data-text="${escAttr(a)}">${esc(a)}</button>`).join('');
    }
    const COMMIT_ASK = 'Please commit and push what you changed in this session.';
    const KEEPS_FILES = 'Close anyway keeps the files on disk, as they are.';

    function statusWord(s) {
      if (needsYou(s)) return ['needs you', 'need'];
      if (s.agent_state === 'running') return ['working', ''];
      if (s.asleep) return ['asleep', ''];
      return s.agent_type ? ['finished', ''] : ['no agent', ''];
    }
    function linkTree(s, depth, seen) {
      return (s.sent_to || []).flatMap(id => {
        const child = allSessions.find(x => x.id === id);
        if (!child || seen.has(id)) return [];
        seen.add(id);
        const tile = tileOf(placeName(child));
        const [word, cls] = statusWord(child);
        return [`<div class="m-link" style="padding-left:${2 + depth * 16}px">
            <span class="m-elbow"></span>
            <span class="m-tile" style="background:${tile.color}">${esc(tile.letter)}</span>
            <b>${esc(rowName(child))}</b><span class="${cls}">· ${esc(word)}</span>
          </div>`, ...linkTree(child, depth + 1, seen)];
      });
    }

    function needsBox(s) {
      const e = s.ending || {};
      const sent = sentAnswers.get(s.id);
      if (sent && sent.at === e.at) {
        return `<div class="m-sent">✓ Sent “${esc(sent.text)}” to its tab</div>`;
      }
      const menu = s.agent_state === 'waiting' || e.menu;
      const ask = e.ask || 'It needs your OK in the tab.';
      const answers = menu ? [] : (e.answers || []);
      return `<div class="m-box">
          <div class="m-ask">${esc(ask)}</div>
          <div class="m-buttons">${answerButtons(s, answers)}${openButton(s)}</div>
          ${e.know ? `<div class="m-know">${esc(e.know)}</div>` : ''}
          ${menu ? '<div class="m-know">Answer this one in the tab.</div>' : ''}
        </div>`;
    }

    function asleepBox(s) {
      const e = s.ending || {};
      const own = s.asleep.left || [];
      const folder = s.asleep.folder || [];
      const question = e.ask && !e.menu ? e.ask : '';
      const mine = e.onlyYou || [];
      const said = Array.isArray(e.left) ? e.left : null;
      const items = [
        ...own.map(x => esc(x)),
        ...(question ? [`Not answered: ${esc(question)}`] : []),
        ...mine.map(x => `For you: ${esc(x)}`),
        ...(said ? said.map(x => `It says: ${esc(x)}`) : []),
        ...(said && !said.length ? ['It says: nothing left'] : []),
        ...folder.map(x =>
          `<span class="soft">In this folder, not from this session: ${esc(x)}</span>`),
      ];
      const leftHere = own.length || question || (said && said.length);
      const heading = leftHere ? ['Left in this session', 'left']
        : mine.length ? ['Left for you', 'left'] : ['Safe to close', 'ok'];
      const state = asking.get(s.id);
      const size = s.size?.context != null ? kTokens(s.size.context) : '';
      const commit = own.some(x => /not committed|not pushed/.test(x));
      const buttons = [
        question && !e.menu ? answerButtons(s, e.answers || []) : '',
        commit ? `<button type="button" class="go" data-answer="${escAttr(s.id)}"
          data-text="${escAttr(COMMIT_ASK)}">Ask it to commit and push</button>` : '',
        `<button type="button" data-close-one="${escAttr(s.id)}">${
          heading[1] === 'ok' ? 'Close it' : mine.length && !leftHere ? 'Done, close it'
            : 'Close anyway'}</button>`,
        state ? '' : `<button type="button" data-ask="${escAttr(s.id)}"
          title="Ask the session what's left${size ? ` (${size} tokens)` : ''}"
          >${size ? `Ask · ${size}` : 'Ask'}</button>`,
        openButton(s),
      ].join('');
      const confirm = state?.stage === 'confirm' ? `<div class="m-confirm">
          <div>This session holds ${esc(size)} tokens. Asking makes Claude re-read all of it,
            which counts against your plan's limits.</div>
          <div class="m-buttons">
            <button type="button" class="go" data-ask-yes="${escAttr(s.id)}">Ask anyway</button>
            <button type="button" data-ask-no="${escAttr(s.id)}">Cancel</button>
          </div></div>` : '';
      const waiting = state?.stage === 'asking'
        ? '<div class="m-know">Asked it. Its answer will show here.</div>' : '';
      return `<div class="m-box">
          <div class="m-ask ${heading[1]}">${heading[0]}</div>
          ${items.length ? `<div class="m-items">${
            items.map(x => `<div>• ${x}</div>`).join('')}</div>` : ''}
          <div class="m-buttons">${buttons}</div>
          ${commit ? `<div class="m-know">${KEEPS_FILES}</div>` : ''}
          ${confirm}${waiting}
        </div>`;
    }

    function macRow(s) {
      const e = s.ending || {};
      const box = needsYou(s) ? needsBox(s) : s.asleep ? asleepBox(s) : '';
      const [word] = statusWord(s);
      const line = needsYou(s) ? ['need', s.agent_state === 'waiting' || e.menu
          ? 'Needs your OK' : 'Your turn']
        : s.agent_state === 'running' ? ['run', s.fwd?.workingOn || 'Working']
        : ['soft', s.fwd?.workingOn || e.said || word];
      const when = s.asleep ? sleptFor(s.asleep.hours) : ago(e.at);
      const asker = s.asked_by ? allSessions.find(x => x.id === s.asked_by) : null;
      const where = [placeName(s), s.branch,
        s.agent_type && s.agent_type !== 'claude' ? s.agent_type : '',
        asker ? `asked by ${rowName(asker)}` : ''].filter(Boolean).join(' · ');
      const links = linkTree(s, 0, new Set([s.id]));
      const classes = ['agent', 'm-row', s.focused && 'current',
        selectedSessions.has(s.id) && 'selected'].filter(Boolean).join(' ');
      return `<div class="${classes}" data-session="${escAttr(s.id)}">
          <div class="m-top">
            <div class="m-rail">
              ${tileHtml(s)}
              ${box ? '<i></i>' : ''}
            </div>
            <div class="m-text">
              <div class="m-title"><b>${esc(rowName(s))}</b><small>${esc(when)}</small></div>
              <div class="m-line ${line[0]}">${esc(line[1])}</div>
              ${where ? `<div class="m-where">${esc(where)}</div>` : ''}
              ${links.length ? `<div class="m-links">${links.join('')}</div>` : ''}
            </div>
          </div>
          ${box}
        </div>`;
    }

    function buildMac(sessions) {
      const asleepSafe = sessions.filter(safeToClose).length;
      const sections = [
        ['Needs you', sessions.filter(s => rank(s) === 0)],
        ['Working', sessions.filter(s => rank(s) === 1)],
        ['Asleep or finished', sessions.filter(s => rank(s) === 2)],
        ['Other tabs', sessions.filter(s => rank(s) === 3)],
      ];
      return sections.filter(([, rows]) => rows.length).map(([name, rows]) => {
        const close = name === 'Asleep or finished' && asleepSafe
          ? `<button type="button" class="refresh-btn" data-close-safe
              >Close ${asleepSafe} safe</button>`
          : '';
        return `<div class="m-section"><span>${name}</span>${close}</div>` +
          rows.map(macRow).join('');
      }).join('');
    }

    function safeToClose(s) {
      return Boolean(s.asleep && !s.asleep.left.length && !(s.ending?.ask && !s.ending?.menu) &&
        !(s.ending?.left || []).length && !(s.ending?.onlyYou || []).length);
    }
    async function sendAnswer(sessionId, text, askLeft = false) {
      const s = allSessions.find(x => x.id === sessionId);
      const status = document.getElementById('group-status');
      status.textContent = askLeft ? 'Asking…' : 'Sending…';
      try {
        const result = await panelRequest('/api/answer', true, {
          method: 'POST',
          headers: {'Content-Type': 'application/json'},
          body: JSON.stringify(askLeft ? {session: sessionId, askLeft: true}
            : {session: sessionId, text, at: s?.ending?.at ?? null}),
        }, 25000);
        if (result.data.ok) {
          status.textContent = '';
          if (askLeft) asking.set(sessionId, {stage: 'asking', at: s?.ending?.at});
          else sentAnswers.set(sessionId, {at: s?.ending?.at, text});
        } else {
          status.textContent = `Not sent: ${result.data.message}`;
          asking.delete(sessionId);
        }
      } catch (error) {
        status.textContent = 'Could not confirm it was sent. Check the tab.';
        asking.delete(sessionId);
      }
      filterSessions(true);
      await loadSessions();
    }
    function askLeft(sessionId) {
      const s = allSessions.find(x => x.id === sessionId);
      if (s?.size && s.size.level && s.size.level !== 'ok') {
        asking.set(sessionId, {stage: 'confirm', at: s.ending?.at});
        filterSessions(true);
      } else {
        sendAnswer(sessionId, '', true);
      }
    }
    // A new message from the session ends "Asked it…" and a sent answer.
    function forgetStale(sessions) {
      for (const [id, value] of [...asking]) {
        const s = sessions.find(x => x.id === id);
        if (!s || (value.stage === 'asking' && s.ending?.at !== value.at)) asking.delete(id);
      }
      for (const [id, value] of [...sentAnswers]) {
        const s = sessions.find(x => x.id === id);
        if (!s || s.ending?.at !== value.at) sentAnswers.delete(id);
      }
    }
    function handleMacClick(e) {
      const target = e.target.closest(
        '[data-answer], [data-ask], [data-ask-yes], [data-ask-no], [data-close-one], ' +
        '[data-open-tab], [data-close-safe], .m-box');
      if (!target) return false;
      e.stopPropagation();
      const d = target.dataset;
      if (d.answer) sendAnswer(d.answer, d.text);
      else if (d.ask) askLeft(d.ask);
      else if (d.askYes) sendAnswer(d.askYes, '', true);
      else if (d.askNo) { asking.delete(d.askNo); filterSessions(true); }
      else if (d.openTab) focusSession(d.openTab);
      else if (d.closeOne) {
        const s = allSessions.find(x => x.id === d.closeOne);
        if (s) closeSessionsMenu([s], e.clientX, e.clientY, false);
      } else if ('closeSafe' in d) {
        const safe = allSessions.filter(safeToClose);
        if (safe.length) closeSessionsMenu(safe, e.clientX, e.clientY, true);
      }
      return true;
    }

    let allSessions = [];
    // Running→done transitions flash the card once. The delay keeps a re-render
    // inside the flash window from restarting it.
    const lastStates = new Map();
    const finishedAt = new Map();
    const FLASH_MS = 600;
    let focusedIndex = -1;
    // The browsing-context name survives reloads and belongs to this WebView.
    // localStorage/cookies would share ownership between different panels.
    const panelWindowPrefix = 'agentsidebar:window:';
    let panelWindowId = typeof window.name === 'string' &&
      window.name.startsWith(panelWindowPrefix)
      ? window.name.slice(panelWindowPrefix.length) : '';
    document.getElementById('focus-hint').hidden = !!panelWindowId;
    let bindingWindow = null;
    let panelFocusEpoch = 0;
    let eventsSource = null;

    // Bound the entire request, including JSON decoding. The deadline also
    // releases callers if a stalled transport fails to honour cancellation.
    async function panelRequest(url, json = false, options = {}, deadline = 8000) {
      const controller = new AbortController();
      let timer;
      try {
        return await Promise.race([
          (async () => {
            const response = await fetch(url, {...options, signal: controller.signal});
            if (response.ok === false) {
              const error = new Error('HTTP ' + response.status);
              error.status = response.status;
              throw error;
            }
            return json ? {response, data: await response.json()} : response;
          })(),
          new Promise((resolve, reject) => {
            timer = setTimeout(() => {
              controller.abort();
              reject(new Error('Request timed out'));
            }, deadline);
          }),
        ]);
      } finally {
        clearTimeout(timer);
      }
    }

    function connectionStatus(message) {
      const status = document.getElementById('connection-status');
      if (status.textContent !== message) status.textContent = message;
      if (status.hidden !== !message) status.hidden = !message;
    }

    function panelUrl(path) {
      return panelWindowId ? path + '?window=' + encodeURIComponent(panelWindowId) : path;
    }

    // Passing stillOwner marks a background attempt: it may recheck a bound
    // panel and stays silent, since the next activation retries anyway.
    async function bindPanelWindow(stillOwner) {
      if (panelWindowId && !stillOwner) return true;
      if (bindingWindow) return bindingWindow;
      const hint = document.getElementById('focus-hint');
      if (!stillOwner) hint.textContent = 'Connecting focus marker…';
      const epoch = panelFocusEpoch;
      bindingWindow = (async () => {
        try {
          const {data} = await panelRequest('/api/panel-window', true);
          // WKWebView's hasFocus() can stay false after a real click. A blur
          // during the handshake, rather than that flag, invalidates ownership.
          if (!data.window_id || epoch !== panelFocusEpoch ||
              (stillOwner && !stillOwner())) return false;
          if (data.window_id === panelWindowId) return true;
          panelWindowId = data.window_id;
          window.name = panelWindowPrefix + panelWindowId;
          hint.hidden = true;
          connectEvents();
          loadSessions();
          return true;
        } catch(e) {
          return false;
        }
      })();
      try {
        return await bindingWindow;
      } finally {
        bindingWindow = null;
        if (!panelWindowId && !stillOwner) {
          hint.textContent = 'Focus connection failed. Click here to retry.';
        }
      }
    }

    // Unlike hasFocus(), this needs no click: it reads only whether the
    // panel's own window is key, so other panels' windows cannot claim it.
    function ownerWindowIsKey() {
      const probe = document.getElementById('owner-probe');
      // WebKit re-resolves the scrollbar style only when it is rebuilt.
      probe.style.overflow = 'hidden';
      void probe.offsetWidth;
      probe.style.overflow = '';
      return probe.offsetWidth - probe.clientWidth === 1;
    }
    // WebKit drops a rule it cannot parse. Without :window-inactive every
    // panel would read as key and claim the current window, so leave binding
    // to clicks instead.
    const ownerProbeSupported = [...document.styleSheets].some(sheet =>
      [...sheet.cssRules].some(rule => (rule.selectorText || '').includes(':window-inactive')));
    let ownerWasKey = false;
    let lastOwnerProbeAt = -Infinity;
    function checkOwnerWindow() {
      if (document.hidden || !ownerProbeSupported || bindingWindow) return;
      // First binding stays fast; afterwards this only repairs ownership.
      // Pane markers arrive over the event connection and never wait on the scrollbar probe.
      const now = Date.now();
      if (now - lastOwnerProbeAt < (panelWindowId ? 1000 : 250)) return;
      lastOwnerProbeAt = now;
      const isKey = ownerProbeSupported && ownerWindowIsKey();
      // Unbound panels retry while key; bound ones recheck once per
      // activation so a wrong binding corrects itself.
      if (isKey && (!panelWindowId || !ownerWasKey)) bindPanelWindow(ownerWindowIsKey);
      ownerWasKey = isKey;
    }
    setInterval(checkOwnerWindow, 250);

    // Auto-focus search input when the Toolbelt panel gets focus.
    // Use multiple strategies since embedded WebViews may not fire focus events.
    // Never steal focus from an open context menu or label editor.
    function focusSearch() {
      if (pointerDown || ctxMenu || labelEditorOpen || dragging) return;
      document.getElementById('search').focus({ preventScroll: true });
    }
    let hadFocus = document.hasFocus();
    window.addEventListener('focus', focusSearch);
    document.addEventListener('visibilitychange', () => {
      if (!document.hidden) focusSearch();
    });
    setInterval(() => {
      const hasFocus = document.hasFocus();
      if (hasFocus && !hadFocus) focusSearch();
      hadFocus = hasFocus;
    }, 200);

    document.addEventListener('keydown', (e) => {
      bindPanelWindow();
      // The context menu and label editor handle their own keys.
      if (ctxMenu || labelEditorOpen) return;
      if (e.key === 'Enter' && e.target?.closest?.('button')) return;
      const items = getAgentElements();
      const search = document.getElementById('search');

      if (e.key === 'ContextMenu' || (e.shiftKey && e.key === 'F10')) {
        const target = e.target?.closest?.('.custom-group-header') || items[focusedIndex];
        if (!target) return;
        e.preventDefault();
        const {left, bottom} = target.getBoundingClientRect();
        openActions(target, left, bottom);
      } else if (e.key === 'ArrowDown') {
        e.preventDefault();
        if (items.length === 0) return;
        focusedIndex = Math.min(focusedIndex + 1, items.length - 1);
        updateFocus(items);
      } else if (e.key === 'ArrowUp') {
        e.preventDefault();
        if (focusedIndex <= 0) {
          // Go back to search box
          focusedIndex = -1;
          clearFocus(items);
          search.focus();
        } else {
          focusedIndex--;
          updateFocus(items);
        }
      } else if (e.key === 'Enter' && focusedIndex >= 0 && focusedIndex < items.length) {
        e.preventDefault();
        items[focusedIndex].click();
      } else if (e.key === 'Escape') {
        clearSelection();
        focusedIndex = -1;
        clearFocus(items);
        search.focus();
        search.select();
      }
    });

    function getAgentElements() {
      return [...document.querySelectorAll('.agent')];
    }

    function updateFocus(items) {
      clearFocus(items);
      if (focusedIndex >= 0 && focusedIndex < items.length) {
        items[focusedIndex].classList.add('focused');
        items[focusedIndex].scrollIntoView({ block: 'nearest' });
        // Remove focus from search so arrow keys don't move cursor
        document.getElementById('search').blur();
      }
    }

    function clearFocus(items) {
      for (const el of items) el.classList.remove('focused');
    }

    // A refresh rewriting the row eats the click, so defer DOM writes until
    // the button is released. Click fires just after pointerup, so keep
    // suppressing briefly or a refresh in that gap still swallows the click.
    let pointerDown = false;
    let pointerSeq = 0;
    let cardPress = null;
    document.addEventListener('pointerdown', (e) => {
      bindPanelWindow();
      pointerDown = true;
      const seq = ++pointerSeq;
      // Window changes can interrupt pointerup/click in the Toolbelt WebView.
      // Bound the render guard even when the release event never arrives.
      setTimeout(() => { if (pointerSeq === seq) pointerDown = false; }, 1000);
      const card = e.target.closest && e.target.closest('.agent');
      cardPress = card && !ctxMenu && !labelEditorOpen && e.button === 0 &&
        !isSelectClick(e) && !e.target.closest('.label-editor') &&
        // Buttons and links on a card do their own thing, not focus the pane.
        !e.target.closest(
          '.card-menu, [data-open-url], [data-restart], [data-rc-on], [data-compact], ' +
          '.m-box, [data-close-safe]') &&
        (!e.pointerType || e.pointerType === 'mouse')
        ? {session: card.dataset.session, x: e.clientX, y: e.clientY, activated: false}
        : null;
    }, true);
    function matchesCardPress(e, card) {
      return cardPress && card?.dataset.session === cardPress.session &&
        Math.abs(e.clientX - cardPress.x) < 5 && Math.abs(e.clientY - cardPress.y) < 5;
    }
    document.addEventListener('pointerup', (e) => {
      const seq = pointerSeq;
      setTimeout(() => { if (pointerSeq === seq) pointerDown = false; }, 300);
      // Activate on release before an iTerm window switch can swallow the click.
      const card = e.target.closest?.('.agent');
      if (e.button === 0 && matchesCardPress(e, card) &&
          !e.target.closest('.label-editor')) {
        cardPress.activated = true;
        focusSession(cardPress.session);
      }
    }, true);
    document.addEventListener('pointercancel', () => {
      pointerDown = false;
      cardPress = null;
    }, true);
    window.addEventListener('blur', () => {
      pointerDown = false;
      panelFocusEpoch++;
    });

    // Collapsed repositories and groups persist across re-renders.
    const collapsedRepos = new Set();
    const collapsedGroups = new Set();
    let closingGroup = false;
    let dragging = null;
    let dropTarget = null;
    let dropStyle = '';
    const groupColors = [
      ['Blue', '#79b8f3'], ['Green', '#71c9a2'], ['Purple', '#c1a0ec'],
      ['Orange', '#f1ad79'], ['Pink', '#eaa1c5'], ['Yellow', '#e2c477'],
    ];
    const sessionsPanel = document.getElementById('sessions');
    const repoToggle = document.getElementById('toggle-repositories');

    sessionsPanel.addEventListener('click', (e) => {
      if (handleMacClick(e)) return;
      // fwdbuilder links on a card open in the browser instead of focusing the pane.
      const link = e.target.closest('[data-open-url]');
      if (link) {
        e.stopPropagation();
        openFwdbuilderUrl(link.dataset.openUrl);
        return;
      }
      const menuButton = e.target.closest('.card-menu');
      if (menuButton) {
        e.stopPropagation();
        const rect = menuButton.getBoundingClientRect();
        openActions(menuButton.closest('.agent'), rect.right, rect.bottom);
        return;
      }
      const compactTarget = e.target.closest('[data-compact]');
      if (compactTarget) {
        e.stopPropagation();
        if (compactTarget.getAttribute('aria-disabled') !== 'true') {
          compactSession(compactTarget.dataset.compact);
        }
        return;
      }
      const rcButton = e.target.closest('[data-rc-on]');
      if (rcButton) {
        e.stopPropagation();
        if (rcButton.getAttribute('aria-disabled') !== 'true') {
          turnOnRemoteControl(rcButton.dataset.rcOn);
        }
        return;
      }
      const update = e.target.closest('[data-restart]');
      if (update) {
        e.stopPropagation();
        const session = allSessions.find(s => s.id === update.dataset.restart);
        if (session) restartSessions([session], e.clientX, e.clientY);
        return;
      }
      const groupToggle = e.target.closest('.group-toggle');
      if (groupToggle) {
        const id = groupToggle.closest('.custom-group').dataset.group;
        if (!collapsedGroups.delete(id)) collapsedGroups.add(id);
        filterSessions(true);
        if (e.detail === 0) {
          document.querySelector(`.custom-group[data-group="${id}"] .group-toggle`)
            ?.focus({preventScroll: true});
        }
        return;
      }
      const header = e.target.closest('.repo-header');
      if (header) {
        toggleGroup(header.parentElement.dataset.key);
        return;
      }
      const card = e.target.closest('.agent');
      if (card && isSelectClick(e)) {
        selectCard(card);
        return;
      }
      if (card) {
        clearSelection();
        const clickedSessionId = card.dataset.session;
        const keyboardClick = e.detail === 0;
        const alreadyActivated = !keyboardClick && cardPress?.activated &&
          matchesCardPress(e, card);
        cardPress = null;
        if (alreadyActivated) return;
        const hit = !keyboardClick && document.elementFromPoint && Number.isFinite(e.clientX)
          ? document.elementFromPoint(e.clientX, e.clientY) : null;
        const hitCard = hit && hit.closest ? hit.closest('.agent') : null;
        // elementFromPoint reflects the card currently visible beneath the
        // pointer. This avoids both stale WebKit click targets and stale press
        // state carried across an iTerm window switch.
        const sessionId = hitCard ? hitCard.dataset.session : clickedSessionId;
        focusSession(sessionId);
      }
    });

    // Selected session IDs; persists across re-renders like the collapsed sets.
    const selectedSessions = new Set();
    const isSelectClick = e => e.metaKey || e.ctrlKey || e.shiftKey;

    function selectCard(card) {
      const id = card.dataset.session;
      if (!selectedSessions.delete(id)) selectedSessions.add(id);
      filterSessions(true);
    }

    function clearSelection() {
      if (!selectedSessions.size) return;
      selectedSessions.clear();
      filterSessions(true);
    }

    // Keep polling from replacing cards while a menu or editor is open.
    let ctxMenu = null;
    let labelEditorOpen = false;

    sessionsPanel.addEventListener('contextmenu', (e) => {
      const header = e.target.closest('.repo-header');
      if (header) {
        e.preventDefault();
        openSectionMenu(header.parentElement.dataset.key, e.clientX, e.clientY);
        return;
      }
      const target = e.target.closest('.custom-group-header, .agent');
      if (!target) return;
      e.preventDefault();
      if (selectedSessions.size > 1 && selectedSessions.has(target.dataset.session)) {
        openSelectionMenu(e.clientX, e.clientY);
      } else {
        openActions(target, e.clientX, e.clientY);
      }
    });

    function openActions(target, x, y) {
      if (target.classList.contains('agent')) openCtxMenu(target.dataset.session, x, y);
      else openGroupMenu(target, x, y);
    }

    sessionsPanel.addEventListener('dragstart', (e) => {
      const source = e.target.closest('.custom-group-header, .agent');
      if (!source) return;
      if (ctxMenu || labelEditorOpen) {
        e.preventDefault();
        return;
      }
      cardPress = null;
      dragging = {
        repo: source.closest('.repo-group').dataset.key,
        group: source.closest('.custom-group')?.dataset.group || '',
        session: source.closest('.agent')?.dataset.session || '',
      };
      pointerDown = false;
      e.dataTransfer.effectAllowed = 'move';
      // WebKit needs a payload to start a drag. Keep the IDs in the panel.
      e.dataTransfer.setData('text/plain', dragging.session ? 'Move session' : 'Move group');
    });

    function insertionTarget(area, target, rect, clientY) {
      const before = clientY < rect.top + rect.height / 2;
      return {area, target, before, style: before ? 'drop-before' : 'drop-after'};
    }

    function dragDestination(e) {
      if (!dragging || e.target.closest('.repo-group')?.dataset.key !== dragging.repo) return null;
      const card = e.target.closest('.agent');
      const groupArea = e.target.closest('.custom-group');
      const group = groupArea?.dataset.group || '';
      if (dragging.session) {
        if (group === dragging.group) {
          if (!card || card.dataset.session === dragging.session) return null;
          return insertionTarget(card, `session:${card.dataset.session}`,
            card.getBoundingClientRect(), e.clientY);
        }
        const header = e.target.closest('.custom-group-header');
        if (!dragging.group && header) {
          const rect = header.getBoundingClientRect();
          // The center accepts a new member, while the edges place a loose card beside the group.
          if (Math.abs(e.clientY - rect.top - rect.height / 2) > rect.height / 4)
            return insertionTarget(groupArea, `group:${group}`, rect, e.clientY);
        }
        const area = groupArea || e.target.closest('.repo-header');
        return area ? {area, group, style: 'drop-target'} : null;
      }
      if (group === dragging.group) return null;
      if (groupArea) return insertionTarget(groupArea, `group:${group}`,
        groupArea.querySelector('.custom-group-header').getBoundingClientRect(), e.clientY);
      return card ? insertionTarget(card, `session:${card.dataset.session}`,
        card.getBoundingClientRect(), e.clientY) : null;
    }

    function highlightDropTarget(target, style = '') {
      if (dropTarget === target && dropStyle === style) return;
      dropTarget?.classList.remove(dropStyle);
      dropTarget = target;
      dropStyle = style;
      dropTarget?.classList.add(style);
    }

    sessionsPanel.addEventListener('dragover', (e) => {
      const destination = dragDestination(e);
      highlightDropTarget(destination?.area || null, destination?.style);
      if (!destination) return;
      e.preventDefault();
      e.dataTransfer.dropEffect = 'move';
    });
    sessionsPanel.addEventListener('dragleave', (e) => {
      if (dropTarget && !dropTarget.contains(e.relatedTarget)) highlightDropTarget(null);
    });
    sessionsPanel.addEventListener('drop', (e) => {
      const destination = dragDestination(e);
      if (!destination) return;
      e.preventDefault();
      const {session, group} = dragging;
      dragging = null;
      highlightDropTarget(null);
      editGroup(destination.target ? {
        action: 'reorder', ...(session ? {session} : {group}),
        target: destination.target, before: destination.before,
      } : {action: 'move', session, group: destination.group});
    });
    document.addEventListener('dragend', () => {
      dragging = null;
      highlightDropTarget(null);
    });

    // A menu entry that asks "Cancel / <label>" before running a group change.
    function confirmItem(label, message, run, x, y) {
      return [`${label}…`, () => openMenu([['Cancel', () => {}], [label, run]], x, y, message)];
    }

    function openCtxMenu(sessionId, x, y) {
      const session = allSessions.find(s => s.id === sessionId);
      const items = [
        ['Add to group…', () => openGroupPicker(session, x, y)],
        ['Label…', () => openLabelEditor(sessionId)],
        ['Focus session', () => focusSession(sessionId)],
      ];
      if (session?.group) {
        items.splice(1, 0, confirmItem('Remove from group',
          `Remove this session from “${session.group.name}”?`,
          () => editGroup({action: 'move', session: sessionId}), x, y));
      }
      if (session?.agent_state === 'awaiting_user')
        items.push(['Mark as read', () => markSessionRead(sessionId)]);
      if (session?.fwd) {
        items.push(session.fwd.status === 'idle' && session.fwd.claudeSessionId
          ? ['Restart session', () => restartSessions([session], x, y)]
          : ['Restart session (only on your turn)', () => {}, {disabled: true}]);
      }
      if (session?.asleep) {
        items.push(['Close session…', () => closeSessionsMenu([session], x, y, false)]);
        items.push([`Asleep ${sleptFor(session.asleep.hours)} · ` +
          (session.asleep.left.join(' · ') || 'nothing left'), () => {}, {disabled: true}]);
        for (const pending of session.asleep.folder || []) {
          items.push([pending, () => {}, {disabled: true}]);
        }
      }
      const info = session?.agent_type === 'claude' ? sizeInfo(session) : '';
      if (info) {
        items.push(yourTurn(session)
          ? ['Compact session (/compact)', () => compactSession(sessionId)]
          : ['Compact session (only on your turn)', () => {}, {disabled: true}]);
        items.push([info, () => {}, {disabled: true}]);
      }
      if (session) {
        const siblings = itemsInRepo(session.root_repo || '');
        const keys = session.group
          ? (siblings.find(([key]) => key === `group:${session.group.id}`)?.[1] || [])
            .map(row => `session:${row.id}`)
          : siblings.map(([key]) => key);
        addReorderActions(items, keys, `session:${sessionId}`, {session: sessionId});
      }
      openMenu(items, x, y);
    }

    function sidebarItems(sessions) {
      const items = new Map();
      for (const s of sessions) {
        const key = s.group ? `group:${s.group.id}` : `session:${s.id}`;
        if (!items.has(key)) items.set(key, []);
        items.get(key).push(s);
      }
      for (const rows of items.values()) {
        rows.sort((a, b) => (a.group_position ?? 0) - (b.group_position ?? 0));
      }
      return [...items].sort(([, a], [, b]) =>
        (a[0].sidebar_position ?? 0) - (b[0].sidebar_position ?? 0));
    }

    function itemsInRepo(repo) {
      return sidebarItems(allSessions.filter(s => (s.root_repo || '') === repo));
    }

    function addReorderActions(items, keys, key, source) {
      const index = keys.indexOf(key);
      if (index < 0) return;
      const above = keys[index - 1];
      const below = keys[index + 1];
      if (above) items.push(['Move up', () => editGroup({
        action: 'reorder', ...source, target: above, before: true,
      })]);
      if (below) items.push(['Move down', () => editGroup({
        action: 'reorder', ...source, target: below, before: false,
      })]);
    }

    function openGroupPicker(session, x, y) {
      if (session) pickGroup([session], x, y);
    }

    function pickGroup(sessions, x, y) {
      const ids = sessions.map(s => s.id);
      const groups = itemsInRepo(sessions[0].root_repo || '')
        .map(([, rows]) => rows[0].group).filter(Boolean);
      const items = [['New group…', () => openTextEditor(
        sessionCard(ids[0]), '', 'Group name', name => {
          if (name) editGroup({action: 'create', sessions: ids, name,
            color: groupColors[groups.length % groupColors.length][1]});
        })]];
      for (const group of groups) {
        if (sessions.some(s => s.group?.id !== group.id))
          items.push([group.name, () => editGroup({
            action: 'move', sessions: ids, group: group.id,
          })]);
      }
      openMenu(items, x, y);
    }

    function openSelectionMenu(x, y) {
      const sessions = allSessions.filter(s => selectedSessions.has(s.id));
      if (!sessions.length) return;
      const ids = sessions.map(s => s.id);
      const count = `${ids.length} ${ids.length === 1 ? 'session' : 'sessions'}`;
      const items = [];
      // Groups are repo-scoped, so grouping only applies to one repo's sessions.
      if (new Set(sessions.map(s => s.root_repo || '')).size === 1)
        items.push([`Add ${count} to group…`, () => pickGroup(sessions, x, y)]);
      if (sessions.some(s => s.group))
        items.push(confirmItem('Remove from group', `Remove ${count} from their groups?`,
          () => editGroup({action: 'move', sessions: ids}), x, y));
      if (!closingGroup) {
        items.push([`Close ${count}…`, () => openMenu([
          ['Cancel', () => {}],
          [`Close ${count}`, () => {
            selectedSessions.clear();
            editGroup({action: 'close', sessions: ids});
          }],
        ], x, y, `Close ${count}? Running commands may stop.`)]);
      }
      items.push(['Clear selection', clearSelection]);
      openMenu(items, x, y);
    }

    function openGroupMenu(header, x, y) {
      const id = header.closest('.custom-group').dataset.group;
      const itemsInOrder = itemsInRepo(header.closest('.repo-group').dataset.key);
      const index = itemsInOrder.findIndex(([key]) => key === `group:${id}`);
      const group = itemsInOrder[index]?.[1][0].group;
      if (!group) return;
      const items = [
        ['Rename group…', () => openTextEditor(header, group.name, 'Group name', name => {
          if (name) editGroup({action: 'rename', group: id, name});
        })],
        ['Change color…', () => openMenu(groupColors.map(([name, color]) =>
          [name, () => editGroup({action: 'recolor', group: id, color})]), x, y)],
      ];
      addReorderActions(items, itemsInOrder.map(([key]) => key), `group:${id}`, {group: id});
      items.push(confirmItem('Ungroup sessions',
        `Dissolve “${group.name}”? Its sessions stay open.`,
        () => editGroup({action: 'ungroup', group: id}), x, y));
      if (!closingGroup) {
        items.push(['Close group…', () => {
          const sessions = itemsInOrder[index][1].map(s => s.id);
          const count = `${sessions.length} ${sessions.length === 1 ? 'session' : 'sessions'}`;
          openMenu([
            ['Cancel', () => {}],
            [`Close ${count}`, () => editGroup({action: 'close', group: id, sessions})],
          ], x, y, `Close “${group.name}” and its ${count}? Running commands may stop.`);
        }]);
      }
      openMenu(items, x, y);
    }

    // Leading glyph per action, drawn from data-icon so the label text stays plain.
    const menuIcons = [
      [/^Cancel/, '↩'], [/^Close/, '✕'], [/^Add .*group/, '⊕'], [/^New group/, '+'],
      [/^(Label|Rename)/, '✎'], [/^Focus/, '◎'], [/^Remove from group/, '⊖'],
      [/^Ungroup/, '⊘'], [/^Mark as read/, '✓'], [/^Move up/, '↑'], [/^Move down/, '↓'],
      [/^Change color/, '◐'], [/^Clear selection/, '↺'], [/^Restart/, '↻'], [/^Sort/, '⇅'],
      [/^Compact/, '⇣'],
    ];

    function openMenu(items, x, y, message = '') {
      closeCtxMenu();
      closeLabelEditor();
      const menu = document.createElement('div');
      menu.className = 'ctx-menu';
      if (message) {
        const prompt = document.createElement('div');
        prompt.className = 'ctx-message';
        prompt.textContent = message;
        menu.appendChild(prompt);
        menu.setAttribute('role', 'group');
        menu.setAttribute('aria-label', message);
      }
      for (const [label, action, options] of items) {
        const item = document.createElement('button');
        item.type = 'button';
        item.className = 'ctx-item';
        item.textContent = label;
        if (options?.disabled) item.disabled = true;
        const icon = menuIcons.find(([re]) => re.test(label))?.[1];
        if (icon) item.dataset.icon = icon;
        item.addEventListener('click', (e) => {
          e.stopPropagation();
          closeCtxMenu();
          action();
        });
        menu.appendChild(item);
      }
      document.body.appendChild(menu);
      menu.style.left = Math.max(4, Math.min(x, window.innerWidth - menu.offsetWidth - 4)) + 'px';
      menu.style.top = Math.max(4, Math.min(y, window.innerHeight - menu.offsetHeight - 4)) + 'px';
      // Focus the menu so the webview actually receives the Esc key — a
      // right-click alone does not move keyboard focus off the terminal.
      menu.tabIndex = -1;
      ctxMenu = menu;
      (message ? menu.querySelector('.ctx-item') : menu).focus({ preventScroll: true });
    }

    async function editGroup(change) {
      const status = document.getElementById('group-status');
      const closing = change.action === 'close';
      if (closing) {
        if (closingGroup) return;
        closingGroup = true;
        status.textContent = 'Waiting for iTerm2 to close sessions…';
      } else if (!closingGroup) {
        status.textContent = '';
      }
      try {
        const result = await panelRequest('/api/groups', closing, {
          method: 'POST',
          headers: {'Content-Type': 'application/json'},
          body: JSON.stringify(change),
        }, closing ? 120000 : 8000);
        if (closing) {
          const {closed, total} = result.data;
          status.textContent = closed === total ? '' : `Closed ${closed} of ${total} sessions.`;
        }
      } catch (error) {
        if (closing) {
          status.textContent = error.status === 409
            ? `${change.group ? 'Group' : 'Selection'} changed or is closing. ` +
              'Check its sessions and try again.'
            : 'Could not confirm the close result. Check which sessions are still open.';
        } else {
          status.textContent = change.action === 'reorder'
            ? 'Could not reorder items. Try again.' : 'Could not update group. Try again.';
        }
      } finally {
        if (closing) closingGroup = false;
      }
      await loadSessions();
    }

    function closeCtxMenu() {
      if (ctxMenu) { ctxMenu.remove(); ctxMenu = null; }
    }

    // While a menu or the label editor is open, the first outside click is
    // spent dismissing it — captured here so it can't also jump to a session,
    // toggle a group, or hit a header button underneath.
    document.addEventListener('click', (e) => {
      if (ctxMenu) {
        if (ctxMenu.contains(e.target)) return;
        e.preventDefault();
        e.stopPropagation();
        closeCtxMenu();
      } else if (labelEditorOpen && !e.target.closest('.label-editor')) {
        e.preventDefault();
        e.stopPropagation();
        closeLabelEditor();
      }
    }, true);
    document.addEventListener('keydown', (e) => {
      if (e.key === 'Escape') closeCtxMenu();
    });
    // Clicks outside the webview never reach the page; the window blur does.
    window.addEventListener('blur', closeCtxMenu);

    async function markSessionRead(sessionId) {
      try {
        await panelRequest('/api/clear?session=' + encodeURIComponent(sessionId));
      } catch(e) {}
      acknowledgeCard(sessionId);
    }

    // Mirror renderCard's done→idle output exactly — keeps markRendered()
    // truthful without a DOM swap.
    function markCardIdle(card) {
      card.classList.remove('awaiting-user');
      card.classList.add('idle');
      const status = card.querySelector('.status');
      if (status) status.innerHTML = '&#9675; your turn';
    }

    function acknowledgeCard(sessionId) {
      const s = allSessions.find(x => x.id === sessionId);
      if (!s || s.agent_state !== 'awaiting_user') return;
      const currentLayout = renderKey(filteredSessions()) === lastRenderedInput;
      s.agent_state = 'idle';
      s.awaiting_user = false;
      const card = document.querySelector(`.agent[data-session="${sessionId}"]`);
      if (card) markCardIdle(card);
      if (s.group) {
        const summary = document.querySelector(
          `.custom-group[data-group="${s.group.id}"] .group-summary`);
        if (summary) summary.textContent = groupSummary(
          filteredSessions().filter(row => row.group?.id === s.group.id));
      }
      if (currentLayout) markRendered();
    }

    function sessionCard(sessionId) {
      return document.querySelector(`.agent[data-session="${CSS.escape(sessionId)}"]`);
    }

    function openLabelEditor(sessionId) {
      const session = allSessions.find(s => s.id === sessionId);
      openTextEditor(sessionCard(sessionId), session?.label || '', 'Label…',
        label => saveLabel(sessionId, label));
    }

    function openTextEditor(anchor, value, title, save) {
      if (!anchor || !anchor.isConnected) return;
      closeLabelEditor();
      const wrap = document.createElement('div');
      wrap.className = 'label-editor';
      const input = document.createElement('input');
      input.value = value;
      input.placeholder = title;
      input.setAttribute('aria-label', title);
      input.maxLength = 40;
      wrap.appendChild(input);
      wrap.addEventListener('click', e => e.stopPropagation());
      anchor.appendChild(wrap);
      labelEditorOpen = true;
      input.focus();
      input.select();
      input.addEventListener('keydown', (e) => {
        e.stopPropagation();
        if (e.isComposing) return;
        if (e.key === 'Enter') {
          closeLabelEditor();
          save(input.value.trim());
        }
        else if (e.key === 'Escape') closeLabelEditor();
      });
      input.addEventListener('blur', () => setTimeout(() => {
        if (wrap.isConnected) closeLabelEditor();
      }, 100));
    }

    function closeLabelEditor() {
      const ed = document.querySelector('.label-editor');
      if (ed) ed.remove();
      labelEditorOpen = false;
    }

    async function saveLabel(sessionId, label) {
      try {
        await panelRequest('/api/label?session=' + encodeURIComponent(sessionId) +
                    '&label=' + encodeURIComponent(label));
      } catch(e) {}
      await loadSessions(true);
    }

    function toggleGroup(key) {
      if (collapsedRepos.has(key)) collapsedRepos.delete(key);
      else collapsedRepos.add(key);
      filterSessions(true);
    }

    function collapseAllGroups() {
      for (const session of allSessions) {
        if (session.group) collapsedGroups.add(session.group.id);
      }
      filterSessions(true);
    }

    function toggleCollapseAll() {
      const keys = [...document.querySelectorAll('.repo-group')]
        .map(g => g.dataset.key);
      const expand = repoToggle.dataset.expand === 'true';
      for (const key of keys) {
        if (expand) collapsedRepos.delete(key);
        else collapsedRepos.add(key);
      }
      if (expand) collapsedGroups.clear();
      filterSessions(true);
    }

    let loadingSessions = false;
    let reloadSessionsPending = false;
    let hasSessionSnapshot = false;
    let sessionFailures = 0;
    let nextSessionRetryAt = 0;
    let lastSuccessfulPollAt = 0;

    async function loadSessions(force) {
      if (!force && Date.now() < nextSessionRetryAt) return;
      if (loadingSessions) {
        reloadSessionsPending = true;
        return;
      }
      loadingSessions = true;
      const requestedWindowId = panelWindowId;
      try {
        const url = panelUrl('/api/sessions');
        const {response: res, data: sessions} = await panelRequest(
          url + (url.includes('?') ? '&' : '?') + 'cached=1', true);
        if (!Array.isArray(sessions)) throw new Error('Invalid session snapshot');
        // An unbound request may finish after the first-click handshake.
        if (requestedWindowId !== panelWindowId) return;
        // Old rows can predate this window. Only the native window snapshot
        // can invalidate its binding; never guess from a missing cached row.
        if (panelWindowId && res.headers?.get('X-Agents-Window') === 'missing') {
          panelWindowId = '';
          window.name = '';
          const hint = document.getElementById('focus-hint');
          hint.hidden = false;
          hint.textContent = 'Click here to enable the blue focus marker';
          connectEvents();
        }
        for (const s of sessions) {
          if (lastStates.get(s.id) === 'running' && s.agent_state === 'awaiting_user')
            finishedAt.set(s.id, Date.now());
          lastStates.set(s.id, s.agent_state);
        }
        allSessions = sessions;
        forgetStale(sessions);
        showBigSessions(sessions);
        showAsleep(sessions);
        if (fwdState && fwdState.state === 'connected') renderFwdbuilder(fwdState);
        for (const id of selectedSessions) {
          if (!sessions.some(row => row.id === id)) selectedSessions.delete(id);
        }
        filterSessions(force);
        hasSessionSnapshot = true;
        sessionFailures = 0;
        nextSessionRetryAt = 0;
        lastSuccessfulPollAt = Date.now();
        connectionStatus(res.headers?.get('X-Agents-Stale') === '1'
          ? 'Updates paused. Showing the last available statuses.' : '');
      } catch(e) {
        sessionFailures++;
        nextSessionRetryAt = Date.now() + Math.min(15000, 1000 * 2 ** (sessionFailures - 1));
        connectionStatus('Updates paused. Reconnecting…');
        if (!hasSessionSnapshot) {
          document.getElementById('sessions').innerHTML =
            '<div class="no-results">Waiting for sessions…</div>';
        }
      } finally {
        loadingSessions = false;
        // Binding or a scan update can arrive during the first fetch. Retry
        // immediately instead of leaving a new panel blank until the next poll.
        if (reloadSessionsPending || requestedWindowId !== panelWindowId) {
          reloadSessionsPending = false;
          loadSessions();
        }
      }
    }

    // The apps worked on today, as tiles over the list; one picked shows only its sessions.
    let onlyApp = '';
    function tileHtml(s) {
      const logo = s.section?.logo;
      if (logo) return `<img class="m-tile" alt="" src="/api/logo/${escAttr(logo)}">`;
      const tile = tileOf(placeName(s));
      return `<span class="m-tile" style="background:${tile.color}">${esc(tile.letter)}</span>`;
    }
    function today(at) {
      const t = new Date(at || '');
      return !isNaN(t) && t.toDateString() === new Date().toDateString();
    }
    function appsToday() {
      const apps = new Map();
      for (const s of allSessions) {
        const key = sectionKey(s);
        if (!key) continue;
        const active = needsYou(s) || s.agent_state === 'running' || today(s.ending?.at);
        if (!active && key !== onlyApp) continue;
        const app = apps.get(key) || {key, s, needs: false, at: 0};
        app.needs = app.needs || needsYou(s);
        app.at = Math.max(app.at, Date.parse(s.ending?.at || '') || 0);
        apps.set(key, app);
      }
      const place = app => app.s.section?.position ?? Infinity;
      return [...apps.values()].sort((a, b) =>
        Number(b.needs) - Number(a.needs) || place(a) - place(b) || b.at - a.at);
    }
    let lastAppBar = '';
    function renderAppBar() {
      const bar = document.getElementById('app-bar');
      if (!bar) return;
      const apps = appsToday();
      const html = apps.length < 2 && !onlyApp ? '' : apps.map(({key, s, needs}) => {
        const name = placeName(s);
        const tip = (onlyApp === key ? `${name}: show every app` : `Show only ${name}`) +
          (s.section?.url ? ". Right-click: what's next in fwdbuilder" : '');
        return `<button type="button" data-only-app="${escAttr(key)}"
          class="${onlyApp === key ? 'picked' : ''}" title="${escAttr(tip)}"
          aria-label="${escAttr(name)}" aria-pressed="${onlyApp === key}"
          >${tileHtml(s)}${needs ? '<i></i>' : ''}</button>`;
      }).join('');
      if (html === lastAppBar) return;
      lastAppBar = html;
      bar.innerHTML = html;
      bar.hidden = !html;
      bar.classList?.toggle('one', Boolean(onlyApp));
    }
    // Right-click: what's next for the app and its roadmap, in fwdbuilder.
    document.getElementById('app-bar')?.addEventListener('contextmenu', (e) => {
      const button = e.target.closest && e.target.closest('[data-only-app]');
      if (!button) return;
      e.preventDefault();
      e.stopPropagation();
      const key = button.dataset.onlyApp;
      const s = allSessions.find(x => sectionKey(x) === key);
      const url = s?.section?.url;
      const pick = () => {
        onlyApp = onlyApp === key ? '' : key;
        lastAppBar = '';
        filterSessions(true);
      };
      const items = [[onlyApp === key ? 'Show every app' : `Show only ${placeName(s)}`, pick]];
      if (url) {
        items.push(["What's next in fwdbuilder", () => openFwdbuilderUrl(`${url}/roadmap#next`)]);
        items.push(['Roadmap', () => openFwdbuilderUrl(`${url}/roadmap`)]);
      }
      openMenu(items, e.clientX, e.clientY,
        url ? '' : 'Not an app in fwdbuilder, so no roadmap to open.');
    });
    document.getElementById('app-bar')?.addEventListener('click', (e) => {
      const button = e.target.closest && e.target.closest('[data-only-app]');
      if (!button) return;
      onlyApp = onlyApp === button.dataset.onlyApp ? '' : button.dataset.onlyApp;
      lastAppBar = '';
      filterSessions(true);
    });

    function filteredSessions() {
      const q = document.getElementById('search').value.toLowerCase();
      if (onlyApp && !allSessions.some(s => sectionKey(s) === onlyApp)) onlyApp = '';
      const shown = onlyApp ? allSessions.filter(s => sectionKey(s) === onlyApp) : allSessions;
      return q
        ? shown.filter(s =>
            [s.name, s.repo, s.branch, s.path, s.agent_type, s.root_repo, s.group?.name,
              s.section?.name, s.fwd?.name, s.fwd?.workingOn].some(
              v => v && v.toLowerCase().includes(q)
            ))
        : shown;
    }

    function searchSessions() {
      if (document.getElementById('search').value) {
        for (const session of filteredSessions()) {
          collapsedRepos.delete(sectionKey(session));
          if (session.group) collapsedGroups.delete(session.group.id);
        }
      }
      filterSessions(true);
    }

    function filterSessions(force) {
      focusedIndex = -1;
      renderSessions(filteredSessions(), force);
    }

    // The last HTML written. Identical renders skip the innerHTML swap —
    // replacing the node under the cursor leaves WebKit showing a stale
    // arrow until the next mouse event.
    let lastRenderedHtml = '';
    let lastRenderedInput = '';
    let lastFocusedSessionId = '';
    let pendingFocusReveal = '';

    function renderKey(sessions) {
      return JSON.stringify([sessions, [...collapsedRepos].sort(), [...collapsedGroups].sort(),
        [...selectedSessions].sort(), panelUiKey()]);
    }

    // A pane's section: its fwdbuilder app when connected, else its repo.
    function sectionKey(s) {
      return s.section ? s.section.key : (s.root_repo || '');
    }

    function buildHtml(sessions) {
      if (panelStyle === 'macos') return buildMac(sessions);
      const groups = new Map();
      for (const s of sessions) {
        const key = sectionKey(s);
        if (!groups.has(key)) groups.set(key, []);
        groups.get(key).push(s);
      }

      // The monitor's order (apps in fwdbuilder's order, then repos by name)
      // only changes on request, so cards never shift out from under the cursor.
      // Without one, repos by name and panes outside a repo last.
      const position = key => groups.get(key)[0].section?.position;
      // Sections with a session that needs you come first.
      const first = key => Math.min(...groups.get(key).map(rank));
      const sortedKeys = [...groups.keys()].sort((a, b) =>
        Math.min(first(a), 1) - Math.min(first(b), 1) ||
        (position(a) ?? Infinity) - (position(b) ?? Infinity) ||
        (a === '') - (b === '') || a.localeCompare(b));

      let html = '';
      for (const key of sortedKeys) {
        const items = groups.get(key);
        const section = items[0].section;
        const name = section?.name || (key ? items[0].repo || key.split('/').pop() || key
          : '(no repo)');
        html += renderGroup(name, key, items, section);
      }
      return html;
    }

    // After an optimistic DOM patch the DOM already matches a fresh render;
    // claim it so the next identical render skips the swap (see above).
    function markRendered() {
      const sessions = filteredSessions();
      lastRenderedHtml = buildHtml(sessions);
      lastRenderedInput = renderKey(sessions);
    }

    function renderSessions(sessions, force) {
      renderAppBar();
      const focusedId = allSessions.find(s => s.focused)?.id || '';
      if (focusedId !== lastFocusedSessionId) {
        lastFocusedSessionId = focusedId;
        pendingFocusReveal = focusedId;
      }
      // pointerDown suppresses stray interval writes mid-click; renders a
      // click handler asked for are safe — the click already dispatched.
      // An open context menu or label editor is also left untouched.
      if (force || (!pointerDown && !labelEditorOpen && !ctxMenu && !dragging)) {
        const reveal = sessions.find(s => s.id === pendingFocusReveal);
        if (reveal) {
          collapsedRepos.delete(sectionKey(reveal));
          if (reveal.group) collapsedGroups.delete(reveal.group.id);
        }
        const key = renderKey(sessions);
        if (key !== lastRenderedInput) {
          const html = sessions.length ? buildHtml(sessions)
            : '<div class="no-results">No sessions found</div>';
          if (html !== lastRenderedHtml) {
            // A swap recreates the cards and restarts their animations; a
            // wall-clock delay keeps the shine in phase instead of jumping.
            sessionsPanel.style.setProperty('--shine-delay', `${-(Date.now() % 1600)}ms`);
            sessionsPanel.innerHTML = html;
            lastRenderedHtml = html;
          }
          lastRenderedInput = key;
          const expand = sessions.length > 0 &&
            sessions.every(s => collapsedRepos.has(sectionKey(s)));
          repoToggle.dataset.expand = String(expand);
          repoToggle.title = expand ? 'Expand all repositories' : 'Collapse all repositories';
          repoToggle.setAttribute('aria-label', repoToggle.title);
          repoToggle.disabled = sessions.length === 0;
        }
        if (reveal) {
          const card = document.querySelector('.agent.current');
          if (card) {
            const rect = card.getBoundingClientRect();
            if (rect.top < 0 || rect.bottom > window.innerHeight) {
              window.scrollTo({
                top: Math.max(0, window.scrollY + rect.top - window.innerHeight / 5),
              });
            }
            pendingFocusReveal = '';
          }
        }
      }

      const running = sessions.filter(s => s.agent_state === 'running').length;
      const awaiting = sessions.filter(s => s.agent_state === 'awaiting_user').length;
      document.getElementById('clear-all').disabled = awaiting === 0;
      const withAgent = sessions.filter(s => s.agent_type).length;
      document.getElementById('count').textContent =
        sessions.length ? `${running} running / ${awaiting} new / ` +
        `${withAgent} agents / ${sessions.length} sessions` : '';
    }

    function renderGroup(repoName, repoPath, items, section = null) {
      const isCollapsed = collapsedRepos.has(repoPath);
      const needsFirst = (a, b) => Math.min(Math.min(...a[1].map(rank)), 1) -
        Math.min(Math.min(...b[1].map(rank)), 1);
      const sessionsHtml = isCollapsed ? '' : sidebarItems(items).sort(needsFirst)
        .map(([, rows]) => rows[0].group ? renderCustomGroup(rows) : renderCard(rows[0]))
        .join('');
      const escapedPath = esc(repoPath).replace(/"/g, '&quot;');
      const isApp = repoPath.startsWith('app:');
      const titleAttr = repoPath && !isApp ? ` title="${escapedPath}"` : '';
      const chevron = isCollapsed ? '&#9656;' : '&#9662;';
      // An app heading links to its page on fwdbuilder.com.
      const appLink = isApp && section?.url
        ? `<span class="app-link" data-open-url="${escAttr(section.url)}"
             title="Open ${escAttr(repoName)} on fwdbuilder">&#8599;</span>`
        : '';

      return `<div class="repo-group" data-key="${escapedPath}">
        <div class="repo-header"${titleAttr}>
          <span>${esc(repoName)}${appLink}</span>
          <span class="chevron">${chevron}</span>
        </div>
        ${sessionsHtml}
      </div>`;
    }

    function groupSummary(items) {
      const running = items.filter(s => s.agent_state === 'running').length;
      const done = items.filter(s => s.agent_state === 'awaiting_user').length;
      const statuses = [running && `${running} running`, done && `${done} new`];
      return statuses.filter(Boolean).join(' · ') ||
        `${items.length} ${items.length === 1 ? 'session' : 'sessions'}`;
    }

    function renderCustomGroup(items) {
      const group = items[0].group;
      const collapsed = collapsedGroups.has(group.id);
      const chevron = collapsed ? '&#9656;' : '&#9662;';
      const name = esc(group.name).replace(/"/g, '&quot;');
      return `<div class="custom-group" data-group="${group.id}"
                   style="--group-color:${group.color}">
        <div class="custom-group-header" draggable="true">
          <button type="button" class="group-toggle" aria-expanded="${!collapsed}" title="${name}">
            <span class="group-name">${name}</span>
            <span class="group-summary">${groupSummary(items)}</span>
            <span aria-hidden="true">${chevron}</span>
          </button>
        </div>
        ${collapsed ? '' : items.map(renderCard).join('')}
      </div>`;
    }

    // Session size (from Claude Code's transcript on this Mac) and Compact.
    const COMPACT_ICON = '<svg width="10" height="10" viewBox="0 0 12 12" fill="none" ' +
      'stroke="currentColor" stroke-width="1.5" stroke-linecap="round" ' +
      'stroke-linejoin="round" aria-hidden="true">' +
      '<path d="M6 1v4M3.5 2.5 6 5l2.5-2.5M6 11V7M3.5 9.5 6 7l2.5 2.5"/></svg>';
    const RING_FULL = 300000;
    const kTokens = n => `${Math.round(n / 1000).toLocaleString('en-US')}k`;
    function yourTurn(s) {
      return s.fwd ? s.fwd.status === 'idle'
        : s.agent_state === 'idle' || s.agent_state === 'awaiting_user';
    }
    function sizeRing(s) {
      const size = s.agent_type === 'claude' ? s.size : null;
      if (!size || size.context == null) return '';
      const color = {big: '#d7ba7d', compact: '#f0a58f'}[size.level] || '#7a7a7a';
      const length = (Math.min(1, size.context / RING_FULL) * 28.3).toFixed(1);
      const title = {
        ok: `Context ${kTokens(size.context)}: fine`,
        big: `Context ${kTokens(size.context)}: getting big; compact at a natural break`,
        compact: `Context ${kTokens(size.context)}: compact recommended. ` +
          'Every reply sends all of it again',
      }[size.level] || '';
      const number = size.level === 'ok' ? ''
        : `<span style="color:${color}">${kTokens(size.context)}</span>`;
      return `<span class="ctx" title="${escAttr(title)}">` +
        '<svg width="12" height="12" viewBox="0 0 12 12" aria-hidden="true">' +
        '<circle cx="6" cy="6" r="4.5" fill="none" stroke="#444" stroke-width="2"/>' +
        `<circle cx="6" cy="6" r="4.5" fill="none" stroke="${color}" stroke-width="2" ` +
        `stroke-dasharray="${length} 28.3" transform="rotate(-90 6 6)"/></svg>${number}</span>`;
    }
    function compactButton(s, iconOnly) {
      if (s.agent_type !== 'claude' || s.size?.level !== 'compact') return '';
      const ready = yourTurn(s);
      const button = `<button type="button" class="fwd-compact" data-compact="${escAttr(s.id)}"
        aria-disabled="${ready ? 'false' : 'true'}" aria-label="Compact"
        title="${ready ? 'Compact (types /compact in this tab)'
          : 'Compact when it is your turn'}">${COMPACT_ICON}${iconOnly ? '' : 'Compact'}</button>`;
      return ready || iconOnly ? button
        : `${button}<span class="fwd-after">after it finishes</span>`;
    }
    function sizeInfo(s) {
      const size = s.size;
      if (!size || size.context == null) return '';
      const model = size.model ? size.model[0].toUpperCase() + size.model.slice(1) : '';
      const replies = `${size.replies.toLocaleString('en-US')} ${size.replies === 1
        ? 'reply' : 'replies'}`;
      return [`Context ${kTokens(size.context)}`, model, replies].filter(Boolean).join(' · ');
    }
    async function compactSession(sessionId) {
      const status = document.getElementById('group-status');
      status.textContent = 'Compacting…';
      try {
        const result = await panelRequest('/api/compact', true, {
          method: 'POST',
          headers: {'Content-Type': 'application/json'},
          body: JSON.stringify({session: sessionId}),
        }, 15000);
        status.textContent = result.data.ok ? '' : `Not compacted: ${result.data.message}`;
      } catch (error) {
        status.textContent = 'Could not confirm the compact. Check the tab.';
      }
      await loadSessions();
    }
    function showBigSessions(sessions) {
      const big = sessions.filter(s => s.agent_type === 'claude' && s.size?.level === 'compact');
      const note = document.getElementById('big-sessions');
      note.textContent = big.length
        ? `${big.length} big session${big.length === 1 ? '' : 's'}` : '';
      note.title = big.length
        ? 'Sessions over the compact size: every reply sends all of it again' : '';
    }

    // Asleep: waiting for you longer than asleepHours (default a day), and what's left.
    const MOON = '<svg width="11" height="11" viewBox="0 0 12 12" fill="none" ' +
      'stroke="#9d9d9d" stroke-width="1.3" aria-hidden="true">' +
      '<path d="M9.5 7.5A4 4 0 0 1 4.5 2.5a4 4 0 1 0 5 5z"/></svg>';
    const sleptFor = hours => hours >= 24 ? `${Math.floor(hours / 24)}d` : `${hours}h`;
    function asleepLine(s) {
      if (!s.asleep) return '';
      const left = s.asleep.left.length
        ? `<span class="sleep-left">· ${esc(s.asleep.left.join(' · '))}</span>`
        : '<span class="sleep-clean">· nothing left</span>';
      // Pending in the folder, made by another session or by hand: shown, never blocking.
      const folder = (s.asleep.folder || []).length
        ? `<span class="sleep-folder">· ${esc(s.asleep.folder.join(' · '))}</span>` : '';
      return `<div class="sleep" title="Waiting for you for ${sleptFor(s.asleep.hours)}">` +
        `${MOON}<span>asleep ${sleptFor(s.asleep.hours)}</span>${left}${folder}</div>`;
    }
    const tabName = s => s.fwd?.name || s.label || s.repo || 'Session';
    function closeSessionsMenu(sessions, x, y, onlyNothingLeft) {
      const count = `${sessions.length} session${sessions.length === 1 ? '' : 's'}`;
      const names = sessions.map(s => `• ${tabName(s)}`).join('\\n');
      const left = sessions.length === 1 && sessions[0].asleep?.left.length
        ? `Left in it: ${sessions[0].asleep.left.join(', ')}.`
        : `Nothing is left in ${sessions.length === 1 ? 'it' : 'them'}.`;
      const folder = sessions.length === 1 && sessions[0].asleep?.folder?.length
        ? ` Not from this session, so closing leaves them as they are: ` +
          `${sessions[0].asleep.folder.join(', ')}.` : '';
      const message = `Close ${sessions.length === 1 ? 'this session' : `these ${count}`}? ` +
        `${left}${folder}\\n${names}\\n\\nEach can come back with claude --resume.`;
      openMenu([
        ['Cancel', () => {}],
        [`Close ${count}`, () => closeSessions(sessions, onlyNothingLeft)],
      ], x, y, message);
    }
    async function closeSessions(sessions, onlyNothingLeft) {
      const status = document.getElementById('group-status');
      status.textContent = sessions.length === 1 ? 'Closing…' : `Closing ${sessions.length}…`;
      try {
        const result = await panelRequest('/api/close-sessions', true, {
          method: 'POST',
          headers: {'Content-Type': 'application/json'},
          body: JSON.stringify({sessions: sessions.map(s => s.id), onlyNothingLeft}),
        }, 60000 * sessions.length);
        const failed = result.data.results.filter(r => !r.ok);
        const name = id => tabName(sessions.find(s => s.id === id) || {});
        status.textContent = failed.map(r => sessions.length === 1
          ? `Not closed: ${r.message}` : `${name(r.session)}: ${r.message}`).join('\\n');
      } catch (error) {
        status.textContent = 'Could not confirm the close. Check the tabs.';
      }
      await loadSessions();
    }
    function showAsleep(sessions) {
      const sleeping = sessions.filter(s => s.asleep);
      const clean = sleeping.filter(s => !s.asleep.left.length);
      document.getElementById('asleep-sessions').textContent = sleeping.length
        ? `${sleeping.length} asleep${clean.length ? ' · ' : ''}` : '';
      const link = document.getElementById('asleep-close');
      link.hidden = !clean.length;
      link.textContent = clean.length ? `Close ${clean.length}…` : '';
      document.getElementById('header-notes').hidden = !sleeping.length &&
        !document.getElementById('big-sessions').textContent;
    }
    document.getElementById('asleep-close').addEventListener('click', (e) => {
      e.stopPropagation();
      const clean = allSessions.filter(s => s.asleep && !s.asleep.left.length);
      if (clean.length) closeSessionsMenu(clean, e.clientX, e.clientY, true);
    });

    function renderCard(s) {
      const meta = stateMeta(s.agent_state);
      const model = s.agent_type === 'claude' ? s.size?.model : null;
      const typeBadge = s.agent_type
        ? `<span class="agent-type ${s.agent_type}${model ? ` ${esc(model)}` : ''}">` +
          `${esc(model || s.agent_type)}</span>`
        : '';
      const labelTitle = s.label ? esc(s.label).replace(/"/g, '&quot;') : '';
      const labelChip = s.label
        ? `<span class="label" title="${labelTitle}">${esc(s.label)}</span>`
        : '';
      const displayName = (s.name || '')
        .replace(/\\s+\\|.*$/, '')
        .replace(/\\s+—\\s+[~/].*$/, '')
        .replace(/\\p{L}/u, c => c.toLowerCase());
      const fwd = s.fwd;
      const nameLine = fwd && fwd.name
        ? `<div class="session-name">${esc(fwd.name)}</div>`
        : s.name && s.name !== s.path
          ? `<div class="session-name">${esc(displayName)}</div>`
          : '';
      // fwdbuilder's details: what it's working on, its roadmap item, Remote Control.
      const openable = (text, url, cls, title = '') => {
        const link = url ? ` data-open-url="${escAttr(url)}"` : '';
        return `<span class="${cls}"${link} title="${escAttr(title || text)}">${esc(text)}</span>`;
      };
      // Restarted onto this Mac's plugin already: fwdbuilder hears on its next report.
      const updatedHere = fwd && fwd.pluginOutdated && fwd.updatedHere;
      const updateFirst = fwd && fwd.pluginOutdated && !updatedHere && fwd.updatePluginFirst;
      const outdated = fwd && fwd.pluginOutdated && !updatedHere && !updateFirst &&
        fwd.status === 'idle' && fwd.claudeSessionId;
      const ring = sizeRing(s);
      const compact = compactButton(s, Boolean(outdated));
      const fwdLines = !fwd ? (compact ? `<div class="fwd-row">${compact}</div>` : '') : [
        fwd.workingOn ? `<div class="fwd-working">${esc(fwd.workingOn)}</div>` : '',
        fwd.item || fwd.remote === 'on' || fwd.remote === 'off' || outdated || updateFirst ||
          updatedHere || compact
          ? `<div class="fwd-row">
               ${updatedHere
                 ? `<span class="fwd-updated" title="${escAttr(UPDATED_HERE_TITLE)}"
                      >updated · fwdbuilder will catch up</span>`
                 : ''}
               ${updateFirst
                 ? `<span class="fwd-update-first" title="${escAttr(UPDATE_FIRST_TITLE)}"
                      >update the plugin first</span>`
                 : ''}
               ${outdated
                 ? `<button type="button" class="fwd-update" data-restart="${escAttr(s.id)}"
                      title="Restart to update (started with an older fwdbuilder plugin)"
                      aria-label="Restart to update">&#8635; Restart to update</button>`
                 : ''}
               ${compact}
               ${fwd.item ? openable(fwd.item.title, fwd.item.url, 'fwd-item') : ''}
               ${fwd.remote === 'on'
                 ? openable('RC', fwd.remoteUrl, 'fwd-rc', fwd.remoteUrl
                     ? 'Remote Control is on: open on claude.ai' : 'Remote Control is on')
                 : ''}
               ${fwd.remote === 'off'
                 ? `<button type="button" class="fwd-rc-off" data-rc-on="${escAttr(s.id)}"
                      aria-disabled="${fwd.status === 'idle' ? 'false' : 'true'}"
                      title="${fwd.status === 'idle'
                        ? 'Remote Control is off. Click to turn it on (types /remote-control)'
                        : 'Remote Control is off. You can turn it on when it is your turn'}"
                      aria-label="Turn on Remote Control">RC</button>`
                 : ''}
             </div>`
          : '',
      ].join('');
      // In an app with several repos, say which one.
      const repoTag = s.section?.multiRepo && s.repo
        ? `<span class="card-repo">${esc(s.repo)}</span>` : '';
      const branchLine = s.branch || labelChip || repoTag
        ? `<div class="branch-row">
             ${repoTag}
             <span class="branch">${s.branch ? esc(s.branch) : ''}</span>
             ${labelChip}
           </div>`
        : '';
      const flashAge = Date.now() - (finishedAt.get(s.id) ?? -Infinity);
      const flashing = flashAge < FLASH_MS;
      const classes = [meta.cls, s.focused && 'current', selectedSessions.has(s.id) && 'selected',
        flashing && 'just-done'].filter(Boolean).join(' ');
      const flashStyle = flashing ? ` style="--flash-delay:-${flashAge}ms"` : '';
      return `<div class="agent ${classes}"
                   data-session="${s.id}" draggable="true"${flashStyle}>
        <div class="agent-top">
          <span class="status">${meta.icon} ${meta.label}</span>
          <span class="agent-top-right">
            ${ring}
            ${typeBadge}
            <button type="button" class="card-menu" title="Actions" aria-label="Actions"
              draggable="false">⋯</button>
          </span>
        </div>
        ${nameLine}
        ${fwdLines}
        ${asleepLine(s)}
        ${branchLine}
      </div>`;
    }

    function escAttr(str) {
      return esc(str).replace(/"/g, '&quot;');
    }

    function esc(str) {
      const d = document.createElement('div');
      d.textContent = str;
      return d.innerHTML;
    }

    function stateMeta(state) {
      switch (state) {
        case 'running':
          return { cls: 'running', icon: '&#9679;', label: 'running' };
        case 'awaiting_user':
          // Waiting for you, and you haven't looked yet: a filled dot.
          return { cls: 'awaiting-user', icon: '&#9679;', label: 'your turn' };
        case 'idle':
          // Waiting for you, already seen: an empty dot. Same words as fwdbuilder.
          return { cls: 'idle', icon: '&#9675;', label: 'your turn' };
        case 'waiting':
          return { cls: 'waiting', icon: '&#9888;', label: 'needs OK' };
        default:
          return { cls: 'idle', icon: '&#9675;', label: state || 'no agent' };
      }
    }

    async function clearAllDone() {
      try {
        await panelRequest('/api/clear');
        await loadSessions(true);
      } catch(e) {}
    }

    async function focusSession(sessionId) {
      // Bind the source panel before a card click can activate another window.
      if (!panelWindowId) await bindPanelWindow();
      try {
        await panelRequest('/api/focus?session=' + encodeURIComponent(sessionId));
      } catch(e) {}
      // Patch the card in place — the marker arrives via the event connection and the poll
      // confirms the rest; a forced rewrite churns the node under the cursor.
      acknowledgeCard(sessionId);
    }

    loadSessions();
    // Polls drive the server's scans. A hidden panel (minimized, covered, on
    // another Space) keeps slow polls so turns still get their done marks.
    let lastPollAt = Date.now();
    function pollSessions() {
      if (document.hidden && Date.now() - lastPollAt < 5000) return;
      lastPollAt = Date.now();
      loadSessions();
    }
    setInterval(pollSessions, 1000);
    document.addEventListener('visibilitychange', () => {
      if (!document.hidden) pollSessions();
    });

    // SSE streams share WebKit's small HTTP connection pool with fetch.
    // Several sidebars can exhaust it and queue a click for seconds. WebSocket
    // events keep that pool available for session reads and pane activation.
    class PanelEvents {
      constructor(url) {
        this.url = url;
        this.listeners = new Map();
        this.closed = false;
        this.socket = new WebSocket(url);
        this.socket.onopen = () => this.dispatch('open', {});
        this.socket.onmessage = (e) => {
          const frame = JSON.parse(e.data);
          this.dispatch(frame.event, {data: JSON.stringify(frame.data)});
        };
        const failed = () => { if (!this.closed && this.onerror) this.onerror(); };
        this.socket.onerror = failed;
        this.socket.onclose = failed;
      }
      addEventListener(name, fn) {
        if (!this.listeners.has(name)) this.listeners.set(name, []);
        this.listeners.get(name).push(fn);
      }
      dispatch(name, event) {
        if (!this.closed) (this.listeners.get(name) || []).forEach(fn => fn(event));
      }
      close() {
        this.closed = true;
        this.socket.close();
      }
    }

    // Optional fwdbuilder connection (docs/connect-design.md). The monitor
    // talks to fwdbuilder; this page only shows its state and sends actions.
    let fwdState = null;
    let fwdDrawn = null;
    function renderFwdbuilder(state) {
      fwdState = state;
      showSortButton(state);
      const line = document.getElementById('fwdbuilder');
      // Redraw only when what the line shows changes: the session list updates
      // often, and a button swapped between press and release loses the click.
      const connected = state?.state === 'connected';
      const drawn = JSON.stringify([state, elsewhereOpen,
        connected ? outdatedSessions().map(s => s.id) : [],
        connected ? updateFirstSessions().length : 0]);
      if (drawn === fwdDrawn) return;
      fwdDrawn = drawn;
      line.replaceChildren();
      if (!state) return;
      const text = (value, className = '') => {
        const span = document.createElement('span');
        span.textContent = value;
        if (className) span.className = className;
        line.appendChild(span);
      };
      const link = (label, action, title = '') => {
        const button = document.createElement('button');
        button.type = 'button';
        button.className = 'fwd-link';
        button.textContent = label;
        if (title) button.title = title;
        button.addEventListener('click', (e) => {
          e.stopPropagation();
          fwdbuilderAction(action);
        });
        line.appendChild(button);
      };
      if (state.state === 'connecting') {
        text(`Approve in your browser… (code ${state.code})`);
        link('Cancel', 'cancel');
      } else if (state.state === 'connected') {
        link(`fwdbuilder · ${state.spaceName || 'connected'}`, 'open',
          'Open fwdbuilder. Right-click to disconnect.');
        if (state.unreachable) text('unreachable', 'fwd-warn');
        const outdated = outdatedSessions();
        if (outdated.length) {
          const all = document.createElement('button');
          all.type = 'button';
          all.className = 'fwd-link fwd-elsewhere';
          const plural = outdated.length === 1 ? '' : 's';
          all.textContent = `↻ Restart ${outdated.length} session${plural} for the update`;
          all.addEventListener('click', (e) => {
            e.stopPropagation();
            restartSessions(outdated, e.clientX, e.clientY, true);
          });
          line.appendChild(all);
        }
        const updateFirst = updateFirstSessions().length;
        if (updateFirst) {
          const box = document.createElement('div');
          box.className = 'fwd-update-box';
          const plural = updateFirst === 1 ? ' runs' : 's run';
          const intro = document.createElement('div');
          intro.textContent = `${updateFirst} session${plural} an old fwdbuilder plugin. ` +
            'Update the plugin first; restarting won\u2019t help yet. In a terminal:';
          box.appendChild(intro);
          for (const command of PLUGIN_UPDATE_COMMANDS) {
            const row = document.createElement('div');
            row.className = 'fwd-command';
            const code = document.createElement('code');
            code.textContent = command;
            const copy = document.createElement('button');
            copy.type = 'button';
            copy.className = 'fwd-copy';
            copy.textContent = 'Copy';
            copy.title = 'Copy this command';
            copy.addEventListener('click', (e) => {
              e.stopPropagation();
              copyText(command, copy);
            });
            row.appendChild(code);
            row.appendChild(copy);
            box.appendChild(row);
          }
          const after = document.createElement('div');
          after.textContent = 'Then each card offers Restart to update.';
          box.appendChild(after);
          line.appendChild(box);
        }
        renderElsewhere(line, state.elsewhere || []);
      } else if (state.state === 'disconnected') {
        text('Disconnected from fwdbuilder ·');
        link('Connect again', 'connect');
      } else if (!state.hidden) {
        link('Connect to fwdbuilder', 'connect',
          'Group sessions by app and see their status in fwdbuilder. Right-click to hide.');
      }
      if (state.notice) {
        const row = document.createElement('div');
        row.className = 'status-row';
        row.style.flexBasis = '100%';
        const notice = document.createElement('span');
        notice.className = 'fwd-notice';
        notice.textContent = state.notice;
        const close = document.createElement('button');
        close.type = 'button';
        close.className = 'status-close';
        close.title = 'Dismiss';
        close.setAttribute('aria-label', 'Dismiss');
        close.textContent = '\\u00d7';
        close.addEventListener('click', () => fwdbuilderAction('dismiss-notice'));
        row.appendChild(notice);
        row.appendChild(close);
        line.appendChild(row);
      }
    }

    // Sessions with no pane on this Mac: one collapsed line, opened on click.
    let elsewhereOpen = false;
    function renderElsewhere(line, sessions) {
      if (!sessions.length) return;
      const waiting = sessions.filter(s => s.status === 'waiting').length;
      const toggle = document.createElement('button');
      toggle.type = 'button';
      toggle.className = 'fwd-link fwd-elsewhere';
      toggle.textContent = `${elsewhereOpen ? '▾' : '▸'} ${sessions.length} ` +
        `session${sessions.length === 1 ? '' : 's'} elsewhere` +
        (waiting ? ` · ${waiting} needs OK` : '');
      toggle.title = 'Your sessions in other terminals, in the cloud, or on another Mac';
      toggle.addEventListener('click', (e) => {
        e.stopPropagation();
        elsewhereOpen = !elsewhereOpen;
        renderFwdbuilder(fwdState);
      });
      line.appendChild(toggle);
      if (!elsewhereOpen) return;
      const list = document.createElement('div');
      list.className = 'fwd-elsewhere-list';
      const labels = {running: 'running', waiting: 'needs OK', idle: 'your turn'};
      for (const s of sessions) {
        const item = document.createElement('button');
        item.type = 'button';
        item.className = 'fwd-link fwd-elsewhere-item';
        item.textContent = s.name;
        const meta = document.createElement('span');
        meta.className = 'fwd-meta';
        meta.textContent = ` · ${s.app ? s.app + ' · ' : ''}${labels[s.status] || s.status}`;
        item.appendChild(meta);
        item.addEventListener('click', (e) => {
          e.stopPropagation();
          openFwdbuilderUrl(s.url);
        });
        list.appendChild(item);
      }
      line.appendChild(list);
    }

    // Sections: move one, or sort everything like fwdbuilder (Martin, 2026-12-02).
    function openSectionMenu(key, x, y) {
      const keys = [...document.querySelectorAll('.repo-group')].map(g => g.dataset.key);
      const index = keys.indexOf(key);
      const items = [];
      if (index > 0) items.push(['Move up', () => sectionRequest(
        {action: 'move', section: key, target: keys[index - 1], before: true})]);
      if (index >= 0 && index < keys.length - 1) items.push(['Move down', () => sectionRequest(
        {action: 'move', section: key, target: keys[index + 1], before: false})]);
      if (fwdState && fwdState.state === 'connected')
        items.push(['Sort like fwdbuilder', () => sortLikeFwdbuilder()]);
      if (items.length) openMenu(items, x, y);
    }

    function sortLikeFwdbuilder() {
      sectionRequest({action: 'sort'});
    }

    async function sectionRequest(change) {
      const status = document.getElementById('group-status');
      try {
        await panelRequest('/api/sections', false, {
          method: 'POST',
          headers: {'Content-Type': 'application/json'},
          body: JSON.stringify(change),
        });
        status.textContent = '';
      } catch (error) {
        status.textContent = 'Could not change the order. Try again.';
      }
      await loadSessions();
    }

    // The "tabs won't come back" note: read-only, it never changes a setting.
    function renderRestoreNote(state) {
      const note = document.getElementById('restore-note');
      note.replaceChildren();
      note.hidden = !state || state.tabsComeBack || state.hidden;
      if (note.hidden) return;
      const title = document.createElement('div');
      title.textContent = "iTerm2 won't reopen your tabs after it quits";
      const why = document.createElement('div');
      why.className = 'restore-why';
      const macos = state.fix === 'macos';
      why.textContent = state.reason + (macos
        ? ' In Desktop & Dock, untick "Close windows when quitting an application".'
        : ' In iTerm2 Settings > General > Startup, choose ' +
          '"Use System Window Restoration Setting".');
      const actions = document.createElement('div');
      actions.className = 'restore-actions';
      const choices = [["Don't show again", 'hide']];
      if (macos) choices.unshift(['Open Desktop & Dock', 'open-settings']);
      for (const [label, action] of choices) {
        const button = document.createElement('button');
        button.type = 'button';
        button.className = 'fwd-link';
        button.textContent = label;
        button.addEventListener('click', () => restoreAction(action));
        actions.appendChild(button);
      }
      note.append(title, why, actions);
    }

    async function loadRestoreNote() {
      try {
        renderRestoreNote((await panelRequest('/api/restoration', true)).data);
      } catch (error) {}
    }

    async function restoreAction(action) {
      try {
        renderRestoreNote((await panelRequest('/api/restoration', true, {
          method: 'POST',
          headers: {'Content-Type': 'application/json'},
          body: JSON.stringify({action}),
        })).data);
      } catch (error) {}
    }

    // The setting only changes in System Settings: check again when the person
    // comes back to iTerm2 while the note shows, so it goes away by itself.
    window.addEventListener('focus', () => {
      if (!document.getElementById('restore-note').hidden) loadRestoreNote();
    });

    // Restart (docs/connect-design.md): the only time the sidebar types into a terminal.
    function outdatedSessions() {
      return allSessions.filter(s => s.fwd && s.fwd.pluginOutdated && !s.fwd.updatePluginFirst &&
        !s.fwd.updatedHere && s.fwd.status === 'idle' && s.fwd.claudeSessionId);
    }
    const UPDATED_HERE_TITLE = 'Claude in this tab started after the fwdbuilder plugin was ' +
      'updated on this Mac, so it already runs the new plugin. fwdbuilder still has its ' +
      'report from before the restart; it catches up the next time this session sends a ' +
      'message. No need to restart again.';

    // Sessions that already run the plugin this Mac has: a restart wouldn't update them.
    const UPDATE_FIRST_TITLE = 'This session already runs the fwdbuilder plugin installed on ' +
      'this Mac, so restarting won\u2019t update it. Update the plugin (commands at the bottom ' +
      'of this panel), then restart.';
    const PLUGIN_UPDATE_COMMANDS = [
      'claude plugin marketplace update fwdbuilder',
      'claude plugin update fwdbuilder@fwdbuilder --scope user',
    ];
    function updateFirstSessions() {
      return allSessions.filter(s => s.fwd && s.fwd.pluginOutdated && s.fwd.updatePluginFirst &&
        !s.fwd.updatedHere);
    }

    async function copyText(value, button) {
      let copied = false;
      try {
        await navigator.clipboard.writeText(value);
        copied = true;
      } catch (error) {
        const area = document.createElement('textarea');
        area.value = value;
        document.body.appendChild(area);
        area.select();
        try { copied = document.execCommand('copy'); } catch (e) { copied = false; }
        area.remove();
      }
      button.textContent = copied ? 'Copied' : 'Select and copy';
      setTimeout(() => { button.textContent = 'Copy'; }, 1500);
    }

    function restartSessions(sessions, x, y, confirmAll = false) {
      const typed = sessions.length === 1
        ? `/exit\\nclaude --resume ${sessions[0].fwd.claudeSessionId}`
        : '/exit\\nclaude --resume <its session id>';
      const names = sessions.map(s => `• ${s.label || s.fwd.name || s.repo || s.path}`)
        .join('\\n');
      const showNotice = !fwdState?.restartNoticeSeen;
      if (!confirmAll && !showNotice) {
        sendRestart(sessions);
        return;
      }
      const message = (confirmAll ? `Restart these sessions?\\n${names}\\n\\n` : '') +
        `Agent Sidebar will type into ${sessions.length === 1 ? 'the tab' : 'each tab'}:` +
        `\\n${typed}`;
      const items = [['Cancel', () => {}], ['Restart', () => sendRestart(sessions)]];
      if (showNotice) {
        items.push(['Restart, and don\\'t show this again', () => {
          fwdbuilderAction('restart-notice-seen');
          sendRestart(sessions);
        }]);
      }
      openMenu(items, x, y, message);
    }

    async function sendRestart(sessions) {
      const status = document.getElementById('group-status');
      status.textContent = sessions.length === 1
        ? 'Restarting…' : `Restarting ${sessions.length} sessions…`;
      try {
        const result = await panelRequest('/api/restart', true, {
          method: 'POST',
          headers: {'Content-Type': 'application/json'},
          body: JSON.stringify({sessions: sessions.map(s => s.id)}),
        }, 60000);
        const failed = result.data.results.filter(r => !r.ok);
        const name = id => {
          const s = sessions.find(row => row.id === id);
          return s ? (s.label || s.fwd?.name || s.repo || 'Session') : 'Session';
        };
        status.textContent = failed.map(r => sessions.length === 1
          ? `Not restarted: ${r.message}` : `${name(r.session)}: ${r.message}`).join('\\n');
      } catch (error) {
        status.textContent = 'Could not confirm the restart. Check the tab.';
      }
      await loadSessions();
    }

    // Remote Control: types `/remote-control` into that tab, on your turn only.
    async function turnOnRemoteControl(sessionId) {
      const status = document.getElementById('group-status');
      status.textContent = 'Turning on Remote Control…';
      try {
        const result = await panelRequest('/api/remote-control', true, {
          method: 'POST',
          headers: {'Content-Type': 'application/json'},
          body: JSON.stringify({session: sessionId}),
        }, 30000);
        status.textContent = result.data.message;
      } catch (error) {
        status.textContent = 'Could not confirm Remote Control. Check the tab.';
      }
      await loadSessions();
      if (fwdState && fwdState.state === 'connected') loadFwdbuilder();
    }

    async function openFwdbuilderUrl(url) {
      try {
        await panelRequest('/api/fwdbuilder', true, {
          method: 'POST',
          headers: {'Content-Type': 'application/json'},
          body: JSON.stringify({action: 'open-url', url}),
        });
      } catch (error) {}
    }

    // Elsewhere also changes when panes open or close here.
    setInterval(() => {
      if (fwdState && fwdState.state === 'connected' && !document.hidden) loadFwdbuilder();
    }, 10000);

    function showSortButton(state) {
      const button = document.getElementById('sort-fwdbuilder');
      if (button) button.hidden = !(state && state.state === 'connected');
    }

    async function loadFwdbuilder() {
      try {
        renderFwdbuilder((await panelRequest('/api/fwdbuilder', true)).data);
      } catch (error) {
        // An older monitor has no fwdbuilder route; keep the line empty.
      }
    }

    async function fwdbuilderAction(action) {
      try {
        const result = await panelRequest('/api/fwdbuilder', true, {
          method: 'POST',
          headers: {'Content-Type': 'application/json'},
          body: JSON.stringify({action}),
        }, 30000);
        renderFwdbuilder(result.data);
      } catch (error) {
        renderFwdbuilder({...(fwdState || {state: 'not_connected'}),
          notice: 'The sidebar could not do that. Try again.'});
      }
    }

    document.getElementById('fwdbuilder').addEventListener('contextmenu', (e) => {
      e.preventDefault();
      e.stopPropagation();
      if (!fwdState) return;
      if (fwdState.state === 'connected') {
        openMenu([
          ['Open fwdbuilder', () => fwdbuilderAction('open')],
          ['Disconnect', () => openMenu([
            ['Disconnect', () => fwdbuilderAction('disconnect')],
            ['Keep connected', () => {}],
          ], e.clientX, e.clientY, 'Disconnect this Mac from fwdbuilder?')],
        ], e.clientX, e.clientY);
      } else if (fwdState.state === 'connecting') {
        openMenu([['Cancel', () => fwdbuilderAction('cancel')]], e.clientX, e.clientY);
      } else {
        openMenu([['Hide this link', () => fwdbuilderAction('hide')]], e.clientX, e.clientY);
      }
    });

    // A hidden "Connect to fwdbuilder" link comes back from the header's menu.
    document.querySelector('.header')?.addEventListener('contextmenu', (e) => {
      if (!fwdState || !fwdState.hidden || fwdState.state === 'connected') return;
      e.preventDefault();
      openMenu([['Show Connect to fwdbuilder', () => fwdbuilderAction('show')]],
        e.clientX, e.clientY);
    });

    function connectEvents() {
      if (eventsSource) eventsSource.close();
      const scheme = window.location.protocol === 'https:' ? 'wss://' : 'ws://';
      const es = new PanelEvents(scheme + window.location.host + panelUrl('/api/ws'));
      eventsSource = es;
      // The event carries the focused session ids — toggle the marker in
      // place; a refetch would add a needless round trip to a fast path.
      es.addEventListener('focus-changed', (e) => {
        const data = JSON.parse(e.data);
        if (eventsSource !== es || !panelWindowId || data.window_id !== panelWindowId) return;
        const ids = new Set(data.focused || []);
        if (allSessions.every(s => !!s.focused === ids.has(s.id))) return;
        const currentLayout = renderKey(filteredSessions()) === lastRenderedInput;
        allSessions.forEach(s => { s.focused = ids.has(s.id); });
        document.querySelectorAll('.agent').forEach(el =>
          el.classList.toggle('current', ids.has(el.dataset.session)));
        if (currentLayout) markRendered();
        renderSessions(filteredSessions());
      });
      es.addEventListener('focus-search', () => {
        if (eventsSource !== es || !panelWindowId) return;
        const search = document.getElementById('search');
        search.focus();
        search.select();
        focusedIndex = -1;
        clearFocus(getAgentElements());
      });
      es.addEventListener('sessions-changed', () => {
        if (eventsSource === es) loadSessions();
      });
      es.addEventListener('style-changed', () => {
        if (eventsSource === es) loadStyle();
      });
      es.addEventListener('fwdbuilder-changed', (e) => {
        if (eventsSource === es) renderFwdbuilder(JSON.parse(e.data));
      });
      // Catch up on changes missed while the event stream was down.
      // Restart waits for the person to answer a question in the tab.
      es.addEventListener('restart-progress', (e) => {
        if (eventsSource !== es) return;
        const data = JSON.parse(e.data);
        if (data.message) document.getElementById('group-status').textContent = data.message;
      });
      es.addEventListener('open', () => {
        if (eventsSource === es) {
          loadFwdbuilder();
          loadRestoreNote();
        }
      });
      // Application acknowledgements establish JS responsiveness, not GPU
      // health. Hidden/suspended pages are never assumed to be broken.
      es.addEventListener('health-check', () => {
        if (eventsSource !== es) return;
        es.socket.send(JSON.stringify({
          event: 'panel-health', visible: !document.hidden,
          busy: !!(pointerDown || labelEditorOpen || ctxMenu || dragging ||
            document.getElementById('search').value),
          data_age_ms: lastSuccessfulPollAt ? Date.now() - lastSuccessfulPollAt : null,
        }));
      });
      es.onerror = () => {
        if (eventsSource !== es) return;
        es.close();
        eventsSource = null;
        setTimeout(() => { if (!eventsSource) connectEvents(); }, 3000);
      };
    }
    connectEvents();
    loadStyle();

    // Focus search on initial load
    document.getElementById('search').focus();
  </script>
</body>
</html>"""
