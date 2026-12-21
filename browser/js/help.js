import { esc, icon } from './ui.js';
import { S, content, split, sideLink } from './blocks.js';

const PAGES = { home: ['#home', 'Go to Home'], lights: ['#lights/white', 'Go to Lights'], system: ['#settings/system', 'Open System'],
  screen: ['#settings/screen', 'Open Screen'], about: ['#settings/about', 'Open About'] };
// The button beside a step does that step. The restarts and Legacy are only on the panel, so those say where.
function step([text, action]) {
  const page = PAGES[action];
  const act = page ? `<a class="btn" href="${page[0]}">${page[1]}</a>`
    : action === 'check' ? '<button class="btn" data-sheet="status">Check connection</button>'
    : action ? '<span class="muted small">On the touch panel</span>' : '';
  return `<li><span>${esc(text)}</span>${act}</li>`;
}

export const topic = (index) => (content().guide || [])[index];
export function help(index) {
  const topics = content().guide || [], open = topic(index);
  const side = (content().guide_sections || []).filter(([, id]) => id !== 'room').map(([title, id]) => `<span class="side-head">${esc(title)}</span>${
    topics.map((t, i) => (t.section === id ? sideLink(`#guide/${i}`, t.title, t.icon, i === index) : '')).join('')}`).join('');
  const detail = open?.steps ? `<h2>${icon(open.icon)}${esc(open.title)}</h2><ol class="steps">${open.steps.map(step).join('')}</ol>`
    : `<p>Pick a task, or what is going wrong. Each topic is a short list of steps, gentlest first. Reading help never changes anything.</p>
      <p class="muted">Room Wi-Fi: <b>${esc(S().network_name || content().network_name)}</b>. Ask at the CSCMS Suite (CII 7015) for access.</p>`;
  return split(side, detail, Boolean(open));
}
