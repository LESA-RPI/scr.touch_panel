// The website's rules without a browser: one command at a time, and pages that say what is true.
// tests/website.py opens every page in Chrome and presses the buttons.
import { beforeEach, test } from 'node:test';
import assert from 'node:assert/strict';
import { readFile } from 'node:fs/promises';
import { store, blocked } from '../browser/js/api.js';
import { view, question } from '../browser/js/painter.js';
import { twin, spotAt } from '../browser/js/tour.js';

const content = JSON.parse(await readFile(new URL('../browser/room-content.json', import.meta.url), 'utf8'));
const can = new Proxy({}, { get: () => '' });
beforeEach(() => Object.assign(store, { content, reachable: true, pending: null, spot: null, state: { available: true, can } }));

async function freshApi(t) {
  t.mock.timers.enable({ apis: ['Date', 'setTimeout'], now: 1000 });
  const source = await readFile(new URL('../browser/js/api.js', import.meta.url), 'utf8');
  return import(`data:text/javascript;base64,${Buffer.from(source + '\n//' + t.name).toString('base64')}`);
}
const flush = () => new Promise((resolve) => setImmediate(resolve));

async function fakePanel(t) {
  const api = await freshApi(t), panel = { state: { available: true, session: 'one', can: { off: '', undo: '' } }, commands: [], reply: null, offline: false };
  t.mock.method(globalThis, 'fetch', async (url, options) => {
    if (url !== '/api/command') {
      if (panel.offline) throw new Error('Offline');
      return { json: async () => panel.state };
    }
    panel.commands.push(JSON.parse(options.body));
    if (!panel.reply) throw new Error('Reply lost');
    return { status: 202, json: async () => panel.reply };
  });
  await api.poll();
  return { api, panel };
}

