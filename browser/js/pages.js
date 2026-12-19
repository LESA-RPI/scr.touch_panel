// Page markup. Pure functions of the store and the route; main.js wires events.
import { store, busy } from './api.js';
import { esc, icon, ago, num, roomTime, weatherIcon } from './ui.js';

export const NAV = [
  ['home', 'home', 'Home'],
  ['lights', 'lighting', 'Lights'],
  ['guide', 'help', 'Help'],
  ['tour', 'tour', 'Tour'],
  ['settings', 'tools', 'Settings'],
];
const LIGHT_TABS = [['white', 'White light'], ['scenes', 'Scenes'], ['programmes', 'Programmes'], ['channels', 'Channels']];
const SETTINGS = [['screen', 'screen', 'Screen'], ['appearance', 'appearance', 'Appearance'], ['weather', 'clock', 'Date & weather'], ['system', 'system', 'System'], ['about', 'about', 'About']];
const IDLE = [[0, 'Off'], [60, '1 minute'], [300, '5 minutes'], [900, '15 minutes']];

const S = () => store.state || {};
const L = () => S().lights || {};
const content = () => store.content || {};

// ---------- Shared state wording ----------
function status() {
  const s = S(), lights = L(), recovery = s.lighting_recovery || {};
  if (!store.reachable) return { key: 'off', label: 'Website offline', detail: 'Join the room Wi-Fi and wait for this page to reconnect.' };
  if (!s.available) return { key: 'warn', label: 'Check needed', detail: 'Use the touch panel or ask at the CSCMS Suite (CII 7015).' };
  if (s.mode === 'original') return { key: 'off', label: 'Legacy open', detail: 'Return the touch panel to Home to use the website controls again.' };
  if (recovery.status === 'restarting') return { key: 'busy', label: 'Restarting lights…', detail: 'Wait for the lights to finish restarting before using the controls.' };
  if (lights.state === 'connecting' || ['checking', 'returning'].includes(recovery.status)) {
    return { key: 'busy', label: 'Connecting…', detail: 'Wait for the panel to check the lights.' };
  }
  if (store.pending || store.awaiting || s.busy || lights.state === 'applying') return { key: 'busy', label: 'Working…', detail: 'Wait for the current request to finish before trying another.' };
  if (s.can_control && !recovery.write_blocked && !['failed', 'disconnected'].includes(lights.state)) {
    return { key: 'ready', label: 'Ready', detail: 'Use Home or Lights to change the room lighting.' };
  }
  const detail = recovery.can_check ? 'Press Check connection to check the current light settings.' : 'Ask at the CSCMS Suite (CII 7015) if the controls stay unavailable.';
  return { key: 'warn', label: 'Check needed', detail };
}

const canLight = () => Boolean(store.reachable && S().can_control && !busy());

function lightsNow() {
  const lights = L();
  if (lights.confirmed_power === 'off' || lights.scene === 'Off') return 'Lights are off';
  if (lights.confirmed_power !== 'on') return 'Lights not confirmed yet';
  if (lights.scene) return `Lights are on · ${lights.scene}`;
  return `Lights are on · ${lights.recent || 'Current room settings'}`;
}

function readback() {
  const pending = store.pending, awaiting = store.awaiting, st = status();
  let text, warn = false;
  if (pending) text = pending.status === 'unknown' ? `<b>Waiting to hear back about ${esc(pending.label)}…</b> Don't press it again.` : `<b>Sending ${esc(pending.label)}…</b>`;
  else if (awaiting) text = `<b>${esc(awaiting.label)}</b> sent · waiting for the lights to confirm…`;
  else if (st.key === 'ready' || st.key === 'busy') text = `<b>${esc(lightsNow())}</b> · confirmed ${ago(L().confirmed_age_s)}`;
  else {
    warn = st.key === 'warn';
    text = `<b>${esc(st.label)}.</b> ${esc(st.detail)} <span class="muted">Last confirmed: ${esc(lightsNow().toLowerCase())}, ${ago(L().confirmed_age_s)}.</span>`;
  }
  return `<p class="readback ${warn ? 'warn' : ''}" role="status">${text}</p>`;
}

// Phone subpages: the header becomes "‹ back" plus the page's own name.
export function phoneHead(page, rest) {
  if (page === 'settings' && rest) {
    if (rest.startsWith('help/')) return { back: '#settings/system', title: decodeURIComponent(rest.slice(5)) };
    const item = SETTINGS.find(([id]) => id === rest);
    return item ? { back: '#settings', title: item[2] } : null;
  }
  if ((page === 'guide' || page === 'tour') && rest !== '' && topics()[Number(rest)]) return { back: '#' + page, title: topics()[Number(rest)].title };
  return null;
}
export function chip() {
  const st = status();
  return `<button class="chip" data-sheet="status" aria-label="Room connection: ${esc(st.label)}"><span class="dot ${st.key}"></span>${esc(st.label)}</button>`;
}

const disabled = (on) => (on ? '' : 'disabled');
const diagnosticsAge = (s) => s == null ? 'Not checked yet'
  : s < 60 ? `${Math.floor(s)} s ago`
  : s < 3600 ? `${Math.floor(s / 60)} min ago` : `${Math.floor(s / 3600)} h ago`;

