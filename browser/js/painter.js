// Draws the page descriptions the panel sends (app/panel_pages.py): one function per kind of block.
// The touch panel draws the same descriptions with app/panel_painter.py, so both say and do the same.
import { blocked } from './api.js';
import { esc, icon } from './ui.js';
import { button, chart } from './blocks.js';

const json = (value) => esc(JSON.stringify(value));
const tone = (name) => ({ muted: 'muted', good: 'good-text', warning: 'warn-text' })[name] || '';
const small = (size) => (size === 'small' ? 'small' : '');
export const why = (item) => item.why || (item.do ? blocked(item.do) : '');

// Something to press: it opens a page, asks first, or does it.
export function press(item, { text = esc(item.text), cls = '' } = {}) {
  if (item.go) return `<a class="btn ${cls}" href="#${encodeURI(item.go)}">${text}</a>`;
  if (!item.ask) return button(item.do, text, { args: item.args, label: item.label || item.text, cls, also: item.why });
  return `<button class="btn ${cls}" data-ask="${json(item)}" ${why(item) ? `disabled title="${esc(why(item))}"` : ''}>${text}</button>`;
}

const PAINT = {
  group: ({ title, side, blocks }) => `<section class="stack"><div class="row"><h2>${esc(title)}</h2><span class="spacer"></span>${paint(side)}</div>${paint(blocks)}</section>`,
  columns: ({ items }) => `<div class="columns">${items.map((part) => `<div class="stack">${paint(part)}</div>`).join('')}</div>`,
  text: (block) => `<p class="${tone(block.tone)} ${small(block.size)}">${esc(block.text)}</p>`,
  values: ({ items }) => `<dl class="facts wide">${items.map((row) => `<dt>${esc(row.name)}</dt><dd class="${tone(row.tone)}">${esc(row.value)}</dd>`).join('')}</dl>`,
  button: (item) => (item.touch_only ? '' : press(item)),
  // What only the touch panel can do is named, not drawn as a dead button.
  buttons: ({ items }) => {
    const here = items.filter((item) => !item.touch_only), panel = items.filter((item) => item.touch_only);
    const reason = here.length && here.every(why) ? why(here[0]) : '';
    return `${here.length ? `<div class="actions">${here.map((item) => `<div>${press(item)}<p class="${tone(item.tone)} small">${esc(item.note)}</p></div>`).join('')}</div>` : ''}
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
export const paint = (blocks = []) => blocks.map((block) => PAINT[block.is](block)).join('');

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
