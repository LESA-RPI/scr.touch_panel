// Routing, drawing and input. Pages are pure markup; app.css alone fits them to the screen.
import { store, onChange, poll, send, notify } from './api.js';
import { esc, icon, applyStyles, progress, num, morph } from './ui.js';
import { button, chip, say, status } from './blocks.js';
import { spotAt } from './tour.js';
import { view, question } from './painter.js';

// page: [icon, name in the menu, heading]
const PAGES = {
  home: ['home', 'Home', '<span class="long">Smart </span>Conference Room'],
  lights: ['lighting', 'Lights', 'Lights'],
  help: ['help', 'Help', 'Help'],
  tour: ['tour', 'Tour', 'Room tour'],
  settings: ['tools', 'Settings', 'Settings'],
};
const $ = (id) => document.getElementById(id);
const dark = matchMedia('(prefers-color-scheme: dark)');
const theme = new URLSearchParams(location.search).get('theme'); // ?theme=dark|light for pictures
let asked = null; // the button or choice whose question is open
let ticked = false; // the box in that dialog
let interacting = false; // a finger is down: don't redraw under it

function route() {
  const address = decodeURIComponent(location.hash.slice(1)), page = address.split('/')[0];
  return PAGES[page] ? [page, address] : ['home', 'home'];
}
const drawn = new Map();
function draw(element, html) {
  if (drawn.get(element) === html) return;
  morph(element, html);
  applyStyles(element);
  drawn.set(element, html);
}

function render() {
  document.documentElement.dataset.theme = theme || (dark.matches ? 'dark' : 'light');
  if (interacting) return;
  const [page, address] = route();
  const menu = Object.entries(PAGES).map(([id, [kind, name]]) =>
    `<a href="#${id}" ${id === page ? 'aria-current="page"' : ''}>${icon(kind)}<span>${name}</span></a>`).join('');
  draw($('rail'), `<a class="brand" href="#home"><img src="/logo.jpg" alt="LESA"></a>${menu}`);
  draw($('tabbar'), menu);
  const legacy = store.reachable && store.state?.page === 'legacy'
    ? `<div class="notice"><p>The original app is open on the touch panel.</p>${button('home', 'Return panel to Home')}</div>` : '';
  const now = status();
  const away = store.lastOk && !(store.reachable && store.state?.available) ? `<p class="notice"><b>${esc(now.label)}</b> ${esc(now.detail)}</p>` : '';
  // Answers stay in one place at the bottom, wherever the page is scrolled to.
  const { text, warn } = store.notice || {};
  draw($('answer'), text ? `<p class="${warn ? 'warn-text' : ''}">${esc(text)}</p><button class="link" data-dismiss>Dismiss</button>` : '');
  const body = store.content && store.lastOk ? view(address) : '<p class="muted">Connecting to the touch panel…</p>';
  // The page before stays until the panel has described this one: a moment, and nothing jumps.
  if (body !== null) draw($('page'), `${legacy}
    <header class="pagehead"><h1>${PAGES[page][2]} <small class="beta">Beta</small></h1>${chip()}</header>${away}
    ${body}`);
  if (asked) {
    draw($('sheet').firstElementChild, question(asked, ticked));
    if (!$('sheet').open) $('sheet').showModal();
  } else if ($('sheet').open) $('sheet').close();
}

// ---------- Input ----------
document.addEventListener('click', async ({ target }) => {
  const el = target.closest('[data-cmd],[data-ask],[data-dismiss],[data-close],[data-spot],#sheet a');
  if (target === $('sheet')) asked = null; // outside the dialog
  if (!el) return render();
  interacting = false;
  if (el.getAttribute('aria-disabled')) return notify(el.title);
  const { cmd, args, label } = el.dataset;
  if (el.dataset.ask) [asked, ticked] = [JSON.parse(el.dataset.ask), false];
  else if (cmd) {
    if (el.closest('#sheet')) asked = null;
    await send(cmd, JSON.parse(args), label);
  } else if ('dismiss' in el.dataset) notify(null);
  else if ('close' in el.dataset || el.closest('#sheet')) asked = null;
  render();
});
document.addEventListener('click', (event) => {
  const picture = event.target.closest('[data-spot]');
  if (!picture) return;
  const at = new DOMPoint(event.clientX, event.clientY).matrixTransform(picture.getScreenCTM().inverse());
  store.spot = spotAt(at.x, at.y);
}, true);
$('sheet').addEventListener('close', () => (asked = null));

// Sliders: show the value while dragging, send once on release.
document.addEventListener('input', ({ target }) => {
  if (!target.dataset.slide) return;
  interacting = true;
  progress(target);
  document.querySelectorAll(`[data-shows="${target.dataset.name}"]`).forEach((shown) => (shown.textContent = say(JSON.parse(shown.dataset.say), Number(target.value))));
});
document.addEventListener('change', async ({ target }) => {
  if (target.matches('[data-tick]')) ticked = target.checked;
  const { slide, args, field, name } = target.dataset;
  if (slide) {
    interacting = false;
    const command = JSON.parse(args), value = Number(target.value);
    if (command.values) command.values[field] = value;
    else command[field] = value;
    drawn.delete($('page')); // a refused change puts the slider back
    await send(slide, command, `${name} ${num(value)}`);
  }
  render();
});
document.addEventListener('pointerdown', () => (interacting = true));
// Release the hold after the click (or slider change) has run.
['pointerup', 'pointercancel'].forEach((type) => document.addEventListener(type, ({ target }) => setTimeout(() => {
  interacting = false;
  render();
}, target.dataset?.slide ? 600 : 250)));

// ---------- Loop ----------
let page = route()[0];
store.address = route()[1];
addEventListener('hashchange', () => {
  const next = route()[0];
  store.address = route()[1];
  poll();
  // A new page starts at the top; on a phone every opened topic is a new page too.
  if (next !== page || !$('rail').offsetParent) scrollTo(0, 0);
  page = next;
  interacting = false;
  render();
});
dark.addEventListener('change', render);
onChange(render);
render();
poll();
document.addEventListener('visibilitychange', () => !document.hidden && poll());
