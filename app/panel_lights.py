"""Lights, blinds and programmes as the buttons see them: what may change now, what was chosen, what was confirmed."""

import json
from panel_common import UNDOABLE, ago, confirmed_power, confirmed_scene, light_selection
from panel_recovery import BLINDS_UNCONFIRMED
from room_controls import BLIND_ACTIONS, PREVIOUS_ON, UNAVAILABLE_LIGHTING, blind_readiness, light_level, nudged
from scr_touch_panel_lights import PRESETS
from time import monotonic

ROUTINE = "Light settings confirmed.", "Lighting ready.", "Current light settings checked."  # nothing to add to the light itself


class PanelLights:
    def lights_blocker(self):
        """Why the lights cannot be changed now, or "": for the buttons, apply() and the website."""
        if (self.page == "legacy" or self.ownership_blocked() or self.release_target or self.closing
                or self.light_state not in ("ready", "applying")):
            return "Lighting unavailable. Open Settings → System."
        return ""

    def apply(self, action, immediate=False, **arguments):
        blocker = self.lights_blocker()
        if blocker:
            self.status_text.set(blocker)
            return
        # Immutable complete intent, one unsent selection shared by all light controls.
        arguments = json.loads(json.dumps(arguments))
        selection = (action, arguments)
        pending = self.pending or {}
        # A button always reaches the lights: something else may have changed them since they
        # were confirmed. Only a slider let go where it already was sends nothing.
        if selection == (pending.get("action"), pending.get("arguments")) or (
            not immediate and not self.pending and selection == self.room_intent
        ):
            if self.intent_timer is not None:
                self.root.after_cancel(self.intent_timer)
            self.intent_timer = self.queued_intent = None
            return
        if self.queued_intent == (action, arguments, self.view_generation):
            return
        self.queued_intent = (action, arguments, self.view_generation)
        if self.intent_timer is not None:
            self.root.after_cancel(self.intent_timer)
        self.intent_timer = None
        if immediate:
            if self.pending:
                self.lighting_feedback(
                    "Selected: "
                    + light_selection(action, arguments)
                    + " · next, after the current change"
                )
            self.dispatch_intent()
            return
        self.intent_timer = self.root.after(250, self.dispatch_intent)
        self.lighting_feedback(
            "Selected: " + light_selection(action, arguments)
        )

    def cancel_intent(self):
        cancelled = self.queued_intent is not None
        if self.intent_timer is not None:
            self.root.after_cancel(self.intent_timer)
        self.intent_timer, self.queued_intent, self.slider_drag = None, None, None
        self.view_generation += 1
        if (
            cancelled and not self.pending and self.light_state == "ready"
            and not self.ownership_blocked()
            and self.light_message.startswith("Selected: ")
        ):
            self.lighting_feedback("That change was not sent.")

    def dispatch_intent(self):
        self.intent_timer = None
        if self.pending or self.recovery.pending:
            return
        intent, self.queued_intent = self.queued_intent, None
        if (
            not intent
            or intent[2] != self.view_generation
            or self.light_state != "ready"
            or self.lights_blocker()
        ):
            return
        action, arguments = intent[:2]
        self.light_state = "applying"
        self.lighting_feedback(
            "Sending: " + light_selection(action, arguments)
        )
        self.status_text.set("Waiting for the lights to confirm…")
        if not self.request(action, arguments):
            self.light_state = "failed"
            self.cancel_intent()
            self.lighting_feedback(
                "The lights cannot be reached. Open Settings → System."
            )
        self.refresh_page()

    def preset(self, name):
        if name == "Gradient":
            self.apply("gradient", immediate=True)
            return
        self.apply("channels", immediate=True, values=list(PRESETS[name]))

    def lights_on(self):
        self.preset("Fid")

    def slider_value(self, item):
        """The panel's own value behind a slider: what is dragged now, or what the room confirmed."""
        return self.channel_values[item["field"]] if item["do"] == "channels" else getattr(self, item["field"])

    def apply_sliders(self, action):
        if action == "channels":
            self.apply("channels", values=[value.get() for value in self.channel_values])
        else:
            self.apply("cct", cct=self.cct.get(), intensity=self.intensity.get())

    def nudge_slider(self, item, sign):
        value = self.slider_value(item)
        value.set(max(item["low"], min(item["high"], value.get() + sign * item["nudge"])))
        self.apply_sliders(item["do"])

    def level_change(self, step):
        """What Dimmer or Brighter would send now, or why it cannot; from the newest light asked for."""
        blocker = self.lights_blocker()
        if blocker:
            return blocker
        pending = self.pending or {}
        asked = self.queued_intent or (pending.get("action"), pending.get("arguments"))
        return nudged(asked[:2] if asked[0] in UNDOABLE and asked[1] else self.room_intent, step, self.level_mix)

    def level_blocker(self, step):
        change = self.level_change(step)
        return change if isinstance(change, str) else ""

    def nudge_level(self, step):
        change = self.level_change(step)
        if isinstance(change, str):
            self.status_text.set(change)
            return
        (action, arguments), self.level_mix = change
        self.apply(action, immediate=True, **arguments)

    def level_text(self):
        """The confirmed light level, shown between Dimmer and Brighter on both front ends."""
        level = light_level(self.room_intent) if self.lights_now() else None
        return "–" if level is None else "%d%%" % round(level) if level else "Off"

    def bind_slider(self, scale, action):
        scale.on_start = lambda: self.slider_pressed(scale, action)
        scale.on_end = lambda: self.slider_released(None)
        scale.config(command=lambda value: self.slider_changed(scale, action))

    def slider_pressed(self, scale, action):
        if scale.cget("state") != "disabled":
            self.slider_drag = (scale, action, self.view_generation)
            if self.settings["hints"]:
                self.status_text.set(
                    "Low kelvin is warm light, high kelvin is cool light."
                    if action == "cct"
                    else "Each slider is one colour. Changes apply by themselves."
                )

    def slider_changed(self, scale, action):
        if self.slider_drag == (scale, action, self.view_generation):
            self.apply_sliders(action)

    def slider_released(self, event):
        drag, self.slider_drag = self.slider_drag, None
        if drag and drag[2] == self.view_generation and self.page == "lights":
            self.apply_sliders(drag[1])

    def sliders_follow(self, action, arguments, response):
        """The sliders show the light the room confirmed, so the next nudge starts from there."""
        if self.confirmed_power is None or self.queued_intent or self.slider_drag:
            return
        for variable, word in zip(self.channel_values, response.get("words") or ()):
            variable.set(round(word * 100 / 65535))
        if action == "cct":
            self.cct.set(arguments["cct"])
            self.intensity.set(arguments["intensity"])
        elif self.confirmed_power == "off":
            self.intensity.set(0)  # a nudge down in a dark room must not turn the lights on
        elif not self.intensity.get():
            self.intensity.set(PREVIOUS_ON["arguments"]["intensity"])

    def set_confirmed(self, text, response=None):
        """Record what the lights confirmed; without a reply nothing is confirmed now."""
        self.confirmed_light = text
        self.confirmed_at = monotonic() if response else None
        self.confirmed_power = confirmed_power(response) if response else None
        self.confirmed_scene = confirmed_scene(response) if response else None
        if response:
            self.confirmed_fixture_words = response.get("fixture_words")

    def remember_for_undo(self, action, arguments, response):
        """Keep what the room was confirmed at, so one tap can put it back."""
        state, before = response.get("state"), self.room_intent
        if state == "completed" and action in UNDOABLE:
            self.room_intent = (action, arguments)
            if before is not None and before != self.room_intent and not self.undoing:
                self.undo_intent = before
            else:
                self.undo_intent = None
            self.undoing = False
        elif "power" in response and state != "failed":  # a reading
            words = response.get("words")
            self.room_intent = (("gradient", {}) if self.confirmed_scene == "Gradient" else
                                ("channels", {"values": [round(w * 100 / 65535) for w in words]})
                                if words else None)
            if state != "checked":  # a new connection, or Sun/Circ ended: not our last change any more
                self.undo_intent = None
        elif state in ("failed", "completed", "ready"):
            self.room_intent = self.undo_intent = None  # unknown, or a programme: no setting to put back

    def undo_available(self):
        """One rule for the panel's and the website's Undo: the light before the last change."""
        return bool(self.undo_intent and self.light_state == "ready" and not self.pending and not self.queued_intent
                    and not self.lights_blocker())

    def undo_light_change(self):
        intent, self.undo_intent = self.undo_intent, None
        if intent is not None:
            self.undoing = True
            self.apply(intent[0], immediate=True, **intent[1])

    def blind_state(self):
        busy = self.light_busy() or self.page == "legacy" or self.ownership_blocked()
        readiness = blind_readiness(
            self.settings["blinds_enabled"],
            bool(
                self.blinds_connected
                and self.worker_ready
                and self.worker and self.worker.poll() is None
            ),
            busy,
        )
        recovery = self.recovery
        blocked = bool(recovery.state["blinds_blocked"]
                       and not (self.pending and self.pending.get("action") == "blind"))
        if blocked:
            readiness.update(available=False, detail=BLINDS_UNCONFIRMED, reason=BLINDS_UNCONFIRMED)
        return dict(readiness, blocked=blocked)

    def blind_command(self, name):
        if name not in dict(BLIND_ACTIONS):
            raise ValueError("Unknown blind action")
        readiness = self.blind_state()
        if not readiness["available"]:
            self.status_text.set("Blinds · " + readiness["detail"])
            return False
        if not self.request("blind", {"name": name}):
            return False
        self.light_state = "applying"
        self.lighting_feedback("Moving the blinds…")
        self.refresh_page()
        return True

    def programme_blocker(self, name):
        """Why Sun or Circ cannot start (or Stop cannot run) now, or ""."""
        if not self.light_capabilities.get("programmes"):
            return UNAVAILABLE_LIGHTING
        if (not self.worker_ready or not self.worker or self.worker.poll() is not None
                or self.pending or self.handoff_busy() or self.page == "legacy" or self.ownership_blocked()
                or self.light_state == "disconnected"
                or self.light_state == "failed" and (self.light_changes_requested or name != "Stop")):
            return "Programmes are unavailable right now. Open Settings → System."
        return ""

    def programme_command(self, name):
        if name not in ("Sun", "Circ", "Stop"):
            raise ValueError("Unknown programme")
        if self.programme_blocker(name):
            return False
        self.cancel_intent()
        if not self.request("programme", {"name": name}):
            return False
        self.light_state = "applying"
        self.lighting_feedback("Stopping Sun and Circ…" if name == "Stop" else "Starting %s…" % name)
        self.refresh_page()
        return True

    def current_power(self):
        """"on" or "off" when that is known to be true now, or None. An older reading is only told with its age."""
        worker = self.worker
        known = (self.confirmed_at is not None and self.args.live_lights and self.light_state == "ready"
                 and self.worker_ready and worker is not None and worker.poll() is None and not worker.stdin.closed
                 and self.recovery.state["status"] == "normal" and not self.ownership_blocked()
                 and not self.light_busy() and self.page != "legacy" and not self.closed)
        return self.confirmed_power if known else None

    def lighting_feedback(self, message):
        problem = self.light_problem
        self.light_message = message + (" " + problem if problem else "")
        self.refresh_page()

    def lights_in_trouble(self):
        """Something about the lights or blinds needs a person, or is being put right."""
        return self.args.live_lights and bool(
            self.recovery_snapshot(ignore_touch=True)["status"] not in ("normal", "writing")
            or self.light_problem or self.blind_state()["blocked"])

    def lights_said(self):
        """What the lights are doing, for both front ends: (title, more, tone)."""
        state = self.recovery_snapshot(ignore_touch=True) if self.args.live_lights else {"status": "normal"}
        age = "" if self.confirmed_at is None else ago(monotonic() - self.confirmed_at)
        name = self.confirmed_light.replace(" scene", "")
        last = "Lights off" if self.confirmed_power == "off" else "Lights on · " + name if self.confirmed_power else name
        if state["status"] not in ("normal", "writing"):
            title = state["title"]
        elif self.light_message.startswith(ROUTINE) and age and self.light_state == "ready" and not (
                self.pending or self.queued_intent or self.release_target or self.closing):
            title = last
        else:
            title = self.light_message
        words = [self.problem_text()] if self.lights_in_trouble() else []
        if age:
            words.append("Confirmed %s." % age if title == last else "Last confirmed: %s, %s." % (last, age))
        warning = self.light_state == "failed" or self.light_problem or state.get("needs_staff")
        return title, " ".join(words).strip(), "warning" if warning else ""
