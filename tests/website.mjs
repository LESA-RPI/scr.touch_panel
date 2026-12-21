// Drives Chrome for tests/website.py: every page at every size, then the main buttons.
import { spawn } from 'node:child_process';
import { mkdtemp, rm, writeFile } from 'node:fs/promises';
import { tmpdir } from 'node:os';
import { join } from 'node:path';

const [browser, folder, urls] = [process.argv[2], process.argv[3], JSON.parse(process.argv[4])];
const SIZES = { phone: [390, 844], tablet: [900, 1100], desktop: [1440, 900], wide: [1920, 1080] };
const profile = await mkdtemp(join(tmpdir(), 'scr-website-'));
const chrome = spawn(browser, ['--headless=new', '--remote-debugging-port=0', `--user-data-dir=${profile}`,
  '--no-first-run', '--hide-scrollbars', '--disable-gpu', ...(process.env.CI ? ['--no-sandbox'] : []), 'about:blank']);
const endpoint = await new Promise((resolve, reject) => {
  let text = '';
  chrome.stderr.on('data', (part) => { text += part; const found = /ws:\/\/\S+/.exec(text); if (found) resolve(found[0]); });
  chrome.on('exit', () => reject(new Error('Chrome stopped: ' + text)));
});
const socket = new WebSocket(endpoint);
await new Promise((resolve) => (socket.onopen = resolve));
const waiting = new Map(), problems = [];
let last = 0;
socket.onmessage = ({ data }) => {
  const message = JSON.parse(data);
  if (message.id) waiting.get(message.id)(message);
  if (message.method === 'Runtime.exceptionThrown') problems.push(message.params.exceptionDetails.exception?.description);
  if (message.method === 'Log.entryAdded' && message.params.entry.level === 'error') problems.push(message.params.entry.text + ' ' + message.params.entry.url);
};
const call = (method, params = {}, sessionId) => new Promise((resolve, reject) => {
  waiting.set(++last, (reply) => (reply.error ? reject(new Error(method + ': ' + reply.error.message)) : resolve(reply.result)));
  socket.send(JSON.stringify({ id: last, method, params, sessionId }));
});
const pause = (ms) => new Promise((resolve) => setTimeout(resolve, ms));

// The same moment in every picture, so two versions can be compared.
const CLOCK = `{ const Real = Date, now = Real.parse('2026-06-01T14:30:00Z');
  window.Date = class extends Real { constructor(...a) { a.length ? super(...a) : super(now); } static now() { return now; } }; }`;
const BUTTON = (label) => `[...document.querySelectorAll('button')].find((b) => !b.disabled
  && (b.dataset.label === ${JSON.stringify(label)} || b.innerText.trim().startsWith(${JSON.stringify(label)})))`;

class Tab {
  static async start(device, theme = 'light') {
    const tab = Object.assign(new Tab(), { device, theme });
    const { targetId } = await call('Target.createTarget', { url: 'about:blank' });
    tab.session = (await call('Target.attachToTarget', { targetId, flatten: true })).sessionId;
    for (const domain of ['Page', 'Runtime', 'Log']) await tab.call(domain + '.enable');
    await tab.call('Page.addScriptToEvaluateOnNewDocument', { source: CLOCK });
    return tab;
  }
  call(method, params) { return call(method, params, this.session); }
  async run(expression) {
    return (await this.call('Runtime.evaluate', { expression, awaitPromise: true, returnByValue: true })).result.value;
  }
  async until(what, expression) {
    for (let i = 0; i < 200; i++) { if (await this.run(expression)) return; await pause(25); }
    throw new Error(`${this.device}: still waiting for ${what}`);
  }
  size(height) {
    const [width, usual] = SIZES[this.device];
    return this.call('Emulation.setDeviceMetricsOverride', { width, height: Math.max(usual, height || 0), deviceScaleFactor: 1, mobile: this.device === 'phone' });
  }
  async open(url, hash) {
    await this.size();
    await this.call('Page.navigate', { url: 'about:blank' });
    await this.call('Page.navigate', { url: `${url}/?theme=${this.theme}#${hash}` });
    await this.until(hash, "document.querySelector('.chip') && !document.body.innerText.includes('Connecting to the')");
    await this.run('document.fonts.ready.then(() => true)');
  }
  async picture(name) {
    if (await this.run('document.documentElement.scrollWidth > innerWidth')) problems.push(`${name}: wider than the screen`);
    await this.size(await this.run('document.documentElement.scrollHeight'));
    const { data } = await this.call('Page.captureScreenshot', { format: 'png' });
    await writeFile(join(folder, name + '.png'), Buffer.from(data, 'base64'));
  }
  async press(label, then) {
    await this.until(`a ready "${label}" button`, `Boolean(${BUTTON(label)})`);
    await this.run(`${BUTTON(label)}.click()`);
    if (then) await this.until(`"${then}" after ${label}`, `document.body.innerText.includes(${JSON.stringify(then)})`);
  }
}

