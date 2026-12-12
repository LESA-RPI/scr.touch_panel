# Panel operation

The root `main.py` is the unchanged Legacy application; `app/` provides Beta and
its website bridge. Keep the installed original checkout, working directory and ROS
environment intact. README owns the user overview; this guide owns operating
procedures. `docs/interface.md` owns data and adapter contracts.

## Before connected control

1. Check power, free memory and storage on the panel.
2. Verify the native fixture server and its ten connections.
3. Verify that no recording, demo or other lighting controller owns the lights.
4. Source the already installed ROS workspace.
5. Set `SCR_PANEL_MASTER` to the approved remote `ROS_MASTER_URI`.
6. Run a bounded trial with a new private journal and `--live-lights`.

No automatic discovery or second fixture server is used. Do not launch old demo
scripts to qualify ownership. Stability reads and a Pi-local file lock cannot
prove global exclusivity; coordinate with the other room users.

```sh
# Deployment-specific ROS variables and approved master are set externally.
python -B app/scr_touch_panel.py --duration 600 --live-lights \
  --journal /tmp/scr-panel-connected-unique.jsonl
```

The bounded trial above requires two matching scans and one uniform Fid, Sat, Dul
or Off preset, because it restores that preset when finished. Arbitrary drive
words cannot be restored exactly by the existing integer-percent setter.
The installed persistent launcher uses `--keep-switcher`; its helper uses
`--keep-settings` instead. It accepts any stable ten-fixture snapshot, including
Gradient, and never restores lighting on navigation, shutdown or parent loss.

One Tk process owns display interaction. One helper owns Beta's ROS calls.
The helper checks all fixture words before each write and after its response.
It does not claim optical accuracy. The existing setter accepts integer
percentages, which cannot reproduce arbitrary fractional drive settings.

## Switching and recovery

The panel's left rail has **Home · Lights · Guide · Settings**. Home combines
Lights on/off with time and outdoor weather. Blind movement defaults to Locked
and requires the existing room blind controls to be connected. **Lights** groups
White light, Scenes, Programmes and Channels. All light controls share one latest
selection queue. Wait for confirmation before trying another change.

**Settings** opens Screen, Appearance, Date & weather, System and About. **System**
has two columns. **Room** shows the lighting status, Check connection, Restart
lights and Room health. **This panel** shows panel health with Restart panel,
Shut down and Open Legacy app. The small **Legacy** item at the bottom of the
panel rail opens the same fallback.

Scenes includes the original ten-fixture Gradient when the coordinate service is
available. Programmes exposes the original Sun/Circ requests through the existing
Status service when configured below. Start/Stop acceptance is not programme
running or completion confirmation. A manual lighting action first stops
Sun/Circ only when a programme may be running, then applies the setting and reads
it back. Opening Beta pages does not stop
programmes or send lighting setters. Blind commands use the same
helper, with service acknowledgements rather than measured physical positions.

In **Settings → System**, **Help and maintenance steps** opens a separate view.
It explains each reference command's computer, purpose and expected result. The
panel shows one step at a time. The website shows all steps, each with a Copy
button, and provides documentation links. These commands are references for staff.
Service-start commands use `cd ... && python ...` so a failed directory change
cannot launch the script from another directory.

