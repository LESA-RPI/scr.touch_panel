# Panel interfaces, version 1

## Optional browser gateway, version 1

`--control-socket` enables an absolute, mode-0600 Unix socket for the same-user gateway.
Send one UTF-8 JSON object per connection, newline terminated, at most 32,768 bytes including
the newline. Read `{"op":"read"}` for a snapshot. `available` requires a snapshot younger than
two seconds. Socket threads serve cached state or enqueue, and the Tk thread owns dispatch.

Commands have exactly `id`, `revision`, `action` and `arguments`. IDs match
`[a-zA-Z0-9-]{16,80}`. `revision` is a 1–100 character string from the current snapshot.
The bridge queues up to eight commands with a two-second acceptance deadline. It retains 64
receipts in memory and exposes the last 16 in the snapshot. An identical ID and payload
reuses its receipt while retained. A different payload with the same ID is refused.

| Command reply field | Meaning |
|---|---|
| `ok`, `code`, `detail` | Boolean, numeric status and user-facing text. |
| `id` | Command ID on a drained request's receipt. Early failures may omit it. |
| `202` | The owner accepted the action. Check readback for lighting confirmation. |
| `400`, `408` | Invalid input or full queue, or expiry before dispatch, respectively. |
| `409` | Stale revision, ID conflict or owner refusal. The HTTP relay also uses it for failure before sending. |
| `503` | Receipt unavailable or unexpected error. Treat the outcome as unknown. |

The HTTP relay exposes `GET /api/controller` (adds `csrf`)
and `POST /api/command` (same envelope, bounded application/json). It enforces the allowlist,
exact Host, matching Origin when supplied on reads, and mandatory matching Origin and
`X-SCR-Token` on commands. The allowlist grants access to all clients in the subnet.
A lost command waits for its receipt, a changed session or a 20-second timeout. Check current
state before continuing. The browser never automatically resends a command.

### Controller snapshot

| Fields | Meaning |
|---|---|
| `version`, `app_version`, `build_commit` | Schema 1, shared About version and build identifier. |
| `session`, `revision`, `page`, `timezone` | Panel run ID, `session:control_sequence:view_generation`, the page on the panel and configured timezone. Pages are `home`, `lights`, `help`, `tour`, the settings pages `screen`, `appearance`, `clock`, `system`, `power`, `about`, then `saver`, `blank` and `legacy`. |
| `status` | One answer to how the room is, for the header and System: `key`, `label`, `icon`, `tone` (`good`, `busy`, `warning`, `off`) and `detail`. |
| `can` | One entry per controller command: `""` when it may be sent now, otherwise the reason not. `execute()` reads the same rules, so a button and the panel cannot disagree. |
| `busy` | A touch, a pending or queued change, or a handoff is under way. |
| `place` | Forecast area label. |
| `lights` | `capabilities` (`gradient`, `programmes` when advertised), `programme`, `level` (as Home shows it), `state`, guarded `power` and `scene` (null when the lights cannot be changed now), and input `cct`, `intensity`, `channels`. Historical readback uses `confirmed_power`, `fixture_words`, `recent`, `confirmed_age_s`. Feedback uses `message`, `problem`. |
| `twin` | The tour's live picture as the panel draws it: `lights` (one colour per light from confirmed readings, null when off, empty until read) and `live` (status line). |
| `preferences` | Every key of the `SETTINGS` table in `app/preferences.py` with its saved value, plus `resolved_theme`. |
| `pages` | Home, Lights (`lights/<tab>`) and the settings pages as lists of blocks, exactly as the touch panel draws them (`app/panel_pages.py` names the kinds). A button carries its command (`do`, `args`), `why` it cannot run now ("" when it can), the question to `ask` first and `touch_only`. `steps` holds the buttons beside help steps. |
| `blinds` | Readiness with `enabled` (saved permission, allowed by default), `connected`, `available`, `detail`, `reason`. |
| `blinds.blocked` | Boolean. A blind result is unconfirmed and needs acknowledgement through Check connection. |
| `weather`, `weather_age_s` | Cached `temperature_f`, `temperature_c`, `condition`, `code`, `sunrise`, `sunset`, `model_time`. Optional `feels_like_f`, `high_f`, `low_f` have corresponding `_c` values. Optional `rain_chance` is today's maximum forecast probability, 0–100. Age is monotonic. |
| `weather.daily_current` | Boolean on cached weather. Daily details are current only for today's recent, successfully refreshed reading. |
| `health`, `room_diagnostics` | Pi cache (`ram_available`, `ram_total`, `load`, `disk_available`, `disk_used`, `temperature`, `uptime`, `power`, `power_warning`, `error` as available) and the room computer's report: `state` (`available`, `unavailable`, `unconfigured`), `services`, `observed_at`, `age_s`, `checking`, `can_check`, `detail`. Rows have `name`, `state` (`listed` or `missing`) and optional `text`. After a failed check the only row says the room computer is not reachable; `age_s` stays that of the last good check. |
| `room_power` | The Power page: `now` and `computer` (text), `age_s`, `outlets` (`name`, `on`), and `charts` (`title`, `points` in watts with null where nothing was read, `hours_each`, `top`, `labels`, `summary`). |
| `climate`, `fault` | Two lines of Home, or empty: the air in the room, and what has been down for over 15 minutes and since when. |
| `power` | Pi OS power availability, with `available`, `actions` (`reboot`, `shutdown` booleans), `phase`, `message`. |
| `network_name` | Configured visitor Wi-Fi display name. The optional private key stays on the physical panel. |
| `available`, `receipts` | Added by the socket bridge. Treat unavailable state as stale. |

