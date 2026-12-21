import { store, blocked } from './api.js';
import { esc, icon, ago, clockTime, roomTime } from './ui.js';
import { S, L, content, button, facts, link, links, split, sideLink, status, lightsNow, health, chart } from './blocks.js';

const PAGES = [['screen', 'Screen'], ['appearance', 'Appearance'], ['clock', 'Date & weather'], ['system', 'System'], ['power', 'Power'], ['about', 'About']];

// Settings come from the panel's own table (app/preferences.py): same titles, choices and notes.
function saved(page) {
  const shown = { auto_theme: S().preferences?.theme === 'auto', blinds: S().blinds?.connected };
  return `<div class="list">${(content().settings || []).filter((item) => item.page === page && (!item.needs || shown[item.needs])).map((item) =>
    `<button data-sheet="${item.key}"><span class="t">${esc(item.title)}${item.note ? `<small>${esc(item.note)}</small>` : ''}</span>
      <span class="v">${esc(item.choices.find(([, value]) => value === S().preferences?.[item.key])?.[0] || '–')}</span>${icon('chevron-right', 'chev')}</button>`).join('')}</div>`;
}

function clock() {
  const w = S().weather || {};
  return `${saved('clock')}${facts([['Room time', roomTime(S(), { weekday: 'long', month: 'long', day: 'numeric', hour: 'numeric', minute: '2-digit' })],
    ['Location', S().place], ['Conditions', w.condition], ['Forecast time', clockTime(S(), w.model_time)], ['Updated', ago(S().weather_age_s)], ['Source', 'Open-Meteo']])}`;
}

// Plain answer first (anyone), technical detail below (researchers), staff steps last.
function system() {
  const room = S().room_diagnostics || {}, h = S().health || {}, now = status(), { services, missing, power } = health();
  const [headline, next] = now.tone !== 'good' ? [now.label, now.detail]
    : missing ? [`${missing} room check${missing > 1 ? 's need' : ' needs'} attention`, 'Lighting still works. Room health below shows which check failed; tell the CSCMS Suite (CII 7015) if it stays.']
    : power ? ['Panel power needs a look', 'The touch panel reported low supply voltage since it last started. Lighting still works; tell the CSCMS Suite (CII 7015).']
    : ['Everything is working', 'The available checks show the lights, room services and this panel are responding.'];
  const checked = room.checking ? 'Checking now.' : room.state === 'unconfigured' ? room.detail
    : room.age_s == null ? 'Not checked yet.' : `${room.state === 'unavailable' ? 'The latest check failed. Last successful check' : 'Checked'} ${ago(room.age_s)}.`;
  const given = (value, text) => (value == null ? '–' : text(value));
  const staff = (content().help || []).filter((item) => item.reference?.steps?.length);
  return `<section class="card"><b class="headline ${now.tone === 'good' && !missing && !power ? '' : 'warn-text'}">${esc(headline)}</b><p>${esc(next)}</p>
      <button class="btn" data-sheet="status">Room connection</button></section>
    <section class="stack"><div class="row"><h3>Room health</h3><span class="spacer"></span>${button('refresh_status', room.checking ? 'Checking…' : 'Check now', { label: 'Room health check' })}</div>
      <p class="muted small">${esc(checked)}</p>
      ${services.length ? facts(services.map(({ name, state, text }) => [name, text ?? (state === 'missing' ? 'Needs attention' : 'OK'), state === 'missing']), 'facts wide') : ''}
      </section>
    <section class="stack"><h3>Fix a problem</h3><div class="row wrap">${(content().restarts || []).map(({ verb, label }) =>
      `<button class="btn" data-sheet="${verb}" ${blocked('restart') ? 'disabled' : ''}>${esc(label)}</button>`).join('')}</div>
      <p class="muted small">${esc(blocked('restart') || 'Each asks first. Power-cycling the lights is only on the touch panel.')}</p></section>
    <section class="stack"><h3>This panel</h3>${facts([['Power supply', h.power, power], ['Processor', given(h.temperature, (v) => `${Math.round(v)} °C`)],
      ['Memory free', given(h.ram_available, (v) => `${v} of ${h.ram_total} MB`)], ['Disk free', given(h.disk_available, (v) => `${v.toFixed(1)} GB`)],
      ['Running for', given(h.uptime, (v) => `${v.toFixed(1)} days`)]], 'facts wide')}
      <div class="row wrap"><button class="btn" data-sheet="reboot" ${blocked('power') ? 'disabled' : ''}>Restart panel</button>
      <span class="muted small">${esc(blocked('power') || 'Use the touch panel to shut it down.')}</span></div></section>
    <section class="stack"><h3>For staff: maintenance steps</h3><p class="muted small">Commands to read or copy. Run them only on the computer named in each step.</p>
      ${links(staff.map(({ title, reference }) => link(`#settings/help/${encodeURIComponent(title)}`, title, `${reference.machine} · ${reference.steps.length} step${reference.steps.length > 1 ? 's' : ''}`)))}</section>`;
}

