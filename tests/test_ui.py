# Changed for agentsidebar (madebyfwd), 2026-12-02: renamed from iterm-agents to agentsidebar;
# added Connect to fwdbuilder, its session details, and Restart; fixed lint;
# 2026-12-21: the macOS style.
"""Exercise the embedded panel script without adding a browser dependency."""

import json
import shutil
import subprocess

import pytest

from agentsidebar.ui import AGENT_MONITOR_HTML


def test_panels_bind_independently_before_cross_window_activation() -> None:
    node = shutil.which("node")
    if node is None:
        pytest.skip("Node.js is needed to exercise the panel JavaScript")
    script = AGENT_MONITOR_HTML.split("<script>", 1)[1].split("</script>", 1)[0]
    result = subprocess.run(
        [
            node,
            "-e",
            r"""
const assert = require('node:assert/strict');
const vm = require('node:vm');
const script = JSON.parse(require('node:fs').readFileSync(0, 'utf8'));
let keyWindow = 'w1';
const focus = {w1: 'one', w2: 'two'};
const activations = [];
function makePanel(savedName = '', probeRule = true) {
  const elements = new Map();
  const documentEvents = {};
  const requests = [];
  const sources = [];
  const timeouts = [];
  let resolveBinding;
  let resolveInitialPoll;
  let ownerKey = false;
  let clock = 1000;
  let probeReads = 0;
  // iTerm2's WebView may report false even during an actual panel click.
  const hasFocus = false;
  const windowEvents = {};
  const rows = [
    {id: 'one', name: 'one', agent_state: 'idle', window_id: 'w1'},
    {id: 'two', name: 'two', agent_state: 'idle', window_id: 'w2'},
  ];
  const document = {
    styleSheets: [{cssRules: [{selectorText: '#owner-probe::-webkit-scrollbar'},
      ...(probeRule ? [{selectorText: '#owner-probe::-webkit-scrollbar:window-inactive'}] : [])]}],
    hasFocus: () => hasFocus,
    addEventListener(name, fn) {(documentEvents[name] ||= []).push(fn);},
    querySelectorAll: () => [], querySelector: () => null,
    createElement: () => ({set textContent(s) {this.innerHTML = s;}}),
    getElementById(id) {
      if (!elements.has(id)) elements.set(id, {
        value: '', innerHTML: '', focus() {}, select() {}, addEventListener() {},
        style: {setProperty() {}}, offsetWidth: 50, dataset: {}, setAttribute() {},
        get clientWidth() { probeReads++; return ownerKey ? 49 : 48; },
      });
      return elements.get(id);
    },
  };
  const context = vm.createContext({
    Date: class extends Date { static now() { return clock; } },
    document, window: {
      name: savedName,
      location: {protocol: 'http:', host: 'panel'},
      addEventListener(name, fn) {(windowEvents[name] ||= []).push(fn);}, innerHeight: 900,
    },
    AbortController, clearTimeout() {},
    setInterval() {}, setTimeout(fn, ms) {timeouts.push({fn, ms});},
    WebSocket: class {
      constructor(url) { this.url = url; sources.push(this); }
      close() {this.closed = true;}
      emit(event, data = {}) {this.onmessage({data: JSON.stringify({event, data})});}
    },
    fetch(url) {
      requests.push(url);
      if (url === '/api/panel-window') {
        const sourceWindow = keyWindow;
        return new Promise(resolve => { resolveBinding = () => resolve({
          ok: true, json: async () => ({window_id: sourceWindow}),
        }); });
      }
      if (url.startsWith('/api/focus')) {
        const session = new URL('http://panel' + url).searchParams.get('session');
        activations.push(session);
        keyWindow = rows.find(row => row.id === session).window_id;
        return Promise.resolve({ok: true});
      }
      if (url.startsWith('/api/sessions') &&
          !new URL('http://panel' + url).searchParams.has('window')) {
        return new Promise(resolve => { resolveInitialPoll = () => resolve({
          json: async () => rows.map(row => ({...row, focused: false})),
        }); });
      }
      const windowId = new URL('http://panel' + url).searchParams.get('window');
      return Promise.resolve({headers: {
        get: () => rows.some(row => row.window_id === windowId) ? 'present' : 'missing',
      }, json: async () => rows.map(row => ({
        ...row, focused: row.id === focus[windowId],
      }))});
    },
  });
  vm.runInContext(script, context);
  return {context, requests, sources, timeouts, documentEvents,
    bind: () => resolveBinding(), initialPoll: () => resolveInitialPoll(),
    setOwnerKey: key => { ownerKey = key; },
    probe: () => { clock += 1000; vm.runInContext('checkOwnerWindow()', context); },
    tick: () => { clock += 250; vm.runInContext('checkOwnerWindow()', context); },
    probeReads: () => probeReads,
    advance: ms => { clock += ms; },
    loseFocus: () => windowEvents.blur.forEach(fn => fn())};
}
async function settle() {for (let i = 0; i < 40; i++) await Promise.resolve();}
(async () => {
  const a = makePanel();
  assert.ok(!a.requests.includes('/api/panel-window'), 'loading cannot guess the owner');
  assert.equal(vm.runInContext("document.getElementById('focus-hint').hidden", a.context),
    false, 'an unbound panel must show its first-click instruction');
  a.documentEvents.pointerdown.forEach(fn => fn({target: {closest: () => null}, button: 0}));
  assert.equal(vm.runInContext("document.getElementById('focus-hint').textContent", a.context),
    'Connecting focus marker…');
  const firstClick = vm.runInContext("focusSession('two')", a.context);
  assert.equal(activations.length, 0, 'binding must finish before activating another window');
  a.bind();
  await firstClick;
  a.loseFocus();
  assert.equal(keyWindow, 'w2');
  assert.equal(vm.runInContext('panelWindowId', a.context), 'w1');
  assert.equal(vm.runInContext("document.getElementById('focus-hint').hidden", a.context), true,
    'successful binding removes the instruction');
  const b = makePanel();
  const binding = vm.runInContext('bindPanelWindow()', b.context);
  b.bind();
  await binding;
  assert.equal(vm.runInContext('panelWindowId', b.context), 'w2');
  for (const [panel, owner] of [[a, 'w1'], [b, 'w2']]) {
    assert.equal(panel.sources.at(-1).url, 'ws://panel/api/ws?window=' + owner);
    assert.ok(panel.sources[0].closed, 'binding replaces the unscoped event stream');
    panel.initialPoll();
    await settle();
    assert.equal(vm.runInContext('allSessions.length', panel.context), 2,
      'a binding completed during startup must refetch without waiting for the poll timer');
    await vm.runInContext('loadSessions()', panel.context);
    assert.deepEqual(Array.from(vm.runInContext('allSessions.map(s => s.focused)', panel.context)),
      owner === 'w1' ? [true, false] : [false, true]);
    assert.ok(vm.runInContext("document.getElementById('sessions').innerHTML", panel.context)
      .includes('idle current'), 'the bound panel must render the blue current-pane indicator');
    const requestsBefore = panel.requests.length;
    panel.sources.at(-1).emit('sessions-changed');
    await settle();
    assert.equal(panel.requests.length, requestsBefore + 1,
      'a completed scan updates the panel immediately without its polling timer');
    assert.ok(panel.requests.at(-1).includes('cached=1'));
  }
  keyWindow = 'w2';
  await vm.runInContext('bindPanelWindow()', a.context);
  assert.equal(vm.runInContext('panelWindowId', a.context), 'w1',
    'ownership cannot follow the key window');
  assert.equal(a.requests.filter(url => url === '/api/panel-window').length, 1);
  for (const [panel, owner] of [[a, 'w1'], [b, 'w2']]) {
    const savedName = vm.runInContext('window.name', panel.context);
    const reloaded = makePanel(savedName);
    await settle();
    assert.equal(vm.runInContext('panelWindowId', reloaded.context), owner,
      'a reload restores its own owner even when another window is key');
    assert.equal(reloaded.sources[0].url, 'ws://panel/api/ws?window=' + owner);
    assert.ok(!reloaded.requests.includes('/api/panel-window'),
      'restoring a known owner requires no simulated click or focus handshake');
    assert.ok(vm.runInContext("document.getElementById('sessions').innerHTML", reloaded.context)
      .includes('idle current'), 'restored binding renders the marker without interaction');
  }
  const stale = makePanel('agentsidebar:window:closed-window');
  await settle();
  assert.equal(vm.runInContext('panelWindowId', stale.context), '',
    'a closed owner is discarded instead of binding to the current window');
  assert.equal(vm.runInContext('window.name', stale.context), '');
  assert.equal(vm.runInContext("document.getElementById('focus-hint').hidden", stale.context),
    false);
  const newWindow = makePanel('agentsidebar:window:w2');
  await settle();
  newWindow.context.fetch = () => Promise.resolve({
    headers: {get: () => 'present'},
    json: async () => [{id: 'one', window_id: 'w1', agent_state: 'idle'}],
  });
  await vm.runInContext('loadSessions()', newWindow.context);
  assert.equal(vm.runInContext('panelWindowId', newWindow.context), 'w2',
    'an older cached list must not invalidate a newly confirmed window binding');
  const c = makePanel();
  const abortedBinding = vm.runInContext('bindPanelWindow()', c.context);
  c.loseFocus(); c.bind();
  assert.equal(await abortedBinding, false,
    'a window switch during binding must not assign the wrong owner');
  assert.equal(vm.runInContext('panelWindowId', c.context), '');
  assert.equal(vm.runInContext("document.getElementById('focus-hint').textContent", c.context),
    'Focus connection failed. Click here to retry.');
  c.documentEvents.keydown.forEach(fn => fn({key: 'x'}));
  c.bind();
  await settle();
  assert.equal(vm.runInContext('panelWindowId', c.context), keyWindow,
    'actual keyboard interaction can also bind the panel');
  keyWindow = 'w1';
  const d = makePanel(), e = makePanel();
  d.setOwnerKey(true);
  d.probe(); e.probe();
  assert.ok(!e.requests.includes('/api/panel-window'),
    'a panel whose own window is not key never asks for the current window');
  d.bind();
  await settle();
  assert.equal(vm.runInContext('panelWindowId', d.context), 'w1');
  keyWindow = 'w2';
  d.setOwnerKey(false); e.setOwnerKey(true);
  d.probe(); e.probe();
  e.bind();
  await settle();
  assert.equal(vm.runInContext('panelWindowId', d.context), 'w1',
    'another window becoming key leaves a bound panel alone');
  assert.equal(vm.runInContext('panelWindowId', e.context), 'w2',
    'each panel binds without a click once its own window is key');
  const f = makePanel();
  f.setOwnerKey(true);
  f.probe();
  f.setOwnerKey(false);
  f.bind();
  await settle();
  assert.equal(vm.runInContext('panelWindowId', f.context), '',
    'losing key status during the handshake must not assign an owner');
  assert.ok(!['Connecting focus marker…', 'Focus connection failed. Click here to retry.']
    .includes(vm.runInContext("document.getElementById('focus-hint').textContent", f.context)),
    'background attempts leave the hint alone');
  keyWindow = 'w1';
  d.setOwnerKey(true);
  d.probe(); d.probe();
  assert.equal(d.requests.filter(url => url === '/api/panel-window').length, 2,
    'a bound panel rechecks once per activation, not on every tick');
  d.bind();
  await settle();
  assert.equal(vm.runInContext('panelWindowId', d.context), 'w1');
  vm.runInContext("panelWindowId = 'w2'", d.context);
  d.setOwnerKey(false); d.probe();
  d.setOwnerKey(true); d.probe();
  d.bind();
  await settle();
  assert.equal(vm.runInContext('panelWindowId', d.context), 'w1',
    'a wrong binding corrects itself the next time its window is key');
  assert.equal(vm.runInContext('window.name', d.context), 'agentsidebar:window:w1');
  const beforeIdleReads = d.probeReads();
  const beforeIdleRequests = d.requests.length;
  for (let i = 0; i < 100; i++) d.tick();
  assert.ok(d.probeReads() - beforeIdleReads <= 25,
    'bound panels rebuild the scrollbar at most once a second');
  assert.equal(d.requests.length, beforeIdleRequests,
    'staying in a bound window requires no further handshakes');
  const noRule = makePanel('', false);
  noRule.setOwnerKey(true);
  noRule.probe();
  assert.ok(!noRule.requests.includes('/api/panel-window'),
    'without the :window-inactive rule every panel reads as key, so never auto-bind');
  const restored = makePanel('agentsidebar:window:w1');
  await settle();
  const oldSocket = restored.sources.at(-1);
  oldSocket.onerror(); oldSocket.onclose();
  assert.equal(restored.timeouts.filter(timer => timer.ms === 3000).length, 1,
    'a failed socket schedules only one reconnect');
  restored.timeouts.find(timer => timer.ms === 3000).fn();
  oldSocket.emit('focus-changed', {window_id: 'w1', focused: []});
  assert.deepEqual(Array.from(vm.runInContext('allSessions.map(s => s.focused)', restored.context)),
    [true, false], 'a closed socket cannot overwrite the restored marker');
  restored.sources.at(-1).emit('focus-changed', {window_id: 'w1', focused: []});
  assert.deepEqual(Array.from(vm.runInContext('allSessions.map(s => s.focused)', restored.context)),
    [false, false], 'the reconnected socket delivers focus updates');
  const hidden = makePanel('agentsidebar:window:w1');
  await settle();
  const polls = () => hidden.requests.filter(url => url.startsWith('/api/sessions')).length;
  const before = polls();
  vm.runInContext('document.hidden = true', hidden.context);
  hidden.advance(1000);
  vm.runInContext('pollSessions()', hidden.context);
  await settle();
  assert.equal(polls(), before, 'a hidden panel skips one-second polls');
  hidden.advance(4000);
  vm.runInContext('pollSessions()', hidden.context);
  await settle();
  assert.equal(polls(), before + 1, 'a hidden panel still polls every five seconds');
  vm.runInContext('document.hidden = false', hidden.context);
  hidden.advance(1000);
  vm.runInContext('pollSessions()', hidden.context);
  await settle();
  assert.equal(polls(), before + 2, 'a visible panel polls every second');

  const stalled = makePanel('agentsidebar:window:w1');
  await settle();
  const previousHtml =
    vm.runInContext("document.getElementById('sessions').innerHTML", stalled.context);
  stalled.context.fetch = (_url, options) => new Promise((resolve, reject) => {
    options.signal.addEventListener('abort', () => reject(new Error('request timed out')));
  });
  const pending = vm.runInContext('loadSessions()', stalled.context);
  await settle();
  stalled.timeouts.at(-1).fn();
  await pending;
  assert.equal(vm.runInContext('loadingSessions', stalled.context), false,
    'a timed-out fetch must release the refresh guard');
  assert.equal(vm.runInContext("document.getElementById('sessions').innerHTML", stalled.context),
    previousHtml, 'a transient failure must keep the last good cards');
  const statusHidden = () =>
    vm.runInContext("document.getElementById('connection-status').hidden", stalled.context);
  assert.equal(statusHidden(), false);
  stalled.context.fetch = async () => ({json: async () => [
    {id: 'recovered', name: 'recovered', agent_state: 'idle', window_id: 'w1'},
  ]});
  await vm.runInContext('loadSessions(true)', stalled.context);
  assert.equal(vm.runInContext('allSessions[0].id', stalled.context), 'recovered');
  assert.equal(statusHidden(), true);
  // A running→done flip flashes once; a session first seen as done does not.
  const flashHtml = async state => {
    stalled.context.fetch = async () => ({json: async () => [
      {id: 'flash', name: 'flash', agent_state: state,
        awaiting_user: state === 'awaiting_user', window_id: 'w1'},
    ]});
    await vm.runInContext('loadSessions(true)', stalled.context);
    return vm.runInContext("document.getElementById('sessions').innerHTML", stalled.context);
  };
  assert.ok(!(await flashHtml('awaiting_user')).includes('just-done'));
  await flashHtml('running');
  assert.ok((await flashHtml('awaiting_user')).includes('just-done'));
})().catch(error => {console.error(error); process.exitCode = 1;});
""",
        ],
        input=json.dumps(script),
        text=True,
        capture_output=True,
        timeout=10,
    )
    assert result.returncode == 0, result.stderr