// ---------- Home ----------
function minutesOf(iso) {
  const [h, m] = (iso || '').slice(11, 16).split(':').map(Number);
  return Number.isFinite(h) ? h * 60 + m : null;
}
function daylight(w) {
  const rise = minutesOf(w.sunrise), set = minutesOf(w.sunset);
  const [h, m] = roomTime(S(), { hour: '2-digit', minute: '2-digit', hourCycle: 'h23' }).split(':').map(Number);
  const now = h * 60 + m;
  if (rise == null || set == null) return null;
  const left = Math.min(100, Math.max(0, ((now - rise) / (set - rise)) * 100));
  const span = (mins) => (mins >= 60 ? `${Math.floor(mins / 60)} h ${mins % 60} min` : `${mins} min`);
  const text = now < rise ? `Sunrise in ${span(rise - now)}` : now > set ? 'After sunset' : `Sunset in ${span(set - now)}`;
  return `<div class="daylight"><div class="daybar"><i data-left="${left.toFixed(1)}%"></i></div>
    <div class="label-row small"><span>Sunrise ${roomTimeOf(w.sunrise)}</span><b>${text}</b><span>Sunset ${roomTimeOf(w.sunset)}</span></div></div>`;
}
function weatherCard() {
  const w = S().weather;
  if (!w) return '<section class="card weather"><p class="muted">Weather is unavailable right now.</p></section>';
  const f = S().preferences?.temperature !== 'c';
  const t = (key) => (w[key + (f ? '_f' : '_c')] == null ? '–' : Math.round(w[key + (f ? '_f' : '_c')]) + '°');
  return `<section class="card weather" aria-label="Outdoor weather">
    <div class="wx-head"><span class="muted small">Outdoors · Troy, NY</span><span class="muted small">Updated ${ago(S().weather_age_s)}</span></div>
    <div class="wx">${icon(weatherIcon(w.daily_current ? w : { code: w.code }), 'wx-icon')}<span class="temp">${t('temperature')}</span>
      <div><div class="cond">${esc(w.condition || '')}</div><div class="muted small">Feels like ${t('feels_like')}</div></div></div>
    ${w.daily_current ? `<dl class="wx-facts"><div><dt>High</dt><dd>${t('high')}</dd></div><div><dt>Low</dt><dd>${t('low')}</dd></div>
      <div><dt>Rain today</dt><dd>${w.rain_chance == null ? '–' : Math.round(w.rain_chance) + '%'}</dd></div></dl>
    ${daylight(w) || ''}` : ''}</section>`;
}
function roomTimeOf(iso) {
  if (!iso) return '–';
  const [h, m] = iso.slice(11, 16).split(':').map(Number);
  if (S().preferences?.clock === '24') return `${String(h).padStart(2, '0')}:${String(m).padStart(2, '0')}`;
  return `${((h + 11) % 12) + 1}:${String(m).padStart(2, '0')} ${h < 12 ? 'AM' : 'PM'}`;
}

function blindsBlock() {
  const s = S(), blinds = s.blinds || {}, prefs = s.preferences || {};
  if (prefs.blinds_display === 'hidden') return '';
  let body;
  if (blinds.blocked) body = `<p class="muted">${esc(blinds.detail)}</p><button class="btn quiet" data-sheet="status">Room connection</button>`;
  else if (!blinds.connected) body = '<p class="muted">Blind controls are not connected right now.</p>';
  else if (!blinds.enabled) body = '<p class="muted">Blinds are locked so they are not moved by accident.</p><a class="link" href="#settings/screen">Unlock in Settings ›</a>';
  else {
    const ok = blinds.available && store.reachable && !busy();
    body = `<div class="blinds">${(content().blind_actions || [['lift', 'Lift blinds'], ['open', 'Open slats'], ['close', 'Close & lower']])
      .map(([name, label]) => `<button class="btn" ${disabled(ok)} data-cmd="blind" data-name="${name}" data-label="${esc(label)}">${esc(label)}</button>`).join('')}</div>
      <p class="muted small">Moves the whole room's blinds. The panel cannot see their actual position.</p>`;
  }
  return `<section class="stack"><h2>Blinds</h2>${body}</section>`;
}

