"""Shared presentation/state and actions, always called on the panel's Tk thread."""

import collections
import time
from panel_version import VERSION, BUILD_COMMIT
from room_controls import BLIND_ACTIONS, PRESETS, ROOM_NETWORK_NAME


def snapshot(panel):
    busy = bool(
        panel.pending
        or panel.queued_intent
        or panel.release_target
        or panel.closing
        or getattr(panel, "legacy_stopping_at", None) is not None
        or panel.press_active
        or getattr(panel, "power_busy", lambda: False)()
    )
    lighting = bool(
        panel.args.live_lights
        and panel.light_state == "ready"
        and not getattr(panel, "ownership_blocked", lambda: False)()
        and not busy
        and panel.mode != "original"
    )
    return {
        "version": 1,
        "app_version": VERSION,
        "build_commit": BUILD_COMMIT,
        "network_name": ROOM_NETWORK_NAME,
        "power": getattr(panel, "power_snapshot", lambda: None)(),
        "session": panel.run_id,
        "timezone": panel.args.timezone,
        "revision": "%s:%s:%s" % (panel.run_id, panel.control_sequence, panel.view_generation),
        "mode": panel.mode,
        "busy": busy,
        "can_control": lighting,
        "lighting_recovery": getattr(panel, "recovery_snapshot", lambda: {})(),
        # The room tour's live picture: the same colours and status line the panel draws.
        "twin": {"lights": getattr(panel, "twin_colours", lambda: [])(),
                 "live": getattr(panel, "twin_live", lambda: "")()},
        "can_programme": getattr(panel, "programme_available", lambda: False)(),
        "lights": {
            "capabilities": getattr(panel, "light_capabilities", {}),
            "undo": bool(getattr(panel, "undo_available", lambda: False)()),
            "programme": getattr(panel, "programme", None),
            "programme_confirmed": False,
            "state": panel.light_state,
            "power": panel.confirmed_power if lighting else None,
            "confirmed_power": panel.confirmed_power,
            "fixture_words": getattr(panel, "confirmed_fixture_words", None),
            "scene": panel.confirmed_scene if lighting else None,
            "cct": panel.cct.get(),
            "intensity": panel.intensity.get(),
            "channels": [v.get() for v in panel.channel_values],
            "message": panel.light_message.replace(" input / level ", " · level "),
            "problem": getattr(panel, "light_problem", ""),
            "recent": panel.confirmed_light.replace(" input / level ", " · level "),
            "confirmed_age_s": (
                None
                if panel.confirmed_at is None
                else max(0, time.monotonic() - panel.confirmed_at)
            ),
        },
        "preferences": {
            "theme": panel.theme_choice,
            "resolved_theme": panel.theme,
            "clock": "24" if panel.clock_24 else "12",
            "temperature": panel.temperature_unit,
            "idle": panel.idle_timeout,
            "tips": panel.help_on,
            "blinds_display": panel.blinds_display,
            "blinds_enabled": panel.blinds_enabled,
            "light_at": panel.args.light_at,
            "dark_at": panel.args.dark_at,
        },
        "palette": {
            key: getattr(panel, key)
            for key in (
                "bg",
                "surface",
                "ink",
                "muted",
                "control",
                "border",
                "accent",
                "selected_ink",
                "icon_colour",
                "accent_pressed",
                "pressed",
                "good",
                "warning",
                "weather_warm",
                "weather_cool",
            )
        },
        "weather": (dict(panel.weather_reading, daily_current=not panel.weather_is_earlier())
                    if panel.weather_reading else None),
        "weather_age_s": (
            None
            if not panel.weather_good
            else max(0, time.monotonic() - panel.weather_good)
        ),
        "health": panel.health_cache,
        "room_status": panel.room_status,
        "room_diagnostics": getattr(panel, "room_diagnostics", lambda: {})(),
        "blinds_enabled": panel.blinds_enabled,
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


def _show(view):
    return lambda panel, a, state: panel.show(view)


def _choose(method):
    return lambda panel, a, state: getattr(panel, method)(a["value"])


# Every website command, once: its arguments, their allowed values, what it needs, and
# the same panel method the touch button calls. panel_control checks requests against
# this table and execute() runs them, so the two front ends cannot drift apart.
# needs: "any" (even while busy), "idle" (panel not busy), "legacy" (also Legacy's
# entry checks), "lights" (not busy and lighting under the panel's control).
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
    "legacy": Command((), None, "legacy", _show("original")),
    "original_fallback": Command((), None, "legacy", _show("original")),
    "blank": Command((), None, "idle", _show("black")),
    "clock_view": Command((), None, "idle", _show("visitor")),
    "power": Command(("operation", "confirmed", "acknowledged"),
                     lambda a: a["operation"] in ("reboot", "shutdown") and a["confirmed"] is True
                     and a["acknowledged"] is True, "idle", _power),
    "schedule": Command(("which", "delta"), lambda a: a["which"] in ("light_at", "dark_at")
                        and type(a["delta"]) is int and a["delta"] in (-60, 60),  # the panel's one-hour step
                        "idle", lambda p, a, s: p.adjust_schedule(a["which"], a["delta"])),
    "theme": Command(("value",), _one_of("value", ("light", "dark", "auto")), "idle", _choose("choose_theme")),
    "clock": Command(("value",), _one_of("value", ("12", "24")), "idle", _choose("choose_clock")),
    "temperature": Command(("value",), _one_of("value", ("c", "f")), "idle", _choose("choose_temperature")),
    "idle": Command(("value",), _one_of("value", (0, 60, 300, 900)), "idle", _choose("choose_idle")),
    "blinds_display": Command(("value",), _one_of("value", ("hidden", "disabled")), "idle",
                              _choose("choose_blinds_display")),
    "blinds_enabled": Command(("value",), _one_of("value", (True, False)), "idle", _choose("choose_blinds_enabled")),
    "tips": Command(("value",), _one_of("value", (True, False)), "idle", _choose("choose_tips")),
}


def execute(panel, request):
    action, args = request["action"], request["arguments"]
    entry = COMMANDS[action]
    state = snapshot(panel)
    if action == "refresh_status":
        if not panel.refresh_status():
            raise RuntimeError("Room service checks are unavailable or already running.")
        panel.activity()
        return {"ok": True, "code": 202,
                "detail": "Checking advertised room services. No sensor data is queried."}
    if entry.needs == "legacy":
        blocker = panel.legacy_entry_blocker()
        if blocker:
            raise RuntimeError(blocker)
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
