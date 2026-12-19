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

The HTTP relay exposes `GET /api/controller` (adds `csrf`), `GET /api/status` (observation)
and `POST /api/command` (same envelope, bounded application/json). It enforces the allowlist,
exact Host, matching Origin when supplied on reads, and mandatory matching Origin and
`X-SCR-Token` on commands. The allowlist grants access to all clients in the subnet.
A lost command waits for its receipt, a changed session or a 20-second timeout. Check current
state before continuing. The browser never automatically resends a command.

### Controller snapshot

| Fields | Meaning |
|---|---|
| `version`, `app_version`, `build_commit` | Schema 1, shared About version and build identifier. |
| `session`, `revision`, `mode`, `timezone` | Panel run ID, `session:control_sequence:view_generation`, current panel view and configured timezone. Legacy is `original`, blank screen is `black`, clock view is `visitor`. |
| `busy`, `can_control`, `can_programme` | Dispatch guards for pending/queued work, touch or handoff, ready lighting and programme availability. |
| `lights` | `capabilities` (`gradient`, `programmes` when advertised), `programme`, `programme_confirmed` (always false), `state`, guarded `power` and `scene` (null when control is unavailable), and input `cct`, `intensity`, `channels`. Historical readback uses `confirmed_power`, `fixture_words`, `recent`, `confirmed_age_s`. Feedback uses `message`, `problem`. |
| `twin` | The tour's live picture as the panel draws it: `lights` (one colour per light from confirmed readings, null when off, empty until read) and `live` (status line). |
| `lighting_recovery` | `status`, `title`, `detail`, `can_check`, `needs_staff`, `write_blocked`. Status is `normal`, `uncertain`, `legacy`, `writing`, `checking`, `returning`, `restarting` or `offline`. Storage errors require staff. |
| `preferences` | `theme`, `resolved_theme`, `clock`, `temperature`, `idle`, `tips`, `blinds_display`, `blinds_enabled`, `light_at`, `dark_at`. Schedule times are minutes since midnight. |
| `palette` | `bg`, `surface`, `ink`, `muted`, `control`, `border`, `accent`, `selected_ink`, `icon_colour`, `accent_pressed`, `pressed`, `good`, `warning`, `weather_warm`, `weather_cool`. |
| `blinds_enabled`, `blinds` | Saved permission, and readiness with `enabled`, `connected`, `available`, `detail`, `reason`. Home visibility is independent of permission. |
| `blinds.blocked` | Boolean. A blind result is unconfirmed and needs acknowledgement through Check connection. |
| `weather`, `weather_age_s` | Cached `temperature_f`, `temperature_c`, `condition`, `code`, `sunrise`, `sunset`, `model_time`. Optional `feels_like_f`, `high_f`, `low_f` have corresponding `_c` values. Optional `rain_chance` is today's maximum forecast probability, 0–100. Age is monotonic. |
| `weather.daily_current` | Boolean on cached weather. Daily details are current only for today's recent, successfully refreshed reading. |
| `health`, `room_status`, `room_diagnostics` | Pi cache (`ram_available`, `ram_total`, `load`, `disk_available`, `disk_used`, `temperature`, `uptime`, `power`, `power_warning`, `error` as available), room status text and `state`, `services`, `observed_at`, `age_s`, `checking`, `can_check`, `detail`. Rows have `name`, `state` (`listed` or `missing`) and optional `text`. Failed metadata probes keep the last good sample and age. |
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
| `programme` | `name` = `Sun`, `Circ`, `Stop`. Requires a qualified helper and capability. Stop can be available without lighting-ready state, subject to ownership and recovery guards. |
| `blind` | `name` = `lift`, `open`, `close`. Requires connected, unlocked and available blinds. |
| `check_connection` | `{}`. Requires `lighting_recovery.can_check`. Reads current settings or runs the recovery path below. |
| `refresh_status` | `{}`. Starts the ROS metadata probe when available, including during a held touch or lighting uncertainty. The physical panel's Check now also requests SSH `status` when its action slot is free. |
| `home`, `legacy`, `original_fallback`, `blank`, `clock_view` | `{}`. Legacy and its alias require a safe ownership handoff. |
| `theme`, `clock`, `temperature` | `value` = `light`/`dark`/`auto`, string `12`/`24`, or `c`/`f`, respectively. |
| `idle`, `blinds_display` | `value` = integer `0`/`60`/`300`/`900` seconds, or `hidden`/`disabled`, respectively. |
| `blinds_enabled`, `tips` | Boolean `value`. Unlocking grants permission only. |
| `schedule` | `which` = `light_at` or `dark_at`, integer `delta` = −60 or +60 minutes. |
| `power` | `operation` = `reboot` or `shutdown`, `confirmed: true`, `acknowledged: true` (recordings and experiments have stopped). The socket owner refuses shutdown. Requires eligible OS policy, settled lighting, confirmed release, helper exit and durable saves before execution. |

