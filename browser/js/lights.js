import { esc, num } from './ui.js';
import { S, L, content, button, slider, tabs, readback, why } from './blocks.js';

const TABS = [['#lights/white', 'White light'], ['#lights/scenes', 'Scenes'], ['#lights/programmes', 'Programmes'], ['#lights/channels', 'Channels']];

function white() {
  const args = { cct: L().cct ?? 3500, intensity: L().intensity ?? 1000 };
  const warm = content().previous_on?.arguments;
  return `<div class="slider-pair">${(content().white_light || []).map((item) => `<div class="card">
      <span class="muted small">${esc(item.label)}</span>
      <div><span class="val" data-shows="${esc(item.label)}">${num(args[item.id])}</span> <span class="muted">${esc(item.unit)}</span></div>
      <div class="slider-row">${slider('cct', args, item.id, args[item.id], { ...item, unit: item.unit === 'K' ? ' K' : '', name: item.label })}</div>
      <p class="muted small">${num(item.low)} to ${num(item.high)}</p></div>`).join('')}</div>
    ${warm ? `<div class="row wrap">${button('cct', 'Apply Warm white', { args: warm, label: 'Warm white', cls: 'primary' })}
      <span class="muted small">${num(warm.cct)} K at light level ${num(warm.intensity)}. Sliders apply when you let go.</span></div>` : ''}`;
}

function scenes() {
  const c = content(), bars = (mix) => `<span class="mix">${mix.map((v, i) =>
    `<i data-h="${Math.max(4, v)}%" data-bg="${c.channels?.[i]?.colour}"></i>`).join('')}</span>`;
  const card = (scene, action, args) => button(action, `<span class="top"><span class="name">${esc(scene.label)}</span>
      <span class="small">${L().scene === scene.id ? 'Current' : ''}</span></span><span class="muted small">${esc(scene.detail)}</span>
      ${bars(c.presets?.[scene.id] || [70, 30, 10, 40, 60, 100, 50, 30])}`, { args, label: scene.label, cls: 'scene' });
  return `<div class="scenes">${(c.scenes || []).map((scene) => card(scene, 'preset', { name: scene.id })).join('')}
      ${c.gradient ? card(c.gradient, 'gradient', {}) : ''}</div>
    ${why('gradient')}<p class="muted small">Choose a scene to change the whole room. The bars show how much of each light colour the scene uses.</p>`;
}

function programmes() {
  const running = L().programme;
  return `<div class="programmes">${(content().programmes || []).map((p) => `<div class="card"><h3>${esc(p.label)}</h3>
      <p class="muted small">${esc(p.detail)}</p>${button('programme', `Start ${esc(p.label)}`, { args: { name: p.id }, cls: 'primary', kind: 'play' })}</div>`).join('')}</div>
    <div class="row wrap">${button('stop', 'Stop programmes', { kind: 'circle-slash' })}
      <span class="muted small">${running ? `${esc(running)} was requested. ` : ''}Changing the lights stops a running programme.</span></div>${why('programme')}`;
}

function channels() {
  const values = L().channels || Array(8).fill(0);
  return `<div class="card">${(content().channels || []).map(({ label, colour }, i) => `<div class="channel">
      <span class="row"><span class="swatch" data-bg="${colour}"></span>${esc(label)}</span>
      <span class="amount"><span data-shows="${esc(label)}">${values[i]}</span>%</span>
      <div class="slider-row">${slider('channels', { values }, i, values[i], { low: 0, high: 100, step: 1, nudge: 5, unit: '%', name: label })}</div></div>`).join('')}</div>
    <p class="muted small">Let go of a slider to apply it, or use − and + to adjust by 5%. Percentages show each colour's setting. Actual brightness can vary.</p>`;
}

export function lights(tab) {
  const body = { scenes, programmes, channels }[tab] || white;
  return `${tabs(TABS, TABS.find(([href]) => href.endsWith(tab))?.[0] || TABS[0][0], 'Lighting')}${body()}
    <div class="foot">${readback()}${L().undo ? button('undo', 'Undo') : ''}</div>`;
}
