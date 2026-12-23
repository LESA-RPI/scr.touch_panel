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
const BUTTON = (label) => `[...document.querySelectorAll('button')].find((b) => !b.getAttribute('aria-disabled')
  && (b.dataset.label === ${JSON.stringify(label)} || b.innerText.trim().startsWith(${JSON.stringify(label)})))`;

// Text that sticks out of its button, card or picture, or off the side of the screen.
const CUT_OFF = `(() => {
  const found = [], walker = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
  while (walker.nextNode()) {
    const node = walker.currentNode, range = document.createRange();
    range.selectNodeContents(node);
    const r = range.getBoundingClientRect();
    if (!node.data.trim() || r.width < 2 || node.parentElement.closest('option, script, style, .sr')) continue;
    if (r.left < -1 || r.right > innerWidth + 1) { found.push(node.data.trim().slice(0, 60)); continue; }
    // Something else lies on its first or last letter (what is fixed to the screen may).
    const covered = [r.left + 2, r.right - 2].map((x) => document.elementFromPoint(x, (r.top + r.bottom) / 2))
      .some((e) => e && !e.contains(node) && !node.parentElement.contains(e) && !e.closest('.tabbar, .pagehead, .foot, .answer, svg, dialog'));
    if (covered) { found.push('covered: ' + node.data.trim().slice(0, 60)); continue; }
    for (let e = node.parentElement; e && e !== document.body; e = e.parentElement) {
      const style = getComputedStyle(e), b = e.getBoundingClientRect();
      if (/auto|scroll/.test(style.overflowX + style.overflowY)) break;
      if (style.display === 'inline' || !(style.overflowX !== 'visible' || e.matches('button, a, .btn, .card, output, dd, .chip'))) continue;
      if (r.left < b.left - 1 || r.right > b.right + 1 || r.top < b.top - 3 || r.bottom > b.bottom + 3) { found.push(node.data.trim().slice(0, 60)); break; }
    }
  }
  return found;
})()`;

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
  size(height, [width, usual] = SIZES[this.device]) {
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
    const slip = await this.run('/undefined|NaN|\\[object|%[ds]/.exec(document.body.innerText)?.[0]');
    if (slip) problems.push(`${name}: says "${slip}"`);
    if (await this.run('document.documentElement.scrollWidth > innerWidth')) problems.push(`${name}: wider than the screen`);
    for (const size of this.device === 'phone' ? [[320, 640], [740, 360], SIZES.phone] : [SIZES[this.device]]) {
      await this.size(0, size);
      for (const text of await this.run(CUT_OFF)) problems.push(`${name} at ${size.join(' x ')}: cut off: ${text}`);
    }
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
  // Every page there is, found by following the links from Home: a new page needs nothing here.
  const pages = ["home", "lights", "help/Everyday%20use", "tour/Overview", "settings/preferences"], finder = await Tab.start('desktop');
  for (const page of pages) {
    await finder.open(urls.ready, page);
    for (const link of await finder.run("[...document.querySelectorAll('a[href^=\"#\"]')].map((a) => a.getAttribute('href').slice(1))")) {
      if (link.includes('/') && !pages.includes(link)) pages.push(link); // "help" is its first tab
    }
  }
  const everyPage = async (device, theme, some = pages) => {
    const tab = await Tab.start(device, theme);
    for (const page of some) {
      await tab.open(urls.ready, page);
      await tab.picture(`${device}${theme === 'dark' ? '-dark' : ''}-${decodeURIComponent(page).replace(/[^a-z0-9]+/gi, '-').toLowerCase()}`);
    }
  };
  const trouble = async () => {
    for (const [room, device] of [['problem', 'phone'], ['problem', 'desktop'], ['offline', 'phone']]) {
      const tab = await Tab.start(device);
      for (const page of ['home', 'lights', "help/Lights%20don't%20respond", 'settings/system']) {
        await tab.open(urls[room], page);
        await tab.picture(`${room}-${device}-${decodeURIComponent(page).split('/').pop().replace(/[^a-z]+/gi, '-').toLowerCase()}`);
      }
    }
  };
  // Press what a visitor presses; the panel's own command table answers.
  const visitor = async () => {
    const tab = await Tab.start('phone');
    await tab.open(urls.pressed, 'home');
    const lit = (label) => tab.until(label, `document.querySelector('[aria-pressed=true]')?.innerText.trim() === '${label}'`);
    await tab.press('Lights off');
    await lit('Off');
    await tab.press('Lights on');
    await lit('On');
    await tab.open(urls.pressed, 'lights');
    await tab.press('Sat', 'Lights on · Sat');
    await tab.open(urls.pressed, 'settings/preferences');
    await tab.press('Time format');
    await tab.press('24-hour');
    await tab.until('the saved choice', "[...document.querySelectorAll('.choice b')].some((b) => b.innerText === '24-hour')");
    await tab.open(urls.pressed, 'home');
    await tab.press('Brightness 90', '90%');
    await tab.press('Undo');
    await tab.until('the light before', "!document.body.innerText.includes('90%')");
    await tab.press('Warmth 4,500', '4,500 K');
    await tab.open(urls.pressed, "help/Lights%20don't%20respond");
    await tab.press('Restart lights', 'Restart lights?');
    await tab.picture('phone-question');
  };
  await Promise.all([everyPage('phone', 'light'), everyPage('phone', 'dark'), everyPage('tablet', 'light'),
    everyPage('desktop', 'light'), everyPage('desktop', 'dark'),
    everyPage('wide', 'light', ['home', 'lights', 'tour/Combo', 'settings/system']).then(trouble), visitor()]);
} catch (error) {
  problems.push(error.stack);
} finally {
  if (problems.length) { console.error([...new Set(problems)].join('\n')); failed = 1; }
  await call('Browser.close').catch(() => {});
  await new Promise((resolve) => (chrome.exitCode === null ? chrome.on('exit', resolve) : resolve()));
  await rm(profile, { recursive: true, force: true, maxRetries: 5, retryDelay: 200 }).catch(() => {});
}
process.exit(failed);
