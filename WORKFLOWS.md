# Panel operation

## Machines and ownership

- Keep one controller per device. Beta's Tk process owns the display and dispatches through one ROS helper.
  The website shares that owner. Preserve Legacy's installed checkout, working directory and ROS environment.
- The Ubuntu room PC owns ROS, the native ten-fixture server and Status (Sun/Circ and TV display).
  Keep room services separate from panel/website maintenance. Coordinate with other users and stop
  experiments and recordings, including on other computers, before interrupting shared work.
- Switch Raritan outlets only through `room/room_action.py`, using the panel's confirmed actions. It can switch
  the Lights (restarts only), TOF sensors and HVAC outlets. Any other room-service restart needs the researcher's yes.
- Treat Room health and ROS registration as diagnostics. Verify physical devices, sensor feeds and
  recording separately. Use the existing HVAC client's passive feed for future readings because
  its connection is shared and unlocked. TV/Status has no verified measurement read API.

### Before connected control

1. Check panel power, memory, storage, the native fixture server and its ten connections.
2. Confirm global ownership with room users. Check for recordings, demos and other controllers.
   Local locks and stable reads cannot establish exclusivity. Leave old demos and extra fixture servers stopped.
3. Source the installed ROS workspace and set the approved remote master. With authorization, start
   connected control with an unused private journal path.

   ```sh
   python -B app/scr_touch_panel.py --live-lights \
     --journal /tmp/scr-panel-connected-unique.jsonl
   ```

   Control starts after two matching scans. Uncertainty blocks further writes until checked.
   Release keeps the current settings.

## Deploy and rollback

1. Check **Settings → About** for the running version, and that nobody is using the room.
2. Run `python deploy.py HOST`, where HOST is the SSH name of the panel computer. It installs the committed
   version for the panel and the website together, never changes the lights, and goes back by itself if the new
   panel is not ready within 90 seconds. `--now` skips the two-minute quiet check; `--recover` does not ask the panel first: for one that is stuck.
3. Versions live in `~/scr-panel/releases`, the running one is `~/scr-panel/current`, and the last five are kept.
   The website runs from the same place: `~/scr-browser-status/current` is a link to `~/scr-panel/current`.
   To go back to an older version, check it out and deploy it again.
4. In an empty room, `python tests/room.py HOST --lights` presses every light control on the real panel and turns
   the lights off again. `python tests/room.py HOST "Tour > Combo" "Settings > Power"` brings back pictures in `room-pictures/`.
   `python tests/room.py HOST --fit` opens every page and lists text that is cut off on the real screen.
5. If `room/room_action.py` changed, copy it to the room computer too (see Room actions), keeping the old file.
6. Look at the website once, and update the private `.local/README.md`.

The panel runs as the user service `scr-panel.service` (`app/scr-panel.service`; `deploy.py` installs it). systemd
starts it again 15 seconds after a crash, or when it has not reported for a minute. The new panel reads the lights
and never repeats a command. The desktop starts the service at login with one entry in `~/.config/autostart`:

```ini
[Desktop Entry]
Type=Application
Name=LESA room panel
Exec=/usr/bin/systemctl --user start scr-panel.service
Terminal=false
```

`systemctl --user status scr-panel` shows how it is, `journalctl --user-unit scr-panel` what it said and when it was
started again, and `systemctl --user stop scr-panel` closes it until the next login or deploy.

Autologin grants local desktop access. Verify the display manager, user and session. Back up the LightDM
seat drop-in before adding `autologin-user` and `autologin-user-timeout=0`. To undo, restore the prior file
or remove only the added one. Use an authorized reboot test.

<a id="switching-and-recovery"></a>

## Daily recovery

- Use **Refresh** in Settings → System for read-only Room health and **Check connection** for current lighting. Wait for
  confirmation. If uncertain, block changes and retries until checked. A replacement helper reads first
  and never replays. A panel that crashed comes back by itself; what was uncertain before stays blocked until checked.
- "This panel's memory card cannot save": the lights still work, but restarts, Legacy and the blinds wait, because
  they need a note that survives a power cut. **Check connection** saves the lighting note again; a setting clears when one is saved again, the log when the panel restarts. Replace the card if it returns.