def test_panel_skips_unchanged_html_and_preserves_focus_updates() -> None:
    node = shutil.which("node")
    if node is None:
        pytest.skip("Node.js is needed to exercise the panel JavaScript")
    script = AGENT_MONITOR_HTML.split("<script>", 1)[1].split("</script>", 1)[0]
    subprocess.run(
        [
            node,
            "-e",
            r"""
const assert = require('node:assert/strict');
const vm = require('node:vm');
const script = JSON.parse(require('node:fs').readFileSync(0, 'utf8'));
let writes = 0;
let escapeElements = 0;
let cards = [];
const scrolls = [];
const focusRequests = [];
const cardPositions = {one: 1650, two: 2650};
const viewport = {
  location: {protocol: 'http:', host: 'panel'},
  innerHeight: 900, scrollY: 600, addEventListener() {},
  scrollTo(options) {
    const session = cards.find(card => card.classList.contains('current')).dataset.session;
    scrolls.push({session, options});
    this.scrollY = options.top;
  },
};
const timeouts = [];
const listeners = {};
const documentListeners = {};
const elementListeners = {};
const elements = new Map();
let hitTestCard = null;
function addListener(registry, key, name, fn) {
  if (!registry[key]) registry[key] = {};
  if (!registry[key][name]) registry[key][name] = [];
  registry[key][name].push(fn);
}
function element(id) {
  if (!elements.has(id)) elements.set(id, {
    value: '', textContent: '', disabled: false, style: {setProperty() {}},
    focus() {}, dataset: {}, setAttribute(name, value) { this[name] = value; },
    addEventListener(name, fn) { addListener(elementListeners, id, name, fn); },
    set innerHTML(html) {
      if (id === 'sessions') {
        writes++;
        cards = [...html.matchAll(/class="agent ([^"]*)"\s+data-session="([^"]*)"/g)]
          .map(([, cls, session]) => {
            const classes = new Set(cls.trim().split(/\s+/));
            return {
              dataset: {session},
              classList: {
                contains: c => classes.has(c),
                toggle(c, enabled) { if (enabled) classes.add(c); else classes.delete(c); },
                add: c => classes.add(c), remove: c => classes.delete(c),
              },
              getBoundingClientRect: () => ({
                top: cardPositions[session] - viewport.scrollY,
                bottom: cardPositions[session] - viewport.scrollY + 60,
              }),
            };
          });
      }
      this.html = html;
    },
    get innerHTML() { return this.html || ''; },
  });
  return elements.get(id);
}
const context = vm.createContext({
  AbortController, clearTimeout() {},
  document: {
    styleSheets: [],
    hasFocus: () => false,
    getElementById: element,
    addEventListener(name, fn) { addListener(documentListeners, 'document', name, fn); },
    elementFromPoint: () => hitTestCard,
    querySelectorAll: selector => selector === '.repo-group'
      ? [...element('sessions').innerHTML.matchAll(/class="repo-group" data-key="([^"]*)"/g)]
        .map(([, key]) => ({dataset: {key}}))
      : cards,
    querySelector: selector => selector === '.agent.current'
      ? cards.find(card => card.classList.contains('current')) : cards[0],
    createElement: () => {
      escapeElements++;
      return { set textContent(s) { this.innerHTML = s; } };
    },
  },
  window: viewport,
  fetch: url => {
    if (url.startsWith('/api/focus')) {
      focusRequests.push(url);
      return Promise.resolve({ ok: true });
    }
    return new Promise(() => {});
  },
  setInterval() {},
  setTimeout: (fn, ms) => { if (ms !== 8000) timeouts.push(fn); },
  WebSocket: class {
    constructor() {
      listeners['focus-changed'] = e => this.onmessage({data: JSON.stringify({
        event: 'focus-changed', data: {window_id: 'w1', ...JSON.parse(e.data)},
      })});
    }
    close() {}
  },
});
vm.runInContext(script, context);
for (const [name, displayed] of [
  ['✳ Bd-knowledge — ~/Project', '✳ bd-knowledge'],
  ['Full System Update — ~', 'full System Update'],
  ['Recent Git Commits — /Users/qukai/My Project', 'recent Git Commits'],
  ['Review — pending', 'review — pending'],
  ['Merge latest main | iTerm', 'merge latest main'],
  ['Remove file path from content | agentsidebar', 'remove file path from content'],
  ['Summary | repo — ~/Project', 'summary'],
  ['Summary — ~/Project | repo', 'summary'],
  ['already lowercase', 'already lowercase'],
  ['Équipe API', 'équipe API'],
]) {
  context.sessionName = name;
  const html = vm.runInContext(
    "renderGroup('', '', [{id: 'case', name: sessionName, agent_state: 'idle'}])", context);
  assert.ok(html.includes(`<div class="session-name">${displayed}</div>`));
}
vm.runInContext(`allSessions = [
  {id: 'one', name: 'visible', agent_state: 'awaiting_user', awaiting_user: true, window_id: 'w1'},
  {id: 'two', name: 'hidden', agent_state: 'idle', window_id: 'w1'}
];`, context);
vm.runInContext("panelWindowId = 'w1'", context);
element('search').value = 'visible';
vm.runInContext('filterSessions()', context);
const classes = new Set(['awaiting-user']);
const status = {};
cards = [{
  dataset: { session: 'one' },
  classList: {
    contains: c => classes.has(c),
    toggle(c, enabled) { if (enabled) classes.add(c); else classes.delete(c); },
    add: c => classes.add(c), remove: c => classes.delete(c),
  },
  querySelector: selector => selector === '.status' ? status : null,
  getBoundingClientRect: () => ({
    top: cardPositions.one - viewport.scrollY,
    bottom: cardPositions.one - viewport.scrollY + 60,
  }),
}];
const originalCard = cards[0];
const initialWrites = writes;
escapeElements = 0;
vm.runInContext('allSessions = JSON.parse(JSON.stringify(allSessions)); filterSessions()', context);
assert.equal(escapeElements, 0, 'unchanged polls must skip HTML generation');
assert.equal(writes, initialWrites);
for (const focused of [['one'], ['two'], ['one']]) {
  listeners['focus-changed']({ data: JSON.stringify({ focused }) });
  while (timeouts.length) timeouts.shift()();
  vm.runInContext('filterSessions()', context);
  assert.equal(writes, initialWrites, 'focus must not replace the hovered card');
  assert.equal(classes.has('current'), focused.includes('one'));
}
assert.equal(scrolls.length, 1, 'refocusing an already visible card must not scroll');
assert.equal(scrolls[0].options.top, 1470);
assert.equal(cardPositions.one - viewport.scrollY, 180, 'card top must land one-fifth down');
const beforeForeignFocus = scrolls.length;
listeners['focus-changed']({data: JSON.stringify({window_id: 'w2', focused: ['two']})});
assert.ok(classes.has('current'), 'another window cannot move this panel marker');
assert.equal(scrolls.length, beforeForeignFocus, 'another window cannot scroll this panel');
escapeElements = 0;
for (let i = 0; i < 100; i++) {
  listeners['focus-changed']({data: JSON.stringify({focused: ['one']})});
}
assert.equal(escapeElements, 0, 'duplicate focus events must skip HTML generation');
assert.equal(scrolls.length, beforeForeignFocus, 'duplicate events must not measure or scroll');
vm.runInContext("acknowledgeCard('one'); filterSessions()", context);
assert.equal(writes, initialWrites, 'clearing done must preserve the card');
assert.equal(cards[0], originalCard);
assert.ok(classes.has('idle'));
assert.ok(!classes.has('awaiting-user'));
assert.equal(status.innerHTML, '&#9675; your turn');
assert.ok(!element('sessions').innerHTML.includes('data-session="two"'));
assert.ok(element('count').textContent.includes('0 new'));
(async () => {
  const pressedCard = { dataset: {session: 'two'} };
  const currentClickCard = {
    dataset: {session: 'one'},
    closest: selector => selector === '.agent' ? currentClickCard : null,
  };
  hitTestCard = currentClickCard;
  const beforePress = focusRequests.length;
  const press = {
    target: { closest: selector => selector === '.agent' ? pressedCard : null },
    button: 0,
    pointerType: 'mouse',
    clientX: 42,
    clientY: 84,
  };
  documentListeners.document.pointerdown[0](press);
  assert.equal(focusRequests.length, beforePress, 'a potential drag must not switch panes');
  documentListeners.document.pointerup[0](press);
  assert.equal(
    focusRequests.length, beforePress + 1,
    'a stationary release activates even when WebKit never dispatches click',
  );
  assert.equal(new URL('http://panel' + focusRequests.at(-1)).searchParams.get('session'), 'two');
  elementListeners.sessions.click[0]({
    detail: 1,
    clientX: 42,
    clientY: 300,
    target: {
      closest: selector => selector === '.agent' ? currentClickCard : null,
    },
  });
  while (timeouts.length) timeouts.shift()();
  await Promise.resolve();
  const captured = new URL('http://panel' + focusRequests.at(-1));
  assert.equal(
    captured.searchParams.get('session'),
    'one',
    'a stale press from another window must not replace the current hit target',
  );

  const beforeCompleteClick = focusRequests.length;
  const clickPress = {
    target: { closest: selector => selector === '.agent' ? currentClickCard : null },
    button: 0, pointerType: 'mouse', clientX: 42, clientY: 300,
  };
  documentListeners.document.pointerdown[0](clickPress);
  documentListeners.document.pointerup[0](clickPress);
  elementListeners.sessions.click[0]({
    detail: 1, clientX: 42, clientY: 300,
    target: { closest: selector => selector === '.agent' ? currentClickCard : null },
  });
  assert.equal(focusRequests.length, beforeCompleteClick + 1,
    'one press/click sends one activation');

  const beforeRightClick = focusRequests.length;
  documentListeners.document.pointerdown[0]({
    target: { closest: selector => selector === '.agent' ? currentClickCard : null },
    button: 2, pointerType: 'mouse', clientX: 42, clientY: 300,
  });
  assert.equal(focusRequests.length, beforeRightClick,
    'right-click must only open the action menu');
  elementListeners.sessions.click[0]({
    detail: 0, clientX: 0, clientY: 0,
    target: { closest: selector => selector === '.agent' ? pressedCard : null },
  });
  assert.equal(new URL('http://panel' + focusRequests.at(-1)).searchParams.get('session'), 'two',
    'keyboard activation uses its selected card rather than screen coordinates');
  documentListeners.document.pointerup[0]({...clickPress, button: 2});
  while (timeouts.length) timeouts.shift()();
  await Promise.resolve();

  for (let i = 0; i < 3; i++) {
    await vm.runInContext("focusSession('one')", context);
    assert.equal(writes, initialWrites);
    assert.equal(cards[0], originalCard);
  }
  vm.runInContext("toggleGroup('')", context);
  assert.ok(!element('sessions').innerHTML.includes('class="agent '));
  escapeElements = 0;
  vm.runInContext("allSessions[0].label = 'new label'; filterSessions()", context);
  assert.equal(escapeElements, 2, 'collapsed groups only escape the header');
  vm.runInContext("toggleGroup('')", context);
  assert.ok(element('sessions').innerHTML.includes('new label'));

  for (const guard of ['pointerDown', 'labelEditorOpen', 'ctxMenu']) {
    const before = writes;
    escapeElements = 0;
    vm.runInContext(`${guard} = true; allSessions[0].name += 'x'; filterSessions()`, context);
    assert.equal(writes, before, 'interaction guards must defer replacement');
    assert.equal(escapeElements, 0);
    vm.runInContext(`${guard} = false; filterSessions()`, context);
    assert.equal(writes, before + 1, 'deferred changes must render after the guard clears');
  }

  vm.runInContext('loadingSessions = false; hasSessionSnapshot = true', context);
  const snapshot = vm.runInContext('JSON.parse(JSON.stringify(allSessions))', context);
  context.fetch = () => Promise.reject(new Error('offline'));
  await vm.runInContext('loadSessions(true)', context);
  assert.ok(element('connection-status').textContent.includes('Updates paused'));
  assert.ok(element('sessions').innerHTML.includes('new label'));
  context.fetch = () => Promise.resolve({json: async () => snapshot});
  await vm.runInContext('loadSessions(true)', context);
  assert.ok(!element('sessions').innerHTML.includes('Failed to load sessions'));
  assert.ok(element('sessions').innerHTML.includes('new label'));

  element('search').value = 'no match';
  vm.runInContext('filterSessions()', context);
  const emptyWrites = writes;
  vm.runInContext('filterSessions()', context);
  assert.equal(writes, emptyWrites, 'unchanged empty results must preserve the DOM');
  assert.equal(element('count').textContent, '');
  assert.ok(element('clear-all').disabled);

  element('search').value = '';
  vm.runInContext(`
    allSessions[0].focused = false; allSessions[1].focused = true; filterSessions();
  `, context);
  assert.equal(scrolls.at(-1).session, 'two', 'polls must reveal focus without an SSE event');
  let scrollCount = scrolls.length;
  vm.runInContext('filterSessions(); filterSessions()', context);
  assert.equal(scrolls.length, scrollCount, 'unchanged polls must allow manual scrolling');

  vm.runInContext("toggleGroup('')", context);
  assert.ok(!element('sessions').innerHTML.includes('class="agent '));
  listeners['focus-changed']({data: JSON.stringify({focused: ['one']})});
  assert.equal(scrolls.at(-1).session, 'one');
  assert.ok(element('sessions').innerHTML.includes('class="agent '), 'focus opens its group');

  element('search').value = 'hidden';
  vm.runInContext('filterSessions()', context);
  listeners['focus-changed']({data: JSON.stringify({focused: ['two']})});
  scrollCount = scrolls.length;
  listeners['focus-changed']({data: JSON.stringify({focused: ['one']})});
  assert.equal(element('search').value, 'hidden', 'focus must preserve the search filter');
  assert.equal(scrolls.length, scrollCount, 'excluded cards cannot be scrolled into view');
  element('search').value = '';
  vm.runInContext('filterSessions()', context);
  assert.equal(scrolls.at(-1).session, 'one', 'clearing search must reveal pending focus');

  for (const guard of ['pointerDown', 'labelEditorOpen', 'ctxMenu']) {
    listeners['focus-changed']({data: JSON.stringify({focused: ['one']})});
    vm.runInContext(`${guard} = true`, context);
    scrollCount = scrolls.length;
    listeners['focus-changed']({data: JSON.stringify({focused: ['two']})});
    assert.equal(scrolls.length, scrollCount, 'focus must not jump during an interaction');
    vm.runInContext(`${guard} = false; filterSessions()`, context);
    assert.equal(scrolls.length, scrollCount + 1);
    assert.equal(scrolls.at(-1).session, 'two');
  }
  const visibilityCases = [[0, false], [180, false], [840, false], [-1, true], [841, true]];
  for (const [top, mustScroll] of visibilityCases) {
    listeners['focus-changed']({data: JSON.stringify({focused: []})});
    viewport.scrollY = 600;
    cardPositions.one = viewport.scrollY + top;
    scrollCount = scrolls.length;
    listeners['focus-changed']({data: JSON.stringify({focused: ['one']})});
    assert.equal(scrolls.length, scrollCount + Number(mustScroll), 'scroll only clipped cards');
    if (mustScroll) assert.equal(cardPositions.one - viewport.scrollY, 180);
    else assert.equal(viewport.scrollY, 600, 'keep the existing view for visible cards');
  }
  listeners['focus-changed']({data: JSON.stringify({focused: []})});
  cardPositions.one = 100;
  viewport.scrollY = 400;
  listeners['focus-changed']({data: JSON.stringify({focused: ['one']})});
  assert.equal(scrolls.at(-1).options.top, 0, 'scrolling must clamp at the start of the list');

  vm.runInContext(`
    allSessions = [
      {id: 'one', root_repo: '/first', group: {id: 'g1', name: 'First'}},
      {id: 'two', root_repo: '/second', group: {id: 'g2', name: 'Second'}},
      {id: 'loose', root_repo: '/first'},
    ];
    filterSessions(true);
  `, context);
  assert.deepEqual(cards.map(card => card.dataset.session).sort(), ['loose', 'one', 'two']);
  vm.runInContext('collapseAllGroups(); collapseAllGroups()', context);
  assert.deepEqual(cards.map(card => card.dataset.session), ['loose']);
  assert.equal(element('sessions').innerHTML.match(/aria-expanded="false"/g).length, 2);

  const repoToggle = element('toggle-repositories');
  assert.equal(repoToggle.title, 'Collapse all repositories');
  vm.runInContext('toggleCollapseAll()', context);
  assert.equal(repoToggle.dataset.expand, 'true');
  assert.equal(repoToggle['aria-label'], 'Expand all repositories');
  assert.equal(cards.length, 0);
  vm.runInContext('toggleCollapseAll()', context);
  assert.equal(repoToggle.dataset.expand, 'false');
  assert.equal(repoToggle['aria-label'], 'Collapse all repositories');
  assert.deepEqual(cards.map(card => card.dataset.session).sort(), ['loose', 'one', 'two']);
})().catch(error => { console.error(error); process.exitCode = 1; });
""",
        ],
        input=json.dumps(script),
        text=True,
        capture_output=True,
        check=True,
        timeout=10,
    )