test('a lost answer is looked up, never sent again', async (t) => {
  const { api, panel } = await fakePanel(t);
  await api.send('off');
  assert.equal(api.store.pending.status, 'unknown');
  assert.equal(await api.send('off'), false);
  assert.match(api.store.notice.text, /^Not sent\. Waiting to hear back/);
  panel.state = { ...panel.state, receipts: [{ id: panel.commands[0].id, ok: true, code: 202 }] };
  await api.poll();
  assert.equal(api.store.pending, null); // it had arrived

  await api.send('off');
  await flush();
  t.mock.timers.tick(8001);
  await api.poll();
  assert.equal(api.store.pending, null);
  assert.match(api.store.notice.text, /did not reach the panel/);

  await api.send('off');
  await flush();
  panel.offline = true;
  t.mock.timers.tick(20001);
  await api.poll();
  assert.match(api.store.notice.text, /Couldn't confirm/);

  panel.offline = false;
  await api.poll();
  await api.send('off');
  await flush();
  panel.state = { ...panel.state, session: 'two' };
  await api.poll();
  assert.match(api.store.notice.text, /The panel restarted/);
  assert.equal(new Set(panel.commands.map((command) => command.id)).size, 4);
});

test('quick presses go out one after another, and none waits for the lights', async (t) => {
  const { api, panel } = await fakePanel(t);
  panel.reply = { ok: true };
  panel.state = { ...panel.state, busy: true };
  assert.deepEqual(await Promise.all([api.send('off'), api.send('undo')]), [true, true]);
  assert.deepEqual(panel.commands.map((command) => [command.action, command.session]), [['off', 'one'], ['undo', 'one']]);
  assert.equal(api.blocked('off'), '');
});

test('only the newest question counts, and a page that cannot be drawn does not stop the next', async (t) => {
  const api = await freshApi(t), answers = [];
  t.mock.method(globalThis, 'fetch', (url) => (url.startsWith('/api') ? new Promise((resolve) => answers.push(resolve)) : Promise.reject(new Error('Offline'))));
  t.mock.method(console, 'error', () => {});
  api.onChange(() => { throw new Error('Unknown block'); });
  const older = api.poll(), newer = api.poll();
  answers[1]({ json: async () => ({ available: true, session: 'new' }) });
  await newer;
  answers[0]({ json: async () => ({ available: true, session: 'old' }) });
  await older;
  assert.equal(api.store.state.session, 'new');
  t.mock.timers.tick(1500);
  assert.equal(answers.length, 3);
});

test('the panel decides what each button may do, and says why not', () => {
  store.state.can = { on: '', gradient: 'Gradient is unavailable from this controller.' };
  assert.equal(blocked('on'), '');
  assert.match(blocked('gradient'), /Gradient is unavailable/);
  assert.match(blocked('anything new'), /not available/);
  store.pending = { label: 'Fid', status: 'unknown' };
  assert.match(blocked('on'), /Waiting to hear back about Fid/);
  store.reachable = false;
  assert.match(blocked('on'), /not connected/);
});

const press = (values) => ({ is: 'button', text: 'Go', do: 'on', args: {}, why: '', note: '', tone: 'muted', touch_only: false, ask: null, ...values });

test('a page the panel describes is drawn as it says', () => {
  store.state.can = { on: '', restart: '' };
  store.state.pages = { 'settings/system': [
    { is: 'card', title: 'Room <health>', side: [press({ text: 'Check now', do: 'on' })], blocks: [
      { is: 'values', items: [{ name: 'Ceiling lights', value: '9 of 10', tone: 'warning' }] },
      { is: 'buttons', columns: 3, items: [press({ text: 'Restart lights', do: 'restart', args: { verb: 'x' }, ask: { title: 'Restart lights', text: 'Sure', tick: '' } }),
        press({ text: 'Shut down', touch_only: true })] }] }] };
  const html = view('settings/system');
  assert.match(html, /Room &lt;health&gt;/);
  assert.match(html, /data-cmd="on"[^>]*>Check now/);
  assert.match(html, /warn-text">9 of 10/);
  assert.match(html, /data-ask="[^"]*"\s*>Restart lights/);
  assert.match(html, /Only on the touch panel: Shut down\./);
  store.state.pages['settings/system'] = [press({ why: 'Wait for the restart to finish.' })];
  assert.match(view('settings/system'), /aria-disabled="true" title="Wait for the restart to finish\."/);
});

test('what the lights do gives way to what this page just sent, and is never told as current when offline', () => {
  store.state.can = { on: '', off: '' };
  store.state.pages = { home: [
    { is: 'buttons', big: true, items: [press({ text: 'On', label: 'Lights on', current: true }), press({ text: 'Off', label: 'Lights off', do: 'off', current: false })] },
    { is: 'row', live: true, title: 'Lights on · Fid', text: 'Confirmed just now.', tone: '', items: [] }] };
  assert.match(view('home'), /aria-pressed="true"[^>]*>On/);
  assert.match(view('home'), /Lights on · Fid.*Confirmed just now/s);
  store.pending = { label: 'Lights off', status: 'sending', slow: true };
  assert.match(view('home'), /Sending Lights off…/);
  store.pending = null;
  store.reachable = false;
  assert.doesNotMatch(view('home'), /aria-pressed="true"|Confirmed just now/);
});

test('a slider sends the whole setting with only its own part changed', () => {
  store.state.can = { channels: '' };
  const slider = { is: 'slider', name: 'Blue 1', unit: '%', low: 0, high: 100, step: 1, nudge: 5, track: [], colour: '', words: [], shown: '', do: 'channels', args: { values: [98, 7] }, field: 0, value: 98, why: '' };
  store.state.pages = { 'lights': [slider] };
  const html = view('lights');
  assert.ok(html.includes('{&quot;values&quot;:[93,7]}') && html.includes('{&quot;values&quot;:[100,7]}')); // held to its limits
  slider.why = 'Not now.';
  assert.match(view('lights'), /<input[^>]*disabled/);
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

test('every tour picture shows the live room, and nothing stale when offline', () => {
  store.state.twin = { lights: Array(10).fill('#ffdca8'), live: 'Lights on · Fid' };
  for (const focus of [null, ...Object.keys(content.twin.scenes).filter((name) => name !== 'overview')]) {
    const html = twin(focus);
    assert.ok(html.includes('#ffdca8') && html.includes('Live ·'), focus);
    assert.doesNotMatch(html, /NaN|undefined|%d/, focus);
  }
  store.reachable = false;
  const html = twin(null);
  assert.ok(html.includes('Not connected to the panel') && !html.includes('#ffdca8') && !html.includes('Live ·'));
});

test('touching the floor asks about that spot', () => {
  store.spot = spotAt(2000, -100);
  assert.match(twin('combo'), /seen by \d+ of 40 combo sensors/);
  store.spot = spotAt(1e6, 1e6); // outside: kept inside the room
  assert.match(twin('combo'), /seen by \d+ of 40/);
});

test('a page waits for the panel to describe it; without a panel Help and Tour can still be read', () => {
  store.state.pages = { home: [] };
  assert.equal(view('lights'), null);
  store.reachable = false;
  assert.equal(view('lights'), '');
  for (const address of Object.keys(content.pages)) assert.doesNotMatch(view(address), /undefined|NaN/, address);
  assert.match(view('help'), /In this room/);
  assert.match(view("help/Lights don't respond"), /aria-disabled="true"[^>]*>Restart lights/);
});
