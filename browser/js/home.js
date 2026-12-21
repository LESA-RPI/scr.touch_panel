import { esc, icon, ago, clockTime, roomTime, weatherIcon } from './ui.js';
import { S, L, content, button, why, links, link, status, readback, health } from './blocks.js';

const minutes = (iso) => {
  const [h, m] = (iso || '').slice(11, 16).split(':').map(Number);
  return Number.isFinite(h) ? h * 60 + m : null;
};
function daylight({ sunrise, sunset }) {
  const rise = minutes(sunrise), set = minutes(sunset);
  if (rise == null || set == null) return '';
  const [h, m] = roomTime(S(), { hour: '2-digit', minute: '2-digit', hourCycle: 'h23' }).split(':').map(Number);
  const now = h * 60 + m;
  const span = (mins) => (mins >= 60 ? `${Math.floor(mins / 60)} h ${mins % 60} min` : `${mins} min`);
  const text = now < rise ? `Sunrise in ${span(rise - now)}` : now > set ? 'After sunset' : `Sunset in ${span(set - now)}`;
  const left = Math.min(100, Math.max(0, ((now - rise) / (set - rise)) * 100));
  return `<div class="daylight"><div class="daybar"><i data-left="${left.toFixed(1)}%"></i></div>
    <div class="label-row small"><span>Sunrise ${clockTime(S(), sunrise)}</span><b>${text}</b><span>Sunset ${clockTime(S(), sunset)}</span></div></div>`;
}
function weather() {
  const w = S().weather;
  if (!w) return '<section class="card"><p class="muted">Weather is unavailable right now.</p></section>';
  const unit = S().preferences?.temperature_unit === 'c' ? '_c' : '_f';
  const t = (key) => (w[key + unit] == null ? '–' : `${Math.round(w[key + unit])}°`);
  const today = [['High', t('high')], ['Low', t('low')], ['Rain today', w.rain_chance == null ? '–' : `${Math.round(w.rain_chance)}%`]];
  return `<section class="card" aria-label="Outdoor weather">
    <div class="label-row small"><span>Outdoors · ${esc(S().place)}</span><span>Updated ${ago(S().weather_age_s)}</span></div>
    <div class="wx">${icon(weatherIcon(w.daily_current ? w : { code: w.code }), 'wx-icon')}<span class="temp">${t('temperature')}</span>
      <div><div class="cond">${esc(w.condition || '')}</div><div class="muted small">Feels like ${t('feels_like')}</div></div></div>
    ${w.daily_current ? `<dl class="wx-facts">${today.map(([name, value]) => `<div><dt>${name}</dt><dd>${value}</dd></div>`).join('')}</dl>${daylight(w)}` : ''}</section>`;
}

function blinds() {
  const state = S().blinds || {};
  if (S().preferences?.home_blinds === false) return '';
  const moves = (content().blind_actions || []).map(([name, label]) => button('blind', esc(label), { args: { name }, label })).join('');
  return `<section class="stack"><h2>Blinds</h2><div class="blinds">${moves}</div>
    ${state.available ? "<p class=\"muted small\">Moves the whole room's blinds. The panel cannot see their actual position.</p>" : why('blind')}</section>`;
}

export function home() {
  const s = S(), room = health();
  return `<section class="home">
    <div class="stack">
      <h2>Lights</h2>
      <div class="pair">${button('on', 'Lights on', { cls: 'big', kind: 'lighting' })}${button('off', 'Lights off', { cls: 'big', kind: 'off' })}</div>
      <div class="pair level">${button('dimmer', 'Dimmer')}<output aria-label="Light level">${esc(L().level || '–')}</output>${button('brighter', 'Brighter')}</div>
      ${readback()}
      ${L().undo ? button('undo', 'Undo') : ''}
      ${links([link('#lights/white', 'More lighting controls', 'White light, scenes, programmes and channels')])}
      ${s.fault ? `<p class="warn-text">${esc(s.fault)}</p>` : ''}
      ${blinds()}
    </div>
    <aside class="stack">
      <div class="clock"><div class="time">${roomTime(s, { hour: 'numeric', minute: '2-digit', hour12: s.preferences?.clock_format !== '24' })}</div>
        <div class="date">${roomTime(s, { weekday: 'long', month: 'long', day: 'numeric' })}</div>
        ${s.climate ? `<div>${esc(s.climate)}</div>` : ''}</div>
      ${weather()}
    </aside>
    <div class="status-row">
      <button data-sheet="status"><span class="muted small">Lighting</span><b>${esc(status().label)}</b><span class="muted small">Confirmed ${ago(L().confirmed_age_s)}</span></button>
      <a href="#settings/system"><span class="muted small">Room health</span><b class="${room.missing ? 'warn-text' : ''}">${room.rooms}</b><span class="muted small">Checked ${ago(s.room_diagnostics?.age_s)}</span></a>
      <a href="#settings/system"><span class="muted small">Touch panel</span><b class="${room.power ? 'warn-text' : ''}">${room.power ? 'Power supply warning' : 'Healthy'}</b><span class="muted small">Power ${esc(s.health?.power || 'not checked')}</span></a></div>
  </section>`;
}