export function home(device) {
  const ok = canLight(), s = S();
  const time = device === 'phone' ? '' : `<div class="time">${roomTime(s, { hour: 'numeric', minute: '2-digit', hour12: s.preferences?.clock !== '24' })}</div>
      <div class="date">${roomTime(s, { weekday: 'long', month: 'long', day: 'numeric' })}</div>`;
  const statusRow = device === 'desktop' ? `<div class="status-row">
      <button data-sheet="status"><span class="muted small">Lighting</span><b>${esc(status().label)}</b><span class="muted small">Confirmed ${ago(L().confirmed_age_s)}</span></button>
      <a href="#settings/system"><span class="muted small">Room health</span><b>${diagSummary()}</b><span class="muted small">${diagnosticsAge(s.room_diagnostics?.age_s)}</span></a>
      <a href="#settings/system"><span class="muted small">Touch panel</span><b class="${powerWarn() ? 'warn-text' : ''}">${powerWarn() ? 'Power supply warning' : 'Healthy'}</b><span class="muted small">${esc(s.health?.power || '')}</span></a></div>` : '';
  const pressed = (label) => (store.pending?.label === label || store.awaiting?.label === label ? 'sending' : '');
  const note = (label) => (store.pending?.label === label ? 'Sending…' : store.awaiting?.label === label ? 'Confirming…' : '');
  return `<section class="home">
    <div class="stack">
      <h2>Lights</h2>
      <div class="pair">
        <button class="btn big ${pressed('Lights on')}" ${disabled(ok)} data-cmd="on" data-label="Lights on">${icon('lighting')}Lights on<span class="note">${note('Lights on')}</span></button>
        <button class="btn big ${pressed('Lights off')}" ${disabled(ok)} data-cmd="off" data-label="Lights off">${icon('off')}Lights off<span class="note">${note('Lights off')}</span></button>
      </div>
      ${readback()}
      ${L().undo ? `<button class="btn" ${disabled(ok)} data-cmd="undo" data-label="Undo">Undo</button>` : ''}
      <nav class="list"><a href="#lights/white"><span class="t">More lighting controls<small>White light, scenes, programmes and channels</small></span>${icon('chevron-right', 'chev')}</a></nav>
      ${blindsBlock()}
    </div>
    <aside class="clock">${time}${weatherCard()}</aside>
    ${statusRow}
  </section>`;
}
function diagSummary() {
  const services = S().room_diagnostics?.services || [];
  if (!services.length) return 'Not checked';
  const attention = services.filter((x) => x.state === 'missing').length;
  return attention ? `${attention} need${attention === 1 ? 's' : ''} attention` : 'All OK';
}
const powerWarn = () => Boolean(S().health?.power_warning);

// ---------- Lights ----------
function slider(key, label, value, min, max, step, unit) {
  return `<div class="card slider-card">
    <div class="slider-head"><span class="muted small">${label}</span><span class="val" data-val="${key}">${num(value)}</span><span class="unit">${unit}</span></div>
    <div class="slider-row">
      <button class="btn step" ${disabled(canLight())} data-step="${key}" data-delta="${-step}" aria-label="Lower ${label}">−</button>
      <input type="range" min="${min}" max="${max}" step="${step}" value="${value}" data-range="${key}" aria-label="${label}" ${disabled(canLight())}>
      <button class="btn step" ${disabled(canLight())} data-step="${key}" data-delta="${step}" aria-label="Raise ${label}">+</button>
    </div>
    <div class="minmax"><span>${num(min)}${unit === 'K' ? ' K warm' : ''}</span><span>${num(max)}${unit === 'K' ? ' K cool' : ''}</span></div></div>`;
}
export function lights(tab) {
  const lights = L(), c = content(), ok = canLight();
  const caps = lights.capabilities || {};
  let body;
  if (tab === 'scenes') {
    const scenes = [...(c.scenes || [])];
    if (caps.gradient && c.gradient) scenes.push(c.gradient);
    body = `<div class="scenes">${scenes.map((scene) => {
      const mix = c.presets?.[scene.id] || [70, 30, 10, 40, 60, 100, 50, 30];
      const current = lights.scene === scene.id && !busy();
      const label = scene.id === 'Gradient' ? 'Gradient' : scene.label + ' scene';
      const cmd = scene.id === 'Gradient' ? 'data-cmd="gradient"' : `data-cmd="preset" data-name="${esc(scene.id)}"`;
      return `<button class="scene ${store.pending?.label === label ? 'sending' : ''}" ${disabled(ok)} ${cmd} data-label="${esc(label)}">
        <span class="top"><span class="name">${esc(scene.label)}</span><span class="state">${current ? 'Current' : store.pending?.label === label ? 'Sending…' : ''}</span></span>
        <span class="muted small">${esc(scene.detail)}</span>
        <span class="mix">${mix.map((v, i) => `<i data-h="${Math.max(4, v)}%" data-bg="${c.channels?.[i]?.colour || '#888'}"></i>`).join('')}</span></button>`;
    }).join('')}</div><p class="muted small">Choose a scene to change the whole room. The bars show how much of each light colour the scene uses.</p>`;
  } else if (tab === 'programmes') {
    if (!caps.programmes) body = `<p class="muted">${esc(c.unavailable_lighting || 'Programmes are not available on this panel.')}</p>`;
    else {
      const start = ok && S().can_programme !== false;
      body = `<div class="programmes">${(c.programmes || []).map((p) => `<div class="card stack"><h3>${esc(p.label)}</h3><p class="muted small">${esc(p.detail)}</p>
        <div><button class="btn primary" ${disabled(start)} data-cmd="programme" data-name="${esc(p.id)}" data-label="Start ${esc(p.label)}">${icon('play')}Start ${esc(p.label)}</button></div></div>`).join('')}</div>
        <div class="stack"><button class="btn quiet" ${disabled(store.reachable && !busy() && S().mode !== 'original')} data-cmd="programme" data-name="Stop" data-label="Stop programmes">${icon('circle-slash')}Stop programmes</button>
        <span class="muted small">${lights.programme ? `${esc(lights.programme)} was requested. Changing the lights stops the programme if it is running.` : 'Changing the lights stops any running programme.'}</span></div>`;
    }
  } else if (tab === 'channels') {
    const values = lights.channels || Array(8).fill(0);
    body = `<div class="card mixer-summary"><div class="mixer" aria-hidden="true">${(c.channels || []).map((ch, i) => `<div><span>${esc(ch.label)}</span><div class="col"><i data-mix="${i}" data-h="${values[i] ?? 0}%" data-bg="${ch.colour}"></i></div><b data-val="chan${i}">${values[i] ?? 0}%</b></div>`).join('')}</div></div>
      <div class="card channels">${(c.channels || []).map((ch, i) => `<div class="channel"><span class="label"><span class="row"><span class="swatch" data-bg="${ch.colour}"></span>${esc(ch.label)}</span><span class="phone-val" data-val="chan${i}">${values[i] ?? 0}%</span></span>
        <button class="btn step" ${disabled(ok)} data-chanstep="${i}" data-delta="-5" aria-label="Lower ${esc(ch.label)}">−</button>
        <input type="range" min="0" max="100" step="1" value="${values[i] ?? 0}" data-chan="${i}" aria-label="${esc(ch.label)}" ${disabled(ok)}>
        <button class="btn step" ${disabled(ok)} data-chanstep="${i}" data-delta="5" aria-label="Raise ${esc(ch.label)}">+</button>
        <span class="pc" data-val="chan${i}">${values[i] ?? 0}%</span></div>`).join('')}</div>
      <p class="muted small">Let go of a slider to apply it, or use − and + to adjust by 5%. Percentages show each colour's setting. Actual brightness can vary.</p>`;
  } else {
    const warm = c.previous_on || { arguments: { cct: 3500, intensity: 1000 } };
    body = `<div class="slider-pair">${slider('cct', 'Colour temperature', lights.cct ?? 3500, 1600, 10000, 100, 'K')}
      ${slider('intensity', 'Light level', lights.intensity ?? 1000, 0, 1900, 50, 'of 1,900')}</div>
      <div class="row wrap"><button class="btn primary" ${disabled(ok)} data-cmd="cct" data-cct="${warm.arguments.cct}" data-intensity="${warm.arguments.intensity}" data-label="Warm white">Apply Warm white</button>
      <span class="muted small">3,500 K at light level 1,000. Sliders apply when you let go.</span></div>`;
  }
  return `<nav class="seg" aria-label="Lighting">${LIGHT_TABS.map(([id, label]) => `<a href="#lights/${id}" ${tab === id ? 'aria-current="page"' : ''}>${label}</a>`).join('')}</nav>
    <div class="lights-body">${body}<div class="foot">${readback()}</div></div>`;
}