def test_fwdbuilder_line_shows_each_connection_state() -> None:
    node = shutil.which("node")
    if node is None:
        pytest.skip("Node.js is needed to exercise the panel JavaScript")
    script = AGENT_MONITOR_HTML.split("<script>", 1)[1].split("</script>", 1)[0]
    result = subprocess.run(
        [
            node,
            "-e",
            r"""
const assert = require('node:assert/strict');
const vm = require('node:vm');
const script = JSON.parse(require('node:fs').readFileSync(0, 'utf8'));
function element(tag = 'div') {
  return {
    tagName: tag, children: [], dataset: {}, style: {setProperty() {}}, listeners: {},
    value: '', innerHTML: '', textContent: '', className: '', title: '',
    appendChild(child) { this.children.push(child); return child; },
    replaceChildren() { this.children = []; },
    addEventListener(name, fn) { (this.listeners[name] ||= []).push(fn); },
    setAttribute() {}, focus() {}, select() {}, querySelector: () => null,
    get text() { return this.children.map(c => c.textContent).join(' '); },
  };
}
const elements = new Map();
const posts = [];
const document = {
  styleSheets: [], hasFocus: () => false, addEventListener() {},
  querySelectorAll: () => [], querySelector: () => null,
  createElement: tag => element(tag),
  getElementById(id) {
    if (!elements.has(id)) elements.set(id, element());
    return elements.get(id);
  },
};
const context = vm.createContext({
  document, Date, AbortController, clearTimeout() {}, setInterval() {}, setTimeout() {},
  window: {name: '', location: {protocol: 'http:', host: 'panel'}, addEventListener() {}},
  WebSocket: class { close() {} },
  fetch(url, options = {}) {
    if (options.method === 'POST') posts.push([url, JSON.parse(options.body)]);
    return new Promise(() => {});
  },
});
vm.runInContext(script, context);
const line = () => document.getElementById('fwdbuilder');
const render = state => vm.runInContext(`renderFwdbuilder(${JSON.stringify(state)})`, context);
const base = {code: '', spaceName: '', hidden: false, unreachable: false, notice: ''};

render({...base, state: 'not_connected'});
assert.equal(line().text, 'Connect to fwdbuilder');
line().children[0].listeners.click[0]({stopPropagation() {}});
assert.deepEqual(posts.pop(), ['/api/fwdbuilder', {action: 'connect'}]);

render({...base, state: 'not_connected', hidden: true});
assert.equal(line().text, '', 'a hidden link shows nothing');

render({...base, state: 'connecting', code: 'ABCD-1234'});
assert.equal(line().text, 'Approve in your browser… (code ABCD-1234) Cancel');

render({...base, state: 'connected', spaceName: 'madebyfwd', hidden: true});
assert.equal(line().text, 'fwdbuilder · madebyfwd', 'hiding never hides a connection');

render({...base, state: 'connected', spaceName: 'madebyfwd', unreachable: true});
assert.equal(line().text, 'fwdbuilder · madebyfwd unreachable');
const before = line().children[0];
render({...base, state: 'connected', spaceName: 'madebyfwd', unreachable: true});
assert.equal(line().children[0], before, 'an unchanged line keeps its buttons, so clicks land');

vm.runInContext(`allSessions = [{id: 'p1', fwd: {pluginOutdated: true, updatePluginFirst: true,
  status: 'idle', claudeSessionId: 'a-1'}}]`, context);
render({...base, state: 'connected', spaceName: 'madebyfwd'});
assert.ok(!line().text.includes('Restart 1'), 'no restart-all when it would not update');
const box = line().children.find(c => c.className === 'fwd-update-box');
assert.match(box.children[0].textContent,
  /^1 session runs an old fwdbuilder plugin\. Update the plugin first/);
assert.equal(box.children[2].children[0].textContent,
  'claude plugin update fwdbuilder@fwdbuilder --scope user');
assert.equal(box.children[2].children[1].textContent, 'Copy');
vm.runInContext(`allSessions = []`, context);

render({...base, state: 'disconnected'});
assert.equal(line().text, 'Disconnected from fwdbuilder · Connect again');

render({...base, state: 'not_connected', notice: 'The code expired.'});
const noticeRow = line().children.at(-1);
assert.equal(noticeRow.children[0].textContent, 'The code expired.');
const closeNotice = noticeRow.children[1];
assert.equal(closeNotice.title, 'Dismiss', 'every notice can be closed');
closeNotice.listeners.click[0]({stopPropagation() {}});
assert.deepEqual(posts.pop(), ['/api/fwdbuilder', {action: 'dismiss-notice'}]);
console.log('DONE fwdbuilder line');
""",
        ],
        input=json.dumps(script),
        capture_output=True,
        text=True,
        timeout=30,
        check=False,
    )
    assert result.returncode == 0 and result.stdout.strip() == "DONE fwdbuilder line", (
        result.stdout + result.stderr
    )


