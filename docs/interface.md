# Panel interfaces, version 1

## Optional browser gateway, version 1

`--control-socket` enables an absolute, mode-0600 Unix socket for the same-user gateway.
Send one UTF-8 JSON object per connection, newline terminated, at most 32,768 bytes including
the newline. Read one page with `{"op":"read","page":"<address>"}`; without `page` it is Home. Socket
threads only pass questions on: the Tk thread answers within two seconds or the reply says
`available: false`. Nothing is prepared while nobody asks.

Commands have exactly `id`, `session`, `action` and `arguments`. IDs match
`[a-zA-Z0-9-]{16,80}`. `session` is the panel run the page came from. The bridge queues up to 64
questions and commands, each with a two-second deadline. It retains 64 receipts in memory and
exposes the last 16 in every reply. An identical ID and payload reuses its receipt while
retained. A different payload with the same ID is refused.

| Command reply field | Meaning |
|---|---|
| `ok`, `code`, `detail` | Boolean, numeric status and user-facing text. |
| `id` | Command ID on a drained request's receipt. Early failures may omit it. |
| `202` | The owner accepted the action. Check readback for lighting confirmation. |
| `400`, `408` | Invalid input or full queue, or expiry before dispatch, respectively. |
| `409` | The panel restarted meanwhile, ID conflict or owner refusal. The HTTP relay also uses it for failure before sending. |
| `503` | Receipt unavailable or unexpected error. Treat the outcome as unknown. |

The HTTP relay exposes `GET /api/controller?page=<address>` (adds `csrf`)
and `POST /api/command` (same envelope, bounded application/json). It enforces the allowlist,
exact Host, matching Origin when supplied on reads, and mandatory matching Origin and
`X-SCR-Token` on commands. The allowlist grants access to all clients in the subnet.
A command whose reply was lost is looked up in the next receipts. If the panel answers eight seconds
later without one, it never arrived; if the panel stays silent, the page gives up after 20 seconds.
The browser never automatically resends a command.

### Controller snapshot

| Fields | Meaning |
|---|---|
| `available`, `receipts` | Added by the socket bridge. |
| `app_version`, `build_commit`, `session` | Version, build and panel run. |
| `page`, `busy` | The page on the panel, and whether a touch, a change or a handoff is under way. |
| `status` | One answer to how the room is: `label`, `tone` (`good`, `busy`, `warning`, `off`), `detail` and `go`, the page that helps. |
| `can` | One entry per command: `""` when it may be sent now, otherwise the reason not. `execute()` reads the same rules. |
| `lights` | For the deploy check and `tests/room.py`: `state`, `programme`, `power` and `scene` (null when the lights cannot be changed now), `confirmed_power`, `fixture_words`. |
| `twin` | The tour's live picture: `lights` (one colour per light, null when off, empty until read) and `live` (status line). |
| `pages` | The page that was asked for, as the list of blocks the touch panel draws (`app/panel_pages.py` names the kinds). A button carries its command (`do`, `args`), `why` it cannot run now, the question to `ask` first and `touch_only`. |

The private Wi-Fi key stays on the physical panel. What can be read while no panel answers (Help, Tour, staff
guides) is in `browser/room-content.json`.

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
| `fix` | `{confirmed: true}`. "Fix the lights": reads them, then restarts the light software and after that all room software, only while they do not all answer. It reads them again after each restart, stops when something else is changing them, and leaves a blind warning standing. |
| `check_connection` | `{}`. Reads current settings or runs the recovery path below. |
| `refresh_status` | `{}`. Asks the room computer for a new report, including during a held touch or lighting uncertainty. |
| `undo`, `home` | `{}`. Undo needs an earlier confirmed light; it lasts until the next change or a new connection. |
| `level` | `percent` (10–100). The present light at this brightness, same colour. |
| `warmth` | `kelvin` (2700–6500). Plain white of this warmth, as bright as the present light. |
| `restart` | `verb` = `restart-lights` or `restart-services`, `confirmed: true`. Same rules as the panel's buttons. |
| `setting` | `key` and `value` from the `SETTINGS` table. Any other pair is refused, and so is any change while a dialog is open on the panel. |
| `power` | `operation` = `reboot`, `confirmed: true`, `acknowledged: true` (recordings and experiments have stopped). Shutdown is only at the panel. Requires eligible OS policy, settled lighting, confirmed release, helper exit and durable saves before execution. |

Every command follows its entry in `can`. A light may be chosen while another is on its way: the newest one wins,
as on the panel. Other commands wait until nothing is under way. Manual lighting is available from ordinary Beta pages and while the cabinet is blank.
Legacy and uncertain ownership block manual lighting. Opening Legacy, power-cycling the lights, switching
outlets, restarting the room computer and
maintenance commands are outside the gateway vocabulary. Reference commands are display/copy text.

### Ownership and recovery

- Persist `normal`, `uncertain` or `legacy` and the `restart_pending` interlock. Legacy,
  restarts and blind movements wait for the note to be on the card, at most ten seconds; without it they do not
  start. Ordinary light commands stay in memory and never wait for the card. A record that cannot be read
  at start counts as `uncertain`: one check comes first.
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