Except for `refresh_status`, a busy owner refuses dispatch. Manual lighting requires
`can_control` and is available from ordinary Beta pages and while the cabinet is blank.
Legacy and uncertain ownership block manual lighting. Status metadata covers registrations,
with no sensor or recording queries. Room-service restarts and maintenance commands are
outside the gateway vocabulary. Reference commands are display/copy text.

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
filesystem stalls. `--status-only` separately returns `version` and `services` (name/boolean
pairs) from the ROS graph, with no fixture reads.

| Action | Arguments and result |
|---|---|
| `acquire` | `{}` → `ready`. Two matching scans establish baseline and power. Persistent acquisition can report `ready` with `manual_blocked` if readings change. Bounded trials require an exactly restorable preset. |
| `check` | `{}` → `checked` for matching scans. Persistent checks adopt stable settings. During requested Sun/Circ the helper can check identities only (`stable: false`), leaving the earlier confirmed state and age. |
| `return_legacy` | `{}` → `ready`. Fresh persistent helper with configured Status only. Stop Sun/Circ, then acquire stable current settings. |
| `cct`, `channels`, `gradient` | Same arguments as above → `completed` after drive-word readback. Gradient applies the fixed spatial pattern. |
| `programme` | `name` = `Sun`, `Circ`, `Stop` → `completed` on accepted fixed Status requests with a stable drive check after Stop. Start acknowledgement does not measure running status. |
| `blind` (alias `blinds`) | `name` = `lift` (lift 100), `open` (tilt 50), `close` (tilt 100, then lift 0 after two seconds) → `completed` with `blind`. Requires a persistent helper and matched service acknowledgement. Physical position is unmeasured. |
| `release` | `{}` → `released`. Persistent release gives `preserved: true, restored: false`. Bounded release gives `restored: true` after exact cleanup or if no change was needed. |
| `heartbeat` | No request ID or response. Renews the parent lease. |

Replies echo `version` and `request_id`. Result fields vary by action and include
`fixtures`, `baseline` (null for a custom mix), `power`, `scene`, `words` (uniform) and
`fixture_words` (pairs of `[x,y]` and drive-word arrays). Checks can report `ownership_verified: false`.
Capability fields are `capabilities`, `programme`, `programme_confirmed`, `blinds_connected`, `manual_blocked`,
`observation_only`, `silent`. Failures use `state: "failed"` with `detail` and
`outcome_unknown`, and may include `stable`, `status_offline` or `fixture`.

Persistent reads expect ten fixture identities. Up to two empty drive replies are treated
as silent and listed in `silent` as `[x,y]` pairs. Gradient skips them. Timeouts, malformed
replies, changing membership or unstable readback block confirmation. With Status configured,
the helper attempts to stop Sun/Circ before a manual setter, then requires stable reads.
Connection refusal can allow those stable reads to qualify manual control or Legacy return.
An undelivered Sun/Circ start gives `status_offline: true, outcome_unknown: false`. Other
delivery errors can leave the outcome uncertain. Bounded trials refuse to overwrite external
changes. Read-only mode refuses acquire and setters. A version or lease mismatch is refused.

## Room actions

