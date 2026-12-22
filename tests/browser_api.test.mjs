// The website's rules without a browser: one command at a time, and pages that say what is true.
// tests/website.py opens every page in Chrome and presses the buttons.
import { beforeEach, test } from 'node:test';
import assert from 'node:assert/strict';
import { readFile } from 'node:fs/promises';
import { store, blocked } from '../browser/js/api.js';
import { weather } from '../browser/js/weather.js';
import { settings } from '../browser/js/settings.js';
import { page, question } from '../browser/js/painter.js';
import { tour, spotAt } from '../browser/js/tour.js';
import { help } from '../browser/js/help.js';

const content = JSON.parse(await readFile(new URL('../browser/room-content.json', import.meta.url), 'utf8'));
const can = new Proxy({}, { get: () => '' });
beforeEach(() => Object.assign(store, { content, reachable: true, pending: null, awaiting: null, spot: null, state: { available: true, can } }));

async function freshApi(t) {
  t.mock.timers.enable({ apis: ['Date', 'setTimeout'], now: 1000 });
  const source = await readFile(new URL('../browser/js/api.js', import.meta.url), 'utf8');
  return import(`data:text/javascript;base64,${Buffer.from(source + '\n//' + t.name).toString('base64')}`);
}
const flush = () => new Promise((resolve) => setImmediate(resolve));

test('commands are sent once and unknown receipts eventually release', async (t) => {
  const api = await freshApi(t);
  let state = { available: true, session: 'one', revision: 'one:1', can: { off: '' }, lights: { state: 'ready' } };
  const commands = [];
  let offline = false;
  t.mock.method(globalThis, 'fetch', async (url, options) => {
    if (url === '/api/command') {
      commands.push(JSON.parse(options.body));
      throw new Error('Reply lost');
    }
    if (offline) throw new Error('Offline');
    return { json: async () => state };
  });
  await api.poll();

  await api.send('off');
  await flush();
  assert.equal(api.store.pending.status, 'unknown');
  assert.equal(await api.send('off'), false);
  assert.match(api.store.notice.text, /^Not sent\./);
  await api.poll();
  assert.equal(commands.length, 1);
  t.mock.timers.tick(19999);
  await api.poll();
  assert.ok(api.store.pending);
  offline = true;
  t.mock.timers.tick(2);
  await api.poll();
  assert.equal(api.store.pending, null);
  assert.equal(commands.length, 1);

  offline = false;
  await api.poll();
  await api.send('off');
  await flush();
  state = { ...state, receipts: [{ id: commands[1].id, ok: true, code: 202 }] };
  await api.poll();
  assert.equal(api.store.pending, null);
  await api.poll();
  assert.equal(api.store.awaiting, null);

  await api.send('off');
  await flush();
  state = { ...state, session: 'two' };
  await api.poll();
  assert.equal(api.store.pending, null);
  assert.equal(commands.length, 3);
  assert.equal(new Set(commands.map((command) => command.id)).size, 3);
});

test('an accepted change waits for a reading asked for after it', async (t) => {
  const api = await freshApi(t);
  const ready = { available: true, can: { undo: '' }, lights: { state: 'ready' } };
  let answer, slow = false;
  t.mock.method(globalThis, 'fetch', async (url) => {
    if (url === '/api/command') return { status: 202, json: async () => ({ ok: true }) };
    if (slow && url === '/api/controller') await new Promise((resolve) => (answer = resolve));
    return { json: async () => ready };
  });
  await api.poll();
  slow = true;
  const older = api.poll();
  t.mock.timers.tick(10);
  await api.send('undo', {}, 'Undo');
  answer();
  await older;
  assert.equal(api.store.awaiting.label, 'Undo'); // the older reading says nothing about Undo
  slow = false;
  await api.poll();
  assert.equal(api.store.awaiting, null);
});

test('the panel decides what each button may do, and says why not', () => {
  store.state.can = { on: '', gradient: 'Gradient is unavailable from this controller.' };
  assert.equal(blocked('on'), '');
  assert.match(blocked('gradient'), /Gradient is unavailable/);
  assert.match(blocked('anything new'), /not available/);
  store.awaiting = { label: 'Fid', since: 0 };
  assert.match(blocked('on'), /Wait/);
  store.reachable = false;
  assert.match(blocked('on'), /not connected/);
});

test('daily weather details disappear for a stale reading', () => {
  store.state.weather = { temperature_f: 60, high_f: 65, low_f: 45, rain_chance: 20,
    sunrise: '2026-10-30T06:00', sunset: '2026-10-30T18:00', daily_current: true };
  assert.match(weather(), /Rain today.*20%/);
  assert.match(weather(), /Sunrise 6:00 AM/);
  store.state.weather.daily_current = false;
  assert.match(weather(), /60°/);
  assert.doesNotMatch(weather(), /Rain today|Sunrise|Sunset|<dt>High<\/dt>|<dt>Low<\/dt>/);
});

const press = (values) => ({ is: 'button', text: 'Go', do: 'on', args: {}, why: '', note: '', tone: 'muted', touch_only: false, ask: null, ...values });