One subprocess under the approved ROS environment. JSON lines carry
`request_id`, `action`, `arguments`, `sent_monotonic_s`. The unsolicited `initialized`
reply includes capabilities. The panel sends one request at a time, up to 4096 bytes. The helper lives as
long as its stdin: when the panel ends, however it ends, the system closes it, nothing more is sent and the
helper lets go of the lights. (systemd ends a panel that hangs for a minute.) Operations have a
30-second budget and individual ROS calls are capped at 12 seconds. These deadlines exclude
filesystem stalls. A failed or uncertain result ends the helper (a refused Sun/Circ request does not); the next one reads the lights first.

| Action | Arguments and result |
|---|---|
| `acquire` | `{}` → `ready`. Two matching scans establish baseline and power. Acquisition can report `ready` with `manual_blocked` if readings change. |
| `check` | `{}` → `checked` for matching scans. Checks adopt stable settings. During requested Sun/Circ the helper can check identities only (`stable: false`), leaving the earlier confirmed state and age. |
| `return_legacy` | `{}` → `ready`. Fresh helper with configured Status only. Stop Sun/Circ, then acquire stable current settings. |
| `cct`, `channels`, `gradient` | Same arguments as above → `completed` after drive-word readback. Gradient applies the fixed spatial pattern. |
| `programme` | `name` = `Sun`, `Circ`, `Stop` → `completed` on accepted fixed Status requests with a stable drive check after Stop. Start acknowledgement does not measure running status. |
| `blind` | `name` = `lift` (lift 100), `open` (tilt 50), `close` (tilt 100, then lift 0 after two seconds) → `completed` with `blind`. Requires matched service acknowledgement. Physical position is unmeasured. |
| `release` | `{}` → `released` with `preserved: true`; current settings are kept. |

Replies echo `request_id`. Result fields vary by action and include
`fixtures`, `baseline` (null for a custom mix), `power`, `scene`, `words` (uniform) and
`fixture_words` (pairs of `[x,y]` and drive-word arrays).
Capability fields are `capabilities`, `programme`, `blinds_connected`, `manual_blocked`,
`silent`. Failures use `state: "failed"` with `detail` and
`outcome_unknown`, and may include `stable`, `changing` (the values moved between two reads while every light kept answering), `status_offline` or `fixture`.

Reads expect ten fixture identities. Up to two empty drive replies are treated
as silent and listed in `silent` as `[x,y]` pairs. Gradient skips them. Timeouts, malformed
replies, changing membership or unstable readback block confirmation. With Status configured,
the helper attempts to stop Sun/Circ before a manual setter, then requires stable reads.
Connection refusal can allow those stable reads to qualify manual control or Legacy return.
An undelivered Sun/Circ start gives `status_offline: true, outcome_unknown: false`. Other
delivery errors can leave the outcome uncertain.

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
result blocks lights, blinds, Legacy and the weekly restart; a person may still start another
restart, and after a power cut the panel tries up to three times. `refused` lifts the interlock it set. The last setting is put back only with `power_cycled`. SSH disconnection does not cancel the room action.

## Panel journal

`--journal` creates a new mode-0600 JSONL file. Every event has `version: 1`, `event`,
`panel_run_id`, `sequence`, `boot_id` (nullable), `utc`, `elapsed_s`, `page`.

- Lifecycle and timing: `panel_opened`, `panel_closed`, `page_opened` (`render_ms`),
  `slow_ui_callback` (`callback`, `duration_ms`, `delay_ms`).
- Settings: `setting_changed` (`key`, `value`).
- Dispatch and results: `light_requested` (`request`), `light_result` (`result`), `browser_command`
  (`command_id`, `action`, `helper_request_id`), `room_action` (`verb`), `room_action_result`
  (`result`), `power_selected`, `power_requested` (both carry `operation`).
- Diagnostics: `browser_bridge_unavailable`, `lighting_recovery_error`, `ancillary_poll_error`.

A thread of its own writes the journal, in order. If it cannot be written, only the journal is lost. The helper receipts use `request`, `result`, `closed`, `restore_failed`
events with `epoch_s`, `pid` and `baseline` when established.

## Content export

Run `python app/export_room_content.py browser/room-content.json` after editing shared content.
It regenerates schema-1 JSON and `browser/tokens.css` from the panel sources. Tests check drift.
The export includes `version`, `app_version`, `icons`, `start` (the tab each page opens at),
`pages` (Help, Tour and staff guides, for when no panel answers) and `twin`. Icons are arrays of SVG
`tag`/`attributes` records. `twin` is the tour's room in metres (x along the room from the whiteboard wall,
y from the door wall, z up). `scenes` has one list per stop of `[role, points]`, painted in that order;
both front ends give each role its look. `places`, `sees` (per stop and floor cell, one character per
sensor) and `seen` answer a touch on the floor. It comes from `app/panel_twin.py` and `app/room_twin.json`, a Project-X
snapshot; positions are approximate and carry no live sensor data.