let failed = 0;
try {
  const { guide } = await (await fetch(urls.ready + '/room-content.json')).json();
  const combo = guide.findIndex((t) => t.chip === 'Combo'), topic = guide.findIndex((t) => t.steps);
  const pages = { home: 'home', 'lights-white': 'lights/white', 'lights-scenes': 'lights/scenes', 'lights-programmes': 'lights/programmes',
    'lights-channels': 'lights/channels', help: 'guide', 'help-topic': `guide/${topic}`, tour: 'tour', 'tour-combo': `tour/${combo}`,
    settings: 'settings', 'settings-screen': 'settings/screen', 'settings-clock': 'settings/clock', system: 'settings/system',
    power: 'settings/power', about: 'settings/about' };
  const everyPage = async (device, theme, names = Object.keys(pages)) => {
    const tab = await Tab.start(device, theme);
    for (const name of names) {
      await tab.open(urls.ready, pages[name]);
      await tab.picture(`${device}${theme === 'dark' ? '-dark' : ''}-${name}`);
    }
  };
  const trouble = async () => {
    for (const [room, device] of [['problem', 'phone'], ['problem', 'desktop'], ['offline', 'phone']]) {
      const tab = await Tab.start(device);
      for (const name of ['home', 'system']) {
        await tab.open(urls[room], pages[name]);
        await tab.picture(`${room}-${device}-${name}`);
      }
    }
  };
  // Press what a visitor presses; the panel's own command table answers.
  const visitor = async () => {
    const tab = await Tab.start('phone');
    await tab.open(urls.pressed, 'home');
    await tab.press('Lights off', 'Lights are off');
    await tab.press('Lights on', 'Lights are on');
    await tab.open(urls.pressed, 'lights/scenes');
    await tab.press('Sat', 'Lights are on · Sat');
    await tab.open(urls.pressed, 'settings/clock');
    await tab.press('Time format');
    await tab.press('24-hour');
    await tab.until('the saved choice', "document.querySelector('.list .v').innerText === '24-hour'");
    await tab.open(urls.pressed, 'home');
    await tab.press('Dimmer', '· 90%');
    await tab.press('Undo', 'Lights are on · Sat');
    await tab.press('Ready', 'Check connection');
    await tab.picture('phone-sheet');
  };
  await Promise.all([everyPage('phone', 'light'), everyPage('phone', 'dark'), everyPage('tablet', 'light'),
    everyPage('desktop', 'light'), everyPage('desktop', 'dark'),
    everyPage('wide', 'light', ['home', 'lights-white', 'tour', 'system']).then(trouble), visitor()]);
} catch (error) {
  problems.push(error.stack);
} finally {
  if (problems.length) { console.error([...new Set(problems)].join('\n')); failed = 1; }
  await call('Browser.close').catch(() => {});
  await new Promise((resolve) => (chrome.exitCode === null ? chrome.on('exit', resolve) : resolve()));
  await rm(profile, { recursive: true, force: true, maxRetries: 5, retryDelay: 200 }).catch(() => {});
}
process.exit(failed);
