// Draws the page descriptions the panel sends (app/panel_pages.py): one function per kind of block.
// The touch panel draws the same descriptions with app/panel_painter.py, so both say and do the same.
import { store, blocked } from './api.js';
import { esc, icon } from './ui.js';
import { S, amount, button, chart, content, json, slider, status } from './blocks.js';
import { twin } from './tour.js';

const tone = (name) => ({ muted: 'muted', good: 'good-text', warning: 'warn-text' })[name] || '';
export const why = (item) => item.why || (item.do ? blocked(item.do) : '');
const current = (item) => item.current && store.reachable;
const elsewhere = '<span class="muted small">On the touch panel</span>'; // beside what only the panel can open

// Something to press: it opens a page, asks first, or does it.
export function press(item, { text = esc(item.text), cls = '' } = {}) {
  // What opens a page has an arrow; what does something has not.
  if (item.go) return `<a class="btn ${cls}" href="#${encodeURI(item.go)}">${item.icon ? icon(item.icon) : ''}${text}${item.icon ? '' : icon('chevron-right', 'chev')}</a>`;
  if (!item.ask) {
    const label = item.label || item.text;
    return button(item.do, text, { args: item.args, label, cls, aria: item.label, also: item.why, kind: item.icon, on: item.current == null ? null : current(item) });
  }
  return `<button class="btn ${cls}" data-ask="${json(item)}" ${why(item) ? `aria-disabled="true" title="${esc(why(item))}"` : ''}>${text}</button>`;
}

// `live` words are about the lights. Only this page knows what it has just sent.
function said({ title = '', text, tone: colour }) {
  const { pending } = store, now = status();
  if (pending?.status === 'unknown') return [`Waiting to hear back about ${pending.label}…`, "Don't press it again."];
  if (pending?.slow) return [`Sending ${pending.label}…`, ''];
  if (!store.reachable) return [now.label, now.detail, 'warning'];
  return [title, text, colour];
}

