# SCR room touch panel

Use the touch panel or the room website to control the LESA Smart Conference
Room. The panel opens in **Beta**. **Legacy** opens the original app as a fallback.
Find the version and build in **Settings → About**, and check the installed build
before maintenance.

## For room users

| Page | What you can do |
|---|---|
| Home | Turn the lights on or off, use the blinds when enabled, and see time and outdoor weather |
| Lights | Adjust white light, choose a scene, run a programme or mix the light colours |
| Guide | Take the room tour, find help with the controls or open the room website |
| Settings | Open Screen, Appearance, Date & weather, System or About |

**Lights on** applies **Fid**. To use the former On setting (3,500 K at level
1,000), choose **Lights → White light → Apply Warm white**. **Scenes** has Fid,
Sat, Dul and, when available, Gradient. **Programmes** has Sun, Circ and Stop
programmes when those controls are available. A programme can take time to
start after the room accepts the request. A manual light change stops it.
Sliders apply when you let go. The last confirmed settings show what the lights
reported and when. Actual brightness can vary.

The **Guide** includes a ceiling map based on a room layout. It shows reference
positions, so a sensor on the map may be offline. Opening pages and using the
map leaves equipment and recording as they are. The labelled scene buttons
change the room lights. The panel's Guide and About show how to join **SCR_AP**
and open the website by QR code. Ask the room host if you need the Wi-Fi key.
[LESA room guide](https://app.notion.com/p/f8f36eb121b04faeac3259d5ce380308)

**Settings → Screen** lets you show or hide the blind buttons on Home. Blind
movement starts locked and can be unlocked when the blind controls are
connected. Only the Home buttons move the blinds. The panel cannot see their
actual position. Screen also sets the screen saver to Off or after 1, 5 or 15
minutes. **Preview screen saver** shows the same clock and weather as idle mode.
The first touch wakes it to Home without activating a control. Idle waits during
Legacy, active touches, pending commands and uncertain lighting. **Blank
screen** leaves the backlight on. Hold still for two seconds to return.

**Settings → Appearance** changes how the panel looks. **Date & weather**
sets time format and temperature units, and shows the source and age of the
outdoor forecast. Preferences save display choices and blind permission.
Light settings and recording state are separate.

### Check the room or switch to Legacy

Open **Settings → System** on the touch panel. **Room** shows the lighting
status, **Check connection**, **Restart lights** and **Room health**. Each
health row shows the name and its latest result. **Check now** refreshes the
list. Room health covers the ceiling lights, room services, room computer
memory and power strip. These checks cannot confirm live sensor readings or
recording. **This panel** shows panel health and gives you **Restart panel**,
**Shut down** and **Open Legacy app**. **Help and maintenance steps** opens a
separate view with reference commands for staff to read or copy.

The header status opens connection help. **Ready** means the lighting controls
are available. If you see **Check needed**, use **Check connection** to see
what the lights are set to. Wait for Ready before trying another change.
Check connection leaves light levels as they are. **Website offline** means the site
cannot reach the panel. It reconnects automatically.

If a light is missing or Check connection does not help, use **Restart lights**
under **Settings → System** on the touch panel. Tap twice to confirm. If a
light is off the network, the power strip cycles the ceiling lights and the
room goes dark for about a minute. The panel checks the lights and restores the
last confirmed scene or setting. This action is only available on the touch panel.

Use **Settings → System → Open Legacy app** or the small **Legacy** item at the
bottom of the panel's left rail. Website lighting pauses while Legacy is open.
Choose **Home** to close Legacy. The panel stops Sun/Circ and checks
the lights before returning to Ready, keeping the current light levels. If
connection fails, use **Check connection** to try again or reopen Legacy.

## Try the panel without room hardware

Use Python 3.11 or newer with Tk. `python -m tkinter` checks Tk availability.
On Linux, install the distribution's Tk and virtual-environment packages if
needed. To try the release branch:

```sh
git clone --branch release/1.0 https://github.com/LESA-RPI/scr.touch_panel.git
cd scr.touch_panel
python3 -m venv .venv
. .venv/bin/activate
python -m pip install -r app/requirements.txt
python -B app/scr_touch_panel.py --windowed --duration 600 --theme light
```

On Windows, use `python` in place of `python3` and activate with
`.venv\Scripts\Activate.ps1`. This preview moves no room devices and starts no
recording. The cabinet layout is 1280 × 800. Other hardware needs its own font,
layout and touch checks. The browser client uses the same panel controller when
the optional trusted-network gateway is enabled.

## Install, operate or restore

| Need | Reference |
|---|---|
| Fresh Raspberry Pi OS installation | [Fresh setup](WORKFLOWS.md#fresh-raspberry-pi-os) |
| Enable connected lighting | [Ownership and connection checks](WORKFLOWS.md#before-connected-control) |
| Autostart, switch modes or roll back | [Startup](WORKFLOWS.md#startup-and-rollback) and [recovery](WORKFLOWS.md#switching-and-recovery) |
| Configure theme, font or weather | [Appearance and weather](WORKFLOWS.md#appearance-and-weather) |
| Rebuild after hardware or storage failure | [Backup and rebuild](WORKFLOWS.md#backup-and-rebuild) |
| Add an experiment or client | [Interface contracts](docs/interface.md) and [future surfaces](WORKFLOWS.md#additional-surfaces--agreed-direction) |
| Contribute code or documentation | [Contributor and agent guidance](AGENTS.md) |

The fresh Pi 3 deployment uses Raspberry Pi OS Legacy 32-bit Bookworm with
distribution Python 3.11, Tk 8.6 and Pillow 9.4. Desktop preview dependencies are
separate; do not install them over system packages. The touch panel defaults to
`/usr/bin/python3` and checks for Python 3.11+, Tk and Pillow before startup.
`SCR_PANEL_PYTHON` selects another supported interpreter. Legacy and the ROS
adapter retain their separate interpreter settings: the older Ubuntu installation
used Python 2.7, while the fresh setup explicitly selects Python 3 for each.

Legacy starts from [main.py](main.py); Beta starts from
[app/scr_touch_panel.py](app/scr_touch_panel.py). The installed
[launcher](app/start_panel.sh) reads private deployment settings and starts one
Beta. Beta starts Legacy only when requested, using a compatibility wrapper
that preserves the original source. Existing room ROS services and custom bindings are required for control;
a local ROS master on the panel is not required.

Git preserves source, not a complete system. Obtain private configuration and
custom client/recovery bundles from the room custodian. Check each archive's
manifest and read-error record: an incomplete image is not an exact restore.
Room servers, fixtures and HTTP demo services are separate dependencies.

## Validation and limits

Run `python -m pytest tests` with pytest installed. Tests cover contracts,
restoration, uncertain operations, preferences and idle guards. UI changes also
need target font, internal text-fit, touch and failure-state checks.

Earlier bounded Pi navigation, lighting and autostart trials are historical evidence;
qualify the current release against the installed configuration before use.
Prolonged reliability, physical blind motion and replacement hardware remain
acceptance checks. Service presence is not physical device health.

General panel code belongs here. Project-X owns its optional recorder integration.
The browser and touch interface share one command owner.
The website has the same four pages, with bottom navigation on phones and a
left rail on wider screens. Settings → System shows Room health and offers
Check now and Check connection.
The optional gateway permits controls from the configured trusted subnet; it has
no separate staff sign-in. Guide/help content, appearance roles and common actions
come from the panel. Browsing the website never wakes or switches the panel;
only its explicit buttons do.
Technical contracts remain available to maintainers and agents through the links
above. Private configuration, captures and incident history stay outside Git.

Touch interface: **Diyanko Bhowmik**, with Codex assistance. Original contributors remain in
Git history. The supplied LESA logo is retained unchanged.

Control and weather artwork is adapted from [Lucide](https://lucide.dev/). Its licence
and original notices are retained in [assets/icons/LICENSE](assets/icons/LICENSE).

The browser fallback [room-content.json](browser/room-content.json) is generated by
[export_room_content.py](app/export_room_content.py) from panel-owned help, guides,
control metadata and themes. It is not edited separately. After changing those
sources, run `python app/export_room_content.py browser/room-content.json`; CI
checks for drift. README owns the overview, WORKFLOWS owns procedures, and the
panel help is the concise on-screen guidance. Private screenshot/demo generators
stay outside the runtime and public source. Use a small representative preview for
everyday iteration; retain the full matrix for release qualification.
