"""Lights, blinds and programmes as the buttons see them: what may change now, what was chosen, what was confirmed."""

import json
import tkinter as tk
from panel_common import (
    FONT, TOUCH, UNDOABLE, ago, alive, confirmed_power, confirmed_scene, enabled, light_selection, set_changed,
    update,
)
from panel_recovery import BLINDS_UNCONFIRMED
from room_controls import BLIND_ACTIONS, PREVIOUS_ON, UNAVAILABLE_LIGHTING, blind_readiness, light_level, nudged
from scr_touch_panel_lights import PRESETS
from time import monotonic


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
            not immediate and not self.pending and selection == self.confirmed_intent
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
        self.update_light_buttons()

    def preset(self, name):
        if name == "Gradient":
            self.apply("gradient", immediate=True)
            return
        self.apply("channels", immediate=True, values=list(PRESETS[name]))

    def lights_on(self):
        self.preset("Fid")

    def previous_on(self):
        self.apply("cct", immediate=True, **PREVIOUS_ON["arguments"])

    def cct_apply(self):
        self.apply("cct", cct=self.cct.get(), intensity=self.intensity.get())

    def channels_apply(self):
        self.apply("channels", values=[item.get() for item in self.channel_values])

    def step_slider(self, variable, low, high, step):
        variable.set(max(low, min(high, variable.get() + step)))
        self.cct_apply()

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
            self.cct_apply() if action == "cct" else self.channels_apply()

    def slider_released(self, event):
        drag, self.slider_drag = self.slider_drag, None
        if drag and drag[2] == self.view_generation and self.page == "lights":
            self.cct_apply() if drag[1] == "cct" else self.channels_apply()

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
        elif state == "ready" or (state == "checked" and response.get("stable") is True):
            words = response.get("words")
            self.room_intent = (("gradient", {}) if self.confirmed_scene == "Gradient" else
                                ("channels", {"values": [round(w * 100 / 65535) for w in words]})
                                if words else None)
            if state == "ready":  # a new connection: the lights may have been used from elsewhere
                self.undo_intent = None
        elif state in ("failed", "completed"):
            self.room_intent = self.undo_intent = None  # scenes and programmes: no single setting to put back

    def undo_available(self):
        """One rule for the panel's and the website's Undo: the light before the last change."""
        return (self.undo_intent is not None and self.light_state == "ready" and not self.pending and not self.queued_intent)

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
        self.update_light_buttons()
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
        self.lighting_feedback("Asked the room computer to start it…")
        self.update_light_buttons()
        return True

    def update_light_buttons(self):
        self.update_navigation_buttons()
        self.update_recovery_view()
        if self.connection_badge is not None:
            self.update_connection_badges()
        ready = not self.lights_blocker()
        lights = self.lights_now()
        update(self.idle_lights, text=lights)
        for card in self.scene_marks:
            update(card, text="Current" if lights and card._scene == self.confirmed_scene else "")
        for button in self.light_buttons:
            needs_gradient = getattr(button, "_gradient", False)
            update(button, state=enabled(ready and (not needs_gradient or self.light_capabilities.get("gradient"))))
        update(self.level_label, text=self.level_text())
        for button, step in self.level_buttons:
            update(button, state=enabled(not self.level_blocker(step)))
        self.update_power_highlights()
        self.update_blind_buttons()
        for button in self.programme_buttons:
            update(button, state=enabled(not self.programme_blocker(button._programme)))

    def update_blind_buttons(self):
        state = self.blind_state()
        for button in self.blind_buttons:
            update(button, state=enabled(state["available"]))
        row = self.home_blind_row
        if alive(row) and state["connected"] != bool(row.winfo_manager()):
            row.pack(fill="x", pady=(10, 0)) if state["connected"] else row.pack_forget()
        text = state["detail"] if state["available"] else state["reason"]
        update(self.blind_status_label, text="Check needed" if state["blocked"] else text)
        update(self.system_blind_status_label, text=text if state["blocked"] else "Blinds · " + text)

    def update_power_highlights(self):
        """Highlight only trusted current power; keep dated readback for history."""
        current = self.confirmed_power
        worker, recovery = self.worker, self.recovery
        available = (
            current in ("on", "off")
            and self.confirmed_at is not None
            and self.args.live_lights
            and self.light_state == "ready"
            and self.worker_ready
            and worker is not None and worker.poll() is None and not worker.stdin.closed
            and recovery.state["status"] == "normal"
            and not self.ownership_blocked() and not self.light_busy()
            and self.page != "legacy" and not self.press_active and not self.closed
        )
        for button, power, label in self.home_power_buttons:
            if button.winfo_exists():
                selected = available and current == power
                background = self.accent if selected else self.control
                foreground = self.selected_ink if selected else self.ink
                icon_colour = foreground if selected else self.icon_colour
                style = (background, foreground, icon_colour, selected)
                if getattr(button, "_power_style", None) == style:
                    continue
                button._power_style = style
                button.config(
                    bg=background,
                    highlightbackground=background,
                    highlightcolor=self.ink if self.keyboard_navigation else background,
                    fg=foreground,
                    activeforeground=foreground,
                    activebackground=background if selected else self.pressed_colour(),
                    font=(self.font_family, 22, "bold" if selected else "normal"),
                    text=label,
                    image=self.icon(power, icon_colour),
                )

    def feedback_card(self, parent, padding=8):
        """Keep dated readback inline; show another line for work or a problem."""
        if self.feedback_message is None:
            self.feedback_message = tk.StringVar()
            self.feedback_detail = tk.StringVar()
        card = tk.Frame(
            parent,
            bg=parent.cget("bg"),
            highlightbackground=self.border,
            highlightthickness=0,
        )
        card.pack(fill="x", pady=(padding, 0))
        self.light_feedback_card = card
        top = tk.Frame(card, bg=card.cget("bg"))
        top.pack(fill="x")
        # Undo sits in a fixed slot on the right, so it appearing never moves anything.
        slot = self.fixed(top, 150, TOUCH, side="right", anchor="n")
        card._undo = self.button(slot, "Undo", self.undo_light_change)
        card._undo.config(image=self.icon("return", self.ink, 20), compound="left")
        message = self.text(top)
        message.config(textvariable=self.feedback_message, font=(FONT, 19, "bold"))
        detail = self.text(top, size=16, muted=True, pady=(2, 0))
        detail.config(textvariable=self.feedback_detail)
        card._message, card._detail = message, detail
        self.recovery_contents(card)
        self.refresh_confirmation_age()

    def lighting_feedback(self, message):
        problem = self.light_problem
        self.light_message = message + (" " + problem if problem else "")
        self.refresh_confirmation_age()

    def refresh_confirmation_age(self):
        if self.feedback_message is not None:
            suffix = "" if self.confirmed_at is None else " · " + ago(monotonic() - self.confirmed_at)
            recovery = self.recovery_snapshot() if self.args.live_lights else {"status": "normal"}
            set_changed(
                self.feedback_message,
                recovery["title"] if recovery["status"] not in ("normal", "writing") else self.light_message,
            )
            recent = self.confirmed_light
            if suffix:
                power = {"on": "Lights on", "off": "Lights off"}.get(self.confirmed_power)
                said = [power] if power == "Lights off" else [power, recent.replace(" scene", "")]
                recent = "Last confirmed: " + " · ".join(filter(None, said)) + suffix
            elif recent == "Not checked":
                recent = "Lighting not checked yet."
            set_changed(self.feedback_detail, recent)
            card = self.light_feedback_card
            if alive(card):
                routine = (
                    self.light_message in ("Light settings confirmed.", "Lighting ready.")
                    and self.light_state == "ready"
                    and recovery["status"] == "normal"
                    and not any(getattr(self, name, None) for name in (
                        "pending", "queued_intent", "release_target", "closing"
                    ))
                )
                message = card._message
                if routine and message.winfo_manager():
                    message.pack_forget()
                elif not routine and not message.winfo_manager():
                    message.pack(fill="x", before=card._detail)
                offer = self.undo_available()
                if offer != bool(card._undo.winfo_manager()):
                    card._undo.pack(fill="both", expand=True) if offer else card._undo.pack_forget()
                colour = self.warning if self.light_state == "failed" or recovery.get("needs_staff") else self.ink
                if message.cget("fg") != colour:
                    message.config(fg=colour)
        self.update_power_highlights()