`room/room_action.py` accepts exactly `status`, `restart-lights`, `power-cycle-lights` or `restart-services` via `SSH_ORIGINAL_COMMAND`
(or argv for a local invocation). SSH uses a dedicated forced-command key. Output is JSONL.
Progress has `step` (`stopping`, `power`, `partial`, `starting`, `checking`) and `detail`.
The final object has `result`. The panel adds `verb` and synthesizes `failed` with `detail`
if SSH exits or times out without a result (30 s for status, 330 s for the light restarts, 480 s for
`restart-services`). If contact is lost early, the panel treats the action as running until that deadline.

| Verb and result | Payload and semantics |
|---|---|
| `status` → `status` | `lights_answering`, `lights_missing`, `light_service`, `ros_master`, `status_service`, `programme_running`, `memory` (`available_mb`, `total_mb`, `swap_used_mb`, `tmux_mb`, `status_mb`), `power` (`watts`, `outlets` with `Lights`, `TOF sensors`, `HVAC` booleans, or null power), `uptime_days`. Read-only. |
| `restart-lights` → `done` / `partial` | `lights_answering`, `power_cycled`, `detail`. Verify outlet first, stop with SIGINT, cycle only the Lights outlet if a fixture is off network, and start in the existing tmux pane. `done` requires ten answering lights and equal passes. |
| `power-cycle-lights` → like `restart-lights` | Always cycles the Lights outlet. |
| `restart-services` → `done` / `partial` / `refused` / `failed` | `detail`; `done` adds `memory`. Refuses while other room software or terminals are in use. Same lock, cooldown and Sun/Circ rules. |
| `restart-lights` → `refused` | `detail`. Concurrent restart, five-minute cooldown or running Sun/Circ. An unknown verb also returns `refused`. |
| Either → `failed` | `detail`. Restart failures may add `failed_phase`, `outlet_state` (`on`, `off`, `unknown`) and `service_running`. After preflight, recovery tries to restore power and starts service only after verifying power. |

The panel persists the restart interlock before SSH dispatch and attempts an automatic
Check connection after `done`, `partial` or `refused`. A lost or failed result requires a
check before another restart or device change. SSH disconnection does not cancel the room action.

## Panel journal

`--journal` creates a new mode-0600 JSONL file. Every event has `version: 1`, `event`,
`panel_run_id`, `sequence`, `boot_id` (nullable), `utc`, `elapsed_s`, `mode`, `recording: false`.

- Lifecycle and timing: `panel_opened`, `panel_closed`, `mode_changed` (`target`, `render_ms`),
  `slow_ui_callback` (`callback`, `duration_ms`, `delay_ms`).
- Preferences: `theme_selected`, `theme_schedule_changed`, `clock_format_selected`, `temperature_unit_selected`,
  `idle_timeout_selected`, `help_selected`, `blinds_display_selected`, `blinds_enabled_selected`.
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
The export includes `version`, `app_version`, `generated_from`, `icons`, `themes`, `weather_accents`,
`lighting_tabs`, `scenes`, `gradient`, `programmes`, `presets`, `previous_on`, `unavailable_lighting`,
`blinds_unavailable`, `blind_actions`, `network_name` (default), `channels`, `guide`,
`guide_sections`, `twin` and `help`. Icons are arrays of SVG `tag`/`attributes` records.

Help has `title`, `text`, `commands`, `command_tokens`, `reference`. The reference exposes
`machine`, `effect`, optional `documentation` (label/URL), and `steps` with `title`, `commands`,
`why`, `expect` and `command_tokens`. Copy uses exact command text. Help and tour navigation are passive; explicit light buttons use
normal dispatch. `twin` is the tour's room in metres (x along the room from the whiteboard wall,
y from the door wall, z up): `room`, `fixtures`, `tiles`, `furniture`, `air`, `vents`, sensor
positions `combo`/`irma`/`colour`, `kinects` (`at`, `corners` at head height), `plane`, `step`,
`shades`, `colours`, and `coverage` (per stop, one string per row, one digit per cell: sensors
seeing it, 3 meaning 3+). It comes from `app/panel_twin.py` and `app/room_twin.json`, a Project-X
snapshot; positions are approximate and carry no live sensor data.
