// The room tour: the panel's own scenes (app/panel_twin.py), drawn as SVG.
import { store } from './api.js';
import { esc, icon } from './ui.js';
import { S, content, button, link, links, tabs } from './blocks.js';

const K = 100; // drawing units per metre
const project = ([x, y, z]) => {
  const [dx, dy, dz] = content().twin.projection;
  return [K * (x + y * dx), -K * (y * dy + z * dz)];
};
const points = (list) => list.map((p) => project(p).map((v) => v.toFixed(1)).join(',')).join(' ');
const mark = (at, r, cls, fill) => {
  const [u, v] = project(at);
  return `<ellipse class="${cls}" cx="${u.toFixed(1)}" cy="${v.toFixed(1)}" rx="${r}" ry="${r * .8}" fill="${fill}"/>`;
};

// Where a touch on the picture lands on the floor, kept inside the room.
export function spotAt(u, v) {
  const { projection: [dx, dy], room: [length, width], step } = content().twin;
  const y = -v / K / dy, x = u / K - y * dx;
  return [Math.min(Math.max(x, 0), length - step), Math.min(Math.max(y, 0), width - step)];
}

function picture(focus) {
  const T = content().twin, live = (store.reachable && S().twin) || {};
  const lights = live.lights || [], layer = T.colours[focus], dim = focus && focus !== 'lights';
  const patches = (spots, colours, radius) => `<g clip-path="url(#floor)"><g transform="matrix(${K} 0 ${K * T.projection[0]} ${-K * T.projection[1]} 0 0)">${
    spots.map(([x, y], i) => (colours[i] ? `<circle cx="${x}" cy="${y}" r="${radius}" fill="url(#patch${colours[i].slice(1)})"/>` : '')).join('')}</g></g>`;
  let light = 0, out = '';
  for (const [role, shape] of T.scenes[focus || 'overview']) {
    const [kind, of] = role.split('-');
    if (role === 'pool') out += patches(shape, lights, 1.5);
    else if (role === 'glow') out += patches(shape, shape.map(() => T.colours.colour), .9);
    else if (role === 'light') out += `<polygon class="light ${dim ? 'dim' : ''}" points="${points(shape)}" fill="${lights[light++] || 'var(--control)'}"/>`;
    else if (kind.startsWith('seen')) out += `<polygon class="cell" points="${points(shape)}" fill="${layer}" fill-opacity="${T.shades[Number(kind.slice(4))]}"/>`;
    else if (kind === 'sensor') out += mark(shape[0], focus ? 7 : 5, 'sensor', T.colours[of]);
    else if (kind === 'device') {
      const [u, v] = project(shape[0]);
      out += `<rect class="device" x="${u - 11}" y="${v - 9}" width="22" height="18" fill="${T.colours[of]}"/>`;
    } else out += `<${T.lines.includes(role) ? 'polyline' : 'polygon'} class="${role}" points="${points(shape)}"/>`;
  }
  let sentence = '';
  if (T.watchers[focus]) {
    const [x, y] = store.spot || T.spot, head = [x, y, T.plane];
    const seen = [...(T.sees[focus][Math.floor(y / T.step)]?.[Math.floor(x / T.step)] || '')].map((c) => T.places[focus][c.charCodeAt(0) - 48]);
    out += mark([x, y, 0], 16, 'foot', 'none') + `<polyline class="person" points="${points([[x, y, 0], head])}"/>`
      + seen.map((at) => `<polyline class="sight" points="${points([at, head])}"/>${mark(at, 9, 'device', layer)}`).join('') + mark(head, 12, 'head', 'var(--ink)');
    const numbers = [seen.length, T.places[focus].length, T.watchers[focus]];
    sentence = T.seen.replace(/%[ds]/g, () => numbers.shift());
  }
  out += T.labels.map(([words, at]) => { const [u, v] = project(at); return `<text x="${u.toFixed(0)}" y="${(v + 8).toFixed(0)}">${esc(words)}</text>`; }).join('');
  const [length, width, height] = T.room, right = project([length, width, 0])[0], top = project([0, width, height])[1];
  const gradients = [...new Set([...lights, T.colours.colour])].filter(Boolean).map((c) =>
    `<radialGradient id="patch${c.slice(1)}"><stop offset="0" stop-color="${c}" stop-opacity=".6"/><stop offset="1" stop-color="${c}" stop-opacity="0"/></radialGradient>`).join('');
  const key = (fill, text, opacity = 1) => `<span class="key"><svg viewBox="0 0 1 1" aria-hidden="true"><rect width="1" height="1" fill="${fill}" fill-opacity="${opacity}"/></svg>${esc(text)}</span>`;
  const legend = T.watchers[focus] ? [[1, '1'], [2, '2'], [3, '3 or more sensors']].map(([n, text]) => key(layer, text, T.shades[n]))
    : focus === 'air' ? [key(layer, 'Air monitor'), key('var(--muted)', 'Fresh-air vent')]
    : !focus ? T.counts.map(([of, count, name]) => key(T.colours[of], `${count} ${name}`)) : [];
  return `<figure class="twin"><figcaption><span class="row"><span class="dot ${live.live ? 'good' : 'off'}"></span>${
    live.live ? `Live · ${esc(live.live)}` : store.reachable ? 'Waiting for a current reading' : 'Not connected to the panel'}</span><span class="legend">${legend.join('')}</span></figcaption>
    <svg viewBox="-12 ${(top - 12).toFixed(0)} ${(right + 24).toFixed(0)} ${(54 - top).toFixed(0)}" role="img" aria-label="The room in 3D" ${sentence ? 'data-spot' : ''}>
    <defs>${gradients}<clipPath id="floor"><polygon points="${points([[0, 0, 0], [length, 0, 0], [length, width, 0], [0, width, 0]])}"/></clipPath></defs>${out}</svg>
    <p class="sentence" aria-live="polite">${esc(sentence)}</p></figure>`;
}

// One page, like the panel: the live room, a tab for each stop, one short story.
export function tour(index) {
  const stops = (content().guide || []).map((topic, i) => [topic, i]).filter(([topic]) => topic.section === 'room');
  if (!stops.length) return '';
  const [topic, at] = stops.find(([, i]) => i === index) || stops[0];
  return `${picture(topic.twin)}${tabs(stops.map(([stop, i]) => [`#tour/${i}`, stop.chip]), `#tour/${at}`, 'Tour stops')}
    <article class="stack"><h2>${icon(topic.icon)}${esc(topic.title)}</h2><p>${esc(topic.text)}</p>
    ${topic.actions ? `<div class="row wrap">${button('on', 'Lights on (Fid)', { label: 'Lights on' })}${button('gradient', 'Show Gradient', { label: 'Gradient' })}</div>
      ${links([link('#lights/white', 'Go to Lights')])}` : ''}</article>`;
}
