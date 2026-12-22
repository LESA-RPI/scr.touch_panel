// Settings: the panel describes every page (app/panel_pages.py); only staff's command steps and the
// connection dialog are the website's own.
import { store } from './api.js';
import { esc, ago } from './ui.js';
import { S, L, content, button, facts, split, sideLink, status, lightsNow } from './blocks.js';
import { paint } from './painter.js';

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
  const body = topic(path) ? maintenance(topic(path)) : paint(S().pages?.[page]);
  return split((content().settings_pages || []).map(([title, id]) => sideLink(`#settings/${id}`, title, id, id === page)).join(''),
    `${topic(path) ? `<h2>${esc(topic(path))}</h2>` : ''}${body || '<p class="muted">The touch panel is not connected to this page.</p>'}`, Boolean(chosen));
}

// The dialog behind the status chip.
export function connection() {
  const s = S(), now = status(), here = store.reachable && s.available;
  return `<h2>Room connection</h2><p class="row"><span class="dot ${now.tone}"></span><b>${esc(now.label)}</b></p><p>${esc(now.detail)}</p>
    ${here && s.page !== 'legacy' && L().problem ? `<p class="warn-text">${esc(L().problem)}</p>` : ''}
    ${facts([['Lights', lightsNow()], ['Last confirmed', ago(L().confirmed_age_s)], ['Blinds', s.blinds?.reason], ['Programme', L().programme ? `${L().programme} requested` : 'None requested']])}
    ${button('check_connection', 'Check connection', { kind: 'system' })}
    <p class="muted small">Check connection reads the lights again. Light levels stay${now.tone === 'good' ? '' : '; Sun or Circ stops'}.</p>
    ${here && s.page === 'legacy' ? button('home', 'Return the touch panel to Home') : ''}`;
}
