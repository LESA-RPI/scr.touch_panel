// Settings: the panel describes every page (app/panel_pages.py); only staff's command steps are the website's own.
import { esc } from './ui.js';
import { content, split, sideLink } from './blocks.js';
import { page as described } from './painter.js';

const topic = (path) => (path.startsWith('help/') ? decodeURIComponent(path.slice(5)) : '');
export const settingsTitle = (path) => topic(path) || content().settings_pages?.find(([, id]) => id === path)?.[0];

function maintenance(title) {
  const { text, reference } = (content().help || []).find((item) => item.title === title) || {};
  if (!text) return '<p>Topic not found.</p>';
  const steps = reference?.steps || [];
  return `<p>${esc(text)}</p>${steps.length ? `<p class="small">On: <b>${esc(reference.machine)}</b> · ${esc(reference.effect)}</p>` : ''}
    ${steps.map((step, i) => `<section class="card"><h3>${i + 1}. ${esc(step.title)}</h3><p class="small">${esc(step.why)}</p>
      <pre><code>${esc(step.commands)}</code></pre><p class="muted small">Expect: ${esc(step.expect)}</p></section>`).join('')}
    ${reference?.documentation ? `<p><a href="${esc(reference.documentation.url)}" target="_blank" rel="noopener">${esc(reference.documentation.label)} ›</a></p>` : ''}
    <p><a href="#settings/system">‹ System</a></p>`;
}

export function settings(path) {
  const chosen = settingsTitle(path) ? path : '', page = topic(path) ? 'system' : chosen || 'screen';
  const body = topic(path) ? maintenance(topic(path)) : described(page);
  return split((content().settings_pages || []).map(([title, id]) => sideLink(`#settings/${id}`, title, id, id === page)).join(''),
    `${topic(path) ? `<h2>${esc(topic(path))}</h2>` : ''}${body}`, Boolean(chosen));
}