### Controller commands

| Action | Exact arguments and guards |
|---|---|
| `on`, `off` | `{}`. Apply Fid or Off. |
| `preset` | `name` = `Fid`, `Sat`, `Dul`, `Off`. |
| `cct` | Integers `cct` (1600–10000 K), `intensity` (0–1900). Warm white is 3500 K, level 1000. |
| `channels` | `values` is eight integer percentages (0–100) in Blue 1, Blue 2, Blue 3, Lime, Amber, Orange, Red 1, Red 2 order. |
| `gradient` | `{}`. Requires the Gradient capability. |
| `programme` | `name` = `Sun`, `Circ`. Requires the Status service and ready lights. |
| `stop` | `{}`. Stops Sun/Circ, also while the lights are not ready, subject to ownership and recovery guards. |
| `blind` | `name` = `lift`, `open`, `close`. Requires connected and allowed blinds. |
| `check_connection` | `{}`. Reads current settings or runs the recovery path below. |
| `refresh_status` | `{}`. Asks the room computer for a new report, including during a held touch or lighting uncertainty. |
| `undo`, `home` | `{}`. Undo needs an earlier confirmed light (`lights.undo`); it lasts until the next change or a new connection. |
| `dimmer`, `brighter` | `{}`. One 10% step of the present light, same colour. Needs a white light, scene or channel mix. |
| `restart` | `verb` = `restart-lights` or `restart-services`, `confirmed: true`. Same rules as the panel's buttons. |
| `setting` | `key` and `value` from the `SETTINGS` table. Any other pair is refused, and so is any change while a dialog is open on the panel. |
| `power` | `operation` = `reboot`, `confirmed: true`, `acknowledged: true` (recordings and experiments have stopped). Shutdown is only at the panel. Requires eligible OS policy, settled lighting, confirmed release, helper exit and durable saves before execution. |

Except for `refresh_status`, a busy owner refuses dispatch. Every command
follows its entry in `can`. Manual lighting is available from ordinary Beta pages and while the cabinet is blank.
Legacy and uncertain ownership block manual lighting. Opening Legacy, power-cycling the lights, switching
outlets, restarting the room computer and
maintenance commands are outside the gateway vocabulary. Reference commands are display/copy text.

### Ownership and recovery

- Persist `normal`, `uncertain` or `legacy` and the `restart_pending` interlock. Handoffs wait
  for the checkpoint. Ordinary writes stay in memory. Storage errors block control.
- Legacy starts the unchanged app via `app/run_original.py --classic-dir <dir>` in its own
  process group after preserving release and helper exit. Home or Legacy self-exit returns
  control to Beta only after Legacy exits. Home sends TERM, then KILL after up to three seconds.
  Startup identifies any surviving child by the private PID file, wrapper and exact classic
  directory before signalling it. Interrupted return stays uncertain.