// ---------- Guide ----------
const topics = () => content().guide || [];
const STEP_ROUTES = { home: ['#home', 'Go to Home'], lights: ['#lights/white', 'Go to Lights'], system: ['#settings/system', 'Open System'], screen: ['#settings/screen', 'Open Screen'], about: ['#settings/about', 'Open About'], check: ['#settings/system', 'Open System'], 'restart-lights': ['#settings/system', 'Open System'], 'restart-services': ['#settings/system', 'Open System'], 'power-cycle-lights': ['#settings/system', 'Open System'] };
const PAGE_ROUTES = { lighting: '#lights/white', home: '#home', screen: '#settings/screen', system: '#settings/system', clock: '#settings/weather', about: '#settings/about' };
// The room tour's picture: the same light schematic as the panel, as SVG.
// Long side left to right, depth up and to the right; sensor stops shade a plane at
// seated head height by how many sensors see it (1, 2, 3+).
function twin(focus) {
  const T = content().twin;
  if (!T) return '';
  const SHADE = T.shades;
  const { length: RL, width: W, height: H, table, door } = T.room, K = 100, DX = 0.5, DY = 0.42, DZ = 0.72;
  const p = (x, y, z = 0) => [K * (x + y * DX), -K * (y * DY + z * DZ)];
  const pts = (list) => list.map((q) => p(...q).map((v) => v.toFixed(1)).join(',')).join(' ');
  const poly = (list, cls, extra = '') => `<polygon class="${cls}" points="${pts(list)}" ${extra}/>`;
  const label = (x, y, z, t, cls = '', anchor = 'middle') => { const [u, v] = p(x, y, z); return `<text class="${cls}" x="${u.toFixed(0)}" y="${v.toFixed(0)}" text-anchor="${anchor}">${esc(t)}</text>`; };
  const colour = T.colours[focus] || '';
  // Offline: draw no light colours and say so, rather than show stale lighting as live.
  const live = (store.reachable && S().twin) || {}, colours = live.lights || [];
  let out = poly([[0, 0], [RL, 0], [RL, W], [0, W]], 'floor') + poly([[0, W, 0], [RL, W, 0], [RL, W, H], [0, W, H]], 'wall')
    + poly([[0, 0, 0], [0, W, 0], [0, W, H], [0, 0, H]], 'wall') + poly([[0, 0, H], [RL, 0, H], [RL, W, H], [0, W, H]], 'ghost');
  for (const f of T.furniture) {
    const [[x0, x1], [y0, y1], [z0, z1]] = f.box, cls = f.kind === 'whiteboard' ? 'board' : 'window';
    out += x1 - x0 < 0.2 ? poly([[x0 < 1 ? 0 : RL, y0, z0], [x0 < 1 ? 0 : RL, y1, z0], [x0 < 1 ? 0 : RL, y1, z1], [x0 < 1 ? 0 : RL, y0, z1]], cls)
      : poly([[x0, W, z0], [x1, W, z0], [x1, W, z1], [x0, W, z1]], cls);
  }
  const [x0, x1] = table.x, [y0, y1] = table.y, top = table.top;
  for (const [x, y] of [[x0 + .15, y0 + .1], [x1 - .15, y0 + .1], [x1 - .15, y1 - .1]]) out += `<polyline class="leg" points="${pts([[x, y, 0], [x, y, top]])}"/>`;
  const seen = ['combo', 'irma', 'kinects', 'colour'].includes(focus);
  out += poly([[x0, y0, top], [x1, y0, top], [x1, y1, top], [x0, y1, top]], seen ? 'table outline' : 'table');
  if (focus === 'colour') for (const [x, y] of T.colour) { const [u, v] = p(x, y); out += `<ellipse cx="${u.toFixed(0)}" cy="${v.toFixed(0)}" rx="${K * .7}" ry="${K * .3}" fill="url(#glow)"/>`; }
  (T.coverage[focus] || []).forEach((row, j) => [...row].forEach((digit, i) => {
    const n = Number(digit), x = i * T.step, y = j * T.step, z = T.plane, d = T.step;
    if (n) out += poly([[x, y, z], [x + d, y, z], [x + d, y + d, z], [x, y + d, z]], 'cell', `fill="${colour}" fill-opacity="${SHADE[n]}"`);
  }));
  if (seen) out += poly([[x0, y0, top], [x1, y0, top], [x1, y1, top], [x0, y1, top]], 'table outline');
  out += `<polyline class="door" points="${pts([[door[0], 0], [door[1], 0]])}"/>`;
  const g = T.tiles;
  for (let i = 0; i <= g.columns; i++) out += `<polyline class="tile" points="${pts([[g.x + i * g.width, g.y, H], [g.x + i * g.width, g.y + g.rows * g.depth, H]])}"/>`;
  for (let j = 0; j <= g.rows; j++) out += `<polyline class="tile" points="${pts([[g.x, g.y + j * g.depth, H], [g.x + g.columns * g.width, g.y + j * g.depth, H]])}"/>`;
  const hw = g.width / 2 - .02, hd = g.depth / 2 - .02, dim = focus && focus !== 'lights';
  T.fixtures.forEach(([x, y], i) => {
    const fill = colours[i] || 'var(--control)';  // the panel's own live colour for this light; off when missing
    out += poly([[x - hw, y - hd, H], [x + hw, y - hd, H], [x + hw, y + hd, H], [x - hw, y + hd, H]], 'light', `fill="${fill}" ${dim ? 'fill-opacity=".35"' : ''}`);
  });
  for (const key of ['combo', 'irma', 'colour']) if (focus === key) for (const [x, y] of T[key]) { const [u, v] = p(x, y, H); out += `<circle cx="${u.toFixed(0)}" cy="${v.toFixed(0)}" r="5" fill="${colour}"/>`; }
  if (focus === 'kinects') for (const k of T.kinects) {
    for (const c of k.corners) out += `<polyline class="ray" stroke="${colour}" points="${pts([k.at, c])}"/>`;
    out += poly(k.corners, 'view', `stroke="${colour}"`);
    const [u, v] = p(...k.at); out += `<rect x="${u - 10}" y="${v - 6}" width="20" height="12" fill="${colour}" class="device"/>`;
  }
  if (focus === 'air') {
    for (const [x, y] of T.vents) out += poly([[x - .25, y - .25, H], [x + .25, y - .25, H], [x + .25, y + .25, H], [x - .25, y + .25, H]], 'vent');
    for (const q of T.air) { const [u, v] = p(...q); out += `<rect x="${u - 10}" y="${v - 10}" width="20" height="20" fill="${colour}" class="device"/>`; }
  }
  out += label(door[0] + .4, -.35, 0, 'Door', 'ink') + label(0, W / 2, -.3, 'Whiteboard', 'ink') + label(RL, W / 2, -.3, 'Windows', 'ink');
  const [, ty] = p(0, 0, -0.7), [, top_] = p(0, W, H + .3), [, rx] = [0, p(RL, W)[0]];
  const swatch = (fill, opacity = 1) => `<svg class="swatch-svg" viewBox="0 0 14 14" aria-hidden="true"><rect width="14" height="14" rx="3" fill="${fill}" fill-opacity="${opacity}"/></svg>`;
  const legend = T.coverage[focus] ? `<p class="legend small"><span>At seated head height, seen by</span> ${[1, 2, 3].map((n) => `<span class="key">${swatch(colour, SHADE[n])}${n}${n === 3 ? '+' : ''}</span>`).join(' ')}</p>`
    : focus === 'air' ? `<p class="legend small">${swatch(colour)} Wall monitor: CO₂, temperature, humidity · ${swatch('var(--muted)')} Ceiling air vent</p>`
    : !focus ? `<p class="legend small muted">10 lights · 40 combo · 18 IRMA · ${T.colour.length} colour · 4 Kinect · 6 air monitors</p>` : '';
  const status = `<p class="legend live small"><span class="dot${live.live ? '' : ' off'}"></span><span>${live.live ? `Live · ${esc(live.live)}` : 'Not connected to the panel'}</span></p>`;
  return `<figure class="twin">${status}<svg viewBox="-20 ${top_.toFixed(0)} ${(rx + 40).toFixed(0)} ${(ty - top_).toFixed(0)}" role="img" aria-label="The room in 3D">
    <defs><radialGradient id="glow"><stop offset="0" stop-color="${T.colours.colour}" stop-opacity=".8"/><stop offset="1" stop-color="${T.colours.colour}" stop-opacity="0"/></radialGradient></defs>${out}</svg>${legend}</figure>`;
}
function topicBody(index) {
  const t = topics()[index];
  if (!t) return '<p class="muted">Topic not found.</p>';
  if (t.steps) return `<ol class="steps">${t.steps.map(([text, action]) => `<li><span>${esc(text)}</span>${STEP_ROUTES[action] ? `<a class="btn" href="${STEP_ROUTES[action][0]}">${STEP_ROUTES[action][1]}</a>` : ''}</li>`).join('')}</ol>`;
  const paragraphs = String(t.text || '').split(/\n\s*\n/).map((p) => `<p>${esc(p)}</p>`).join('');
  let visual = '';
  if (t.section === 'room') visual = twin(t.twin);
  if (t.actions) visual += `<div class="chanbar">${(content().channels || []).map((ch) => `<div><i data-bg="${ch.colour}"></i>${esc(ch.label)}</div>`).join('')}</div>
    <p class="muted small">These buttons change the room lights.</p>
    <div class="row wrap"><button class="btn" ${disabled(canLight())} data-cmd="on" data-label="Lights on">Try it: Lights on</button>${L().capabilities?.gradient ? `<button class="btn" ${disabled(canLight())} data-cmd="gradient" data-label="Gradient">Try it: Gradient</button>` : ''}</div>
`;
  const links = (t.links || []).filter((l) => PAGE_ROUTES[l.page]).map((l) => `<a href="${PAGE_ROUTES[l.page]}"><span class="t">Open ${esc(l.page === 'lighting' ? 'Lights' : l.label.replace(/^Open /, ''))}</span>${icon('chevron-right', 'chev')}</a>`).join('');
  // Tour stops lead with the room, like the panel; help topics lead with their text.
  const body = t.section === 'room' ? visual + paragraphs : paragraphs + visual;
  return `${body}${links ? `<nav class="list">${links}</nav>` : ''}`;
}
export function guide(index, device, page = 'guide') {
  const ids = page === 'tour' ? ['room'] : ['use', 'help'];
  const sections = (content().guide_sections || []).filter(([, id]) => ids.includes(id));
  const list = sections.map(([title, id]) => `<span class="side-head">${esc(title)}</span>${topics()
    .map((t, i) => (t.section === id ? `<a href="#${page}/${i}" ${index === i ? 'aria-current="page"' : ''}>${icon(t.icon || 'guide')}<span>${esc(t.title)}</span></a>` : ''))
    .join('')}`).join('');
  const welcome = page === 'tour'
    ? `<div class="stack"><h2>Welcome</h2><p>The Smart Conference Room is a working meeting room and a research lab of LESA, the Lighting Enabled Systems & Applications Center at Rensselaer. Pick a stop to see how it lights and senses the room.</p></div>`
    : `<div class="stack"><h2>Help</h2><p>Pick a task, or what is going wrong. Each topic is a short list of steps, gentlest first. Reading help never changes anything.</p>
    <p class="muted">Room Wi-Fi: <b>${esc(S().network_name || content().network_name || 'SCR_AP')}</b>. Ask at the CSCMS Suite (CII 7015) for access.</p></div>`;
  const detail = index == null ? welcome : `<article class="topic"><h2>${icon(topics()[index]?.icon || 'guide')}${esc(topics()[index]?.title || '')}</h2>${topicBody(index)}</article>`;
  if (device === 'phone') return index == null ? `<nav class="side list">${list}</nav>${welcome}` : detail;
  return `<div class="split"><nav class="side" aria-label="Topics">${list}</nav><div class="detail">${detail}</div></div>`;
}

