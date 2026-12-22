"""Shared presentation/state and actions, always called on the panel's Tk thread."""

import collections
import preferences
from room_actions import WEBSITE_RESTARTS
from panel_version import VERSION, BUILD_COMMIT
from room_controls import BLIND_ACTIONS, BRIGHTNESS, PRESETS, PROGRAMMES, WARMTH, WHITE_LIGHT, dimmed, warmed


def blockers(panel, touch=False):
    """Why each kind of command cannot run now ("" means it can). Both front ends draw their buttons from
    this and check it again when pressed. A `touch` at the panel does not wait for itself or for its own dialog."""
    finger = "Someone is touching the panel. Try again in a moment." if panel.press_active and not touch else ""
    busy = "Wait for the current change to finish." if panel.light_busy() else finger
    # The next light may be chosen while one is on its way: apply() keeps the newest.
    lights = finger or panel.lights_blocker()
    dialog = "Someone is using a dialog on the touch panel." if panel.dialog_open() and not touch else ""
    blinds, power = panel.blind_state(), panel.power_snapshot()
    why = {
        "idle": busy,
        "lights": lights,
        "gradient": lights or ("" if panel.light_capabilities.get("gradient")
                               else "Gradient is not available right now."),
        "undo": lights or ("" if panel.undo_available() else "Nothing to undo."),
        "level": finger or panel.home_slider_blocker(dimmed(panel.asked_light(), 100)),
        "warmth": finger or panel.home_slider_blocker(warmed(panel.asked_light(), WARMTH["low"])),
        "restart": busy or dialog or panel.restart_lights_blocker() or "",
        "programme": busy or panel.programme_blocker("Sun"),
        "stop": busy or panel.programme_blocker("Stop"),
        "blinds": busy or ("" if blinds["available"] else "Blinds · " + blinds["reason"]),
        "setting": "" if touch else busy or dialog,
        "outlet": panel.outlet_blocker(),
        "check": "" if panel.recovery_snapshot(ignore_touch=touch)["can_check"] else busy or "The lights cannot be checked right now.",
        "reboot": busy or ("" if power["available"] and any(power["actions"].values())
                           else power["message"] or "Restarting the panel is not available."),
        # Room health is only read, so it may be checked while the panel is held.
        "health": ("" if panel.room_diagnostics()["can_check"]
                   else "Room health is unavailable or already being checked."),
    }
    why["fix"] = "The panel is already on it." if panel.fixing is not None else why["restart"] or why["check"]
    return why


def snapshot(panel, address="home"):
    """What the website needs to draw one page, the deploy check to choose its moment and tests/room.py to judge."""
    why = blockers(panel)
    trusted = not why["lights"]
    return {
        "app_version": VERSION,
        "build_commit": BUILD_COMMIT,
        "session": panel.run_id,
        "page": panel.page,
        "busy": bool(why["idle"]),
        "status": panel.room_status(),
        "can": {name: why[entry.needs] for name, entry in COMMANDS.items()},  # "" or the reason not
        # The room tour's live picture: the same colours and status line the panel draws.
        "twin": {"lights": panel.twin_colours(), "live": panel.twin_live()},
        "lights": {
            "state": panel.light_state,
            "programme": panel.programme,
            "power": panel.confirmed_power if trusted else None,
            "scene": panel.confirmed_scene if trusted else None,
            "confirmed_power": panel.confirmed_power,
            "fixture_words": panel.confirmed_fixture_words,
        },
        "pages": {address: panel.web_page(address)},
    }


def _whole(value, low, high):
    return type(value) is int and low <= value <= high


def _within(slider):
    return lambda a: _whole(a[slider["id"]], slider["low"], slider["high"])


def _one_of(key, values):
    return lambda a: type(a[key]) is type(values[0]) and a[key] in values


def _white(panel, a):
    panel.cct.set(a["cct"])  # show the choice at once, like a finger on the slider
    panel.intensity.set(a["intensity"])
    panel.apply("cct", immediate=True, **a)


def _channels(panel, a):
    for variable, value in zip(panel.channel_values, a["values"]):
        variable.set(value)
    panel.apply("channels", immediate=True, **a)


