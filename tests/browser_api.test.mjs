import { test } from 'node:test';
import assert from 'node:assert/strict';
import { readFile } from 'node:fs/promises';
import { store } from '../browser/js/api.js';
import { home, settings, sheet } from '../browser/js/pages.js';

test('commands are sent once and unknown receipts eventually release', async (t) => {
  t.mock.timers.enable({ apis: ['Date', 'setTimeout'], now: 1000 });
  const source = await readFile(new URL('../browser/js/api.js', import.meta.url), 'utf8');
  const api = await import(`data:text/javascript;base64,${Buffer.from(source).toString('base64')}`);
  let state = { available: true, session: 'one', revision: 'one:1', lights: { state: 'ready' } };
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
  const flush = () => new Promise((resolve) => setImmediate(resolve));
  await api.poll();

  await api.send('off');
  await flush();
  assert.equal(api.store.pending.status, 'unknown');
  assert.equal(await api.send('off'), false);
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
  assert.equal(api.busy(), false);

  await api.send('off');
  await flush();
  state = { ...state, session: 'two' };
  await api.poll();
  assert.equal(api.store.pending, null);
  assert.equal(commands.length, 3);
  assert.equal(new Set(commands.map((command) => command.id)).size, 3);
});

test('daily weather details disappear for a stale reading', () => {
  store.state = { weather: { temperature_f: 60, high_f: 65, low_f: 45,
    rain_chance: 20, sunrise: '2026-10-30T06:00', sunset: '2026-10-30T18:00', daily_current: true } };
  assert.match(home('desktop'), /Rain today.*20%/);
  assert.match(home('desktop'), /Sunrise/);
  store.state.weather.daily_current = false;
  const stale = home('desktop');
  assert.match(stale, /60°/);
  assert.doesNotMatch(stale, /Rain today|Sunrise|Sunset|<dt>High<\/dt>|<dt>Low<\/dt>/);
});

test('room health uses the short probe age and offers Check now', () => {
  store.reachable = true;
  store.state = { room_diagnostics: { age_s: 43, can_check: true } };
  assert.match(settings('system', 'desktop'), /data-cmd="refresh_status"[^>]*>Check now/);
  assert.match(settings('system', 'desktop'), /Checked 43 s ago/);
  store.state.room_diagnostics.age_s = 120;
  assert.match(settings('system', 'phone'), /2 min ago/);
});

test('restart requires the same acknowledgement as the panel', () => {
  store.reachable = true;
  store.state = { power: { available: true, actions: { reboot: true } } };
  assert.match(sheet('reboot'), /I have stopped any recording or experiment/);
  assert.match(sheet('reboot'), /The website reconnects when the panel is back\./);
  assert.match(sheet('reboot'), /disabled data-cmd="power"/);
  assert.doesNotMatch(sheet('reboot', true), /disabled data-cmd="power"/);
});

test('every help topic and tour stop renders on phone and desktop, tour stops with the live room', async () => {
  const { guide } = await import('../browser/js/pages.js');
  store.content = JSON.parse(await readFile(new URL('../browser/room-content.json', import.meta.url), 'utf8'));
  const lights = store.content.twin.fixtures.map(() => '#ffdca8');
  store.reachable = true;
  store.state = { available: true, lights: { state: 'ready' }, twin: { lights, live: 'Lights on · Fid' } };
  store.content.guide.forEach((topic, index) => {
    for (const device of ['phone', 'desktop']) {
      const page = topic.section === 'room' ? 'tour' : 'guide';
      const html = guide(index, device, page);
      assert.ok(!html.includes('Topic not found'), topic.title);
      if (topic.section === 'room') {
        assert.ok(html.includes('<svg') && html.includes('#ffdca8') && html.includes('Live'), topic.title);
      }
    }
  });
});

test('an offline tour stop shows no stale lights and says it is not connected', async () => {
  const { guide } = await import('../browser/js/pages.js');
  store.reachable = false;
  const index = store.content.guide.findIndex((t) => t.section === 'room');
  const html = guide(index, 'desktop', 'tour');
  assert.ok(html.includes('Not connected to the panel') && !html.includes('#ffdca8') && !html.includes('Live ·'));
});