- Use **Restart lights** on the panel only after checking state and coordinating the potential blackout.
  Wait for the automatic check after `done` or `partial`. After failure, timeout or reboot, run
  **Check connection**. The durable interlock blocks lighting, blinds and Legacy until the check succeeds.
  If it does not, a person may use the next, stronger restart; the weekly restart waits. A `refused` restart
  changed nothing, so it blocks nothing. Only when the lights' power was switched does the panel put the
  last confirmed setting back, within two minutes and if no newer command was accepted. Check the fixture's power and network cable if it still fails.
- Use **Legacy** only after safe release. **Home** waits for Legacy to exit and checks current settings
  before resuming Beta. A failed return permits a fresh Check connection, or Legacy again when its entry
  guards permit. The handoff needs configured Status. If Status refuses a connection, stable fixture
  reads may still permit return and manual lighting. Sun/Circ remain unavailable. Ask the researcher
  before repairing ownership files or restoring Status. Verify uncertain results before retrying a setter.
- Use **Settings → System → Staff guides** for the [installed reference commands](app/help_reference.py).
  With the researcher's yes, stop experiments, coordinate ownership and use the installed working
  directories. The launchers replace their named tmux sessions. Use the installed environment and
  `DISPLAY=:0` for the TV. The commands below bypass a ROS rebuild.

  ```sh
  cd ~/catkin_ws/src/scr_control && bash -ic 'python startROS.py'
  cd ~/scr.status_display && DISPLAY=:0 bash -ic 'python startStatus.py'
  ```

  Coordinate memory-related maintenance with the researcher in a quiet window. Status restart alone
  leaves tmux memory allocated. Use `tmux kill-server` only with approval for every affected session.
  Verify one process per server, Status on port 5000, TV and feeds. Qualify live controls with room approval.
- For Pi restart or shutdown, coordinate with room users and explicitly confirm. Website power permits
  reboot only. Wait for confirmed ownership release, helper exit and saved preferences.
  Uncertainty or a lighting record that cannot be saved blocks execution. Use existing noninteractive permissions or the
  operator's normal desktop/admin workflow. Respect OS inhibitors and avoid forced shutdown or power cuts.
  Verify desktop autostart, one owner, website and build. After an outage preserve receipts and read a fresh
  baseline before operating. Test power-cycle recovery with an operator in a maintenance window.
- Keep journals, screenshots and host configuration private. Export needed receipts before retention
  cleanup. The launcher keeps ten run directories and rotates `original.log`
  at 5 MiB with one old copy. Helper `.lights-*.jsonl` receipts rotate at the same size.
  Keep logs and services during investigation. Blank screen leaves the backlight on;
  use qualified display-power control for complete darkness.

## Room actions

1. On the room PC, copy `room/room_action.py` into `~/scr-panel-room/`. Keep existing room dependencies and credentials there.
2. On the panel, run `ssh-keygen -t ed25519 -f ~/.ssh/scr_room_action -N ''`. Verify and pin the room PC's host key in `~/.ssh/known_hosts`.
3. Prefix the dedicated public key's `~/.ssh/authorized_keys` line on the room PC with these options. Use the installed account path and remove that line to revoke access.

   ```text
   command="/usr/bin/python /home/<user>/scr-panel-room/room_action.py",no-port-forwarding,no-X11-forwarding,no-agent-forwarding,no-pty
   ```

4. Set the room action host in the panel's deployment file. Test read-only access with
   `ssh -i ~/.ssh/scr_room_action <user>@<room-computer> status` (substitute the approved destination).

