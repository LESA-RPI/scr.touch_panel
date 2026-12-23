// The only code that talks to the panel. One command at a time, never resent.
export const store = {
  state: null, // last /api/controller snapshot
  content: null, // room-content.json (guide, icons, scenes, settings, tour)
  reachable: false,
  lastOk: 0,
  pending: null, // {id, action, label, session, sentAt, status: 'sending' | 'unknown'}
  notice: null, // {text, warn}
  address: 'home', // the page to ask the panel for
  spot: null, // the place someone touched in the tour, in metres
};
const listeners = new Set();
export const onChange = (fn) => listeners.add(fn);
const emit = () => listeners.forEach((fn) => {
  try { fn(); } catch (error) { console.error(error); } // a page that cannot be drawn must not stop the next answer
});

const LOST_MS = 8000; // the panel answers or drops a command within 5 s
const UNKNOWN_GIVE_UP_MS = 20000;

const get = async (url, ms, cache = 'no-store') => (await fetch(url, { cache, signal: AbortSignal.timeout(ms) })).json();

let fading;
export function notify(text, warn = false) {
  store.notice = text ? { text, warn } : null;
  clearTimeout(fading);
  if (text && !warn) fading = setTimeout(() => notify(null), 8000);
  emit();
}

let loading = false;
async function loadContent() {
  if (loading || store.content) return;
  loading = true;
  store.content = await get('/room-content.json', 20000, 'no-cache').catch(() => null);
  loading = false;
  emit();
}

// Asks for the open page, again and again. Only the newest question counts: a phone that wakes up, a page that
// was opened or a button that was pressed asks at once and does not wait for the answer before.
let newest = 0, next;
export async function poll() {
  const mine = ++newest, started = Date.now();
  clearTimeout(next);
  loadContent(); // again after a failed first try
  let value = null;
  try {
    value = await get(`/api/controller?page=${encodeURIComponent(store.address)}`, 4000);
  } catch { /* no answer */ }
  if (mine !== newest) return;
  if (value) {
    // The website restarted, so its files may be new too.
    if (store.state?.csrf && value.csrf !== store.state.csrf && !store.pending) location.reload();
    store.state = value;
    store.reachable = true;
    store.lastOk = Date.now();
  } else if (Date.now() - store.lastOk > 6000) store.reachable = false;
  settle(value || {}, started);
  next = setTimeout(poll, store.pending || value?.busy ? 500 : globalThis.document?.hidden ? 5000 : 1500);
  emit();
}

// What became of a command whose answer was lost. Never repeats it.
function settle(state, started) {
  const { pending } = store;
  if (pending?.status !== 'unknown') return;
  const receipt = (state.receipts || []).find((r) => r.id === pending.id);
  const done = (text) => { store.pending = null; if (text) notify(text, true); };
  if (receipt) done(receipt.ok ? '' : receipt.detail || 'The panel did not accept that.');
  else if (state.session && state.session !== pending.session) done('The panel restarted. Look at the lights before trying again.');
  else if (state.available && started - pending.sentAt > LOST_MS) done('That did not reach the panel. Nothing changed. Try again.');
  else if (Date.now() - pending.sentAt > UNKNOWN_GIVE_UP_MS) done("Couldn't confirm that change. Look at the lights before trying again.");
}

// Why a command cannot run now, or '' when it can: the panel's own answer, plus what only this page knows.
export function blocked(action) {
  const { state, pending } = store;
  if (!store.reachable || !state?.available) return 'The touch panel is not connected to this page.';
  if (pending?.status === 'unknown') return `Waiting to hear back about ${pending.label}.`;
  return state.can?.[action] ?? 'This is not available from the website.';
}

// One at a time, in the order pressed.
let before = Promise.resolve();
export const send = (action, args = {}, label = action) => (before = before.then(() => sendNow(action, args, label)));

async function sendNow(action, args, label) {
  const why = blocked(action);
  if (why) {
    notify(`Not sent. ${why}`, true);
    return false;
  }
  const { session, csrf } = store.state;
  const id = Array.from(crypto.getRandomValues(new Uint8Array(16)), (b) => b.toString(16).padStart(2, '0')).join('');
  store.pending = { id, label, session, sentAt: Date.now(), status: 'sending' };
  notify(null);
  const slow = setTimeout(() => { if (store.pending?.id === id) store.pending.slow = true; emit(); }, 400);
  let response, reply;
  try {
    response = await fetch('/api/command', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json', 'X-SCR-Token': csrf },
      body: JSON.stringify({ id, session, action, arguments: args }),
      signal: AbortSignal.timeout(6000),
    });
    reply = await response.json().catch(() => null);
  } catch { /* the reply was lost: the command may still have arrived */ }
  clearTimeout(slow);
  if (reply?.ok && response.status === 202) store.pending = null;
  else if (response && response.status !== 503 && (reply || response.status === 403)) {
    // Refused before running (busy panel, restarted website): nothing changed.
    store.pending = null;
    notify(reply?.detail || 'The website was restarted. Nothing changed. Try again.', true);
  } else store.pending.status = 'unknown';
  poll();
  return Boolean(reply?.ok);
}
