// The only code that talks to the panel. One command at a time, never resent.
export const store = {
  state: null, // last /api/controller snapshot
  content: null, // room-content.json (guide, icons, scenes, settings, tour)
  reachable: false,
  lastOk: 0,
  pending: null, // {id, action, label, session, sentAt, status: 'sending' | 'unknown'}
  awaiting: null, // {label, since}: accepted, waiting for the lights to confirm
  notice: null, // {text, warn}
  spot: null, // the place someone touched in the tour, in metres
};
const listeners = new Set();
export const onChange = (fn) => listeners.add(fn);
const emit = () => listeners.forEach((fn) => fn());

const UNKNOWN_GIVE_UP_MS = 20000; // the panel discards queued work after 2 s
const AWAIT_GIVE_UP_MS = 30000;
const INSTANT = ['setting', 'home', 'power', 'restart', 'refresh_status']; // done when accepted: no lights to wait for

const get = async (url, ms) => (await fetch(url, { cache: 'no-store', signal: AbortSignal.timeout(ms) })).json();

export function notify(text, warn = false) {
  store.notice = text ? { text, warn } : null;
  emit();
}

let loading = false;
async function loadContent() {
  if (loading || store.content) return;
  loading = true;
  store.content = await get('/room-content.json', 8000).catch(() => null);
  loading = false;
  emit();
}

let polling = false;
export async function poll() {
  if (polling) return;
  polling = true;
  loadContent(); // again after a failed first try
  const started = Date.now();
  try {
    const value = await get('/api/controller', 4000);
    // The website restarted, so its files may be new too.
    if (store.state?.csrf && value.csrf !== store.state.csrf && !store.pending) location.reload();
    store.state = value;
    store.reachable = true;
    store.lastOk = Date.now();
    settle(value, started);
  } catch {
    if (Date.now() - store.lastOk > 6000) store.reachable = false;
    settle({}, 0);
  }
  polling = false;
  emit();
}

// Resolve the last command from what the panel reports. Never repeats a command.
function settle(state, started) {
  const pending = store.pending;
  if (pending) {
    const receipt = (state.receipts || []).find((r) => r.id === pending.id);
    if (receipt) {
      store.pending = null;
      if (receipt.ok) startAwaiting(pending);
      else notify(receipt.detail || 'The panel did not accept that.', true);
    } else if (state.session && state.session !== pending.session) {
      store.pending = null;
      notify('The panel restarted. Check the current light settings before trying again.', true);
    } else if (pending.status === 'unknown' && Date.now() - pending.sentAt > UNKNOWN_GIVE_UP_MS) {
      store.pending = null;
      notify("Couldn't confirm that change. Use Check connection before trying again.", true);
    }
  }
  const awaiting = store.awaiting;
  if (awaiting) {
    // Only a reading asked for after the command can say that the lights are done with it.
    const settled = started >= awaiting.since && !state.busy && !['applying', 'connecting'].includes(state.lights?.state);
    if (settled || Date.now() - awaiting.since > AWAIT_GIVE_UP_MS) store.awaiting = null;
  }
}

function startAwaiting({ action, label }) {
  if (!INSTANT.includes(action)) store.awaiting = { label, since: Date.now() };
}

// Why a command cannot run now, or '' when it can: the panel's own answer, plus what only this page knows.
export function blocked(action) {
  const state = store.state;
  if (!store.reachable || !state?.available) return 'The touch panel is not connected to this page.';
  if (store.pending || (store.awaiting && !['refresh_status', 'check_connection'].includes(action))) {
    return 'Wait for the current request to finish.';
  }
  return state.can?.[action] ?? 'This is not available from the website.';
}

export async function send(action, args = {}, label = action) {
  const why = blocked(action);
  if (why) {
    notify(`Not sent. ${why}`, true);
    return false;
  }
  const { session, revision, csrf } = store.state;
  const id = Array.from(crypto.getRandomValues(new Uint8Array(16)), (b) => b.toString(16).padStart(2, '0')).join('');
  store.pending = { id, action, label, session, sentAt: Date.now(), status: 'sending' };
  store.notice = null;
  emit();
  let response, reply;
  try {
    response = await fetch('/api/command', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json', 'X-SCR-Token': csrf },
      body: JSON.stringify({ id, revision, action, arguments: args }),
      signal: AbortSignal.timeout(6000),
    });
    reply = await response.json().catch(() => null);
  } catch { /* the reply was lost: the command may still have arrived */ }
  if (reply?.ok && response.status === 202) {
    store.pending = null;
    startAwaiting({ action, label });
  } else if (response && response.status !== 503 && (reply || response.status === 403)) {
    // Refused before running (stale page, busy panel, restarted website): nothing changed.
    store.pending = null;
    notify(reply?.detail || 'The website was restarted. Nothing changed. Try again.', true);
  } else if (store.pending) store.pending.status = 'unknown';
  emit();
  poll();
  return Boolean(reply?.ok);
}