`status` reads lights, services, memory and power every five minutes, including after a failed poll.
`restart-lights`, `power-cycle-lights` and `restart-services` share one lock (`actions.lock`, closed on
exec so tmux never inherits it), refuse overlap and active Sun/Circ, and keep a five-minute cooldown.
`restart-lights` verifies the outlet first and cycles power only for a missing light; `power-cycle-lights`
always cycles it; `restart-services` restarts the room PC's light, blinds, sensor and Status software.
The panel runs `restart-services` itself once a week at 04:00 after two idle hours, once a night at most,
unless Weekly restart is Paused in Settings → Power. It also runs it when the room PC came up the same day with
no room software (a power cut): up to three times, 30 minutes apart, then a person has to look. The TV display and Sun/Circ need someone signed in there.
`restart-computer` stays off until an administrator of the room PC sets up both: a sudoers entry allowing
only `/sbin/reboot` without a password, and automatic desktop sign-in (Sun/Circ and the TV display draw there).
Power readings are kept for a week in `power-history.json` beside the panel's saved settings.
After SSH loss, an action can still run.
Observe first and use Check connection. [Reply contract](docs/interface.md#room-actions)

## Settings in deployment.env

Keep `~/.config/scr-panel/deployment.env` private, mode 0600 and outside Git. Use verified deployment values.

| Variable | Value |
|---|---|
| `SCR_CLASSIC_DIR` | Absolute path to the installed original checkout. |
| `SCR_ROS_SETUP` | Absolute path to the installed ROS setup or private `ros-client.env` on fresh Pi OS. |
| `SCR_PANEL_MASTER` | Approved remote ROS HTTP master URI. The launcher sets `ROS_MASTER_URI` from it. |
| `ROS_IP` | Panel address reachable from the ROS room network, when used. |
| `ROS_HOSTNAME` | Panel hostname reachable on that network, when used. |
| `DISPLAY` | Panel desktop display, defaults to `:0`. |
| `SCR_START_DELAY` | Startup wait in seconds, defaults to 8. |
| `SCR_PANEL_PYTHON` | Python 3.11+ with Tk and Pillow for the panel and its light helper, defaults to `/usr/bin/python3`. |
| `SCR_CLASSIC_PYTHON` | Legacy interpreter, defaults to `/usr/bin/python3`. |
| `SCR_STATUS_URL` | Existing approved HTTP(S) Status base URL, with no credentials, query or fragment. Enables Sun/Circ and Legacy return. Also available as `--status-url`. |
| `SCR_ROOM_ACTION_HOST` | Approved SSH destination for room actions as `user@host`. |
| `SCR_ROOM_ACTION_KEY` | Optional exported private key path. Defaults to `~/.ssh/scr_room_action`. |
| `SCR_PANEL_POWER_WARNINGS` | Set to `0` only if a known supply dip has been accepted. Panel reports Not monitored. |
| `SCR_ROOM_NETWORK_NAME` | Visitor Wi-Fi label, defaults to `SCR_AP`. |
| `SCR_ROOM_NETWORK_PASSWORD` | Optional physical-panel Wi-Fi display only. Keep out of browser state, exports and journals. |
| `SCR_WEATHER_LATITUDE` | Forecast latitude for the chosen area. Set with longitude. |
| `SCR_WEATHER_LONGITUDE` | Forecast longitude for the chosen area. Set with latitude. |
| `SCR_WEATHER_NAME` | Forecast area label, defaults to Local area. |
| `SCR_PANEL_PREFERENCES` | Private preferences file, defaults to `~/.config/scr-panel/appearance.json`. |
| `SCR_CONTROL_SOCKET` | Optional absolute controller socket path under the panel user's private cache. |

Choices made in Settings are saved in that file. Back up and remove it while stopped to reset.
A preview saves only with `--preferences PATH`. Weather is display-only.

## Fresh Raspberry Pi OS

1. Flash Raspberry Pi OS Legacy 32-bit Bookworm for Pi 3. Set the user, hostname and SSH key, boot the desktop
   and let OS setup finish. Check the power supply and cable, storage and connectivity.
2. Install only the fresh client dependencies using the distribution packages (Python 3.11, Tk 8.6, Pillow 9.4).

   ```sh
   sudo apt-get install --no-install-recommends python3-tk python3-pil.imagetk \
     python3-requests python3-rospy python3-genpy
   ```

3. Extract the custodian's verified custom bundle under `~/.local/share/scr-panel/ros-clients`. In private
   `ros-client.env`, export `PYTHONPATH` with `bindings`, `scripts/lights` and `scripts/blinds`. The captured
   utility client needs `except rospy.ServiceException as e` for Python 3. Preserve definitions and wire MD5s.
   Avoid rebuilding Python 2 native components or replacing system packages with pip.
4. Check imports, serialization and service types/MD5s. Read `/get_lights` and `/get_sources` before
   enabling setters. Use the existing remote ROS master, light/blind servers and HTTP services.
5. Use the X11 desktop, not Wayland: in `/etc/lightdm/lightdm.conf` set `user-session` and
   `autologin-session` to `LXDE-pi-x`, and turn screen blanking off (`raspi-config nonint do_blanking 1`).
   Tk draws through XWayland 20-50x slower on a Pi 3 (page switches 1-3 s instead of ~50 ms).
6. Deploy a published release and use the fresh settings above. Run `app/start_panel.sh` from the
   desktop. Add the XDG entry; the desktop session runs it after login.
7. Qualify Beta → Legacy → Beta with readback unchanged, settings, authorized dynamic lighting and
   duplicate-launch rejection. Confirm one active owner throughout. Test unattended reboot separately.

## Backup and rebuild

- Keep verified off-Pi archives outside Git. Preserve Legacy and Beta, launcher, private startup/settings
  and SSH, display/touch and network configuration, catkin sources and generated files, fixture lookup,
  service definitions, boot/partition IDs, kernel/modules and package versions. Capture image read errors,
  source/scope/date, repair provenance, size and SHA-256. Verify the downloaded copies.
- Secure essential files first. For a consistent device image, shut down cleanly and acquire it offline
  read-only. Preserve warnings, unreadable ranges and original media. Repair a copy. Never overlay an
  incomplete runtime archive, even with a matching transfer hash.
- Restore a verified image onto known-good media. Verify written bytes and saved root/boot IDs before
  booting, with the old card disconnected. Compare installed versions and files before restoring private
  configuration. For a fresh OS, use the client migration above and verify the external room services separately.
- Verify login, touch alignment, one owner, touch-only switching, read-only checks, and authorized
  light control and restoration. With the room's existing owners, check actual blind movement and demo
  services when authorized. Record untested behavior and check power/storage before an unattended reboot.
  Review OS updates in a maintenance window and recheck startup, Python/Tk, fonts and connectivity.

## Website gateway

Run compatible releases as the same user. In `~/.config/scr-browser-status/deployment.env`, set
`SCR_WEB_CONTROL_SOCKET` to the same absolute path, `SCR_WEB_BIND` to the verified interface and
`SCR_WEB_CLIENTS` to the trusted subnet. Optional: `SCR_WEB_PORT` (8768). Weather and diagnostics come
from the panel.
Everyone on the allowlist can control the room. Keep the subnet explicit and never forward the site publicly.
Restart only the owned website unit (`systemctl --user restart scr-browser-status.service`) after selecting
its release. It restarts on failure after 15 seconds. Check controller availability and receipts with a
same-value `setting`. With a missing bridge, web controls disable and guidance stays available.
See the [gateway contract](docs/interface.md#optional-browser-gateway-version-1).

## Desktop preview

On a development machine, check Tk with `python -m tkinter` and use a separate Python 3.11+ environment.

```sh
git clone --branch release/1.0 https://github.com/LESA-RPI/scr.touch_panel.git
cd scr.touch_panel
python3 -m venv .venv
. .venv/bin/activate
python -m pip install -r app/requirements.txt
python -B app/scr_touch_panel.py --windowed
```

Supply Tk and venv packages on Linux as needed. On Windows, use `python` and `.venv\Scripts\Activate.ps1`.

### Pretend room and checks

`python app/fake_room.py` runs the real panel and light helper against ten simulated lights, blinds and
a room computer with canned replies, so every button works without the room. `--silent 2` takes two
lights off the network to try the recovery screens. It needs Linux (a Linux desktop or WSL with
`python3-tk`); the tests use the same `FakeRoom`.

`python check.py` runs every test, several files at a time; `python check.py tests/test_tour.py` runs some. Two more checks use
the pretend room and need a display (or `xvfb-run -a`): `python check.py pictures` draws every page into
`panel-pictures/`, and `python check.py poke` taps at random while the light helper dies and lights drop
out, then expects the panel to recover by itself. A failed poke prints its seed; `python check.py poke 45
SEED` repeats it.

`python check.py website` opens every website page in Chrome (phone, tablet, desktop, light and dark, with
and without trouble), presses its main buttons against the panel's real rules and fails on a script error or
a page wider than its screen. It draws `website-pictures/` and needs Chrome and Node 22, on any system.

CI runs all four on every push. Each picture run lists the pages that changed in its summary, with before
and after pictures in the `panel-pictures` and `website-pictures` downloads.