def test_card_shows_fwdbuilder_details_and_escapes_them() -> None:
    node = shutil.which("node")
    if node is None:
        pytest.skip("Node.js is needed to exercise the panel JavaScript")
    script = AGENT_MONITOR_HTML.split("<script>", 1)[1].split("</script>", 1)[0]
    result = subprocess.run(
        [
            node,
            "-e",
            r"""
const assert = require('node:assert/strict');
const vm = require('node:vm');
const script = JSON.parse(require('node:fs').readFileSync(0, 'utf8'));
const escape = s => String(s).replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;');
function element() {
  return {
    children: [], dataset: {}, style: {setProperty() {}}, value: '', className: '',
    set textContent(s) { this.innerHTML = escape(s); },
    appendChild(c) { this.children.push(c); return c; }, replaceChildren() {},
    addEventListener() {}, setAttribute() {}, focus() {}, select() {},
  };
}
const elements = new Map();
const document = {
  styleSheets: [], hasFocus: () => false, addEventListener() {},
  querySelectorAll: () => [], querySelector: () => null, createElement: element,
  getElementById(id) {
    if (!elements.has(id)) elements.set(id, element());
    return elements.get(id);
  },
};
const context = vm.createContext({
  document, Date, AbortController, clearTimeout() {}, setInterval() {}, setTimeout() {},
  window: {name: '', location: {protocol: 'http:', host: 'panel'}, addEventListener() {}},
  WebSocket: class { close() {} }, fetch: () => new Promise(() => {}),
});
vm.runInContext(script, context);
const card = vm.runInContext(`renderCard(${JSON.stringify({
  id: 'p1', agent_type: 'claude', agent_state: 'waiting', name: 'zsh', path: '/p',
  branch: 'main', fwd: {
    status: 'waiting', name: 'Fix <b>login</b>', workingOn: 'Reading "auth.ts"',
    item: {title: 'Sidebar Connect', url: 'https://app.fwdbuilder.com/i/1?a=1&b="x"'},
    remote: 'on', remoteUrl: 'https://claude.ai/code/session_abc', pluginOutdated: false,
  },
})})`, context);
assert.match(card, /class="agent waiting/);
assert.match(card, /needs OK/);
assert.match(card, /Fix &lt;b&gt;login&lt;\/b&gt;/);
assert.ok(!card.includes('<b>login'), 'fwdbuilder text is escaped');
assert.match(card, /Reading "auth.ts"/);
assert.match(card, /data-open-url="https:\/\/app.fwdbuilder.com\/i\/1\?a=1&amp;b=&quot;x&quot;"/);
assert.match(card, /class="fwd-rc" data-open-url="https:\/\/claude.ai\/code\/session_abc"/);
const plain = vm.runInContext(`renderCard(${JSON.stringify({
  id: 'p2', agent_type: 'codex', agent_state: 'running', name: 'zsh', path: '/p', branch: '',
})})`, context);
assert.ok(!plain.includes('fwd-'), 'cards without fwdbuilder data are unchanged');
const fwdIdle = {status: 'idle', name: 'x', workingOn: '', item: null, remote: 'off',
  remoteUrl: null, claudeSessionId: 'abc-1', pluginOutdated: true};
const card3 = s => vm.runInContext(`renderCard(${JSON.stringify(s)})`, context);
assert.match(card3({id: 'p3', agent_type: 'claude', agent_state: 'idle', path: '/p', fwd: fwdIdle}),
  /class="fwd-update" data-restart="p3"/);
assert.ok(!card3({id: 'p4', agent_type: 'claude', agent_state: 'running', path: '/p',
  fwd: {...fwdIdle, status: 'running'}}).includes('fwd-update'), 'no update mark while running');
assert.ok(!card3({id: 'p5', agent_type: 'claude', agent_state: 'idle', path: '/p',
  fwd: {...fwdIdle, pluginOutdated: false}}).includes('fwd-update'), 'only outdated sessions');
// Already on the plugin this Mac has: no Restart, say to update the plugin first.
const stale = card3({id: 'p9', agent_type: 'claude', agent_state: 'idle', path: '/p',
  fwd: {...fwdIdle, updatePluginFirst: true}});
assert.ok(!stale.includes('fwd-update"'), 'no Restart when it would not update');
assert.match(stale, /class="fwd-update-first"[^>]*>update the plugin first</);
// Already restarted onto this Mac's plugin: a grey note, no Restart, not in Restart all.
const caught = card3({id: 'p16', agent_type: 'claude', agent_state: 'idle', path: '/p',
  fwd: {...fwdIdle, updatedHere: true, updatePluginFirst: false}});
assert.ok(!caught.includes('fwd-update"'), 'no Restart once restarted');
assert.match(caught, /class="fwd-updated"[^>]*>updated · fwdbuilder will catch up</);
vm.runInContext(`allSessions = [{id: 'p16', fwd: ${JSON.stringify(
  {...fwdIdle, updatedHere: true})}}]`, context);
assert.equal(vm.runInContext('outdatedSessions().length', context), 0);
// Size and model, from the transcript on this Mac.
const sized = (level, context, extra = {}) => card3({id: 'p10', agent_type: 'claude',
  agent_state: 'idle', path: '/p', size: {context, model: 'sonnet', replies: 3, level}, ...extra});
const quiet = sized('ok', 42000);
assert.match(quiet, /class="agent-type claude sonnet">sonnet</);
assert.match(quiet, /title="Context 42k: fine"/);
assert.ok(!quiet.includes('42k</span>') && !quiet.includes('data-compact'), 'no number, no button');
assert.match(sized('big', 190000), /color:#d7ba7d">190k</);
const huge = sized('compact', 316000);
assert.match(huge, /color:#f0a58f">316k</);
assert.match(huge, /data-compact="p10"\s+aria-disabled="false"/);
assert.ok(huge.includes('</svg>Compact</button>'), 'the word, without fwdbuilder too');
const busy = sized('compact', 292000, {agent_state: 'running'});
assert.match(busy, /aria-disabled="true"/);
assert.match(busy, /after it finishes/);
const both = card3({id: 'p11', agent_type: 'claude', agent_state: 'idle', path: '/p',
  fwd: fwdIdle, size: {context: 288000, model: 'opus', replies: 9, level: 'compact'}});
assert.ok(both.includes('Restart to update') && both.includes('</svg></button>'),
  'next to Restart it is the icon alone');
assert.ok(!card3({id: 'p12', agent_type: 'codex', agent_state: 'idle', path: '/p',
  size: {context: 316000, model: 'opus', replies: 1, level: 'compact'}}).includes('ctx'),
  'only Claude cards');
// Asleep: how long, and whether anything is left.
const sleeper = (hours, left) => card3({id: 'p13', agent_type: 'claude', agent_state: 'idle',
  path: '/p', asleep: {hours, left}});
assert.match(sleeper(50, []), /asleep 2d<\/span><span class="sleep-clean">· nothing left/);
assert.match(sleeper(30, ['2 commits not pushed', 'Remote Control on']),
  /asleep 1d<\/span><span class="sleep-left">· 2 commits not pushed · Remote Control on/);
assert.match(sleeper(6, []), /asleep 6h/);
assert.match(card3({id: 'p15', agent_type: 'claude', agent_state: 'idle', path: '/p',
  asleep: {hours: 72, left: [], folder: ['17 commits not pushed in this folder']}}),
  /nothing left<\/span><span class="sleep-folder">· 17 commits not pushed in this folder/);
assert.ok(!card3({id: 'p14', agent_type: 'claude', agent_state: 'idle', path: '/p'})
  .includes('class="sleep"'), 'awake cards have no line');
// Remote Control off: a struck-through RC that turns it on, clickable only on your turn.
assert.match(card3({id: 'p6', agent_type: 'claude', agent_state: 'idle', path: '/p', fwd: fwdIdle}),
  /class="fwd-rc-off" data-rc-on="p6"\s+aria-disabled="false"/);
assert.match(card3({id: 'p7', agent_type: 'claude', agent_state: 'running', path: '/p',
  fwd: {...fwdIdle, status: 'running'}}), /data-rc-on="p7"\s+aria-disabled="true"/);
assert.ok(!card3({id: 'p8', agent_type: 'claude', agent_state: 'idle', path: '/p',
  fwd: {...fwdIdle, remote: null}}).includes('fwd-rc-off'), 'no button when the state is unknown');
console.log('DONE fwdbuilder card');
""",
        ],
        input=json.dumps(script),
        capture_output=True,
        text=True,
        timeout=30,
        check=False,
    )
    assert result.returncode == 0 and result.stdout.strip() == "DONE fwdbuilder card", (
        result.stdout + result.stderr
    )


