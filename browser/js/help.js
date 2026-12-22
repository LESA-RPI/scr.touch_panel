import { esc, icon } from './ui.js';
import { S, content, split, sideLink } from './blocks.js';
import { press } from './painter.js';

// The button beside a step does that step: the panel sends the same one it shows itself.
function step([text, action]) {
  const item = S().pages?.steps?.[action];
  return `<li><span>${esc(text)}</span>${!item ? '' : item.touch_only ? '<span class="muted small">On the touch panel</span>' : press(item)}</li>`;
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
