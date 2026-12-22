// The clock and the weather on Home: drawn here because the time is this device's to count.
import { esc, icon, ago, clockTime, roomTime, weatherIcon } from './ui.js';
import { S } from './blocks.js';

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
export function clock() {
  return `<div class="clock"><div class="time">${roomTime(S(), { hour: 'numeric', minute: '2-digit', hour12: S().preferences?.clock_format !== '24' })}</div>
    <div class="date">${roomTime(S(), { weekday: 'long', month: 'long', day: 'numeric' })}</div></div>`;
}
export function weather() {
  const w = S().weather;
  if (!w) return '<p class="muted">Weather is unavailable right now.</p>';
  const unit = S().preferences?.temperature_unit === 'c' ? '_c' : '_f';
  const t = (key) => (w[key + unit] == null ? '–' : `${Math.round(w[key + unit])}°`);
  const today = [['High', t('high')], ['Low', t('low')], ['Rain today', w.rain_chance == null ? '–' : `${Math.round(w.rain_chance)}%`]];
  return `<section class="stack" aria-label="Outdoor weather">
    <div class="label-row small"><span>Outdoors · ${esc(S().place)}</span><span>Updated ${ago(S().weather_age_s)}</span></div>
    <div class="wx">${icon(weatherIcon(w.daily_current ? w : { code: w.code }), 'wx-icon')}<span class="temp">${t('temperature')}</span>
      <div><div class="cond">${esc(w.condition || '')}</div><div class="muted small">Feels like ${t('feels_like')}</div></div></div>
    ${w.daily_current ? `<dl class="wx-facts">${today.map(([name, value]) => `<div><dt>${name}</dt><dd>${value}</dd></div>`).join('')}</dl>${daylight(w)}` : ''}</section>`;
}