def _blind(panel, a):
    if not panel.blind_command(a["name"]):
        raise RuntimeError("Blind command was not accepted")


def _programme(panel, name):
    if not panel.programme_command(name):
        raise RuntimeError("Programme controls are unavailable. Check the panel.")


def _health(panel, a):
    if not panel.refresh_status():
        raise RuntimeError("Room health is unavailable or already being checked.")


CCT, LEVEL = [(item["low"], item["high"]) for item in WHITE_LIGHT]
# Every website command, once: its arguments, their allowed values, which blocker applies,
# and the same panel method the touch button calls. panel_control checks requests against
# this table and execute() runs them, so the two front ends cannot drift apart.
Command = collections.namedtuple("Command", "args valid needs run")
COMMANDS = {
    "refresh_status": Command((), None, "health", _health),
    "check_connection": Command((), None, "check", lambda p, a: p.check_connection(ignore_touch=True)),
    "fix": Command(("confirmed",), lambda a: a["confirmed"] is True, "fix", lambda p, a: p.fix_lights()),
    "on": Command((), None, "lights", lambda p, a: p.lights_on()),
    "off": Command((), None, "lights", lambda p, a: p.preset("Off")),
    "preset": Command(("name",), _one_of("name", tuple(PRESETS)), "lights", lambda p, a: p.preset(a["name"])),
    "cct": Command(("cct", "intensity"),
                   lambda a: _whole(a["cct"], *CCT) and _whole(a["intensity"], *LEVEL), "lights", _white),
    "channels": Command(("values",), lambda a: isinstance(a["values"], list) and len(a["values"]) == 8
                        and all(_whole(v, 0, 100) for v in a["values"]), "lights", _channels),
    "gradient": Command((), None, "gradient", lambda p, a: p.apply("gradient", immediate=True)),
    "undo": Command((), None, "undo", lambda p, a: p.undo_light_change()),
    "level": Command(("percent",), _within(BRIGHTNESS), "level", lambda p, a: p.set_level(a["percent"], True)),
    "warmth": Command(("kelvin",), _within(WARMTH), "warmth", lambda p, a: p.set_warmth(a["kelvin"], True)),
    "programme": Command(("name",), _one_of("name", tuple(item["id"] for item in PROGRAMMES)), "programme",
                         lambda p, a: _programme(p, a["name"])),
    "stop": Command((), None, "stop", lambda p, a: _programme(p, "Stop")),
    "blind": Command(("name",), _one_of("name", tuple(name for name, label in BLIND_ACTIONS)), "blinds", _blind),
    "home": Command((), None, "idle", lambda p, a: p.open_home()),
    "power": Command(("operation", "confirmed", "acknowledged"),
                     lambda a: a["operation"] == "reboot" and a["confirmed"] is True  # shut down only at the panel
                     and a["acknowledged"] is True, "reboot", lambda p, a: p.request_power(a["operation"], confirmed=True)),
    "outlet": Command(("name", "on", "confirmed"), lambda a: False, "outlet",  # only at the panel
                      lambda p, a: p.switch_outlet(a["name"], a["on"])),
    "restart": Command(("verb", "confirmed"), lambda a: a["verb"] in WEBSITE_RESTARTS and a["confirmed"] is True,
                       "restart", lambda p, a: p.confirm_restart_lights(a["verb"])),
    "setting": Command(("key", "value"), lambda a: preferences.valid(a["key"], a["value"]), "setting",
                       lambda p, a: p.choose(a["key"], a["value"])),
}


def execute(panel, request):
    action, args = request["action"], request["arguments"]
    entry = COMMANDS[action]
    why = blockers(panel)[entry.needs]
    if why:
        raise RuntimeError(why)
    if entry.needs in ("lights", "gradient", "undo", "level", "warmth") and panel.page == "saver":
        panel.return_from_idle()
    entry.run(panel, args)
    panel.emit(
        "browser_command",
        command_id=request["id"],
        action=action,
        helper_request_id=panel.pending.get("request_id") if panel.pending else None,
    )
    panel.activity(False)
    return {
        "ok": True,
        "code": 202,
        "detail": "Checking room health." if action == "refresh_status"
        else "Sent. Waiting for the room to confirm.",
    }
