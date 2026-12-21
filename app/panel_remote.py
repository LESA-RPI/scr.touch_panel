"""Shared presentation/state and actions, always called on the panel's Tk thread."""

import collections
import time
import preferences
from panel_version import VERSION, BUILD_COMMIT
from room_controls import BLIND_ACTIONS, PRESETS, ROOM_NETWORK_NAME


def snapshot(panel):
    busy = bool(panel.light_busy() or panel.press_active)
    lighting = bool(
        panel.args.live_lights
        and panel.light_state == "ready"
        and not panel.ownership_blocked()
        and not busy
        and panel.mode != "original"
    )
    return {
        "version": 1,
        "app_version": VERSION,
        "build_commit": BUILD_COMMIT,
        "network_name": ROOM_NETWORK_NAME,
        "power": panel.power_snapshot(),
        "session": panel.run_id,
        "timezone": panel.args.timezone,
        "revision": "%s:%s:%s" % (panel.run_id, panel.control_sequence, panel.view_generation),
        "mode": panel.mode,
        "busy": busy,
        "can_control": lighting,
        "lighting_recovery": panel.recovery_snapshot(),
        # The room tour's live picture: the same colours and status line the panel draws.
        "twin": {"lights": panel.twin_colours(),
                 "live": panel.twin_live()},
        "can_programme": panel.programme_available(),
        "lights": {
            "capabilities": panel.light_capabilities,
            "undo": panel.undo_available(),
            "programme": panel.programme,
            "state": panel.light_state,
            "power": panel.confirmed_power if lighting else None,
            "confirmed_power": panel.confirmed_power,
            "fixture_words": panel.confirmed_fixture_words,
            "scene": panel.confirmed_scene if lighting else None,
            "cct": panel.cct.get(),
            "intensity": panel.intensity.get(),
            "channels": [v.get() for v in panel.channel_values],
            "message": panel.light_message.replace(" input / level ", " · level "),
            "problem": panel.light_problem,
            "recent": panel.confirmed_light.replace(" input / level ", " · level "),
            "confirmed_age_s": (
                None
                if panel.confirmed_at is None
                else max(0, time.monotonic() - panel.confirmed_at)
            ),
        },
        "preferences": dict(panel.settings, resolved_theme=panel.theme),
        "weather": (dict(panel.weather_reading, daily_current=not panel.weather_is_earlier())
                    if panel.weather_reading else None),
        "weather_age_s": (
            None
            if not panel.weather_good
            else max(0, time.monotonic() - panel.weather_good)
        ),
        "health": panel.health_cache,
        "room_diagnostics": panel.room_diagnostics(),
        "blinds": panel.blind_state(),
    }


def _whole(value, low, high):
    return type(value) is int and low <= value <= high


def _one_of(key, values):
    return lambda a: type(a[key]) is type(values[0]) and a[key] in values


def _set_cct(panel, a, state):
    panel.cct.set(a["cct"])
    panel.intensity.set(a["intensity"])
    panel.apply("cct", immediate=True, **a)


def _set_channels(panel, a, state):
    for var, value in zip(panel.channel_values, a["values"]):
        var.set(value)
    panel.apply("channels", immediate=True, **a)


def _gradient(panel, a, state):
    if not state["lights"]["capabilities"].get("gradient"):
        raise RuntimeError("Gradient is unavailable from this controller.")
    panel.apply("gradient", immediate=True)


def _undo(panel, a, state):
    if not state["lights"]["undo"]:
        raise RuntimeError("Nothing to undo.")
    panel.undo_light_change()


def _programme(panel, a, state):
    if not panel.programme_command(a["name"]):
        raise RuntimeError("Programme controls are unavailable. Check the panel.")


def _blind(panel, a, state):
    if not state["blinds"]["available"]:
        raise RuntimeError("Blinds · " + state["blinds"]["detail"])
    if not panel.blind_command(a["name"]):
        raise RuntimeError("Blind command was not accepted")


def _power(panel, a, state):
    if a.get("acknowledged") is not True:
        raise ValueError("Confirm that you have stopped any recording or experiment.")
    if a["operation"] != "reboot":
        raise ValueError("Website power control permits reboot only. Shut down on the panel.")
    panel.request_power(a["operation"], confirmed=a["confirmed"])


# Every website command, once: its arguments, their allowed values, what it needs, and
# the same panel method the touch button calls. panel_control checks requests against
# this table and execute() runs them, so the two front ends cannot drift apart.
# needs: "any" (even while busy), "idle" (panel not busy), "lights" (not busy and lighting under the panel's control).
Command = collections.namedtuple("Command", "args valid needs run")
COMMANDS = {
    "refresh_status": Command((), None, "any", None),  # handled first: it may run while busy
    "check_connection": Command((), None, "idle", lambda p, a, s: p.check_connection()),
    "on": Command((), None, "lights", lambda p, a, s: p.lights_on()),
    "off": Command((), None, "lights", lambda p, a, s: p.preset("Off")),
    "preset": Command(("name",), _one_of("name", tuple(PRESETS)), "lights", lambda p, a, s: p.preset(a["name"])),
    "cct": Command(("cct", "intensity"),
                   lambda a: _whole(a["cct"], 1600, 10000) and _whole(a["intensity"], 0, 1900), "lights", _set_cct),
    "channels": Command(("values",), lambda a: isinstance(a["values"], list) and len(a["values"]) == 8
                        and all(_whole(v, 0, 100) for v in a["values"]), "lights", _set_channels),
    "gradient": Command((), None, "lights", _gradient),
    "undo": Command((), None, "lights", _undo),
    "programme": Command(("name",), _one_of("name", ("Sun", "Circ", "Stop")), "idle", _programme),
    "blind": Command(("name",), _one_of("name", tuple(name for name, label in BLIND_ACTIONS)), "idle", _blind),
    "home": Command((), None, "idle", lambda p, a, s: p.open_home()),
    "power": Command(("operation", "confirmed", "acknowledged"),
                     lambda a: a["operation"] in ("reboot", "shutdown") and a["confirmed"] is True
                     and a["acknowledged"] is True, "idle", _power),
    "setting": Command(("key", "value"), lambda a: preferences.valid(a["key"], a["value"]), "idle",
                       lambda p, a, s: p.choose(a["key"], a["value"])),
}


def execute(panel, request):
    action, args = request["action"], request["arguments"]
    entry = COMMANDS[action]
    state = snapshot(panel)
    if action == "refresh_status":
        if not panel.refresh_status():
            raise RuntimeError("Room health is unavailable or already being checked.")
        panel.activity()
        return {"ok": True, "code": 202,
                "detail": "Checking room health."}
    if state["busy"]:
        raise RuntimeError(
            "The panel is busy. Wait for the current touch or command to finish."
        )
    if entry.needs == "lights":
        if not state["can_control"]:
            raise RuntimeError(
                "Lighting is unavailable, uncertain or in Legacy. Check the panel."
            )
        if panel.idle_active:
            panel.return_from_idle()
    entry.run(panel, args, state)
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
        "detail": "Accepted by the panel. Lighting changes still need controller confirmation.",
    }