**Settings → System → Open Legacy app** starts the unchanged original app
after the lighting helper has released control and exited. Beta owns its child
process group and shows a navigation strip above it. Website lighting pauses.
**Home** closes Legacy (TERM, up to
three seconds, then KILL if needed), waits for exit, then stops Sun/Circ and reads
all ten fixtures twice. Matching stable settings return to Ready without restoring
an old scene. A Legacy crash or window close uses the same path. Failed returns
leave Check connection available to retry this bounded check; Legacy can reopen.
The [interface contract](docs/interface.md#optional-browser-gateway-version-1) defines the handoff.

The helper has a ten-second parent lease and 30-second operation budget, with
individual service calls bounded to at most twelve seconds. Persistent control
releases without setters; bounded trials restore only while the last confirmed
drive state still matches. In everyday room control, lights changed
outside the panel are accepted as they are. A failed or lost result ends the helper;
the panel starts a new one that reads the lights before the next change and never
repeats the old command. Bounded trials still refuse writes and restoration after
an external change. Interrupted Legacy handoffs use the same Check connection path.
Receipts are in the private `.lights-*.jsonl` files.

Deadlines do not bound filesystem stalls.

Ownership checkpoints (Legacy handoffs) use one ordered
background writer; the UI stays responsive while saving and the handoff waits for
it. Everyday commands are kept in memory and are not saved per press.

Legacy is absent while Beta is in everyday use. A durable Legacy checkpoint and
private PID file let a restarted Beta identify and stop its previous Legacy child
before returning control through the same bounded check. Persisted uncertain or
interrupted-return states expose Check connection; failed checks can be retried.
The private journal records widget-update time as `render_ms` and rate-limited
callback delays over 200 ms; these are not physical touch latency.

An initializing helper is cancelled after 30 seconds without sending a lighting
command. The normal UI
waits for ownership release for Legacy, shutdown and power actions;
a process exit alone cannot confirm an in-flight
lighting result. A helper still initializing can be cancelled without a write.
`SIGKILL` or host power loss cannot guarantee bounded-trial restoration.

### When controls are unavailable

Press Check connection to stop Sun/Circ and confirm two matching all-ten stable
reads after an uncertain handoff. Success keeps current settings and restores
Ready; failure leaves the button available. Staff can inspect the deployed version,
current owner and private receipts if the connection remains unavailable.

If the panel says a light is not answering (for example "light 2,0"), the other
lights keep working. On the touch panel, open **Settings → System** and tap
**Restart lights** in the **Room** column. Read the blackout warning and choose
**Restart lights** in the confirmation dialog. If a light is off the network,
the ceiling lights go dark for about a minute while the power strip cycles.
Lighting, blinds, Legacy and another restart stay blocked until Check connection
succeeds. The panel checks automatically after the restart reports success or
partial success. If it reports an error or the panel restarts, press **Check
connection**. An automatic check can restore the last confirmed on setting
if the panel has accepted no newer light command. If the light
still does not answer, check its power and network cable. Room health shows rows
for the room services, lights answering, the light service, Sun/Circ and TV
display, room computer memory and the power strip.

Setting up room actions (done 2026-12-11): copy `room/room_action.py` to
`~/scr-panel-room/` on the room computer; on the panel, `ssh-keygen -t ed25519 -f
~/.ssh/scr_room_action -N ''` and pin the room computer's host key in
`~/.ssh/known_hosts`; on the room computer append the public key to
`~/.ssh/authorized_keys` prefixed with `command="/usr/bin/python
/home/<user>/scr-panel-room/room_action.py",no-port-forwarding,no-X11-forwarding,no-agent-forwarding,no-pty`;
set `SCR_ROOM_ACTION_HOST=<user>@<room computer>` in the panel's deployment.env.
Test with `ssh -i ~/.ssh/scr_room_action <user>@<room computer> status`.

`SCR_PANEL_POWER_WARNINGS=0` in deployment.env stops the panel reporting the Pi's
supply voltage (it shows "Not monitored"); use it only when a known dip is accepted.
Remove access by deleting that one authorized_keys line. Found on 2026-12-11: light 2,0 dropped off the network; before this change the panel then refused every
light change and Check connection could not clear it. The same pattern appears
on 26 and 31 Oct and 5 Nov.

Beyond Restart lights, do not restart ROS/Status by hand, delete ownership state or
retry an uncertain setter to clear a block without the researcher's yes. Record deployment/recovery results in the private `.local/README.md`.

Blank screen displays black pixels. A stationary two-second press returns to the
previous view; movement beyond 40 pixels cancels. The backlight remains powered.
The website keeps controlling the lights while the panel screen is blank.
Use qualified display-power control for experiments needing complete darkness.

## Appearance and weather

The launcher uses `~/.config/scr-panel/appearance.json` for theme, clock style,
weather temperature units, help tips and light/dark schedule. Set `SCR_PANEL_PREFERENCES` to change its
location. Saved appearance choices override CLI appearance defaults. Writes
are atomic and use one background worker with one pending snapshot. Invalid
files fall back to defaults and show a warning; they cannot start recordings
or restore light settings. Remove this private file to reset appearance.
A direct preview saves preferences only when `--preferences PATH` is supplied.
`blinds_enabled` is a strict boolean, defaults to false and is saved separately
from Home visibility. Changing this setting never sends a blind command.
Settings → Screen omits unlocking until the blind controls are connected.
Its permission controls update when connection state changes, including while the
page remains open. Unlocking changes permission only; explicit Home buttons move blinds.
Settings → Date & weather selects the time format and Celsius or Fahrenheit.
Old preference files default to Fahrenheit. Direct previews can use `--temperature-unit c` or `f`.
Switching units converts cached data; it does not fetch again or change room controls.
Screen settings save `idle_timeout` as 0, 60, 300 or 900 seconds, defaulting to
300 seconds. `blinds_display` defaults to `disabled`; `hidden` removes the blind section
from Home. This is a display choice only and cannot enable blind commands.
`--idle-timeout` selects the preview default. Idle reuses
the screen saver and its existing weather cache/cadence. The Preview screen saver
button opens this same view. Every wake opens Home so visitors
can find Lights on/off. The first wake touch is intercepted before button bindings;
controls need a subsequent touch. Legacy, blank screen, active touches,
pending/queued commands, restoration and uncertain lighting block idle entry.
Lighting failures leave idle automatically. Confirmation age uses monotonic time
from matching successful acquire/apply replies; failures never refresh it. It is
historical feedback, not continuous measurement. No preference saves light state.

The room website is reachable only on the approved room network. The room host
confirmed the visitor Wi-Fi name as **SCR_AP**. The panel's guide and About show
the network and website QR together. Other installations can set
`SCR_ROOM_NETWORK_NAME` in private `deployment.env`. Set
`SCR_ROOM_NETWORK_PASSWORD` there if the physical panel should display the access
key. The launcher exports these values to Beta; the key is omitted from browser
snapshots, generated content and event journals. Keep the file private and out of
Git. The website identifies the network and directs visitors to the room host.

Weather is optional. Set these private values in `deployment.env`:

```sh
SCR_WEATHER_LATITUDE=42.7284
SCR_WEATHER_LONGITUDE=-73.6918
SCR_WEATHER_NAME="Troy, NY"
```

These example coordinates represent the Troy city area, not the panel's exact
position. Other installations must choose their own location. Without both
coordinates, the screen saver shows weather as unconfigured. Direct previews accept
`--weather-latitude`, `--weather-longitude` and `--weather-name`.

The [Open-Meteo forecast API](https://open-meteo.com/en/docs) provides temperature,
feels-like temperature, today's high/low and maximum rain probability, condition,
sunrise and sunset in the panel timezone. The public endpoint needs
no API key for its free non-commercial use; review its terms for other uses.
Settings → Date & weather displays attribution and model time. Home keeps these
details out of the everyday view. The panel starts one weather helper at most
every 15 minutes while Home or the screen saver is open, bounds its response to 32 KiB and kills
the helper after eight seconds. Requests never use the Tk thread. A failed
refresh labels the last available data; data older than 30 minutes has an age
warning. Weather never drives lights, screen themes.

The weather helper and UI ship together: its JSON contains numeric temperatures,
optional feels-like/high/low/rain fields,
condition/code and dated sunrise, sunset and model timestamps. The UI validates
these fields before displaying them. Daylight progress is clamped before sunrise
and after sunset; it is hidden when the timestamps refer to another date.
After sunset, the card says night rather than calculating tomorrow from old data.
Cantarell is already installed on
the qualified Raspberry Pi OS image; other hosts may select another family with
`--font`. A requested font name alone does not establish what Tk rendered.

## Room guide and troubleshooting

**Guide** separates the room tour from help with the controls.
The tour uses static channel/ranging illustrations and a selectable ceiling
schematic. Its source snapshot is identified in `app/ceiling_map.json`; Project-X
owns the canonical geometry. Update that snapshot only from reviewed source
data, preserving its source date/hash and the distinction between mapped and
live devices. It omits unmapped wall sensors and unverified fixture positions.
Opening pages or changing map families starts no equipment or recording.
The lighting story's explicit scene buttons share the normal controller guards
and confirmation feedback. Safe page links keep the selected guide topic.
The slim Beta header has one lighting status chip. It reflects the existing
connection state with no extra network request. Choose it for connection help.
About shows the version and build.

**Settings → System** shows **Room health** directly in the Room column, with the
name and result of each check, their age and **Check now**. The service check uses
the existing bounded metadata worker and its 60-second automatic cadence. A
failed check retains the last successful observation and its original age. The
website shows the same rows and age from the panel snapshot. It offers Check now
and Check connection, and points to the touch panel for Restart lights. Standalone
diagnostics retain their own bounded probe. These checks never query a sensor or
start a room service.
TV/Status currently accepts pushed measurements without a verified read API.
Direct HVAC getters share an unlocked controller connection with the existing
HVAC client; use its passive feed for future readings, without another getter
poller. No indoor-temperature or host-health value is inferred from registration.
[app/panel_guides.py](app/panel_guides.py) owns the concise displayed guidance.
The room's installed `startROS.py` and `startStatus.py` were inspected on
2026-10-14: each destroys its existing named tmux session before rebuilding it.
The Status launcher starts its server before waiting and launching clients.
These launch paths were not executed or qualified as whole-system recovery.
Use them only from their installed directories after stopping experiments and
coordinating shared room ownership. Service autostart on the Ubuntu room computer
is unverified. A restart can interrupt controls and passive/acquisition consumers.
Keep the panel's own autostart separate from room-server maintenance.

Room computer memory (found 2026-11-30): ROS and Status run in one tmux 1.8
server. After 31 days it held about 7 GB (RAM plus swap) while its panes held
under 1 MB of text; it grows during busy output and does not shrink. On 26-27 Nov
the system ran out of memory and killed shells inside tmux, which stopped the
Status server, four Status clients and the ROS `cos` node. Restarting Status
alone does not free that memory. Suggested to the room owner, at a quiet time:
restart the room computer (or the tmux server) and run `startROS.sh` then
`startStatus.sh` as usual; plan that restart about every three weeks; optionally
give Status its own tmux server (`libtmux.Server(socket_name="status")` in
`startStatus.py`) so one session cannot take the other down. The panel keeps
on/off working while Status is down.

Done on 2026-11-30 at a quiet time: `tmux kill-server`, then, with `DISPLAY=:0`
so the Status screen reaches the TV, `bash -ic` running `python startROS.py` in
`~/catkin_ws/src/scr_control` (skipping the launcher's `catkin_make`), then
`python startStatus.py` in `~/scr.status_display`. Check one process per server,
port 5000 listening, and on, Sun, Stop, off from the panel. tmux fell from about
7 GB to 4 MB. COS stays offline while its sensor is in use for other work.

Checked 2026-12-11 (day 11 after that restart): tmux about 1.2 GB and the Status
server (`Status_v4.py`) about 1.8 GB, together about 3 GB of the computer's 8 GB.
Both grow by roughly 250 MB a day, so plan the restart about every two weeks,
not three, until the cause is fixed.

## Startup and rollback

The client does not install or change OS services. The deployment launcher
uses a private `~/.config/scr-panel/deployment.env` file:

```sh
SCR_CLASSIC_DIR=/absolute/path/to/installed/original
SCR_ROS_SETUP=/absolute/path/to/installed/workspace/devel/setup.bash
SCR_PANEL_MASTER=http://approved-room-master:11311
ROS_IP=panel-address
ROS_HOSTNAME=panel-hostname
DISPLAY=:0
SCR_START_DELAY=8
SCR_PANEL_PYTHON=/usr/bin/python3
# Optional: existing approved programme service; omit to hide Sun/Circ controls.
SCR_STATUS_URL=http://approved-status-service:5000
```

Use existing, verified deployment values. Keep this file mode 0600 and outside
Git. Beta requires Python 3.11+, Tk and Pillow; the launcher checks these before
sourcing ROS or starting Legacy. `SCR_PANEL_PYTHON` defaults to `/usr/bin/python3`.
`SCR_STATUS_URL` is the private base URL of the existing Status owner, not a new
service to install or restart. The launcher passes it as `--status-url` to Beta
and its helper. Direct launches can use the same option. Use an approved HTTP(S)
address without embedded credentials, query or fragment; keep real addresses out
of Git. Only the fixed original `sun`/`circ` Run/Kill requests are admitted.
Omitting it leaves programme controls unavailable while ordinary lighting remains
usable. Automatic return from Legacy also requires this existing programme service
to stop Sun/Circ; without it, lighting stays uncertain with Check connection available.
If the configured Status service is down (connection refused), on/off, scenes and
Legacy return still work when two reads show the lights steady; Sun/Circ show
"the room service is offline". Ask the room owner to restart Status.
Capability advertisement identifies configured services, not their health;
qualify request acceptance and stable readback before a live change.
Legacy and the light adapter use independent interpreter settings. The launcher
sources the installed ROS setup, sets the same original
environment, and passes `--classic-dir` / `--classic-python` to Beta.
The launcher starts only Beta; `SCR_START_MODE=original` asks Beta to open Legacy.
Its file lock prevents two switchers. Journals and logs stay under
`~/.cache/scr-panel`; retain them for investigation and manage their disk use.

Deploy each published commit to a separate release directory. Point a `current`
symlink to that release. An XDG user autostart entry runs:

```ini
[Desktop Entry]
Type=Application
Name=LESA room panel
Exec=/bin/bash /absolute/path/to/current/app/start_panel.sh
Terminal=false
```

The launcher uses `--keep-switcher --duration 0`. Legacy, Escape and window close
use the guarded original-application path described above. Signal shutdown stops
the switcher, its Legacy child and helper, leaving current light settings in place.

User autostart runs only after desktop login. Check the actual display manager
and session before enabling autologin; use that OS's supported configuration.
On older LightDM deployments, back up the configuration before adding a seat
drop-in with `autologin-user` and `autologin-user-timeout=0`. These settings do
not configure a different display manager. Autologin grants local desktop access.
Confirm the configured user/session and perform an authorized reboot test.

Rollback: send SIGTERM to the observed Beta PID and wait for its helper and
Legacy child to exit. If the original app is needed independently, launch its
wrapper with the configured classic interpreter and working directory only after
Beta and its helper have exited. Disable only the owned XDG autostart entry,
or repoint `current` to a tested release. Restore the exact previous LightDM
drop-in when undoing autologin; if none existed, remove only the added file.
Preserve the private deployment values and receipts. Do not overwrite legacy code.

Keep journals, host configuration, participant data and screenshots private.
Do not delete logs or disable services merely because they look unused.

Panel event logging uses one background thread and a bounded queue.
Close drains the writer asynchronously after lighting cleanup. Ordinary navigation
does not wait for SD-card fsync. Hardware-command recovery receipts remain synced
in the separate light helper.

Theme times use the panel process's configured timezone. Auto changes wait for
60 seconds without a touch. Settings use familiar
appearance, date/time, schedule and screen rows. Font defaults are launch
configuration; no separate settings service is needed.

## Reliable operation and maintenance

Coordinate with other room users before maintenance or power actions, including
recordings started on other computers. The website shares the panel's command
owner; it does not own ROS devices independently. Keep room-server maintenance
separate from restarting this Pi or its website.

Desktop autostart starts the panel after login, and the launcher lock rejects a
duplicate instance. This is not automatic recovery from a panel crash. The website's
separate user service restarts on failure after 15 seconds; a missing panel leaves
room controls unavailable. Before manually relaunching a crashed panel, inspect
its last receipt and verify the current owner. Do not repeat uncertain commands.

Restart and shut-down controls require explicit confirmation that the room is ready.
The trusted-network website can request a restart; shutdown is available only
on the physical panel. Both use the panel owner. Only
fixed OS actions authorized by [existing system policy](https://github.com/systemd/systemd/blob/v252/man/org.freedesktop.login1.xml) are eligible; the panel does
not install privilege rules or execute arbitrary commands. An authentication
challenge alone is insufficient for unattended execution. Existing narrowly
authorized noninteractive operator commands may supply an alternative. An unavailable
action requires the operator's normal desktop or administration workflow.

Before requesting OS power changes, finish lighting operations, confirm ownership release
and helper exit, and wait for saved preferences and the event journal to finish.
An uncertain lighting result or a persistence error blocks the action. Do not use forced
shutdown or a direct power cut as the normal procedure. An accepted restart is
not proof of a successful boot: check desktop autostart, one panel/controller,
website availability and the new release identity afterward.

Use a [suitable power supply and cable](https://www.raspberrypi.com/documentation/computers/raspberry-pi.html#power-supply)
and keep a verified backup off the Pi.
File and directory synchronization improves saved-preference durability, but
sudden power loss can still damage storage or interrupt an unconfirmed hardware
operation. After an outage, preserve receipts, establish a fresh baseline and
verify room state before controlling again. A real power-cycle and recovery test
requires an available operator and a maintenance window.

Keep SSH keys and the explicit trusted-network allowlist; do not expose room control
through public port forwarding. Review OS/security updates in planned maintenance
windows and recheck Python/Tk, startup, fonts and room connectivity afterward.
Enabled APT timers alone do not establish that security upgrades are installed;
[Debian's update guidance](https://wiki.debian.org/PeriodicUpdates) explains the
separate configuration. At startup the launcher keeps ten run directories and
rotates `original.log`, `switcher.log` and `launcher.log` at 5 MiB with one old copy.
Each helper receipt also rotates at 5 MiB with one old copy during operation.
Export any receipts needed for investigation before the next retention cleanup.

## Fresh Raspberry Pi OS

The fresh-install profile uses Raspberry Pi OS Legacy 32-bit (Bookworm) on Pi 3.
Both applications use distribution Python 3.11, Tk 8.6 and Pillow 9.4. The modern
preview requirements are a separate optional environment; do not replace system
packages with pip. The room server remains unchanged.

1. Flash the OS, configure the user, hostname and SSH key, and boot the desktop.
2. Check power, storage and connectivity. Let any OS installation finish first.
3. Install the small client dependency set; no local ROS master is required:

   ```sh
   sudo apt-get install --no-install-recommends python3-tk python3-pil.imagetk \
     python3-requests python3-rospy python3-genpy
   ```

4. Obtain the verified custom client bundle from the room custodian. It contains
   `scr_control` generated Python bindings and the existing lights/blinds clients.
   The recovery capture also retains their `.srv` definitions and original source.
   Do not rebuild the old workspace's Python 2 native components on the new OS.
5. Extract the bundle under `~/.local/share/scr-panel/ros-clients`. Add its
   `bindings`, `scripts/lights` and `scripts/blinds` directories to `PYTHONPATH`
   in a private `ros-client.env` shell file. The captured utility client needs
   `except rospy.ServiceException as e` for Python 3; service definitions stay unchanged.
6. Verify client imports, request/response serialization, and live service type/MD5
   agreement. Read `/get_lights` and `/get_sources` before enabling setters.
7. Deploy a published checkout and create the private deployment file described
   above. Use the approved room address and the panel's reachable address. Add:

   ```sh
   SCR_ROS_SETUP="$HOME/.config/scr-panel/ros-client.env"
   SCR_CLASSIC_PYTHON=/usr/bin/python3
   SCR_PANEL_PYTHON=/usr/bin/python3
   SCR_ADAPTER_PYTHON=/usr/bin/python3
   SCR_START_MODE=room
   ```

8. Start `app/start_panel.sh` from the desktop session. The compatibility entrypoint
   `app/run_original.py` supplies Tk/Pillow aliases without modifying original code.
9. Add the owned XDG autostart entry shown above. Bookworm's labwc desktop calls
   `lxsession-xdg-autostart`; existing desktop autologin must also be enabled.
10. Check Beta → Legacy → Beta without lighting changes, settings and dynamic lighting.
    Confirm one process of each application and test duplicate launcher rejection.
    An unattended reboot is a separate final acceptance check.

The light helper announces initialization before receiving its first request.
Slow imports therefore do not age a queued lighting command beyond its ten-second
freshness limit. Heartbeats and operation deadlines remain enforced.

This is a room-specific client migration, not a complete server installation.
The external ROS master, fixture server and legacy HTTP demo runner are separate
dependencies. Do not infer working demos or physical blind motion from UI startup.

## Additional surfaces — agreed direction

Tk owns connected commands. The optional browser gateway already provides the
shared controls, preferences and guidance on the configured trusted room network,
with responsive tablet, desktop and phone layouts. Navigation, units, feedback and
theme semantics are shared; screen geometry can differ. Finer access roles below
remain a proposed direction; the current website admits everyone on its configured
trusted subnet.

| Role | Intended access |
|---|---|
| Visitor | Room introduction and non-personal status; no device writes |
| Room user | Everyday lighting |
| Staff | Advanced controls and configuration |

Enforce roles in the backend, not only by hiding buttons. Do not expose personal
experiment metadata to visitors. These proposed roles do not secure the existing
legacy ROS services or change the original application's access policy.

Use one shared, documented command/state contract and one command owner. Multiple
clients may observe; independent browser ROS owners must not compete with Tk.
Reuse the existing adapter and confirmed-readback rules. Migrate ownership only
after qualifying the new transport and updating its consumers together. Report
requested, pending, confirmed and uncertain results with age; do not infer physical
brightness or sensor health from service presence. Connection loss must not cause
automatic command retries.

Prefer standard semantic HTML/CSS, large touch targets and visible keyboard focus.
Keep weather/help usable when room control is unavailable. Describe capabilities
as data; keep Project-X's recorder integration in its own
repository. The implemented version 1 gateway schema is in docs/interface.md.
Choose packages for that tested workflow; no framework or room-server upgrade is
required for the current client. README owns setup, WORKFLOWS owns operation,
and tests/adapter contracts provide the starting point for human and agent changes.

## Backup and rebuild

The Git repository preserves panel source. It does not preserve the installed
operating system, private configuration or the room's custom ROS workspace.
Keep private recovery archives outside Git, with capture dates, source identity,
scope, read errors, archive size and SHA-256. Verify the downloaded backup too.

Preserve these layers before changing a working deployment:

1. Original application and assets, beta release and launcher.
2. Custom catkin source and generated workspace, including service definitions,
   clients, launch files and fixture lookup data.
3. User startup/settings, private deployment environment, SSH configuration,
   LightDM configuration, networking and display/touch settings.
4. Boot files, partition layout/identifiers, kernel/modules and installed package
   versions. Old package lists alone do not guarantee old binaries remain available.
5. A full-device image with its read-error map, repair provenance and checksums.

A live archive captures files at different times. A live image of a writable root
is not a consistent clone. Preserve any warnings and unreadable ranges. For a
consistent new device image, use clean shutdown and offline read-only acquisition
after the essential files are secured. Repair a separate copy; preserve the source.
Do not overlay an incomplete runtime archive, even if its transfer hash matches.

The fastest legacy restore uses a verified system image on known-good replacement
media. Check written bytes before booting. Match the saved root/boot identifiers
to the chosen SD or USB medium. Keep the original card disconnected during the
replacement test. Restore the current private application/configuration layer
only after comparing it with the image's files and installed versions.

A fresh OS is a migration. The original UI uses Python 2/Tkinter, Pillow and
custom ROS 1 clients. Preserve their service definitions and wire MD5s before
porting. Rebuild generated bindings for the chosen interpreter; verify service
types and wire MD5s before enabling writes. The ROS master, native light/blind
servers and HTTP demo/status endpoints are external dependencies. A Pi image
does not back them up. Use the room's existing deployment owner and contracts.

Restore acceptance requires desktop login, touch alignment, one Beta panel
process and the retained separate original Legacy process, touch-only switching,
read-only service/status checks, and an
authorized light-control/restoration trial. Verify original blinds and HTTP demo
controls through their existing owners when the room permits those actions.
Confirm power/storage health before an unattended reboot test. Record untested
behavior explicitly.


## Trusted-network browser controls

The browser release must include the gateway and the panel must include its local
bridge. Set `SCR_CONTROL_SOCKET` in the private panel deployment file and
`SCR_WEB_CONTROL_SOCKET` in the browser service’s private EnvironmentFile to the
same absolute socket path under the panel user’s private cache. Both processes run
as that user. The launchers pass their explicit socket options; omitting them keeps
browser control disabled. The fixed bind address and trusted-client subnet still
determine who can access the site. No separate staff login is implemented.
With the control socket configured, browser startup needs no weather coordinates
or ROS master: weather and room diagnostics come from the panel snapshot.
Standalone observation can still use an optional `SCR_WEB_MASTER`.

Deploy and qualify both compatible releases. Keep the original application and
room servers running. Legacy waits for safe release and helper exit, then pauses
website controls. Preserve its receipts. Restart only the owned browser service after
selecting its release. Check controller availability and receipt handling with a
same-value display preference, not an actuator command. If the panel bridge is
unavailable, web controls disable while the panel and guide/help remain usable.

Common actions and their rejection rules are owned by
[the interface contract](docs/interface.md#optional-browser-gateway-version-1).
Changing a website page does not move room devices. Explicit Legacy/display
controls affect the cabinet. Ordinary Beta pages leave lighting available through
the other interface. The gateway
also relays Gradient, original programme requests and permitted whole-room blind
actions through the same owner; it does not add independent hardware drivers.
Individual fixture/window selectors remain unimplemented. Reference commands may be copied,
never executed.