// ---------- Settings ----------
function idleLabel(value) {
  const label = (IDLE.find(([v]) => v === value) || [0, 'Off'])[1];
  return label === 'Off' ? 'Off' : 'After ' + label;
}
function pref(key, label, value, hint) {
  return `<button class="pref" data-pick="${key}"><span class="t">${label}${hint ? `<small>${hint}</small>` : ''}</span><span class="v">${esc(value)}</span>${icon('chevron-right', 'chev')}</button>`;
}
export function settings(cat, device) {
  const s = S(), p = s.preferences || {}, blinds = s.blinds || {};
  let d;
  if (cat === 'appearance') {
    d = `<h2>Appearance</h2><p class="muted small">The website follows your device's light or dark setting.</p>
      ${pref('theme', 'Panel theme', { auto: 'Automatic', light: 'Light', dark: 'Dark' }[p.theme] || p.theme, 'Automatic switches between light by day and dark at night')}`;
  } else if (cat === 'weather') {
    const w = s.weather || {};
    d = `<h2>Date & weather</h2>
      ${pref('clock', 'Time format', p.clock === '24' ? '24-hour' : '12-hour')}
      ${pref('temperature', 'Temperature', p.temperature === 'c' ? '°C' : '°F')}
      <dl class="facts2"><dt>Room time</dt><dd>${roomTime(s, { weekday: 'long', month: 'long', day: 'numeric', hour: 'numeric', minute: '2-digit' })}</dd>
      <dt>Location</dt><dd>Troy, NY</dd><dt>Conditions</dt><dd>${esc(w.condition || '–')}</dd><dt>Forecast time</dt><dd>${esc((w.model_time || '–').replace('T', ' '))}</dd>
      <dt>Updated</dt><dd>${ago(s.weather_age_s)}</dd><dt>Source</dt><dd>Open-Meteo</dd></dl>`;
  } else if (cat === 'system') {
    const diag = s.room_diagnostics || {}, h = s.health || {};
    const power = s.power || {};
    const services = diag.services || [];
    const checked = diag.checking ? 'Checking now.'
      : diag.state === 'unconfigured' ? 'Room health checks are unavailable on this panel.'
      : diag.age_s == null ? 'Not checked yet.'
      : `${diag.state === 'unavailable' ? 'The latest check failed. Last successful check' : 'Checked'} ${diagnosticsAge(diag.age_s)}.`;
    // Plain answer first (anyone), technical detail below (researchers), staff steps last.
    const st = status(), attention = services.filter((x) => x.state === 'missing').length;
    const fine = st.key === 'ready' && !attention && !powerWarn();
    const headline = fine ? 'Everything is working' : st.key === 'ready' ? (attention ? `${attention} room check${attention > 1 ? 's' : ''} need${attention > 1 ? '' : 's'} attention` : 'Panel power needs a look') : st.label;
    const next = fine ? 'The available checks show the lights, room services and this panel are responding.'
      : st.key !== 'ready' ? st.detail
      : attention ? 'Lighting still works. Room health below shows which check failed; tell the CSCMS Suite (CII 7015) if it stays.'
      : 'The touch panel reported low supply voltage since it last started. Lighting still works; tell the CSCMS Suite (CII 7015).';
    d = `<h2>System</h2>
      <section class="card stack summary ${fine ? '' : 'warn'}"><b class="headline">${esc(headline)}</b><p>${esc(next)}</p>
        <button class="btn quiet" data-sheet="status">What the status means</button></section>
      <section class="stack"><div class="row"><h3>Room health</h3><span class="spacer"></span><button class="btn quiet small-btn" ${disabled(diag.can_check && store.reachable && !store.pending)} data-cmd="refresh_status" data-label="Room health check">${diag.checking ? 'Checking…' : 'Check now'}</button></div>
        <p class="muted small">${checked}</p>
        ${services.length ? `<dl class="services">${services.map(({ name, state, text }) => {
          const missing = state === 'missing';
          return `<dt>${esc(name)}</dt><dd class="${missing ? 'warn-text' : ''}">${esc(text ?? (missing ? 'Needs attention' : state === 'listed' ? 'OK' : '–'))}</dd>`;
        }).join('')}</dl>` : ''}
        <p class="muted small">To restart the lights or the room services, use the touch panel: Settings → System.</p></section>
      <section class="stack"><h3>This panel</h3><dl class="facts2">
        <dt>Power supply</dt><dd class="${powerWarn() ? 'warn-text' : ''}">${esc(h.power || '–')}</dd>
        <dt>Processor</dt><dd>${h.temperature == null ? '–' : Math.round(h.temperature) + ' °C'}</dd>
        <dt>Memory free</dt><dd>${h.ram_available == null ? '–' : `${h.ram_available} of ${h.ram_total} MB`}</dd>
        <dt>Disk free</dt><dd>${h.disk_available == null ? '–' : h.disk_available.toFixed(1) + ' GB'}</dd>
        <dt>Running for</dt><dd>${h.uptime == null ? '–' : h.uptime.toFixed(1) + ' days'}</dd></dl>
        <div class="row wrap"><button class="btn quiet" ${disabled(power.available && power.actions?.reboot && store.reachable && !busy())} data-sheet="reboot">Restart panel</button>
        <span class="muted small">Use the touch panel to shut it down. ${esc(power.phase !== 'ready' ? power.message || '' : '')}</span></div></section>
      <section class="stack"><h3>For staff: maintenance steps</h3><p class="muted small">Reference commands to read or copy. Run them only on the computer named in each step.</p>
        <div class="list">${(content().help || []).filter((x) => x.reference?.steps?.length).map((x) => `<a href="#settings/help/${encodeURIComponent(x.title)}">${icon('system')}<span class="t">${esc(x.title)}<small>${esc(x.reference.machine)} · ${x.reference.steps.length} step${x.reference.steps.length > 1 ? 's' : ''}</small></span>${icon('chevron-right', 'chev')}</a>`).join('')}</div></section>`;
  } else if (cat?.startsWith('help/')) {
    const topic = (content().help || []).find((x) => x.title === decodeURIComponent(cat.slice(5)));
    d = topic ? `<a class="link back-inline" href="#settings/system">‹ System</a><h2>${esc(topic.title)}</h2><p class="muted">${esc(topic.text)}</p>
      <p class="small">On: <b>${esc(topic.reference.machine)}</b> · ${esc(topic.reference.effect)}</p>
      ${topic.reference.steps.map((step, i) => `<section class="card stack"><h3>${i + 1}. ${esc(step.title)}</h3><p class="small">${esc(step.why)}</p>
        <pre><code>${esc(step.commands)}</code></pre><div class="row wrap"><button class="btn quiet small-btn" data-copy="${esc(step.commands)}">Copy</button><span class="muted small">Expect: ${esc(step.expect)}</span></div></section>`).join('')}
      ${topic.reference.documentation ? `<p><a class="link" href="${esc(topic.reference.documentation.url)}" target="_blank" rel="noopener">${esc(topic.reference.documentation.label)} ›</a></p>` : ''}` : '<p>Topic not found.</p>';
  } else if (cat === 'about') {
    d = `<h2>About</h2><dl class="facts2"><dt>Version</dt><dd>${esc(s.app_version || content().app_version || '–')}</dd><dt>Build</dt><dd>${esc(s.build_commit || '–')}</dd>
      <dt>Touch interface</dt><dd>Diyanko Bhowmik</dd><dt>Room Wi-Fi</dt><dd>${esc(s.network_name || 'SCR_AP')}</dd></dl>
      <p class="muted small">LESA Smart Conference Room. Icons adapted from Lucide. Original contributors are in the project's Git history.</p>`;
  } else {
    d = `<h2>Screen</h2>
      ${pref('idle', 'Screen saver', idleLabel(p.idle), 'Clock and weather after the panel is left alone')}
      ${pref('blinds_display', 'Blind buttons on Home', p.blinds_display === 'hidden' ? 'Hidden' : 'Shown')}
      ${blinds.connected ? pref('blinds_enabled', 'Blind movement', p.blinds_enabled ? 'Unlocked' : 'Locked', 'Locked keeps the blind buttons from moving anything') : '<p class="muted small">Blind movement can be unlocked once the blind controls are connected.</p>'}`;
  }
  // Phone: the list is its own page, so nothing in it is current.
  const open = device === 'phone' ? null : (cat || 'screen').startsWith('help/') ? 'system' : (cat || 'screen');
  const side = `<nav class="side${device === 'phone' ? ' list' : ''}" aria-label="Settings">${SETTINGS.map(([id, ic, label]) => `<a href="#settings/${id}" ${open === id ? 'aria-current="page"' : ''}>${icon(ic)}<span>${label}</span></a>`).join('')}</nav>`;
  if (device === 'phone') return cat ? `<div class="detail">${d}</div>` : side;
  return `<div class="split">${side}<div class="detail">${d}</div></div>`;
}