test('a page the panel describes is drawn as it says', () => {
  store.state.can = { on: '', restart: '' };
  store.state.pages = { system: [
    { is: 'group', title: 'Room <health>', side: [press({ text: 'Check now', do: 'on' })], blocks: [
      { is: 'values', items: [{ name: 'Ceiling lights', value: '9 of 10', tone: 'warning' }] },
      { is: 'buttons', columns: 3, items: [press({ text: 'Restart lights', do: 'restart', args: { verb: 'x' }, ask: { title: 'Restart lights', text: 'Sure', tick: '' } }),
        press({ text: 'Shut down', touch_only: true })] }] }] };
  const html = settings('system');
  assert.match(html, /Room &lt;health&gt;/);
  assert.match(html, /data-cmd="on"[^>]*>Check now/);
  assert.match(html, /warn-text">9 of 10/);
  assert.match(html, /data-ask="[^"]*"\s*>Restart lights/);
  assert.match(html, /Only on the touch panel: Shut down\./);
  store.state.pages.system = [press({ why: 'Wait for the restart to finish.' })];
  assert.match(settings('system'), /disabled title="Wait for the restart to finish\."/);
});

test('what the lights do gives way to what this page just sent, and is never told as current when offline', () => {
  store.state.can = { on: '', off: '' };
  store.state.pages = { home: [
    { is: 'buttons', big: true, items: [press({ text: 'Lights on', current: true }), press({ text: 'Lights off', do: 'off', current: false })] },
    { is: 'row', live: true, title: 'Lights on · Fid', text: 'Confirmed just now.', tone: '', items: [] }] };
  assert.match(page('home'), /aria-pressed="true"[^>]*>Lights on/);
  assert.match(page('home'), /Lights on · Fid.*Confirmed just now/s);
  store.pending = { label: 'Lights off', status: 'sending' };
  assert.match(page('home'), /Sending Lights off…/);
  store.pending = null;
  store.awaiting = { label: 'Lights off', since: 0 };
  assert.match(page('home'), /Lights off sent.*Waiting for the lights/s);
  store.awaiting = null;
  store.reachable = false;
  assert.doesNotMatch(page('home'), /aria-pressed="true"|Confirmed just now/);
});

test('a slider sends the whole setting with only its own part changed', () => {
  store.state.can = { channels: '' };
  const slider = { is: 'slider', name: 'Blue 1', unit: '%', low: 0, high: 100, step: 1, nudge: 5, do: 'channels', args: { values: [98, 7] }, field: 0, value: 98, why: '' };
  store.state.pages = { 'lights/channels': [slider] };
  const html = page('lights/channels');
  assert.ok(html.includes('{&quot;values&quot;:[93,7]}') && html.includes('{&quot;values&quot;:[100,7]}')); // held to its limits
  slider.why = 'Not now.';
  assert.match(page('lights/channels'), /<input[^>]*disabled/);
});

test('a question with a box waits for the tick, a choice marks the current one', () => {
  store.state.can = { on: '' };
  const asked = press({ ask: { title: 'Restart panel', text: 'About 1 minute.', tick: 'Nobody is recording' } });
  assert.match(question(asked, false), /Nobody is recording/);
  assert.match(question(asked, false), /data-cmd="on"[^>]*disabled/);
  assert.doesNotMatch(question(asked, true), /data-cmd="on"[^>]*disabled/);
  const html = question({ is: 'choice', title: 'Theme', now: 'Dark', items: [press({ text: 'Light' }), press({ text: 'Dark' })] });
  assert.match(html, /Dark<\/span><b>Current/);
  assert.match(html, /data-label="Theme: Light"/);
});

test('every tour stop draws the live room, and nothing stale when offline', () => {
  const stops = content.guide.map((topic, i) => [topic, i]).filter(([topic]) => topic.section === 'room');
  store.state.twin = { lights: Array(10).fill('#ffdca8'), live: 'Lights on · Fid' };
  for (const [topic, i] of stops) {
    const html = tour(i);
    assert.ok(html.includes('#ffdca8') && html.includes('Live ·') && html.includes(topic.title), topic.title);
    assert.doesNotMatch(html, /NaN|undefined|%d/, topic.title);
  }
  store.reachable = false;
  const html = tour(stops[0][1]);
  assert.ok(html.includes('Not connected to the panel') && !html.includes('#ffdca8') && !html.includes('Live ·'));
});

test('touching the floor asks about that spot', () => {
  const combo = content.guide.findIndex((topic) => topic.chip === 'Combo');
  store.spot = spotAt(2000, -100);
  assert.match(tour(combo), /seen by \d+ of 40 combo sensors/);
  store.spot = spotAt(1e6, 1e6); // outside: kept inside the room
  assert.match(tour(combo), /seen by \d+ of 40/);
});

test('every help topic opens', () => {
  content.guide.forEach((topic, i) => topic.steps && assert.ok(help(i).includes('class="steps"'), topic.title));
});