const PAINT = {
  card: ({ title, side, blocks, fill }) => `<section class="card ${fill ? 'fill' : ''}">${
    title ? `<div class="head"><h2>${esc(title)}</h2>${paint(side)}</div>` : ''}${paint(blocks)}</section>`,
  columns: ({ items, widths }) => `<div class="columns w${widths.join('')}">${items.map((part) => `<div class="stack">${paint(part)}</div>`).join('')}</div>`,
  text(block) {
    const words = block.live ? said(block).filter((part) => typeof part === 'string' && part)[0] || '' : block.text;
    return words && `<p class="${tone(block.tone)} ${block.size}" ${block.live ? 'role="status"' : ''}>${esc(words)}</p>`;
  },
  values: ({ items }) => `<dl class="facts">${items.map((row) => `<div><dt>${esc(row.name)}</dt><dd class="${tone(row.tone)}">${esc(row.value)}</dd></div>`).join('')}</dl>`,
  figures: ({ items }) => `<dl class="figures">${items.map((one) => `<div><dt>${esc(one.name)}</dt><dd>${esc(one.value)}</dd></div>`).join('')}</dl>`,
  button: (item) => (item.touch_only ? '' : press(item)),
  tabs: ({ items }) => `<nav class="seg" aria-label="Parts of this page">${items.map((item) =>
    `<a href="#${encodeURI(item.go)}" ${item.current ? 'aria-current="page"' : ''}>${esc(item.text)}</a>`).join('')}</nav>`,
  row(block) {
    const [title, text, colour] = block.live ? said(block) : [block.title, block.text, block.tone];
    return `<div class="line"><p ${block.live ? 'role="status"' : ''}><b class="${tone(colour)}">${esc(title)}</b><br><span class="muted small">${esc(text)}</span></p>
      <div class="does">${block.items.map((item) => (item.touch_only ? elsewhere : press(item))).join('')}</div></div>`;
  },
  ends: ({ items }) => `<div class="ends">${items.map((item) => press(item, { cls: 'quiet' })).join('')}</div>`,
  steps: ({ items }) => `<ol class="steps">${items.map(({ text, button: item }) => `<li><span>${esc(text)}</span>${
    !item ? '' : item.touch_only ? elsewhere : press(item)}</li>`).join('')}</ol>`,
  tiles: ({ items, columns }) => `<div class="tiles n${columns}">${items.map((item) => press(item, { cls: 'tile', text: `<span>${esc(item.text)}</span><small>${esc(item.note)}</small>
      <span class="mix">${item.picture.map(([value, colour]) => `<i data-h="${Math.max(5, value)}%" data-bg="${colour}"></i>`).join('')}</span>` })).join('')}</div>`,
  slider: (item) => `<div class="slide"><div class="label-row"><span>${esc(item.name)}</span>${amount(item)}</div>${slider(item)}</div>`,
  mixer: ({ items }) => items.map((item) => `<div class="channel"><span>${esc(item.name)}</span>
      ${amount(item)}${slider(item)}</div>`).join(''),
  // The panel's clock: shown only while the panel is answering, so it is never an old time.
  clock: ({ time, date }) => (store.reachable && S().available ? `<div class="time">${esc(time)}</div><div class="muted">${esc(date)}</div>` : ''),
  weather: (now) => `<div class="wx">${icon(`weather-${now.icon}`)}<div>${esc(now.text)}<div class="muted small">${esc(now.note)}</div></div></div>`,
  twin: ({ focus }) => twin(focus),
  code: ({ text }) => `<pre><code>${esc(text)}</code></pre>`,
  // What only the touch panel can do is named, not drawn as a dead button.
  buttons: ({ items, big, columns }) => {
    if (big) return `<div class="pair">${items.map((item) => press(item, { cls: 'big' })).join('')}</div>`;
    const here = items.filter((item) => !item.touch_only), panel = items.filter((item) => item.touch_only);
    const reason = here.length && here.every(why) && !blocked('on') ? why(here[0]) : '';
    return `${here.length ? `<div class="actions ${here.some((item) => item.note) ? 'noted' : ''} n${columns}">${here.map((item) =>
      `<div>${press(item)}${item.note ? `<p class="${tone(item.tone)} small">${esc(item.note)}</p>` : ''}</div>`).join('')}</div>` : ''}
      ${reason ? `<p class="muted small">${esc(reason)}</p>` : ''}
      ${panel.length ? `<p class="muted small">Only on the touch panel: ${esc(panel.map((item) => item.text).join(', '))}.</p>` : ''}`;
  },
  choice: (block) => (block.title
    ? `<button class="line choice" data-ask="${json(block)}"><span class="t">${esc(block.title)}${block.note ? `<small>${esc(block.note)}</small>` : ''}</span>
        <b>${esc(block.now)}</b>${icon('chevron-right', 'chev')}</button>`
    : `<button class="btn" data-ask="${json(block)}">${esc(block.now)}${icon('dropdown', 'chev down')}</button>`),
  chart,
  picture: () => '',
};
export const paint = (blocks = []) => blocks.map((block) => (block.foot ? `<div class="foot">${PAINT[block.is](block)}</div>` : PAINT[block.is](block))).join('');

// A page by its address, such as "settings/power", as the panel describes it now; null until that arrives.
// While no panel answers: what can still be read.
export function view(address) {
  if (store.reachable && S().available) return S().pages?.[address] ? paint(S().pages[address]) : null;
  const saved = content().pages || {};
  return paint(saved[address] || saved[`${address}/${content().start?.[address]}`]);
}

// The dialog behind a button that asks first, or behind a choice.
export function question(asked, ticked) {
  if (asked.is === 'choice') {
    return `<h2>${esc(asked.title || asked.now)}</h2><div class="list">${asked.items.map((item) => press({ ...item, label: `${asked.title}: ${item.text}` }, { cls: 'choice',
      text: `<span class="t">${esc(item.text)}</span>${item.text === asked.now ? '<b>Current</b>' : ''}` })).join('')}</div>`;
  }
  const { title, text, tick } = asked.ask;
  return `<h2>${esc(title)}?</h2><p>${esc(text)}</p>
    ${tick ? `<label class="row"><input type="checkbox" data-tick ${ticked ? 'checked' : ''}> ${esc(tick)}</label>` : ''}
    ${button(asked.do, esc(title), { args: asked.args, label: title, cls: 'primary', also: tick && !ticked ? 'Tick the box first.' : asked.why })}`;
}
