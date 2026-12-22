"""Lights, blinds and programmes as the buttons see them: what may change now, what was chosen, what was confirmed."""

import json
from lighting_recovery import CARD_TROUBLE
from panel_common import UNDOABLE, ago, confirmed_power, confirmed_scene, light_change, light_selection
from panel_recovery import BLINDS_UNCONFIRMED
from room_controls import (
    BLIND_ACTIONS, BRIGHTNESS, PREVIOUS_ON, UNAVAILABLE_LIGHTING, WARMTH, blind_readiness, dimmed, light_level, warmed,
)
from scr_touch_panel_lights import PRESETS
from time import monotonic

ROUTINE = "Light settings confirmed.", "Lighting ready.", "Current light settings checked."  # nothing to add to the light itself


class PanelLights:
    def lights_blocker(self):
        """Why the lights cannot be changed now, or "": for the buttons, apply() and the website."""
        if (self.page == "legacy" or self.ownership_blocked() or self.handoff_busy()
                or self.light_state not in ("ready", "applying")):
            return "The lights are not ready. See Help → Lights don't respond."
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
                self.lighting_feedback(light_change(action, arguments))
            self.dispatch_intent()
            return
        self.intent_timer = self.root.after(250, self.dispatch_intent)
        self.lighting_feedback(light_change(action, arguments))

    def cancel_intent(self):
        cancelled = self.queued_intent is not None
        if self.intent_timer is not None:
            self.root.after_cancel(self.intent_timer)
        self.intent_timer, self.queued_intent, self.slider_drag = None, None, None
        self.view_generation += 1
        if (
            cancelled and not self.pending and self.light_state == "ready"
            and not self.ownership_blocked()
        ):
            self.lighting_feedback("That change was not sent.")

    def dispatch_intent(self):
        self.intent_timer = None
        if self.pending:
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
        self.lighting_feedback(light_change(action, arguments))
        if not self.request(action, arguments):
            self.light_state = "failed"
            self.cancel_intent()
            self.lighting_feedback(
                "The lights cannot be reached. See Help → Lights don't respond."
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
        elif action == "level":
            self.set_level(self.percent.get())
        elif action == "warmth":
            self.set_warmth(self.kelvin.get())
        else:
            self.apply("cct", cct=self.cct.get(), intensity=self.intensity.get())

    def nudge_slider(self, item, sign):
        value = self.slider_value(item)
        value.set(max(item["low"], min(item["high"], value.get() + sign * item["nudge"])))
        self.apply_sliders(item["do"])

    def asked_light(self):
        """The newest light asked for, or the one the room confirmed: what Home's sliders change."""
        for asked in (self.queued_intent, self.pending and (self.pending["action"], self.pending.get("arguments"))):
            if asked and asked[0] in UNDOABLE and asked[1]:
                return asked[:2]
        return self.room_intent

    def home_slider_blocker(self, change):
        """Why `change` (dimmed or warmed) cannot be made to the present light, or ""."""
        return self.lights_blocker() or (change if isinstance(change, str) else "")

    def set_level(self, percent, immediate=False):
        change = dimmed(self.asked_light(), percent, self.level_mix)
        why = self.home_slider_blocker(change)
        if why:
            return self.status_text.set(why)
        (action, arguments), self.level_mix = change
        self.apply(action, immediate, **arguments)

    def set_warmth(self, kelvin, immediate=False):
        change = warmed(self.asked_light(), kelvin)
        why = self.home_slider_blocker(change)
        if why:
            return self.status_text.set(why)
        self.apply(change[0], immediate, **change[1])

    def brightness_now(self):
        """(where Home's brightness slider stands, the words when there is no single level)"""
        level = light_level(self.asked_light()) if self.confirmed_power else None
        return (max(BRIGHTNESS["low"], round(level or 0)), "–" if level is None else "" if level else "Off")

    def warmth_now(self):
        """(where Home's warmth slider stands, the words when the light is not a plain white)"""
        light = self.asked_light() if self.confirmed_power else None
        if light and light[0] == "cct":
            return min(WARMTH["high"], max(WARMTH["low"], light[1]["cct"])), ""
        return self.kelvin.get(), "–" if light is None else light_selection(*light).split(" ·")[0].replace("Fid", "Everyday")

    def bind_slider(self, scale, action):
        scale.on_start = lambda: self.slider_pressed(scale, action)
        scale.on_end = lambda: self.slider_released(None)
        scale.config(command=lambda value: self.slider_changed(scale, action))

    def slider_pressed(self, scale, action):
        if scale.cget("state") != "disabled":
            self.slider_drag = (scale, action, self.view_generation)

    def slider_changed(self, scale, action):
        if self.slider_drag == (scale, action, self.view_generation):
            self.apply_sliders(action)

    def slider_released(self, event):
        drag, self.slider_drag = self.slider_drag, None
        if drag and drag[2] == self.view_generation:
            self.apply_sliders(drag[1])
            if self.intent_timer is not None:  # the finger is up: nothing more to wait for
                self.root.after_cancel(self.intent_timer)
                self.dispatch_intent()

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
        wait = ("Restarting" if self.restarting() else "Check the lights first" if self.ownership_blocked()
                else "Wait a moment" if self.light_busy() or self.page == "legacy" else "")
        readiness = blind_readiness(
            self.settings["blinds_enabled"],
            bool(
                self.blinds_connected
                and self.worker_ready
                and self.worker and self.worker.poll() is None
            ),
            wait,
        )
        recovery = self.recovery
        blocked = bool(recovery.state["blinds_blocked"]
                       and not (self.pending and self.pending.get("action") == "blind"))
        if blocked:
            readiness.update(available=False, reason=BLINDS_UNCONFIRMED)
        elif recovery.error:
            readiness.update(available=False, reason="The panel cannot save")
        return dict(readiness, blocked=blocked)

    def blind_command(self, name):
        if name not in dict(BLIND_ACTIONS):
            raise ValueError("Unknown blind action")
        readiness = self.blind_state()
        if not readiness["available"]:
            self.status_text.set("Blinds · " + readiness["reason"])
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
            return "Programmes are not available now. See Help → Lights don't respond."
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
        self.light_message = message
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
        name, trouble = self.confirmed_light, self.lights_in_trouble()
        last = "Lights off" if self.confirmed_power == "off" else "Lights on · " + name if self.confirmed_power else name
        if state["status"] not in ("normal", "writing"):
            title = state["title"]
        elif self.light_problem:
            title = self.light_problem
        elif self.programme and self.light_state == "ready" and not self.pending:
            known = self.programme in ("Sun", "Circ")
            return "%s is changing the lights" % self.programme if known else "The lights are changing", "Press On or Off to stop it.", ""
        elif self.light_message.startswith(ROUTINE) and age and self.light_state == "ready" and not (
                self.pending or self.queued_intent or self.release_target or self.closing):
            title = last
        else:
            title = self.light_message
        words = [self.problem_text()] if trouble else []
        if age and not trouble:
            words.append("Confirmed %s." % age if title == last else "Last confirmed: %s, %s." % (last, age))
        warning = self.light_state == "failed" or self.light_problem
        return title, " ".join(words).strip(), "warning" if warning else ""

    def lights_brief(self):
        """The same in a few words, for beside the title on Home, where the controls already show the light."""
        title, words, _ = self.lights_said()
        return words.rstrip(".") if words.startswith("Confirmed ") else title if not self.programme else title + ". " + words