def test_macos_style_puts_what_needs_you_first_with_answers_and_whats_left() -> None:
    node = shutil.which("node")
    if node is None:
        pytest.skip("Node.js is needed to exercise the panel JavaScript")
    script = AGENT_MONITOR_HTML.split("<script>", 1)[1].split("</script>", 1)[0]
    result = subprocess.run(
        [
            node,
            "-e",
            r"""
const assert = require('node:assert/strict');
const vm = require('node:vm');
const script = JSON.parse(require('node:fs').readFileSync(0, 'utf8'));
const escape = s => String(s).replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;');
function element() {
  return {
    children: [], dataset: {}, style: {setProperty() {}}, value: '', className: '',
    set textContent(s) { this.innerHTML = escape(s); },
    appendChild(c) { this.children.push(c); return c; }, replaceChildren() {},
    addEventListener() {}, setAttribute() {}, focus() {}, select() {},
  };
}
const elements = new Map();
const document = {
  styleSheets: [], hasFocus: () => false, addEventListener() {},
  querySelectorAll: () => [], querySelector: () => null, createElement: element,
  getElementById(id) {
    if (!elements.has(id)) elements.set(id, element());
    return elements.get(id);
  },
};
const context = vm.createContext({
  document, Date, AbortController, clearTimeout() {}, setInterval() {}, setTimeout() {},
  window: {name: '', location: {protocol: 'http:', host: 'panel'}, addEventListener() {}},
  WebSocket: class { close() {} }, fetch: () => new Promise(() => {}),
});
vm.runInContext(script, context);
const sessions = [
  {id: 'done', agent_type: 'claude', agent_state: 'idle', name: 'Old work', path: '/p',
   repo: 'Recipe Box', root_repo: '/r', branch: 'photos',
   asleep: {hours: 50, left: ['3 files not committed'], folder: []},
   size: {context: 220000, level: 'big', replies: 9},
   ending: {ask: null, said: 'Upload works.', at: 't0', answers: [], onlyYou: [], menu: false}},
  {id: 'run', agent_type: 'claude', agent_state: 'running', name: 'Offline maps', path: '/p',
   repo: 'Trail Map', root_repo: '/t', branch: 'offline', asked_by: 'ask'},
  {id: 'ask', agent_type: 'claude', agent_state: 'idle', name: 'Release', path: '/p',
   repo: 'weather-cli', root_repo: '/w', branch: 'main', sent_to: ['run'],
   ending: {ask: 'Push the <v0.4> tag?', at: 't1', answers: ['Yes, push it', 'Not yet'],
            know: 'It goes live.', onlyYou: [], menu: false}},
];
vm.runInContext(`allSessions = ${JSON.stringify(sessions)}; panelStyle = 'macos'`, context);
const html = vm.runInContext(`buildHtml(allSessions)`, context);
const at = s => html.indexOf(s);
assert.ok(at('Needs you') < at('Working') && at('Working') < at('Asleep or finished'));
assert.ok(at('data-session="ask"') < at('data-session="run"'), 'the question comes first');
assert.match(html, /Push the &lt;v0.4&gt; tag\?/);
assert.match(html, /class="go" data-answer="ask"[^>]*data-text="Yes, push it">Yes, push it</);
assert.match(html, /data-open-tab="ask"/);
assert.match(html, /m-link[\s\S]*Offline maps[\s\S]*· working/, 'the work it sent shows');
assert.match(html, /asked by Release/);
assert.match(html, /Left in this session[\s\S]*3 files not committed/);
assert.match(html, /Ask it to commit and push/);
assert.match(html, /data-ask="done"[^>]*>Ask · 220k</);
assert.match(html, />Close anyway</);
// A big session asks before Ask types anything.
vm.runInContext(`askLeft('done')`, context);
assert.match(vm.runInContext(`buildHtml(allSessions)`, context), /re-read all of it/);
// The Terminal style keeps its cards, with the one that needs you first.
vm.runInContext(`panelStyle = 'terminal'`, context);
const cards = vm.runInContext(`buildHtml(allSessions)`, context);
assert.ok(cards.indexOf('weather-cli') < cards.indexOf('Trail Map'));
// Apps worked on today: tiles, the one that needs you first; one picked shows only its sessions.
vm.runInContext(`renderAppBar()`, context);
const bar = document.getElementById('app-bar').innerHTML;
assert.ok(bar.indexOf('data-only-app="/w"') < bar.indexOf('data-only-app="/t"'));
assert.ok(!bar.includes('data-only-app="/r"'), 'not worked on today');
vm.runInContext(`onlyApp = '/t'`, context);
assert.equal(vm.runInContext(`filteredSessions().map(s => s.id).join()`, context), 'run');
""",
        ],
        input=json.dumps(script),
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0, result.stderr
