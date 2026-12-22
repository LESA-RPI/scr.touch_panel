// Draws the page descriptions the panel sends (app/panel_pages.py): one function per kind of block.
// The touch panel draws the same descriptions with app/panel_painter.py, so both say and do the same.
import { store, blocked } from './api.js';
import { esc, icon, num } from './ui.js';
import { S, button, chart, slider, status, tabs } from './blocks.js';
import { clock, weather } from './weather.js';

const json = (value) => esc(JSON.stringify(value));
const tone = (name) => ({ muted: 'muted', good: 'good-text', warning: 'warn-text' })[name] || '';
const small = (size) => (size === 'small' ? 'small' : '');
export const why = (item) => item.why || (item.do ? blocked(item.do) : '');

// Something to press: it opens a page, asks first, or does it.
export function press(item, { text = esc(item.text), cls = '' } = {}) {
  // What opens a page has an arrow; what does something has not.
  if (item.go) return `<a class="btn ${cls}" href="#${encodeURI(item.go)}">${text}${icon('chevron-right', 'chev')}</a>`;
  if (!item.ask) {
    const on = item.current == null ? null : item.current && store.reachable;
    return button(item.do, text, { args: item.args, label: item.label || item.text, cls, also: item.why, kind: item.icon, on });
  }
  return `<button class="btn ${cls}" data-ask="${json(item)}" ${why(item) ? `disabled title="${esc(why(item))}"` : ''}>${text}</button>`;
}

const PAINT = {
  group: ({ title, side, blocks }) => `<section class="stack"><div class="head"><h2>${esc(title)}</h2>${paint(side)}</div>${paint(blocks)}</section>`,
  columns: ({ items }) => `<div class="columns">${items.map((part) => `<div class="stack">${paint(part)}</div>`).join('')}</div>`,
  text: (block) => block.text && `<p class="${tone(block.tone)} ${small(block.size)}">${esc(block.text)}</p>`,
  values: ({ items }) => `<dl class="facts wide">${items.map((row) => `<dt>${esc(row.name)}</dt><dd class="${tone(row.tone)}">${esc(row.value)}</dd>`).join('')}</dl>`,
  button: (item) => (item.touch_only ? '' : press(item)),
  tabs: ({ items }) => tabs(items.map((item) => [`#${item.go}`, item.text]), `#${items.find((item) => item.current)?.go}`, 'Pages'),
  level: ({ items: [down, up], text }) => `<div class="pair level">${press(down)}<output aria-label="Light level">${esc(text)}</output>${press(up)}</div>`,
  // `live`: what the lights are doing. Only this page knows what it has just sent.
  row(block) {
    const { pending, awaiting } = store, now = status();
    const [title, text, warn] = !block.live ? [block.title, block.text]
      : pending?.status === 'unknown' ? [`Waiting to hear back about ${pending.label}…`, "Don't press it again."]
      : pending ? [`Sending ${pending.label}…`, '']
      : awaiting ? [`${awaiting.label} sent`, 'Waiting for the lights to confirm…']
      : !store.reachable ? [now.label, now.detail, true] : [block.title, block.text, block.tone === 'warning'];
    return `<div class="words"><p role="status"><b class="${warn ? 'warn-text' : ''}">${esc(title)}</b><br><span class="muted small">${esc(text)}</span></p>
      ${block.items.map((item) => press(item)).join('')}</div>`;
  },
  card: ({ blocks }) => `<section class="card">${paint(blocks)}</section>`,
  cards: ({ items }) => `<div class="cards">${items.map((item) => `<section class="card"><div class="row"><h2>${esc(item.text)}</h2><span class="spacer"></span>
      <span class="small">${item.current && store.reachable ? 'Current' : ''}</span></div><p class="muted small">${esc(item.note)}</p>
      ${item.mix.length ? `<span class="mix">${item.mix.map(([value, colour]) => `<i data-h="${Math.max(6, value)}%" data-bg="${colour}"></i>`).join('')}</span>` : ''}
      ${press({ ...item, current: null }, { text: esc(item.verb) })}</section>`).join('')}</div>`,
  slider: (item) => `<div class="card"><div class="row"><span>${esc(item.name)}</span><span class="spacer"></span><span><span class="val" data-shows="${esc(item.name)}">${num(item.value)}</span>
      <span class="muted">${esc(item.unit)}</span></span></div><div class="slider-row">${slider(item)}</div></div>`,
  mixer: ({ items }) => `<div class="card">${items.map((item) => `<div class="channel"><span class="row"><span class="swatch" data-bg="${item.colour}"></span>${esc(item.name)}</span>
      <span class="amount"><span data-shows="${esc(item.name)}">${item.value}</span>%</span><div class="slider-row">${slider(item)}</div></div>`).join('')}</div>`,
  clock, weather,
  // What only the touch panel can do is named, not drawn as a dead button.
  buttons: ({ items, big, columns }) => {
    if (big) return `<div class="pair">${items.map((item) => press(item, { cls: 'big' })).join('')}</div>`;
    const here = items.filter((item) => !item.touch_only), panel = items.filter((item) => item.touch_only);
    const reason = here.length && here.every(why) && !blocked('on') ? why(here[0]) : '';
    return `${here.length ? `<div class="actions ${columns === 3 ? 'three' : ''}">${here.map((item) => `<div>${press(item)}<p class="${tone(item.tone)} small">${esc(item.note)}</p></div>`).join('')}</div>` : ''}
      ${reason ? `<p class="muted small">${esc(reason)}</p>` : ''}
      ${panel.length ? `<p class="muted small">Only on the touch panel: ${esc(panel.map((item) => item.text).join(', '))}.</p>` : ''}`;
  },
  choice: (block) => (block.title
    ? `<div class="list"><button data-ask="${json(block)}"><span class="t">${esc(block.title)}${block.note ? `<small>${esc(block.note)}</small>` : ''}</span>
        <span class="v">${esc(block.now)}</span>${icon('chevron-right', 'chev')}</button></div>`
    : `<button class="btn" data-ask="${json(block)}">${esc(block.now)}${icon('dropdown')}</button>`),
  chart,
  picture: () => '',
};
export const paint = (blocks = []) => blocks.map((block) => (block.foot ? `<div class="foot stack">${PAINT[block.is](block)}</div>` : PAINT[block.is](block))).join('');
// A whole page by its name in the panel's list.
export const page = (name) => paint(S().pages?.[name]);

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
