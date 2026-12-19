"""Shared presentation/state and actions, always called on the panel's Tk thread."""

import time
from panel_version import VERSION, BUILD_COMMIT
from room_controls import ROOM_NETWORK_NAME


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


def execute(panel, request):
    action, args = request["action"], request["arguments"]
    state = snapshot(panel)
    if action == "refresh_status":
        if not panel.refresh_status():
            raise RuntimeError("Room service checks are unavailable or already running.")
        panel.activity()
        return {"ok": True, "code": 202,
                "detail": "Checking advertised room services. No sensor data is queried."}
    if action in ("legacy", "original_fallback"):
        blocker = getattr(panel, "legacy_entry_blocker", lambda: None)()
        if blocker:
            raise RuntimeError(blocker)
    if state["busy"]:
        raise RuntimeError(
            "The panel is busy. Wait for the current touch or command to finish."
        )
    if action == "check_connection":
        panel.check_connection()
    elif action in ("on", "off", "preset", "cct", "channels", "gradient", "undo"):
        if not state["can_control"]:
            raise RuntimeError(
                "Lighting is unavailable, uncertain or in Legacy. Check the panel."
            )
        if panel.idle_active:
            panel.return_from_idle()
        if action == "on":
            panel.lights_on()
        elif action == "off":
            panel.preset("Off")
        elif action == "preset":
            panel.preset(args["name"])
        elif action == "cct":
            panel.cct.set(args["cct"])
            panel.intensity.set(args["intensity"])
            panel.apply("cct", immediate=True, **args)
        elif action == "undo":
            if not state["lights"]["undo"]:
                raise RuntimeError("Nothing to undo.")
            panel.undo_light_change()
        elif action == "gradient":
            if not state["lights"]["capabilities"].get("gradient"):
                raise RuntimeError("Gradient is unavailable from this controller.")
            panel.apply("gradient", immediate=True)
        else:
            for var, value in zip(panel.channel_values, args["values"]):
                var.set(value)
            panel.apply("channels", immediate=True, **args)
    elif action == "programme":
        if not panel.programme_command(args["name"]):
            raise RuntimeError("Programme controls are unavailable. Check the panel.")
    elif action == "blind":
        if not state["blinds"]["available"]:
            raise RuntimeError("Blinds · " + state["blinds"]["detail"])
        if not panel.blind_command(args["name"]):
            raise RuntimeError("Blind command was not accepted")
    elif action in ("home", "legacy", "original_fallback", "blank", "clock_view"):
        if action == "home":
            panel.open_home()
        else:
            panel.show(
                {"legacy": "original", "original_fallback": "original", "blank": "black", "clock_view": "visitor"}[
                    action
                ]
            )
    elif action == "power":
        if args.get("acknowledged") is not True:
            raise ValueError("Confirm that you have stopped any recording or experiment.")
        if args["operation"] != "reboot":
            raise ValueError("Website power control permits reboot only. Shut down on the panel.")
        panel.request_power(args["operation"], confirmed=args["confirmed"])
    elif action == "schedule":
        panel.adjust_schedule(args["which"], args["delta"])
    else:
        methods = {
            "theme": panel.choose_theme,
            "clock": panel.choose_clock,
            "temperature": panel.choose_temperature,
            "idle": panel.choose_idle,
            "blinds_display": panel.choose_blinds_display,
            "blinds_enabled": panel.choose_blinds_enabled,
            "tips": panel.choose_tips,
        }
        methods[action](args["value"])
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