- Normal Check connection checks or reacquires current lighting. An uncertain/Legacy handoff
  uses a fresh helper's `return_legacy` after Legacy exits. A restart-only interlock checks
  for stable readback before clearing. A failed check keeps writes blocked. An ordinary lost
  result ends the helper and a new acquisition reads first, without replay.

## Local light helper

One subprocess under the approved ROS environment. JSON lines carry `version: 1`,
`request_id`, `action`, `arguments`, `sent_monotonic_s`. The unsolicited `initialized`
reply includes capabilities. The same-host monotonic lease is ten seconds. One non-heartbeat
request may be pending, up to 4096 bytes per line and 8192 bytes buffered. Operations have a
30-second budget and individual ROS calls are capped at 12 seconds. These deadlines exclude
filesystem stalls.

| Action | Arguments and result |
|---|---|
| `acquire` | `{}` → `ready`. Two matching scans establish baseline and power. Acquisition can report `ready` with `manual_blocked` if readings change. |
| `check` | `{}` → `checked` for matching scans. Checks adopt stable settings. During requested Sun/Circ the helper can check identities only (`stable: false`), leaving the earlier confirmed state and age. |
| `return_legacy` | `{}` → `ready`. Fresh helper with configured Status only. Stop Sun/Circ, then acquire stable current settings. |
| `cct`, `channels`, `gradient` | Same arguments as above → `completed` after drive-word readback. Gradient applies the fixed spatial pattern. |
| `programme` | `name` = `Sun`, `Circ`, `Stop` → `completed` on accepted fixed Status requests with a stable drive check after Stop. Start acknowledgement does not measure running status. |
| `blind` | `name` = `lift` (lift 100), `open` (tilt 50), `close` (tilt 100, then lift 0 after two seconds) → `completed` with `blind`. Requires matched service acknowledgement. Physical position is unmeasured. |
| `release` | `{}` → `released` with `preserved: true`; current settings are kept. |
| `heartbeat` | No request ID or response. Renews the parent lease. |

Replies echo `version` and `request_id`. Result fields vary by action and include
`fixtures`, `baseline` (null for a custom mix), `power`, `scene`, `words` (uniform) and
`fixture_words` (pairs of `[x,y]` and drive-word arrays). Checks can report `ownership_verified: false`.
Capability fields are `capabilities`, `programme`, `programme_confirmed`, `blinds_connected`, `manual_blocked`,
`silent`. Failures use `state: "failed"` with `detail` and
`outcome_unknown`, and may include `stable`, `status_offline` or `fixture`.

Reads expect ten fixture identities. Up to two empty drive replies are treated
as silent and listed in `silent` as `[x,y]` pairs. Gradient skips them. Timeouts, malformed
replies, changing membership or unstable readback block confirmation. With Status configured,
the helper attempts to stop Sun/Circ before a manual setter, then requires stable reads.
Connection refusal can allow those stable reads to qualify manual control or Legacy return.
An undelivered Sun/Circ start gives `status_offline: true, outcome_unknown: false`. Other
delivery errors can leave the outcome uncertain. A version or lease mismatch is refused.

## Room actions

`room/room_action.py` accepts exactly the verbs below via `SSH_ORIGINAL_COMMAND`
(or argv for a local invocation). SSH uses a dedicated forced-command key. Output is JSONL.
Progress has `step` (`stopping`, `power`, `partial`, `starting`, `checking`) and `detail`.
The final object has `result`. The panel adds `verb` and synthesizes `failed` with `detail`
if SSH exits or times out without a result (30 s for status, 330 s for the light restarts, 480 s for
`restart-services`). If contact is lost early, the panel treats the action as running until that deadline.