// The panel's Power page: the same charts and words; switching stays at the panel.
function power() {
  const room = S().room_power || {};
  return `<section class="stack"><div class="row"><h3>Power use</h3><span class="spacer"></span>
      <span class="muted small">${esc(room.now || 'Not known now')}${room.age_s == null ? '' : ` · read ${esc(ago(room.age_s))}`}</span></div>
      <div class="charts">${(room.charts || []).map(chart).join('')}</div></section>
    <section class="stack"><h3>Outlets and room computer</h3>${facts([...(room.outlets || []).map(({ name, on }) => [name, on ? 'On' : 'Off', !on]),
      ['Room computer', room.computer || 'Not known now']], 'facts wide')}
      <p class="muted small">Switch them on the touch panel: Settings → Power.</p></section>
    ${saved('power')}`;
}

function maintenance(title) {
  const { text, reference } = (content().help || []).find((item) => item.title === title) || {};
  if (!reference) return '<p>Topic not found.</p>';
  return `<p class="muted">${esc(text)}</p><p class="small">On: <b>${esc(reference.machine)}</b> · ${esc(reference.effect)}</p>
    ${reference.steps.map((step, i) => `<section class="card"><h3>${i + 1}. ${esc(step.title)}</h3><p class="small">${esc(step.why)}</p>
      <pre><code>${esc(step.commands)}</code></pre><p class="muted small">Expect: ${esc(step.expect)}</p></section>`).join('')}
    ${reference.documentation ? `<p><a href="${esc(reference.documentation.url)}" target="_blank" rel="noopener">${esc(reference.documentation.label)} ›</a></p>` : ''}
    <p><a href="#settings/system">‹ System</a></p>`;
}

const about = () => `${facts([['Version', S().app_version || content().app_version], ['Build', S().build_commit], ['Touch interface', 'Diyanko Bhowmik'],
  ['Room Wi-Fi', S().network_name || content().network_name]])}
  <p class="muted small">LESA Smart Conference Room. Icons adapted from Lucide. Original contributors are in the project's Git history.</p>`;

export const settingsTitle = (page) => (page.startsWith('help/') ? decodeURIComponent(page.slice(5)) : PAGES.find(([id]) => id === page)?.[1]);
export function settings(chosen) {
  const page = settingsTitle(chosen) ? chosen : 'screen', open = page.startsWith('help/') ? 'system' : page;
  const body = open !== page ? maintenance(settingsTitle(page)) : { clock, system, power, about }[page]?.()
    || `${saved(page)}${page === 'appearance' ? '<p class="muted small">The website follows your device\'s light or dark setting.</p>' : ''}`;
  return split(PAGES.map(([id, title]) => sideLink(`#settings/${id}`, title, id, id === open)).join(''), `<h2>${esc(settingsTitle(page))}</h2>${body}`, Boolean(chosen));
}

// ---------- Sheets: a dialog over the page ----------
export function sheet(name, acknowledged = false) {
  if (name === 'status') {
    const s = S(), now = status(), here = store.reachable && s.available;
    return `<h2>Room connection</h2><p class="row"><span class="dot ${now.tone}"></span><b>${esc(now.label)}</b></p><p>${esc(now.detail)}</p>
      ${here && s.page !== 'legacy' && L().problem ? `<p class="warn-text">${esc(L().problem)}</p>` : ''}
      ${facts([['Lights', lightsNow()], ['Last confirmed', ago(L().confirmed_age_s)], ['Blinds', s.blinds?.reason], ['Programme', L().programme ? `${L().programme} requested` : 'None requested']])}
      ${button('check_connection', 'Check connection', { kind: 'system' })}
      <p class="muted small">Check connection reads the lights again. Light levels stay${now.tone === 'good' ? '' : '; Sun or Circ stops'}.</p>
      ${here && s.page === 'legacy' ? button('home', 'Return the touch panel to Home') : ''}`;
  }
  if (name === 'reboot') {
    return `<h2>Restart panel?</h2><p>This interrupts the touch panel and website. The room computer and its recorders are separate. Stop any recording or experiment first.</p>
      <p>The website reconnects when the panel is back.</p>
      <label class="row"><input type="checkbox" data-acknowledge ${acknowledged ? 'checked' : ''}> I have stopped any recording or experiment</label>
      ${button('power', 'Restart panel', { args: { operation: 'reboot', confirmed: true, acknowledged: true }, also: acknowledged ? '' : 'Tick the box first.' })}`;
  }
  const restart = (content().restarts || []).find(({ verb }) => verb === name);
  if (restart) {
    return `<h2>${esc(restart.label)}?</h2><p>${esc(restart.text)}</p>
      ${button('restart', esc(restart.label), { args: { verb: name, confirmed: true }, label: restart.label, cls: 'primary' })}`;
  }
  const item = (content().settings || []).find(({ key }) => key === name);
  if (!item) return '';
  return `<h2>${esc(item.title)}</h2><div class="list">${item.choices.map(([label, value]) => button('setting',
    `<span class="t">${esc(label)}</span>${value === S().preferences?.[name] ? '<b>Current</b>' : ''}`,
    { args: { key: name, value }, label: `${item.title}: ${label}`, cls: 'choice' })).join('')}</div>
    <p class="muted small">Saved on the touch panel. Changing it never moves equipment.</p>`;
}
