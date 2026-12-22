// The small blocks every page is built from. Each returns markup; nothing here talks to the room.
import { store, blocked } from './api.js';
import { esc, icon, ago, num } from './ui.js';

export const S = () => store.state || {};
export const content = () => store.content || {};
const working = (label) => [store.pending, store.awaiting].some((command) => command?.label === label);
const json = (value) => esc(JSON.stringify(value));

// A button that sends one command. The panel decides whether it may, and why not.
export function button(action, text, { args = {}, label = text, cls = '', kind = '', also = '', aria = '', on = null } = {}) {
  const why = blocked(action) || also;
  return `<button class="btn ${cls} ${working(label) ? 'sending' : ''}" data-cmd="${action}" data-args="${json(args)}" data-label="${esc(label)}"
    ${aria ? `aria-label="${esc(aria)}"` : ''} ${on === null ? '' : `aria-pressed="${on}"`} ${why ? `disabled title="${esc(why)}"` : ''}>${kind ? icon(kind) : ''}${text}</button>`;
}
// A slider with − and +. It sends when let go; `args` is the whole command and `field` the part it changes.
export function slider({ name, unit, low, high, step, nudge, do: action, args, field, value, why }) {
  const at = (v) => (Array.isArray(args.values) ? { values: args.values.map((old, i) => (i === field ? v : old)) } : { ...args, [field]: v });
  const nudged = (sign, text, verb) => {
    const to = Math.min(high, Math.max(low, value + sign * nudge));
    return button(action, text, { args: at(to), label: `${name} ${num(to)}`, cls: 'step', aria: `${verb} ${name}`, also: why });
  };
  return `${nudged(-1, '−', 'Lower')}
    <input type="range" min="${low}" max="${high}" step="${step}" value="${value}" data-slide="${action}" data-args="${json(args)}" data-field="${field}"
      data-name="${esc(name)}" aria-label="${esc(`${name}, ${unit}`)}" ${why || blocked(action) ? 'disabled' : ''}>
    ${nudged(1, '+', 'Raise')}`;
}
// One thin line over time, drawn from the panel's own points. Touch or point at it to read a value.
export function chart({ title, points, labels, top, summary, hours_each: each }) {
  const x = (i) => ((i / (points.length - 1)) * 100).toFixed(2), y = (watts) => (100 - (watts / top) * 100).toFixed(1);
  const line = points.map((watts, i) => (watts == null ? '' : `${points[i - 1] == null ? `M${x(i)} ${y(watts)}` : ''}L${x(i)} ${y(watts)}`)).join('');
  const alone = points.map((watts, i) => (watts != null && points[i - 1] == null && points[i + 1] == null ? `M${x(i)} ${y(watts)}h0` : '')).join('');
  const wide = 100 / (points.length - 1);
  const when = (i) => ((points.length - 1 - i) * each < 1 ? 'in the last hour' : `${Math.round((points.length - 1 - i) * each)} h ago`);
  return `<figure class="chart"><figcaption>${esc(title)}</figcaption>
    <div class="plot"><div class="scale">${[top, top / 2, 0].map((watts) => `<span>${num(watts)} W</span>`).join('')}</div>
      <svg viewBox="0 0 100 100" preserveAspectRatio="none" role="img" aria-label="${esc(`${title}. ${summary}`)}">
        <path class="rule" d="M0 0H100M0 50H100M0 100H100"/><path class="line" d="${line}"/><path class="line dot" d="${alone}"/>
        ${points.map((watts, i) => (watts == null ? '' : `<rect x="${(i - 0.5) * wide}" y="0" width="${wide}" height="100"><title>${num(watts)} W, ${when(i)}</title></rect>`)).join('')}</svg></div>
    <div class="when">${labels.map((text) => `<span>${esc(text)}</span>`).join('')}</div><p class="muted small">${esc(summary)}</p></figure>`;
}
export const tabs = (rows, open, label) => `<nav class="seg" aria-label="${label}">${rows.map(([href, title]) =>
  `<a href="${href}" ${href === open ? 'aria-current="page"' : ''}>${esc(title)}</a>`).join('')}</nav>`;
// A list beside the chosen page. On a phone the list and the page are separate screens (app.css).
export const split = (side, detail, chosen) =>
  `<div class="split ${chosen ? 'chosen' : ''}"><nav class="side" aria-label="Topics">${side}</nav><div class="detail">${detail}</div></div>`;
export const sideLink = (href, title, kind, open) =>
  `<a href="${href}" ${open ? 'aria-current="page"' : ''}>${icon(kind)}<span>${esc(title)}</span></a>`;

// ---------- One status, worded by the panel ----------
export function status() {
  if (!store.reachable) return { tone: 'off', label: 'Website offline', detail: 'Join the room Wi-Fi and wait for this page to reconnect.' };
  if (!S().available) return { tone: 'off', label: 'Panel offline', detail: 'The touch panel is not answering this page. Use the panel itself, or ask at the CSCMS Suite (CII 7015).' };
  if (store.pending || store.awaiting) return { tone: 'busy', label: 'Sending', detail: 'Wait for the current request to finish before trying another.' };
  return S().status || { tone: 'off', label: 'Not known', detail: '' };
}
export const chip = () => `<a class="chip" href="#settings/system" aria-label="Room connection: ${esc(status().label)}"><span class="dot ${status().tone}"></span>${esc(status().label)}</a>`;