| Verb and result | Payload and semantics |
|---|---|
| `status` → `status` | `lights_answering`, `lights_missing`, `light_service`, `ros_master`, `status_service`, `programme_running`, `memory` (`available_mb`, `total_mb`, `swap_used_mb`, `tmux_mb`, `status_mb`), `power` (`watts`, `outlets` with `Lights`, `TOF sensors`, `HVAC` booleans, or null power), `uptime_days`, `can_restart_computer`, `climate` (`temperatures_c`, `humidity`, `co2_ppm`: what the HVAC service last logged, at most ten minutes old). Read-only. |
| `restart-lights` → `done` / `partial` | `lights_answering`, `power_cycled`, `detail`. Verify outlet first, stop with SIGINT, cycle only the Lights outlet if a fixture is off network, and start in the existing tmux pane. `done` requires ten answering lights and equal passes. |
| `power-cycle-lights` → like `restart-lights` | Always cycles the Lights outlet. |
| `restart-services` → `done` / `partial` / `refused` / `failed` | `detail`; `done` adds `memory`. Refuses while other room software or terminals are in use. Same lock, cooldown and Sun/Circ rules. |
| `outlet-tof-on`, `outlet-tof-off`, `outlet-hvac-on`, `outlet-hvac-off` → `done` / `failed` / `refused` | `detail`. Switches that one outlet; `done` only once it reads back. No cooldown. |
| `restart-computer` → `done` / `refused` | `detail`. `done` means the reboot starts in 3 s. Same checks as `restart-services`; also refused without password-free `/sbin/reboot` and automatic desktop sign-in. The panel then waits up to 10 minutes and sends `restart-services` once the computer is back. |
| `restart-lights` → `refused` | `detail`. Concurrent restart, five-minute cooldown or running Sun/Circ. An unknown verb also returns `refused`. |
| Either → `failed` | `detail`. Restart failures may add `failed_phase`, `outlet_state` (`on`, `not confirmed on`, `unknown`) and `service_running`. After preflight, recovery switches the power on again for up to a minute and starts the service only once the outlet reads on; otherwise the button works again at once. |

The panel persists the restart interlock before SSH dispatch and attempts an automatic
Check connection after `done`, `partial` or `refused`. Until a check succeeds, a lost or failed
result blocks lights, blinds, Legacy and automatic restarts; a person may still start another
restart. `refused` lifts the interlock it set. The last setting is put back only with `power_cycled`. SSH disconnection does not cancel the room action.

## Panel journal

`--journal` creates a new mode-0600 JSONL file. Every event has `version: 1`, `event`,
`panel_run_id`, `sequence`, `boot_id` (nullable), `utc`, `elapsed_s`, `page`, `recording: false`.

- Lifecycle and timing: `panel_opened`, `panel_closed`, `page_opened` (`render_ms`),
  `slow_ui_callback` (`callback`, `duration_ms`, `delay_ms`).
- Settings: `setting_changed` (`key`, `value`).
- Dispatch and results: `light_requested` (`request`), `light_result` (`result`), `browser_command`
  (`command_id`, `action`, `helper_request_id`), `room_action` (`verb`), `room_action_result`
  (`result`), `power_selected`, `power_requested` (both carry `operation`).
- Diagnostics: `browser_bridge_unavailable`, `lighting_recovery_error`, `ancillary_poll_error`.

The journal uses an ordered, bounded background queue (128). Power requests and final close sync
to storage. The separate helper receipts use `request`, `result`, `closed`, `restore_failed`
events with `epoch_s`, `pid` and `baseline` when established.

## Content export

Run `python app/export_room_content.py browser/room-content.json` after editing shared content.
It regenerates schema-1 JSON and `browser/tokens.css` from the panel sources. Tests check drift.
The export includes `version`, `app_version`, `icons`, `network_name` (default), `settings_pages`, `guide`,
`guide_sections`, `twin` and `help`. Icons are arrays of SVG `tag`/`attributes` records.

Help has `title`, `text`, `commands`, `reference`. The reference exposes
`machine`, `effect`, optional `documentation` (label/URL), and `steps` with `title`, `commands`,
`why` and `expect`. Help and tour navigation are passive; explicit light buttons use
normal dispatch. `twin` is the tour's room in metres (x along the room from the whiteboard wall,
y from the door wall, z up). `scenes` has one list per stop of `[role, points]`, painted in that order;
both front ends give each role its look. `places`, `sees` (per stop and floor cell, one character per
sensor) and `seen` answer a touch on the floor. It comes from `app/panel_twin.py` and `app/room_twin.json`, a Project-X
snapshot; positions are approximate and carry no live sensor data.