// ---------- Sheets ----------
export function sheet(name, powerAcknowledged = false) {
  const s = S();
  if (name === 'status') {
    const st = status();
    const recovery = s.lighting_recovery || {};
    const canCheck = store.reachable && recovery.can_check && !store.pending;
    return `<h2>Room connection</h2><p class="row"><span class="dot ${st.key}"></span><b>${esc(st.label)}</b></p><p>${esc(st.detail)}</p>
      ${store.reachable && s.available && s.mode !== 'original' && L().problem ? `<p class="warn-text">${esc(L().problem)}</p>` : ''}
      <dl class="facts2"><dt>Lights</dt><dd>${esc(lightsNow())}</dd><dt>Last confirmed</dt><dd>${ago(L().confirmed_age_s)}</dd>
      <dt>Blinds</dt><dd>${esc(s.blinds?.reason || '–')}</dd><dt>Programme</dt><dd>${esc(L().programme ? L().programme + ' requested' : 'None requested')}</dd></dl>
      <button class="btn" ${disabled(canCheck)} data-cmd="check_connection" data-label="Connection check">${icon('system')}Check connection</button>
      <p class="muted small">${recovery.write_blocked && canCheck ? 'This stops Sun/Circ and keeps the current light levels while it checks them.' : 'This checks the current light settings without changing them.'}</p>
      ${s.mode === 'original' ? '<button class="btn quiet" data-cmd="home" data-label="Return panel to Home">Return the touch panel to Home</button>' : ''}`;
  }
  if (name === 'reboot') {
    return `<h2>Restart this Pi?</h2><p>This interrupts the touch panel and website. The room computer and its recorders are separate. Stop any recording or experiment first.</p>
      <p>The website reconnects when the panel is back.</p>
      <p><label><input type="checkbox" data-power-acknowledgement ${powerAcknowledged ? 'checked' : ''}> I have stopped any recording or experiment</label></p>
      <button class="btn" ${disabled(powerAcknowledged && s.power?.available && s.power?.actions?.reboot && store.reachable && !busy())} data-cmd="power" data-operation="reboot" data-label="Restart panel">Restart panel</button>`;
  }
  const p = s.preferences || {};
  const choices = {
    idle: ['Screen saver', IDLE, p.idle],
    theme: ['Panel theme', [['auto', 'Automatic'], ['light', 'Light'], ['dark', 'Dark']], p.theme],
    clock: ['Time format', [['12', '12-hour'], ['24', '24-hour']], p.clock],
    temperature: ['Temperature', [['f', '°F'], ['c', '°C']], p.temperature],
    blinds_display: ['Blind buttons on Home', [['disabled', 'Shown'], ['hidden', 'Hidden']], p.blinds_display],
    blinds_enabled: ['Blind movement', [[false, 'Locked'], [true, 'Unlocked']], p.blinds_enabled],
  }[name];
  if (!choices) return '';
  const [title, options, current] = choices;
  return `<h2>${title}</h2><div class="list">${options.map(([value, label]) => `<button data-pref="${name}" data-value='${JSON.stringify(value)}' data-label="${esc(title)}: ${esc(label)}">
      <span class="t">${esc(label)}</span>${value === current ? '<b>Current</b>' : ''}</button>`).join('')}</div>
    <p class="muted small">Saved on the touch panel. Changing it never moves equipment.</p>`;
}
