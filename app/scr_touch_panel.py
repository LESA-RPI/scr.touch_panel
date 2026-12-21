#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""Independent SCR touchscreen. Author: Diyanko Bhowmik, with Codex assistance.

Python 3.11+, installed Tk and Pillow. A private UI journal works standalone.
An opt-in adapter uses existing ROS lights.
"""

import argparse
import base64
import datetime
import json
import os
import select
import signal
import subprocess
import sys
import threading
import time
import traceback
import uuid
from io import BytesIO, FileIO
from time import monotonic
from scr_touch_panel_lights import PRESETS
from event_journal import EventJournal
from preferences import SETTINGS, Preferences, load as load_preferences, valid as valid_setting
import weather as weather_data
import panel_icons
from design_tokens import THEMES
from touch_slider import TouchSlider
from room_controls import (
    PREVIOUS_ON,
    BLIND_ACTIONS,
    UNAVAILABLE_LIGHTING,
    blind_readiness,
)
from panel_power import PowerActions
import tkinter as tk
from tkinter.font import Font

from panel_common import (
    HELPER_ACTIONS,
    LIGHT_WRITES,
    UNDOABLE,
    WRITES,
    FONT,
    GAP,
    TEXT,
    TOUCH,
    PAGE_REFERENCES,
    TIPS,
    boot_identity,
    ago,
    confirmed_power,
    confirmed_scene,
    light_problem,
    health,
    light_selection,
    scheduled_theme,
    alive,
    enabled,
    set_changed,
    update,
)


from panel_views import PanelViews
from panel_screensaver import PanelScreensaver
from panel_guidance import PanelGuidance
from panel_recovery import BLINDS_UNCONFIRMED, PanelRecovery
from panel_twin import PanelTwin
from room_actions import RoomActions

RECONNECTING = "That change could not be confirmed. Reading the lights again…"


def unhover(event):
    """Show a button as active only while a finger is down on it."""
    pressed = str(event.type) == "Enter" and event.state & 0x100  # finger slid back on
    if isinstance(event.widget, str) or pressed:  # str: a Tk-internal button
        return
    try:
        if str(event.widget.cget("state")) == "active":
            event.widget.config(state="normal")
    except tk.TclError:  # the command replaced the page
        pass


class Panel(PanelViews, PanelScreensaver, PanelGuidance, PanelRecovery, PanelTwin):
    # Every starting value lives here once; __init__ only builds what needs building.
    recovery = room_actions = power = journal = preferences = control_bridge = None
    # Light helper and the one request it may have.
    worker = worker_started = worker_poll_due = pending = unsent_request = release_target = closing = None
    worker_buffer = ""
    worker_ready = closed = release_confirmed = reconnect_after_exit = light_changes_requested = False
    last_heartbeat, request_seq, light_command_revision = -10, 0, 0
    # What the lights last confirmed, and the selection waiting to be sent.
    light_state, confirmed_light, light_message, light_problem = "disconnected", "Not checked", "Lighting not connected", ""
    light_capabilities, blinds_connected, programme = {}, False, None
    confirmed_at = confirmed_power = confirmed_scene = confirmed_fixture_words = confirmed_intent = None
    queued_intent = intent_timer = slider_drag = None
    helper_stopping_at = reconnect_at = None
    reconnect_wait = 60
    view_generation = 0
    room_intent = undo_intent = None  # Undo: the confirmed lighting before the last change, offered for 30 s
    undo_until, undoing = 0, False
    # Legacy, room restarts and panel power.
    legacy_process = legacy_previous_pid = legacy_stopping_at = None
    legacy_returning = False
    restart_save_started = restore_after_restart = auto_restart_day = recovery_displayed = None
    power_deadline = power_sequence = power_dialog = power_dialog_close = None
    power_cleanup_confirmed = power_checkpoint_saved = False
    # Where the panel is.
    font_family = FONT
    mode, theme, advanced_page, last_advanced_page, last_settings_page = "room", None, None, "lighting", "screen"
    lighting_tab, guide_family, guide_section, guide_page = "white", "help", "room", -1
    support_page, support_step, support_open, support_commands_visible = 0, 0, False, False
    idle_active = press_active = keyboard_navigation = False
    blank_return, blank_advanced_return, hold, hold_origin = "room", None, None, None
    sequence = control_sequence = 0
    # Weather and this Pi.
    weather_worker = weather_started = weather_good = weather_last_text = None
    weather_reading = weather_rendered_minute = None
    weather_checked, weather_refresh_failed = -900, False
    health_worker = health_pending = None
    health_at, health_cache = -10, {}
    # Widgets of the page on screen; they travel with the page when it is kept (PAGE_REFERENCES).
    root = page_title = blank_hint = guide_footer_navigation = footer_status = connection_badge = None
    diagnostics_rows = idle_lights = twin_canvas = feedback_message = light_feedback_card = home_blind_row = None
    legacy_button = recovery_label = blind_status_label = system_blind_status_label = None
    advanced_shell = advanced_sidebar = advanced_detail = advanced_detail_key = None
    recovery_button = restart_button = services_button = power_cycle_button = None
    weather_symbol = weather_symbol_size = weather_symbol_key = weather_symbol_item = weather_notice = None
    daylight_label = daylight_canvas = daylight_drawn = None
    advanced_sidebar_buttons = weather_metric_cells = weather_metric_values = ()
    programme_buttons = light_buttons = scene_marks = home_power_buttons = blind_buttons = power_buttons = ()
    navigation_buttons = rail_buttons = ()

    def __init__(self, args):
        self.args = args
        self.settings, self.preference_error = load_preferences(args.preferences)
        self.preferences = Preferences(args.preferences) if args.preferences else None
        self.started, self.run_id = monotonic(), uuid.uuid4().hex
        self.boot_id, self.last_touch = boot_identity(), self.started
        self.clear_page_references()
        self.room_actions = RoomActions(
            args.room_action_host, os.path.expanduser(args.room_action_key or "~/.ssh/scr_room_action"),
        )
        self.power = PowerActions(
            enabled=sys.platform.startswith("linux")
            and not args.windowed
            and args.live_lights
            and bool(args.journal)
        )
        self.init_recovery()
        self.journal = EventJournal(args.journal, sys.stdout)
        self.root = tk.Tk()
        # X11 turns a touch into a pointer that stays where the finger lifted (and
        # re-enters the button on release), so Tk would keep the last button in its
        # hover colours. Buttons look active only while pressed.
        for sequence in ("<Enter>", "<ButtonRelease-1>"):
            self.root.bind_class("Button", sequence, unhover, add="+")
        self.font_family = Font(root=self.root, font=(FONT, 19)).actual("family")
        self.icon_cache = {}
        self.body_cache, self.detail_cache = {}, {}
        self.body_key = self.advanced_detail_key = None
        self.root.title("LESA Smart Conference Room · Beta")
        if (self.root.winfo_screenwidth(), self.root.winfo_screenheight()) != (
            1280,
            800,
        ) and not args.windowed:
            self.root.destroy()
            self.journal.close()
            raise ValueError("Expected 1280x800; use --windowed for local review")
        self.root.geometry("1280x800+0+0")
        self.root.overrideredirect(not args.windowed)
        self.root.attributes("-topmost", True)
        self.root.bind("<Escape>", lambda event: self.close("escape"))
        self.root.protocol("WM_DELETE_WINDOW", lambda: self.close("window_close"))
        self.root.bind_all("<ButtonRelease-1>", self.slider_released, add="+")
        self.root.bind_all(
            "<ButtonPress-1>", lambda event: self.activity(True), add="+"
        )
        self.root.bind_all(
            "<ButtonRelease-1>", lambda event: self.activity(False), add="+"
        )
        self.root.bind_all("<KeyPress>", lambda event: self.activity(), add="+")
        self.root.bind_all("<KeyPress>", lambda event: self.button_focus(True), add="+")
        self.root.bind_all("<ButtonPress-1>", lambda event: self.button_focus(False), add="+")
        self.root.bind_class(
            "PanelWake", "<ButtonPress-1>", lambda event: self.wake_idle(True)
        )
        self.root.bind_class(
            "PanelWake", "<ButtonRelease-1>",
            lambda event: self.wake_idle(False, getattr(event.widget, "_wake_to", None))
        )
        self.root.bind_class(
            "PanelWake",
            "<B1-Motion>",
            lambda event: "break" if self.idle_active else None,
        )
        self.root.bind_class(
            "PanelWake", "<KeyPress>", lambda event: self.wake_idle(False)
        )
        self.cct, self.intensity = tk.IntVar(value=3500), tk.IntVar(value=1000)
        self.channel_values = [tk.IntVar(value=value) for value in PRESETS["Fid"]]
        self.status_text = tk.StringVar()
        self.visitor_time, self.visitor_date = tk.StringVar(), tk.StringVar()
        self.idle_digits, self.idle_period = tk.StringVar(), tk.StringVar()
        self.visitor_time.trace_add("write", self.sync_idle_clock)
        self.preference_text = tk.StringVar(value=self.preference_summary())
        self.weather_text = tk.StringVar(value="Not configured. A location is needed.")
        self.weather_temperature = tk.StringVar(value="—")
        self.weather_condition = tk.StringVar(value="Weather unavailable")
        self.artwork = None
        if args.logo:
            from PIL import Image

            artwork = Image.open(args.logo)
            # Viewport of the supplied 900-square logo. Keep its original pixels and colours.
            if artwork.size == (900, 900):
                artwork = artwork.crop((55, 160, 780, 578))
            artwork.thumbnail((116, 66), Image.Resampling.LANCZOS)
            buffer = BytesIO()
            artwork.save(buffer, format="PNG")
            self.artwork = tk.PhotoImage(
                data=base64.b64encode(buffer.getvalue()).decode("ascii")
            )
        self.dock = tk.Toplevel(self.root)
        self.dock.overrideredirect(True)
        self.dock.attributes("-topmost", True)
        self.dock.withdraw()
        self.set_theme()
        self.startup_lighting()
        self.repeat(self.tick, 1000)
        self.root.after(100, self.poll_worker)
        self.emit("panel_opened", author="Diyanko Bhowmik")
        if args.control_socket:
            from panel_control import Bridge

            try:
                self.control_bridge = Bridge(args.control_socket)
            except (OSError, ValueError) as error:
                self.status_text.set(
                    "Browser controls unavailable. The touch panel still works."
                )
                self.emit("browser_bridge_unavailable", detail=str(error))
            else:
                self.repeat(self.poll_control, 80)

    def repeat(self, step, delay, due=None):
        """Run one loop step, then schedule the next unless it returned False or the
        panel closed. An unexpected error is logged once per step; the loop goes on."""
        again = True
        started = monotonic()
        try:
            again = step() is not False
        except Exception:
            failed = self.__dict__.setdefault("loop_failures", set())
            if step.__name__ not in failed:
                failed.add(step.__name__)
                traceback.print_exc()
        if again and not self.closed:
            self.note_slow_ui(step.__name__, started, due)
            next_due = monotonic() + delay / 1000
            self.root.after(delay, lambda: self.repeat(step, delay, next_due))

    def note_slow_ui(self, step, started, due=None):
        now = monotonic()
        duration, lateness = now - started, max(0, started - due) if due else 0
        previous = self.__dict__.setdefault("slow_ui_reported", {})
        if max(duration, lateness) >= 0.2 and now - previous.get(step, -30) >= 30:
            previous[step] = now
            try:
                self.emit("slow_ui_callback", callback=step,
                          duration_ms=round(duration * 1000, 1), delay_ms=round(lateness * 1000, 1))
            except Exception:
                pass  # Optional timing diagnostics must never end a UI loop.

    def poll_control(self):
        if self.closed or self.closing or self.control_bridge is None:
            return False
        import panel_remote

        self.refresh_resources()
        self.control_bridge.drain(
            lambda: panel_remote.snapshot(self),
            lambda request: panel_remote.execute(self, request),
        )

    def emit(self, event, **values):
        self.sequence += 1
        # Timing logs must not invalidate an otherwise current control command.
        if event != "slow_ui_callback":
            self.control_sequence += 1
        values.update(
            version=1,
            event=event,
            mode=self.mode,
            panel_run_id=self.run_id,
            boot_id=self.boot_id,
            sequence=self.sequence,
            utc=datetime.datetime.now(datetime.timezone.utc)
            .replace(tzinfo=None)
            .isoformat()
            + "Z",
            elapsed_s=round(monotonic() - self.started, 3),
            recording=False,
        )
        line = json.dumps(values, sort_keys=True) + "\n"
        try:
            self.journal.append(
                line, self.sequence, durable=event == "power_requested"
            )
        except (IOError, OSError) as error:
            if event == "power_requested":
                raise
            self.status_text.set("Panel journal unavailable: " + str(error))
        return self.sequence

    def label(self, parent, text="", size="body", muted=False):
        return tk.Label(
            parent,
            text=text,
            font=(FONT, TEXT.get(size, size)),
            fg=self.muted if muted else self.ink,
            bg=parent.cget("bg"),
            anchor="w",
            justify="left",
        )

    def wrap_label(self, label):
        """Wrap to allocated width, including narrower settings/weather cards."""
        label.config(wraplength=600)

        def fit(event):
            width = max(
                1, event.width - 2 * label.winfo_pixels(str(label.cget("padx"))) - 8
            )
            if label.winfo_pixels(str(label.cget("wraplength"))) != width:
                label.config(wraplength=width)

        label.bind("<Configure>", fit)
        return label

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
                recovery["title"] if recovery["status"] not in ("normal", "writing") else self.light_message.replace(" input / level ", " · level "),
            )
            recent = self.confirmed_light.replace(" input / level ", " · level ")
            if suffix:
                recent = "Last confirmed: " + {
                    "on": "Lights on · ", "off": "Lights off · "
                }.get(self.confirmed_power, "") + recent + suffix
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

    def remember_for_undo(self, action, arguments, response):
        """Keep what the room was confirmed at, so one tap can put it back."""
        state, before = response.get("state"), self.room_intent
        if state == "completed" and action in UNDOABLE:
            self.room_intent = (action, arguments)
            if before is not None and before != self.room_intent and not self.undoing:
                self.undo_intent, self.undo_until = before, monotonic() + 30
            else:
                self.undo_intent = None
            self.undoing = False
        elif state == "ready" or (state == "checked" and response.get("stable") is True):
            words = response.get("words")
            self.room_intent = (("gradient", {}) if self.confirmed_scene == "Gradient" else
                                ("channels", {"values": [round(w * 100 / 65535) for w in words]})
                                if words else None)
        elif state in ("failed", "completed"):
            self.room_intent = self.undo_intent = None  # scenes and programmes: no single setting to put back

    def undo_available(self):
        """One rule for the panel's and the website's Undo."""
        return (self.undo_intent is not None and monotonic() < self.undo_until
                and self.light_state == "ready" and not self.pending and not self.queued_intent)

    def undo_light_change(self):
        intent, self.undo_intent = self.undo_intent, None
        if intent is not None:
            self.undoing = True
            self.apply(intent[0], immediate=True, **intent[1])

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
        # Undo sits in a fixed slot on the right, so it appearing never moves anything.
        slot = self.fixed(card, 150, TOUCH, side="right", anchor="n")
        card._undo = self.button(slot, "Undo", self.undo_light_change)
        card._undo.config(image=self.icon("return", self.ink, 20), compound="left")
        message = self.text(card)
        message.config(textvariable=self.feedback_message, font=(FONT, 19, "bold"))
        detail = self.text(card, size=16, muted=True, pady=(2, 0))
        detail.config(textvariable=self.feedback_detail)
        card._message, card._detail = message, detail
        self.recovery_contents(card)
        self.refresh_confirmation_age()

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
            and self.mode != "original" and not self.press_active and not self.closed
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

    def activity(self, pressed=None):
        self.last_touch = monotonic()
        if pressed is not None:
            self.press_active = pressed

    def idle_eligible(self):
        return (
            self.settings["idle_timeout"] > 0
            and self.mode
            in ("room", "advanced", "settings", "health", "guide", "support", "about")
            and self.light_state in ("ready", "disconnected")
            and not self.ownership_blocked()
            and not (self.light_busy() or self.intent_timer or self.slider_drag or self.press_active)
        )

    def update_idle(self):
        if self.idle_active:
            if self.light_state == "failed":
                self.return_from_idle()
            return
        if self.idle_eligible() and monotonic() - self.last_touch >= self.settings["idle_timeout"]:
            self.idle_active = True
            self.show("visitor")
            self.status_text.set("Touch anywhere for Home and light controls.")
            self.root.focus_set()

    def install_wake_bindings(self):
        def visit(widget):
            if widget == self.dock:
                return
            tags = widget.bindtags()
            if "PanelWake" not in tags:
                widget.bindtags(("PanelWake",) + tags)
            for child in widget.winfo_children():
                visit(child)

        visit(self.root)

    def wake_idle(self, pressed, destination=None):
        """Any touch on the idle screen opens Home; the Room tour button opens the tour."""
        if not self.idle_active:
            return None
        self.activity(pressed)
        if not pressed:
            self.root.after_idle(lambda: self.return_from_idle(destination))
        return "break"

    def return_from_idle(self, destination=None):
        if not self.idle_active:
            return
        self.activity(False)
        self.show("room")
        if destination == "tour":
            self.open_tour()

    def pressed_colour(self):
        return THEMES[self.theme or "light"]["pressed"]

    def button_focus(self, keyboard):
        """Show a neutral focus outline for keyboard use, without a touch halo."""
        self.keyboard_navigation = keyboard
        if self.closed:
            return
        widget = self.root.focus_get()
        if isinstance(widget, tk.Button):
            widget.config(highlightcolor=self.ink if keyboard else widget.cget("bg"))

    def button(self, parent, text, action, accent=False):
        button = tk.Button(
            parent,
            text=text,
            command=action,
            font=(FONT, TEXT["body"], "bold" if accent else "normal"),
            fg=self.ink,
            bg=self.control,
            activebackground=self.pressed_colour(),
            activeforeground=self.ink,
            disabledforeground=self.muted,
            bd=0,
            relief="flat",
            highlightthickness=1,
            highlightbackground=self.control,
            highlightcolor=self.control,
            padx=2 * GAP,
            pady=10,  # with body text: TOUCH tall
            takefocus=True,
        )
        if accent:  # the one main action: LESA blue
            button.config(bg=self.accent, fg=self.selected_ink, activebackground=self.accent_pressed,
                          activeforeground=self.selected_ink, highlightbackground=self.accent,
                          highlightcolor=self.accent)
        button.bind("<ButtonPress-1>", lambda event: self.show_tip(text), add="+")
        button.bind("<FocusIn>", lambda event: button.config(
            highlightcolor=self.ink if self.keyboard_navigation else button.cget("bg")
        ), add="+")
        return button

    def show_tip(self, text):
        if (
            self.settings["hints"]
            and not self.pending
            and not self.release_target
            and not self.closing
            and self.light_state != "failed"
        ):
            tip = TIPS.get(text)
            if text in ("Fid", "Sat", "Dul"):
                tip = (
                    "Applies the room's "
                    + text
                    + " spectral scene to all lights. The name matches Legacy."
                )
            if tip:
                self.status_text.set(tip)

    def photo(self, key, image):
        if key not in self.icon_cache:
            buffer = BytesIO()
            image.save(buffer, format="PNG")
            self.icon_cache[key] = tk.PhotoImage(
                data=base64.b64encode(buffer.getvalue()).decode("ascii")
            )
        return self.icon_cache[key]

    def icon(self, kind, colour, size=32):
        key = (kind, colour, size)
        if key not in self.icon_cache:
            self.photo(key, panel_icons.control(kind, colour, size))
        return self.icon_cache[key]

    def tick_box(self, ticked):
        """A clear 28 px checkbox drawn in the theme colours."""
        key = ("tick", ticked, self.ink, self.bg)
        if key not in self.icon_cache:
            from PIL import Image, ImageDraw
            image = Image.new("RGBA", (28, 28), (0, 0, 0, 0))
            draw = ImageDraw.Draw(image)
            draw.rounded_rectangle((1, 1, 26, 26), 5, outline=self.ink, width=2,
                                   fill=self.ink if ticked else None)
            if ticked:
                draw.line((7, 14, 12, 19, 21, 8), fill=self.bg, width=3, joint="curve")
            self.photo(key, image)
        return self.icon_cache[key]

    def link_button(self, parent, text, icon, action):
        """A row that opens a page or topic: icon, words, and a chevron on the right."""
        button = self.button(parent, text + "  ›", action)
        button.config(image=self.icon(icon, self.icon_colour, 24), compound="left", anchor="w", padx=2 * GAP)
        return button

    def text(self, parent, text="", size="body", muted=False, **pack):
        """A paragraph: wraps to the width it is given."""
        label = self.wrap_label(self.label(parent, text, size, muted))
        label.pack(fill="x", **pack)
        return label

    def note(self, parent, text="", **pack):
        """Small muted explanation under a control."""
        return self.text(parent, text, "small", True, pady=(GAP // 2, 0), **pack)

    def value_row(self, parent, title="", size="body"):
        """A name on the left, its value on the right. Returns (row, name, value)."""
        row = tk.Frame(parent, bg=parent.cget("bg"))
        row.pack(fill="x")
        name, value = self.label(row, title, size), self.label(row, size=size)
        name.pack(side="left")
        value.pack(side="right")
        return row, name, value

    def fixed(self, parent, width=0, height=0, bg=None, **pack):
        """A box that keeps its size whatever goes in it, so nothing around it moves.
        Packed straight away when given pack options."""
        box = tk.Frame(parent, bg=bg or parent.cget("bg"), width=width, height=height)
        box.pack_propagate(False)
        if pack:
            box.pack(**pack)
        return box

    def card(self, parent, bg=None):
        """A bordered panel: a scene, a step, a slider, a dialog. The caller places it."""
        return tk.Frame(parent, bg=bg or self.surface, highlightthickness=1, highlightbackground=self.border)

    def card_grid(self, parent, count, columns=2, below=0):
        """Equal-width cards read left to right, 10 px apart; `below` is the space under each."""
        grid = tk.Frame(parent, bg=parent.cget("bg"))
        grid.pack(fill="x")
        cards = []
        for index in range(count):
            row, column = divmod(index, columns)
            grid.columnconfigure(column, weight=1, uniform="cards")
            card = self.card(grid)
            card.grid(row=row, column=column, sticky="nsew", pady=(0, below),
                      padx=(0, 10) if column < columns - 1 else 0)
            cards.append(card)
        return cards

    def section(self, parent, title=None, right=None):
        """A titled group. `right` builds a widget for the header's right side."""
        frame = tk.Frame(parent, bg=parent.cget("bg"))
        frame.pack(fill="x", pady=(0, 2 * GAP))
        if title:
            header = tk.Frame(frame, bg=frame.cget("bg"))
            header.pack(fill="x", pady=(0, GAP))
            self.label(header, title, "heading").pack(side="left")
            if right:
                right(header).pack(side="right")
            frame.header = header
        return frame

    def selector(self, parent, labels, current, choose):
        """The one dropdown: current value shown, choices on touch."""
        value = tk.StringVar(master=self.root, value=current)
        menu = tk.OptionMenu(parent, value, *labels, command=choose)
        menu._value = value  # Tk keeps only a name; keep the variable alive with the menu
        menu.config(
            font=(FONT, TEXT["body"]), bg=self.control, fg=self.ink,
            activebackground=self.pressed_colour(), activeforeground=self.ink,
            highlightthickness=0, bd=0, padx=2 * GAP, pady=12, width=220,
            image=self.icon("dropdown", self.ink, 24), compound="right", indicatoron=False,
        )
        menu["menu"].config(
            font=(FONT, TEXT["heading"]), bg=self.control, fg=self.ink,
            activebackground=self.pressed_colour(), activeforeground=self.ink, activeborderwidth=6,
        )
        return menu

    def setting(self, parent, key):
        """A saved setting: name on the left, its current value on the right."""
        item = SETTINGS[key]
        frame = tk.Frame(parent, bg=parent.cget("bg"))
        frame.pack(fill="x", pady=(0, 2 * GAP))
        row = tk.Frame(frame, bg=frame.cget("bg"))
        row.pack(fill="x")
        self.label(row, item.title).pack(side="left")
        values = dict(item.choices)
        self.selector(row, list(values), next(label for label, value in item.choices if value == self.settings[key]),
                      lambda label: self.choose(key, values[label])).pack(side="right")
        if item.note:
            self.note(frame, item.note)

    def action_grid(self, parent, items, columns=2):
        """Buttons with a one-line note under each, read left to right, top to bottom."""
        grid = tk.Frame(parent, bg=parent.cget("bg"))
        grid.pack(fill="x")
        buttons = []
        for index, (text, action, note) in enumerate(items):
            row, column = divmod(index, columns)
            grid.columnconfigure(column, weight=1, uniform="actions")
            cell = tk.Frame(grid, bg=grid.cget("bg"))
            cell.grid(row=row, column=column, sticky="nsew", padx=(0 if column == 0 else GAP, 0), pady=(0, GAP))
            button = self.button(cell, text, action)
            button.pack(fill="x")
            self.note(cell, note)
            buttons.append(button)
        return buttons

    def row_buttons(self, parent, items, height=TOUCH, gap=GAP):
        row = tk.Frame(parent, bg=parent.cget("bg"), height=height)
        row.pack(fill="x", pady=(0, GAP))
        row.grid_propagate(False)
        row.rowconfigure(0, weight=1)
        buttons = []
        for index, (text, action, accent) in enumerate(items):
            button = self.button(row, text, action, accent)
            # Spacer columns keep the actual button widths equal, including the last.
            row.columnconfigure(index * 2, weight=1, uniform="buttons")
            if index:
                row.columnconfigure(index * 2 - 1, minsize=gap)
            button.grid(row=0, column=index * 2, sticky="nsew")
            buttons.append(button)
        return buttons

    def set_theme(self):
        if (
            self.theme is not None
            and self.settings["theme"] == "auto"
            and monotonic() - self.last_touch < 60
        ):
            return
        chosen = self.settings["theme"]
        if chosen == "auto":
            local = time.localtime()
            chosen = scheduled_theme(
                local.tm_hour * 60 + local.tm_min, self.settings["light_at"], self.settings["dark_at"]
            )
        if chosen == self.theme:
            return
        self.cancel_intent()
        self.theme = chosen
        for name, value in THEMES[chosen].items():
            setattr(self, name, value)
        self.navigation_buttons = []
        self.body_cache.clear()
        self.detail_cache.clear()
        self.body_key = self.advanced_detail_key = None
        for child in self.root.winfo_children():
            if child != self.dock:
                child.destroy()
        self.blank_hint = None
        self.root.configure(bg=self.bg)
        self.build_rail()
        self.main = tk.Frame(self.root, bg=self.bg)
        self.main.pack(side="left", fill="both", expand=True)
        # Slim page header: what this page is, and the one room status chip.
        self.banner = self.fixed(self.main, height=72, fill="x", padx=28, pady=(12, 4))
        self.page_title = self.label(self.banner, "Smart Conference Room", 30)
        self.page_title.pack(side="left", anchor="w")
        badge = self.label(self.banner, "Beta", 14)
        badge.config(fg=self.icon_colour, bg=self.control, padx=8, pady=2)
        badge.pack(side="left", padx=(14, 0))
        chip = self.fixed(self.banner, 230, 56, side="right")
        self.connection_badge = self.button(chip, "", self.open_lighting_help)
        self.connection_badge.config(
            font=(FONT, 16), padx=10, compound="left",
            bg=self.bg, activebackground=self.pressed_colour(),
            highlightbackground=self.border, highlightcolor=self.border,
        )
        self.connection_badge.pack(fill="both", expand=True)
        self.navigation_buttons.append(self.connection_badge)
        self.update_connection_badges()
        self.footer = self.fixed(self.main, height=64)
        status = self.label(self.footer, size=16, muted=True)
        self.footer_status = status
        status.config(textvariable=self.status_text)
        self.wrap_label(status)
        status.pack(side="left", fill="both", expand=True)
        self.body = tk.Frame(self.main, bg=self.bg)
        self.build_dock()
        self.render()

    RAIL = (("Home", "home", "home"), ("Lights", "lighting", "lights"),
            ("Help", "help", "help"), ("Tour", "tour", "tour"), ("Settings", "advanced", "settings"))

    def build_rail(self):
        """One left rail on every page: Home, Lights, Guide at the top, Settings at the bottom."""
        self.rail = self.fixed(self.root, 148, bg=self.surface, side="left", fill="y")
        self.rail_edge = tk.Frame(self.root, bg=self.border, width=1)
        self.rail_edge.pack(side="left", fill="y")
        if self.artwork:
            tk.Label(self.rail, image=self.artwork, bg="white", bd=0, padx=6, pady=4).pack(pady=(16, 18))
        else:
            brand = self.label(self.rail, "LESA", 26)
            brand.config(bg=self.surface, fg=self.accent)
            brand.pack(pady=(18, 18))
        self.rail_buttons = []
        targets = {
            "home": self.open_home,
            "lights": lambda: self.open_advanced("lighting"),
            "help": self.open_guide,
            "tour": self.open_tour,
            "settings": self.open_settings,
        }
        for text, icon, key in self.RAIL:
            button = self.button(self.rail, text, targets[key])
            button.config(font=(FONT, 16), compound="top", padx=4, pady=10,
                          image=self.icon(icon, self.ink, 30))
            button._rail = (key, icon)
            if key == "settings":
                button.pack(side="bottom", fill="x", padx=12, pady=(0, 16), ipady=4)
            else:
                button.pack(fill="x", padx=12, pady=(0, 10), ipady=4)
            self.rail_buttons.append(button)
            self.navigation_buttons.append(button)
        self.home_button, self.lights_button, self.guide_button, self.tour_button, self.settings_button = self.rail_buttons

    def open_settings(self):
        self.open_advanced(self.last_settings_page)

    def current_destination(self):
        page = self.advanced_page
        if self.mode == "guide" or self.mode == "support":
            return self.guide_family
        if page == "lighting":
            return "lights"
        if page:
            return "settings"
        return "home" if self.mode == "room" else None

    def build_dock(self):
        # The 144px footprint covers only the preserved application's banner.
        for child in self.dock.winfo_children():
            child.destroy()
        self.dock.configure(bg=self.bg)
        top = self.fixed(self.dock, height=76, fill="x", padx=24, pady=(8, 6))
        if self.artwork:
            tk.Label(top, image=self.artwork, bg="white", bd=0, padx=8).pack(
                side="left", anchor="n", padx=(0, 18)
            )
        else:
            self.label(top, "LESA", 30).pack(side="left", padx=(0, 18))
        identity = tk.Frame(top, bg=self.bg)
        identity.pack(side="left", anchor="s")
        self.label(identity, "Smart Conference Room", 32).pack(side="left", anchor="s")
        badge = self.label(identity, "Beta", 16)
        badge.config(fg=self.icon_colour, bg=self.control, padx=10, pady=4)
        badge.pack(side="left", anchor="s", padx=(12, 0), pady=(0, 10))
        navigation = self.fixed(top, 444, 64, side="right")
        home = self.button(self.fixed(navigation, 140, 64, side="left", padx=(0, 12)), "Home", self.open_home)
        home.config(padx=6, image=self.icon("home", self.ink, 24), compound="left")
        home.pack(fill="both", expand=True)
        self.navigation_buttons.append(home)
        mode = tk.Label(
            navigation,
            text="Legacy",
            font=(FONT, 20),
            bg=self.control,
            fg=self.ink,
            image=self.icon("original", self.ink, 24),
            compound="left",
            padx=16,
        )
        mode.pack(side="left", fill="both", expand=True)
        row = self.fixed(self.dock, height=48, fill="x", padx=24, pady=(0, 6))
        for title, kind, action, gap in [
            ("Help", "help", self.open_guide, 0),
            ("Room tools", "advanced", lambda: self.show("advanced"), 12),
        ]:
            button = self.button(self.fixed(row, 224, 48, side="right", padx=(0, gap)), title, action)
            button.config(pady=6, image=self.icon(kind, self.ink, 24), compound="left")
            button.pack(fill="both", expand=True)
            self.navigation_buttons.append(button)
        self.label(
            row, "Original application below · Home checks the connection and returns to Beta", 16, True
        ).pack(side="left", fill="y")

    def update_connection_badges(self):
        status, button = self.room_status(), self.connection_badge
        if button.cget("text") != status["label"]:
            theme = THEMES[self.theme]
            ink = {"good": theme["good"], "warning": theme["warning"],
                   "busy": self.icon_colour}.get(status["tone"], self.muted)
            button.config(text=status["label"], fg=ink, activeforeground=ink, image=self.icon(status["icon"], ink))

    def show(self, mode, advanced_page=None):
        if self.handoff_busy():
            return
        recovery = self.recovery
        if mode == "original":
            blocker = self.legacy_entry_blocker()
            if blocker:
                self.status_text.set(blocker)
                return
        if self.mode == "original" and mode != "original" and self.args.live_lights:
            self.stop_legacy()
            return
        if mode == "advanced":
            self.open_advanced()
            return
        self.idle_active = mode == "visitor"
        self.cancel_intent()
        if mode == "original" and self.worker:
            self.release_target = "original"
            self.status_text.set("Finishing lighting control before opening Original fallback...")
            if self.light_state not in ("ready", "applying", "connecting"):
                if not self.worker.stdin.closed:
                    self.worker.stdin.close()
            elif not self.pending:
                self.request("release")
            self.update_light_buttons()
            return
        if mode == "original" and self.args.live_lights and self.worker is None:
            if recovery.state["status"] != "legacy":
                recovery.enter_legacy()
            if recovery.pending:
                self.release_target = "legacy_save"
                self.legacy_save_started = monotonic()
                self.status_text.set("Saving lighting handoff before opening Legacy…")
                self.update_light_buttons()
                return
            if not self.start_legacy():
                return
        if mode == "black":
            self.blank_return = (
                self.mode if self.mode not in ("black", "original") else "room"
            )
            self.blank_advanced_return = self.advanced_page
        self.cancel_hold()
        self.mode = mode
        self.advanced_page = advanced_page
        if self.light_state != "failed" and not self.pending:
            # The footer carries feedback only; pages explain themselves.
            self.status_text.set("")
        render_started = monotonic()
        self.render()
        self.emit("mode_changed", target=mode, render_ms=round(1000 * (monotonic() - render_started), 1))

    def update_navigation_buttons(self):
        """Make a pending handoff visible instead of accepting ignored touches."""
        free = not self.handoff_busy()
        for button in self.navigation_buttons:
            update(button, state=enabled(free))
        update(self.legacy_button, state=enabled(free and not self.restart_interlock()),
               text="Opening…" if self.release_target in ("original", "legacy_save") else "Legacy")
        destination = self.current_destination()
        for button in self.rail_buttons:
            key, icon = button._rail
            current = key == destination
            if button.winfo_exists() and getattr(button, "_nav_current", None) != current:
                # Current page: filled dark, like the website; no edge strips.
                button._nav_current = current
                fg, bg = (self.selected_ink, self.accent) if current else (self.ink, self.surface)
                button.config(font=(FONT, 16, "bold" if current else "normal"), fg=fg, bg=bg,
                              activeforeground=fg, highlightbackground=bg,
                              image=self.icon(icon, fg, 30))
        update(self.page_title, text={"lights": "Lights", "help": "Help", "tour": "Room tour",
                                      "settings": "Settings"}.get(destination, "Smart Conference Room"))

    def render(self):
        if alive(self.guide_footer_navigation):
            self.guide_footer_navigation.destroy()
        self.guide_footer_navigation = None
        if alive(self.footer_status):
            self.footer_status.pack(side="left", fill="both", expand=True)
        self.cancel_intent()
        if self.blank_hint is not None:
            self.blank_hint.place_forget()
        self.dock.withdraw()
        if self.mode == "original":
            self.root.withdraw()
            self.dock.geometry("1280x144+0+0")
            self.dock.deiconify()
            self.dock.lift()
            self.update_navigation_buttons()
            return
        if self.root.state() == "withdrawn":
            self.root.deiconify()
            self.root.lift()
        for binding in ("<ButtonPress-1>", "<ButtonRelease-1>", "<B1-Motion>"):
            self.root.unbind(binding)
        if self.mode == "black":
            for widget in (self.rail, self.rail_edge, self.main):
                widget.pack_forget()
            self.root.configure(bg="black")
            if self.blank_hint is None:
                self.blank_hint = tk.Label(
                    self.root,
                    text="Hold anywhere for 2 seconds to return",
                    font=(FONT, 13),
                    fg="#808080",
                    bg="black",
                    bd=0,
                    padx=0,
                    pady=0,
                )
            self.blank_hint.place(relx=0.5, rely=1, y=-18, anchor="s")
            self.root.bind("<ButtonPress-1>", self.begin_hold)
            self.root.bind("<ButtonRelease-1>", lambda event: self.cancel_hold())
            self.root.bind("<B1-Motion>", self.move_hold)
            return
        self.root.configure(bg=self.bg)
        if not self.main.winfo_manager():
            self.main.pack(side="left", fill="both", expand=True)
        if self.idle_active:
            self.rail.pack_forget()
            self.rail_edge.pack_forget()
            self.banner.pack_forget()
            self.footer.pack_forget()
            self.rebuild_body(self.screensaver_view)
            self.install_wake_bindings()
            return
        if not self.rail.winfo_manager():
            self.rail.pack(side="left", fill="y", before=self.main)
            self.rail_edge.pack(side="left", fill="y", before=self.main)
        if not self.banner.winfo_manager():
            self.banner.pack(fill="x", padx=28, pady=(12, 4), before=self.body)
        if not self.footer.winfo_manager():
            self.footer.pack(side="bottom", fill="x", padx=28, pady=(0, 6))
        if (
            self.advanced_page
            and self.advanced_shell is self.body
        ):
            self.rebuild_advanced_detail()
        else:
            self.rebuild_body(
                self.advanced_view
                if self.advanced_page
                else getattr(self, self.mode + "_view")
            )
        # Blank display unmaps the shell too. Retained tool pages still need it shown.
        self.body.pack(fill="both", expand=True, padx=28)
        self.update_navigation_buttons()

    def rebuild_body(self, build):
        """Retain the everyday pages so returning does not rebuild their layout."""
        previous = self.body
        old_key = self.body_key
        key = None
        if self.advanced_page:
            key = ("tools",)
        elif self.mode == "room" or self.idle_active:
            key = (
                "idle" if self.idle_active else "room",
                self.settings["temperature_unit"],
                self.settings["home_blinds"],
            )
        if key is not None and key == old_key:
            self.refresh_page()
            return
        if old_key is not None:
            self.body_cache[old_key] = (previous, self.page_references())
        cached = self.body_cache.pop(key, None)
        if cached:
            self.body, references = cached
            self.__dict__.update(references)
            if key[0] == "tools":
                self.rebuild_advanced_detail()
            else:
                self.refresh_page()
        else:
            self.clear_page_references()
            self.body = tk.Frame(self.main, bg=self.bg)
            try:
                build()
            except Exception:
                self.body.destroy()
                self.body = previous
                raise
        self.body_key = key
        previous.pack_forget()
        self.root.focus_set()
        self.body.pack(fill="both", expand=True, padx=28)
        if old_key is None:
            previous.destroy()

    def page_references(self):
        names = PAGE_REFERENCES + (
            "advanced_shell",
            "advanced_sidebar",
            "advanced_sidebar_buttons",
            "advanced_detail",
            "advanced_detail_key",
        )
        return {name: getattr(self, name) for name in names}

    def clear_page_references(self):
        (
            self.light_buttons,
            self.home_power_buttons,
            self.blind_buttons,
            self.programme_buttons,
        ) = ([], [], [], [])

    def remember_detail(self):
        key = self.advanced_detail_key
        if key is not None and self.advanced_detail is not None:
            self.detail_cache[key] = (
                self.advanced_detail,
                {name: getattr(self, name) for name in PAGE_REFERENCES},
            )

    def refresh_page(self):
        """Refresh what may have changed while this page was hidden."""
        for control in self.light_buttons:
            if isinstance(control, TouchSlider):
                control.pressed = False
                control.draw()
        self.update_light_buttons()
        self.refresh_confirmation_age()
        if self.mode in ("room", "visitor") and not self.advanced_page:
            self.update_weather(force=True)

    def blind_state(self):
        busy = self.light_busy() or self.mode == "original" or self.ownership_blocked()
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
        self.lighting_feedback("Blind movement requested. Waiting for controller response.")
        self.update_light_buttons()
        return True

    def programme_blocker(self, name):
        """Why Sun or Circ cannot start (or Stop cannot run) now, or ""."""
        if not self.light_capabilities.get("programmes"):
            return UNAVAILABLE_LIGHTING
        if (not self.worker_ready or not self.worker or self.worker.poll() is not None
                or self.pending or self.handoff_busy() or self.mode == "original" or self.ownership_blocked()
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
        self.lighting_feedback("Programme request sent. Waiting for the room computer to start it.")
        self.update_light_buttons()
        return True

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

    def adapter_metadata(self, response):
        previous = self.blinds_connected
        self.light_capabilities = response.get("capabilities", self.light_capabilities)
        self.blinds_connected = response.get("blinds_connected", previous) is True
        self.programme = response.get("programme", self.programme)
        self.light_problem = light_problem(response, self.light_problem)
        if previous != self.blinds_connected and self.advanced_page == "screen":
            self.rebuild_advanced_detail()

    def start_weather(self):
        now = monotonic()
        if (
            self.weather_worker
            or now - self.weather_checked < 900
            or self.args.weather_latitude is None
        ):
            return
        self.weather_checked, self.weather_started = now, now
        if not self.weather_last_text:
            self.weather_text.set("Loading weather...")
        command = [
            sys.executable,
            "-B",
            os.path.join(os.path.dirname(__file__), "weather.py"),
            str(self.args.weather_latitude),
            str(self.args.weather_longitude),
            self.args.timezone,
        ]
        try:
            self.weather_worker = subprocess.Popen(
                command, close_fds=True, stdout=subprocess.PIPE
            )
        except OSError:
            self.weather_refresh_failed = True
            self.weather_text.set("Weather unavailable. Room controls still work.")

    def poll_weather(self):
        worker = self.weather_worker
        if not worker:
            return
        code = worker.poll()
        if code is None:
            if monotonic() - self.weather_started > 8:
                worker.kill()
            return
        try:
            if code != 0:
                raise ValueError("Weather refresh failed")
            reply = json.loads(worker.stdout.read(4097).decode("utf-8"))
            data = weather_data.validate(reply)
            text = "Open-Meteo · model " + data["model_time"].replace("T", " ")
            self.weather_reading = data
            self.weather_last_text, self.weather_good = text, monotonic()
            self.weather_refresh_failed = False
            self.weather_text.set(text)
            self.update_weather(force=True)
        except (ValueError, KeyError, TypeError, IOError):
            self.weather_refresh_failed = True
            self.weather_text.set(
                ("Last available weather (refresh failed):\n" + self.weather_last_text)
                if self.weather_last_text
                else "Weather unavailable. Room controls still work."
            )
        finally:
            worker.stdout.close()
            if worker.stderr:
                worker.stderr.close()
            self.weather_worker = None

    def step_slider(self, variable, low, high, step):
        variable.set(max(low, min(high, variable.get() + step)))
        self.cct_apply()

    def bind_slider(self, scale, action):
        scale.on_start = lambda: self.slider_pressed(scale, action)
        scale.on_end = lambda: self.slider_released(None)
        scale.config(command=lambda value: self.slider_changed(scale, action))

    def slider_pressed(self, scale, action):
        if scale.cget("state") != "disabled":
            self.slider_drag = (scale, action, self.view_generation)
            if self.settings["hints"]:
                self.status_text.set(
                    "Warm to cool white: kelvin and controller light-level input."
                    if action == "cct"
                    else "Eight channel percentages. Changes send automatically."
                )

    def slider_changed(self, scale, action):
        if self.slider_drag == (scale, action, self.view_generation):
            self.cct_apply() if action == "cct" else self.channels_apply()

    def slider_released(self, event):
        drag, self.slider_drag = self.slider_drag, None
        if drag and drag[2] == self.view_generation and self.mode == "room":
            self.cct_apply() if drag[1] == "cct" else self.channels_apply()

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

    def lights_blocker(self):
        """Why the lights cannot be changed now, or "": for the buttons, apply() and the website."""
        if (self.mode == "original" or self.ownership_blocked() or self.release_target or self.closing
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
                    + " / waiting for current request"
                )
            self.dispatch_intent()
            return
        self.intent_timer = self.root.after(250, self.dispatch_intent)
        self.lighting_feedback(
            "Selected: " + light_selection(action, arguments) + " / waiting to send"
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
            and self.light_message.endswith(" / waiting to send")
        ):
            self.lighting_feedback("Unsent selection cancelled.")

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
            "Sending: "
            + light_selection(action, arguments)
            + " / awaiting confirmation"
        )
        self.status_text.set("Updating lights. Waiting for confirmation…")
        if not self.request(action, arguments):
            self.light_state = "failed"
            self.cancel_intent()
            self.lighting_feedback(
                "Lighting adapter unavailable. Open Settings → System."
            )
        self.update_light_buttons()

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
        self.update_power_highlights()
        self.update_blind_buttons()
        for button in self.programme_buttons:
            update(button, state=enabled(not self.programme_blocker(button._programme)))

    def power_busy(self):
        return bool(self.power and self.power.busy)

    def power_snapshot(self):
        power = self.power
        clear = (self.mode != "original" and self.light_state == "ready" and self.worker is not None
                 and not self.ownership_blocked()
                 and not (self.light_busy() or self.intent_timer or self.slider_drag))
        message = power.message
        if power.phase == "ready" and not clear:
            message = "Wait for confirmed lighting before restarting or shutting down."
        elif power.phase == "failed":
            message += " Power controls stay off until the panel restarts."
            if self.light_state == "disconnected" and self.worker is None:
                message += " Open Legacy, then Home, to reconnect lighting."
        return {
            "available": power.phase == "ready" and clear,
            "actions": {name: name in power.commands for name in ("reboot", "shutdown")},
            "phase": power.phase,
            "message": message,
        }

    def confirmation_dialog(self, title, text, action, on_confirm, check=None):
        """Every confirmation looks the same: the page is covered, one card says what will
        happen, then Cancel and the action. With `check`, the action waits for a tick.
        on_confirm(close, say) runs the action; say(text) shows a problem in the card."""
        dialog = tk.Toplevel(self.root)
        dialog.title(title)
        dialog.geometry("1280x800+0+0")
        dialog.overrideredirect(True)
        dialog.configure(bg=self.surface)
        dialog.transient(self.root)
        dialog.grab_set()
        card = self.card(dialog, self.bg)
        card.place(relx=0.5, rely=0.5, anchor="center", width=720)
        content = tk.Frame(card, bg=self.bg)
        content.pack(fill="both", padx=4 * GAP, pady=4 * GAP)
        self.label(content, title, "title").pack(anchor="w", pady=(0, 2 * GAP))
        self.text(content, text)
        ticked = tk.BooleanVar(master=self.root, value=check is None)

        def close():
            dialog.grab_release()
            dialog.destroy()

        def confirm():
            if ticked.get():
                on_confirm(close, lambda message: problem.config(text=message))

        def tick():
            ticked.set(not ticked.get())
            box.config(image=self.tick_box(ticked.get()))
            self.main_action_ready(buttons[1], ticked.get())

        if check:
            box = self.button(content, "  " + check, tick)
            box.config(anchor="w", image=self.tick_box(False), compound="left")
            box.pack(fill="x", pady=(3 * GAP, 0))
        row = tk.Frame(content, bg=self.bg)
        row.pack(fill="x", pady=(3 * GAP, 0))
        buttons = self.row_buttons(row, [("Cancel", close, False), (action, confirm, True)])
        problem = self.label(content, size="small")  # under the buttons: never moves them
        problem.config(fg=self.warning)
        problem.pack(fill="x", pady=(GAP, 0))
        if check:
            self.main_action_ready(buttons[1], False)
        dialog.protocol("WM_DELETE_WINDOW", close)
        dialog._buttons = buttons
        return dialog

    def main_action_ready(self, button, ready):
        """A main action waiting for a tick looks like an ordinary disabled button."""
        colour = self.accent if ready else self.control
        button.config(state="normal" if ready else "disabled", bg=colour,
                      highlightbackground=colour, highlightcolor=colour)

    def confirm_power(self, operation):
        state = self.power_snapshot()
        if not state["available"] or not state["actions"].get(operation):
            self.status_text.set(state["message"])
            return
        if alive(self.power_dialog):
            return
        restart = operation == "reboot"

        def confirm(close, say):
            try:
                self.request_power(operation, confirmed=True)
            except (ValueError, RuntimeError) as error:
                say(str(error))
                return
            dialog._buttons[0].config(state="disabled")
            self.main_action_ready(dialog._buttons[1], False)
            say("Restarting this screen…" if restart else "Shutting down this screen…")

        dialog = self.confirmation_dialog(
            "Restart panel?" if restart else "Shut down panel?",
            ("This screen and the room website restart, about 1 minute. The lights stay as they are."
             if restart else "This screen and the room website turn off until the panel is "
             "unplugged and plugged back in. The lights stay as they are."),
            "Restart panel" if restart else "Shut down panel", confirm,
            check="Nobody is recording or running an experiment")
        self.power_dialog = dialog
        self.power_dialog_close = dialog._buttons[0]

    def request_power(self, operation, confirmed=False):
        state = self.power_snapshot()
        if confirmed is not True or operation not in ("reboot", "shutdown"):
            raise ValueError("Explicit power confirmation is required.")
        if not state["available"] or not state["actions"][operation]:
            raise RuntimeError(state["message"])
        if self.idle_active:
            self.return_from_idle()
        self.power.prepare(operation)
        self.power_deadline = monotonic() + 45
        self.power_cleanup_confirmed = self.power_checkpoint_saved = False
        self.power_sequence = None
        self.release_target = "power"
        self.emit("power_selected", operation=operation)
        if not self.request("release"):
            self.release_target = None
            self.power.fail("Lighting cleanup could not start. Power action cancelled.")
        self.poll_power()

    def poll_power(self):
        power = self.power
        if power is None:
            return
        if (
            power.busy
            and power.phase != "executing"
            and monotonic() >= self.power_deadline
        ):
            power.fail(
                "Cleanup did not finish. Power action cancelled; check the panel."
            )
        if power.phase == "saving":
            preferences = self.preferences
            recovery = self.recovery
            if self.journal.error or (preferences and preferences.error) or recovery.error:
                power.fail("Local state could not be saved. Power action cancelled.")
            elif self.power_checkpoint_saved and not recovery.pending and (
                preferences is None or preferences.settled.is_set()
            ):
                power.execute()
        state = self.power_snapshot()
        if power.busy or power.phase == "failed":
            set_changed(self.status_text, state["message"])
        elif self.mode == "health" and self.advanced_page == "system":
            # Footer speaks only when power actions are unavailable, and says why.
            set_changed(self.status_text, "" if state["available"] else state["message"])
        for button, operation in self.power_buttons:
            update(button, state=enabled(state["available"] and state["actions"][operation]))
        update(self.power_dialog_close, state=enabled(not power.busy))

    def power_after_release(self, returncode):
        if self.power.phase != "restoring":
            return
        if not self.power_cleanup_confirmed or returncode != 0:
            self.power.fail("Lighting cleanup is unconfirmed. Power action cancelled.")
            return
        self.power.phase = "saving"
        self.power.message = "Saving local state before " + (
            "restart…" if self.power.operation == "reboot" else "shutdown…"
        )
        try:
            self.power_sequence = self.emit(
                "power_requested", operation=self.power.operation
            )
        except (IOError, OSError):
            self.power.fail("Power request could not be saved. Power action cancelled.")

    def refresh_resources(self):
        now = monotonic()
        pending = self.health_pending
        if pending is not None:
            self.health_cache, self.health_pending = pending, None
        worker = self.health_worker
        if now - self.health_at >= 5 and (worker is None or not worker.is_alive()):
            self.health_at = now

            def read_resources():
                # No Tk calls on this thread; a slow SD or power query cannot hold a touch.
                try:
                    self.health_pending = health()
                except Exception as error:
                    self.health_pending = {"error": str(error)}

            self.health_worker = threading.Thread(
                target=read_resources, name="scr-panel-resources"
            )
            self.health_worker.daemon = True
            self.health_worker.start()

    def update_health(self):
        if self.mode != "health":
            return
        self.refresh_resources()
        if self.support_open:
            return
        if alive(self.diagnostics_rows):
            self.update_room_diagnostics()
        h = self.health_cache
        key = (tuple(sorted(h.items())), self.theme)
        if key == self.health_rendered:
            return
        self.health_rendered = key
        if not h or "error" in h:
            self.power_label.config(
                text="", fg=self.muted,
            )
        if not h:
            self.health_details.config(text="Checking panel resources…")
            return
        if "error" in h:
            self.health_details.config(
                text="Reading unavailable"
            )
            return
        self.health_details.config(
            text="%d MB memory free · %.0f GB disk free · %.0f °C"
            % (h["ram_available"], h["disk_available"], h["temperature"])
        )
        # Only a problem is worth a word here.
        self.power_label.config(
            text="Low power supply" if h.get("power_warning") else "",
            fg=THEMES[self.theme]["warning"],
        )

    def room_diagnostics(self):
        """Room health as both front ends show it: the room computer's own report."""
        actions = self.room_actions
        checking = actions.running == "status"
        observed, observed_at = actions.status_observation or (None, None)
        state = ("unconfigured" if not actions.configured
                 else "available" if actions.reachable is not False else "unavailable")
        return {
            "state": state,
            "services": actions.rows(),
            "observed_at": observed_at,
            "age_s": None if observed is None else max(0, monotonic() - observed),
            "checking": checking,
            "can_check": bool(actions.configured and actions.running is None
                              and not self.closed and not self.closing and not self.power_busy()),
            "detail": {"unconfigured": "Room health checks are not set up on this panel.",
                       "unavailable": "The room computer did not answer."}.get(state, ""),
        }

    def refresh_status(self):
        return self.room_diagnostics()["can_check"] and self.room_actions.start("status")

    def choose(self, key, value):
        """Change one saved setting; the page and the website follow."""
        if not valid_setting(key, value):
            raise ValueError("Unknown setting")
        if value == self.settings[key]:
            return
        self.settings[key] = value
        if self.preferences:
            self.preference_error = None
            self.preferences.save(self.settings)
        if key in ("theme", "light_at", "dark_at"):
            self.theme = None  # apply now, even within a minute of the last touch
            self.set_theme()
        else:
            self.activity()
            self.render()
        self.emit("setting_changed", key=key, value=value)

    def open_lighting_help(self):
        if self.handoff_busy():
            return
        changed = (self.support_open
                   or self.support_commands_visible or self.support_page != 0 or self.support_step != 0)
        self.support_page = 0
        self.support_step = 0
        self.support_commands_visible = self.support_open = False
        if self.mode == "health" and self.advanced_page == "system" and changed:
            self.rebuild_advanced_detail()
        else:
            self.open_advanced("system")

    def preference_summary(self):
        error = (
            self.preferences.error if self.preferences else None
        ) or self.preference_error
        if error:
            return "Appearance settings could not be saved or loaded; current choices still work."
        # Saving is silent when it works; only a problem or a preview is worth a line.
        return "" if self.preferences else "Preview: choices last for this session only."

    def start_worker(self, legacy_return=False, check_restart=False):
        if self.legacy_active() or self.worker is not None:
            return
        if self.ownership_blocked() and not (legacy_return or check_restart):
            self.lighting_feedback(self.recovery_snapshot().get("detail", "Lighting needs staff attention."))
            return
        self.legacy_returning = legacy_return
        path = os.path.join(
            os.path.dirname(os.path.abspath(__file__)), "scr_touch_panel_lights.py"
        )
        receipt = self.args.journal + ".lights-" + uuid.uuid4().hex[:8] + ".jsonl"
        command = [
            sys.executable,
            "-u",
            "-B",
            path,
            "--receipt",
            receipt,
            "--parent-pid",
            str(os.getpid()),
            "--expected-master",
            self.args.expected_master,
        ]
        if self.args.status_url:
            command.extend(["--status-url", self.args.status_url])
        self.release_confirmed = self.light_changes_requested = False
        self.worker_started, self.helper_stopping_at = monotonic(), None
        try:
            self.worker = subprocess.Popen(
                command,
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=sys.stderr,
                close_fds=True,
                bufsize=0,
            )
            if isinstance(self.worker.stdin, FileIO) and sys.platform.startswith("linux"):
                os.set_blocking(self.worker.stdin.fileno(), False)
        except OSError:
            if self.worker is not None:
                self.worker.stdin.close()
                self.worker.terminate()  # No acquire or hardware command was sent.
            self.worker = None
            self.light_state = "failed"
            if legacy_return:
                self.legacy_returning = False
                self.recovery.mark_uncertain("The lighting helper could not start. Press Check connection to try again.")
            self.status_text.set("Lighting helper could not start. Open Settings → System.")
            self.lighting_feedback("Lighting unavailable; helper could not start.")
            return
        self.light_state = "connecting"
        self.set_confirmed("Not checked")
        self.lighting_feedback("Checking the current light settings…")
        self.worker_buffer = ""
        self.worker_ready = False
        self.light_capabilities = {}
        self.blinds_connected = False

    def set_confirmed(self, text, response=None):
        """Record what the lights confirmed; without a reply nothing is confirmed now."""
        self.confirmed_light = text
        self.confirmed_at = monotonic() if response else None
        self.confirmed_power = confirmed_power(response) if response else None
        self.confirmed_scene = confirmed_scene(response) if response else None
        if response:
            self.confirmed_fixture_words = response.get("fixture_words")

    def request(self, action, arguments=None):
        recovery = self.recovery
        if (
            self.pending
            or recovery.error
            or not self.worker
            or self.worker.poll() is not None
            or not self.worker_ready
        ):
            return False
        if self.legacy_active():
            return False
        if action in WRITES and self.restart_interlock():
            return False
        self.request_seq += 1
        item = {
            "version": 1,
            "request_id": self.run_id + ":" + str(self.request_seq),
            "action": action,
            "arguments": arguments or {},
            "sent_monotonic_s": monotonic(),
        }
        self.emit("light_requested", request=item)
        if action in WRITES or action == "return_legacy":
            try:
                recovery.begin_write(item["request_id"], returning=action == "return_legacy",
                                     blind=action == "blind")
            except (RuntimeError, ValueError) as error:
                self.status_text.set(str(error))
                return False
            # A lost pipe response must never permit an unverified controller handoff.
            self.light_changes_requested = True
        elif action == "release":
            self.release_confirmed = False
        self.pending = item
        if recovery.pending:
            self.unsent_request = item
            self.unsent_request_at = monotonic()
        elif not self.send_request(item):
            return False
        if action in LIGHT_WRITES:
            self.light_command_revision = self.light_command_revision + 1
        return True

    def write_helper(self, value):
        raw = (json.dumps(value) + "\n").encode("utf-8")
        # One small atomic pipe write; a stuck helper must never block Tk.
        if len(raw) > 4096 or self.worker.stdin.write(raw) != len(raw):
            raise OSError("Lighting helper pipe is busy")
        self.worker.stdin.flush()

    def send_request(self, item):
        item["sent_monotonic_s"] = monotonic()
        try:
            self.write_helper(item)
        except (IOError, OSError) as error:
            self.fail_worker("Light adapter disconnected: " + str(error),
                             "The controller response was lost. Check the previous operation.")
            return False
        return True

    def poll_journal(self):
        journal = self.journal
        if journal is None:
            return
        for sequence in journal.poll():
            if sequence == self.power_sequence:
                self.power_checkpoint_saved = True
        error = journal.error or (
            journal.output_error if not self.args.journal else None
        )
        if error:
            self.status_text.set("Panel journal unavailable: " + error)

    def fail_worker(self, message, lost="Lighting confirmation was lost. Check the previous controller."):
        """The one way a helper failure ends: nothing pending, nothing resent, helper told to stop.

        State changes come first, so a later display error cannot leave a command pending."""
        self.pending = self.unsent_request = None
        self.light_state = "failed"
        self.worker_ready = False
        self.worker_buffer = ""
        try:
            self.command_lost(lost)
        except (RuntimeError, ValueError):
            pass  # The recovery file keeps its own error; controls stay blocked.
        if self.worker and self.worker.poll() is None and not self.worker.stdin.closed:
            try:
                self.worker.stdin.close()
            except (IOError, OSError):
                pass
        self.cancel_intent()
        self.status_text.set(message)
        self.lighting_feedback(RECONNECTING if self.reconnect_after_exit else "Lighting unavailable. Press Check connection to try again.")
        self.update_light_buttons()

    def poll_worker(self):
        if self.closed:
            return
        started = monotonic()
        try:
            self.poll_worker_once()
        except Exception as error:
            self.fail_worker("Lighting stopped responding. No command will be repeated.",
                             "Lighting recovery could not be confirmed. Ask at the CSCMS Suite (CII 7015).")
            self.emit("lighting_recovery_error", detail=str(error)[:240])
        finally:
            if not self.closed:
                self.note_slow_ui("poll_worker", started, self.worker_poll_due)
                self.worker_poll_due = monotonic() + 0.1
                self.root.after(100, self.poll_worker)

    def poll_worker_once(self):
        """One tick of the light path. The order matters and is fixed."""
        if self.closed:
            return
        self.poll_legacy()
        if self.closed:
            return
        self.poll_journal()
        self.poll_ancillary()
        self.check_handoff_save()
        self.flush_unsent_request()
        worker = self.worker
        if worker:
            self.watch_worker(worker)
            self.read_worker(worker)
            self.handle_replies()
            if worker.poll() is not None and self.worker_exited(worker):
                return  # the panel finished closing
        self.reconnect_when_due()
        if not self.pending and self.queued_intent and self.intent_timer is None:
            self.dispatch_intent()
        self.show_recovery_saved()

    def poll_ancillary(self):
        """Power, room status, room actions and weather: one failing never stops the light path."""
        polls = ("poll_power", "poll_room_actions", "poll_weather")
        if self.mode == "health" and self.health_pending is not None:
            polls = ("update_health",) + polls
        for name in polls:
            try:
                getattr(self, name)()
            except Exception as error:
                self.emit("ancillary_poll_error", poll=name, detail=str(error)[:240])

    def check_handoff_save(self):
        """Legacy starts only once the handoff is saved; a slow or failed save stops it."""
        recovery = self.recovery
        if self.release_target == "legacy_save" and recovery.pending and monotonic() - self.legacy_save_started > 10:
            self.release_target = None
            recovery.mark_uncertain("Legacy handoff could not be saved in time. Ask at the CSCMS Suite (CII 7015).")
            self.fail_worker("Lighting handoff save did not finish. Legacy has not started. Press Check connection to try again.")
        if self.release_target == "legacy_save" and not recovery.pending:
            self.release_target = None
            if recovery.error:
                self.fail_worker("Lighting handoff could not be saved. Ask at the CSCMS Suite (CII 7015).")
            else:
                self.show("original")

    def flush_unsent_request(self):
        """Send a request held back until its recovery checkpoint was saved."""
        recovery = self.recovery
        unsent = self.unsent_request
        if unsent is not None:
            if recovery.error or monotonic() - self.unsent_request_at > 10:
                self.fail_worker("Lighting save did not finish. No command was sent.")
            elif not recovery.pending:
                self.unsent_request = None
                self.send_request(unsent)

    def watch_worker(self, worker):
        """Startup and reply deadlines, and the heartbeat that keeps the helper's lease."""
        if (
            self.light_state == "connecting"
            and not self.worker_ready
            and monotonic() - self.worker_started > 30
        ):
            # No acquire or setter has been sent before initialization.
            worker.terminate()
            self.fail_worker("Lighting helper startup timed out. Original fallback remains available.")
            self.lighting_feedback("Lighting unavailable; helper startup timed out.")
        if self.pending and monotonic() - self.pending.get("sent_monotonic_s", monotonic()) > 35:
            self.fail_worker("Lighting response timed out. Result unconfirmed; no retry.")
        if worker.stdin.closed:
            self.helper_stopping_at = self.helper_stopping_at or monotonic()
            if monotonic() - self.helper_stopping_at > 45:
                worker.kill()  # told to stop but hung: its own deadline was 30 s
        if (
            worker.poll() is None
            and not worker.stdin.closed
            and monotonic() - self.last_heartbeat >= 2
        ):
            try:
                self.write_helper({
                    "version": 1,
                    "action": "heartbeat",
                    "sent_monotonic_s": monotonic(),
                })
                self.last_heartbeat = monotonic()
            except (IOError, OSError):
                pass

    def read_worker(self, worker):
        try:
            while select.select([worker.stdout], [], [], 0)[0]:
                chunk = os.read(worker.stdout.fileno(), 8192)
                if not chunk:
                    break
                self.worker_buffer += chunk.decode("utf-8")
                if len(self.worker_buffer) > 8192:
                    raise ValueError("Adapter reply too large")
        except (IOError, OSError, ValueError, UnicodeError):
            self.fail_worker("Unreadable lighting reply.")

    def handle_replies(self):
        """Parse each complete reply line; anything malformed ends the helper safely."""
        while "\n" in self.worker_buffer:
            line, self.worker_buffer = self.worker_buffer.split("\n", 1)
            try:
                response = json.loads(line)
            except (ValueError, RecursionError):
                self.fail_worker("Invalid lighting reply.")
                return
            if not isinstance(response, dict) or (
                "detail" in response and not isinstance(response["detail"], str)
            ) or (
                response.get("baseline") is not None
                and not isinstance(response["baseline"], str)
            ) or (
                "capabilities" in response and (
                    not isinstance(response["capabilities"], dict)
                    or any(type(value) is not bool for value in response["capabilities"].values())
                )
            ) or (
                "programme" in response and response["programme"] not in (None, "Sun", "Circ")
            ) or (
                "blinds_connected" in response and type(response["blinds_connected"]) is not bool
            ):
                self.fail_worker("Invalid lighting reply.")
                return
            if (
                response.get("version") == 1
                and response.get("state") == "initialized"
                and not self.worker_ready
                and self.light_state == "connecting"
            ):
                self.worker_ready = True
                self.adapter_metadata(response)
                if self.release_target or self.closing:
                    action = "release"
                elif self.legacy_returning:
                    action = "return_legacy"
                else:
                    action = "acquire"
                self.request(action)
                continue
            if (
                not self.pending
                or response.get("request_id") != self.pending["request_id"]
            ):
                continue
            expected = HELPER_ACTIONS.get(self.pending["action"])
            if (expected is None or response.get("version") != 1
                    or response.get("state") not in (expected, "failed")):
                self.fail_worker("Invalid lighting reply.")
                continue
            self.handle_result(response)

    def handle_result(self, response):
        """The reply to the pending request: record it, show it, then move on."""
        completed_request, self.pending = self.pending, None
        action = completed_request["action"]
        self.emit("light_result", result=response)
        state = response["state"]
        # Status refused a Sun/Circ request: nothing was sent and the helper stays.
        status_offline = (state == "failed" and response.get("status_offline") is True
                          and response.get("outcome_unknown") is False)
        self.adapter_metadata(response)
        self.confirmed_intent = (
            (action, completed_request["arguments"])
            if state == "completed" and action in UNDOABLE
            else None
        )
        self.light_state = {
            "completed": "ready",
            "released": "disconnected",
            "checked": "failed" if self.ownership_blocked() else "ready",
        }.get(state, "ready" if status_offline else state)
        detail = response.get("detail", "Lighting ready.")
        if status_offline:
            detail = "Sun and Circ are unavailable: the room service is offline. On, off and scenes still work."
        elif state == "failed":
            # Full exception text remains in the emitted result/receipt.
            # Keep the touch feedback bounded, even for verbose ROS errors.
            detail = (BLINDS_UNCONFIRMED if action == "blind" else
                      "That change could not be confirmed." if action in LIGHT_WRITES else
                      "Lighting could not be read.")
        if state == "completed" and action not in ("programme", "blind"):
            self.set_confirmed(light_selection(action, completed_request["arguments"]), response)
            detail = "Light settings confirmed."
        elif state == "completed" and action == "programme":
            self.set_confirmed("Programme request accepted; live state unavailable")
        elif state == "ready" or (state == "checked" and response.get("stable") is True):
            if state == "ready":
                detail = "Lighting ready."
            baseline = response.get("baseline")
            self.set_confirmed(baseline + " scene" if baseline in PRESETS else "Current room settings",
                               response)
            if self.confirmed_scene == "Gradient":
                self.confirmed_light = "Gradient scene"
        elif state == "released":
            self.set_confirmed("Session ended")
        self.sliders_follow(action, completed_request["arguments"], response)
        self.remember_for_undo(action, completed_request["arguments"], response)
        self.lighting_feedback(detail)
        self.recovery_result(completed_request, response)
        self.status_text.set("" if state in ("ready", "completed", "checked") or status_offline else detail)
        if action == "release":
            self.release_confirmed = state == "released" and response.get("preserved") is True
            if self.power and self.power.phase == "restoring":
                if self.release_confirmed:
                    self.power_cleanup_confirmed = True
                else:
                    self.power.fail(
                        "Lighting cleanup is unconfirmed. Power action cancelled."
                    )
            if not self.release_confirmed:
                self.light_state = "failed"
                self.release_target = None
                self.status_text.set(
                    "Lighting release unconfirmed. Stay here; inspect the receipt before further control."
                )
        elif self.release_target and state != "failed":
            self.request("release")
        elif state == "failed" and not status_offline:
            self.release_target = None
            self.cancel_intent()
            self.status_text.set(detail if action == "blind" else detail + (" " + RECONNECTING if self.reconnect_after_exit else " Press Check connection to try again."))
        elif self.queued_intent and self.intent_timer is None:
            self.dispatch_intent()
        self.update_light_buttons()

    def worker_exited(self, worker):
        """The helper ended. Returns True when that finished closing the panel."""
        lost = "The lighting helper stopped before ownership or a command was confirmed."
        if self.pending or self.light_state != "disconnected":
            self.fail_worker("Lighting helper stopped. Press Check connection to try again.", lost)
            if self.reconnect_after_exit:
                self.status_text.set(RECONNECTING)
        else:
            self.command_lost(lost)
        self.worker = None
        target, self.release_target = self.release_target, None
        if self.closing:
            self.finish_close()
            return True
        if self.reconnect_after_exit:
            self.reconnect_after_exit = False
            if target is None and not self.ownership_blocked():
                self.start_worker()  # Read-only acquire; the failed command is never repeated.
        if target == "original":
            safe = (
                worker.returncode == 0 and self.release_confirmed
            )
            if safe:
                self.show("original")
            else:
                self.status_text.set(
                    "Lighting release unconfirmed. Check the receipt before switching controllers."
                )
        elif target == "power":
            self.power_after_release(worker.returncode)
        elif target == "check_connection":
            self.start_worker(legacy_return=True)
        self.update_light_buttons()
        return False

    def show_recovery_saved(self):
        recovery = self.recovery
        saved = (recovery.pending, recovery.error, recovery.state["revision"])
        if saved != self.recovery_displayed:
            self.recovery_displayed = saved
            if recovery.error:
                self.fail_worker("Lighting state could not be saved. Ask at the CSCMS Suite (CII 7015).")
            else:
                self.update_light_buttons()

    def begin_hold(self, event):
        self.cancel_hold()
        self.hold_origin = (event.x_root, event.y_root)
        self.hold = self.root.after(2000, self.return_from_blank)

    def return_from_blank(self):
        page = self.blank_advanced_return
        if page:
            self.open_advanced(page)
        else:
            self.show(self.blank_return)

    def move_hold(self, event):
        if self.hold_origin and (
            (event.x_root - self.hold_origin[0]) ** 2
            + (event.y_root - self.hold_origin[1]) ** 2
            > 40**2
        ):
            self.cancel_hold()

    def cancel_hold(self):
        if self.hold is not None:
            self.root.after_cancel(self.hold)
        self.hold = self.hold_origin = None

    def tick(self):
        if self.closed:
            return False
        self.set_theme()
        set_changed(
            self.visitor_time,
            (
                time.strftime("%H:%M")
                if self.settings["clock_format"] == "24"
                else time.strftime("%I:%M %p").lstrip("0")
            ),
        )
        set_changed(self.visitor_date, time.strftime("%A, %d %B %Y"))
        if self.advanced_page in ("screen", "appearance", "clock"):
            set_changed(self.preference_text, self.preference_summary())
        self.update_connection_badges()
        self.update_blind_buttons()
        self.update_recovery_view()
        self.update_navigation_buttons()
        self.refresh_confirmation_age()
        self.twin_refresh()
        self.update_idle()
        self.start_weather()
        self.update_weather()
        if (self.advanced_page == "clock" and self.weather_good is not None
                and monotonic() - self.weather_good > 1800):
            set_changed(self.weather_text, "Weather older than 30 minutes:\n" + self.weather_last_text)
        self.update_health()

    def close(self, reason):
        if self.closed or self.closing:
            return
        if not self.args.windowed and reason in ("escape", "window_close"):
            self.show("original")
            return
        if self.power_busy() and self.power.phase != "executing":
            self.power.fail("Power action cancelled while the panel is closing.")
        self.closing = reason
        if self.control_bridge:
            self.control_bridge.close()
            self.control_bridge = None
        if self.weather_worker and self.weather_worker.poll() is None:
            self.weather_worker.kill()
        self.cancel_intent()
        if self.worker and self.light_state in ("ready", "applying", "connecting"):
            self.release_target = "close"
            self.status_text.set("Closing panel. Keeping current light settings...")
            if not self.pending:
                self.request("release")
        elif self.worker:
            self.worker.stdin.close()
        else:
            self.finish_close()

    def finish_close(self):
        if not self.closed:
            if self.recovery.pending:
                self.root.after(50, self.finish_close)
                return
            if self.legacy_process is not None or self.legacy_previous_pid is not None:
                self.stop_legacy()
                self.root.after(50, self.finish_close)
                return
            if self.preferences:
                self.preferences.close()
                if not self.preferences.done.is_set():
                    self.root.after(50, self.finish_close)
                    return
            if self.weather_worker:
                if self.weather_worker.poll() is None:
                    self.weather_worker.kill()
                    self.root.after(50, self.finish_close)
                    return
                self.weather_worker.stdout.close()
                if self.weather_worker.stderr:
                    self.weather_worker.stderr.close()
                self.weather_worker = None
            if not self.journal.closing:
                self.emit(
                    "panel_closed",
                    reason=self.closing or "mainloop_exit",
                    light_state=self.light_state,
                )
                self.journal.close()
            if not self.journal.done.is_set():
                self.root.after(50, self.finish_close)
                return
            self.poll_journal()
            try:
                if sys.stderr is not None:
                    if self.journal.error:
                        sys.stderr.write(
                            "Panel journal shutdown failed: " + self.journal.error + "\n"
                        )
                    if self.preferences and self.preferences.error:
                        sys.stderr.write(
                            "Appearance settings shutdown failed: "
                            + self.preferences.error
                            + "\n"
                        )
                    sys.stderr.flush()
            except (IOError, OSError, ValueError):
                pass  # A broken diagnostic stream must not interrupt completed cleanup.
            self.closed = True
            if self.worker:
                self.worker.stdin.close()
            # Cancel only: widgets delete their own callbacks when destroyed (doing both raises).
            for timer in self.root.tk.call("after", "info"):
                self.root.tk.call("after", "cancel", timer)
            try:
                self.root.destroy()
            except tk.TclError:
                self.root.quit()  # never stay half-destroyed on screen


def arguments(argv=None):
    """The command line, checked."""
    app = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    parser = argparse.ArgumentParser(description=__doc__)

    def option(name, text, **kwargs):
        parser.add_argument(name, help=text, **kwargs)

    option("--windowed", "Local 1280x800 review without screen-size enforcement", action="store_true")
    option("--live-lights", "Control the room lights; needs Linux, --journal and --expected-master", action="store_true")
    option("--expected-master", "Approved ROS_MASTER_URI", default=os.environ.get("SCR_PANEL_MASTER"))
    option("--status-url", "Existing Status service for Sun and Circ", default=os.environ.get("SCR_STATUS_URL"))
    option("--room-action-host", "user@host that runs room/room_action.py for this panel's key",
           default=os.environ.get("SCR_ROOM_ACTION_HOST"))
    option("--room-action-key", "Restricted SSH key for room actions (default ~/.ssh/scr_room_action)",
           default=os.environ.get("SCR_ROOM_ACTION_KEY"))
    option("--control-socket", "Private socket for the room website")
    option("--journal", "New private JSONL event journal")
    option("--preferences", "Private file for the saved settings")
    option("--lighting-state", "Private file recording who controls the lights")
    option("--classic-dir", "The original app's main.py directory", default=app)
    option("--classic-python", "Interpreter for the original app", default="/usr/bin/python3")
    option("--weather-latitude", "Forecast location, -90..90 degrees", type=float)
    option("--weather-longitude", "Forecast location, -180..180 degrees", type=float)
    option("--weather-name", "Forecast area label", default="Local area")
    option("--timezone", "Timezone for the clock and theme schedule", default="America/New_York")
    option("--logo", "Logo image", default=os.path.join(app, "assets", "lesa-logo.jpeg"))
    args = parser.parse_args(argv)
    if (
        (args.weather_latitude is None) != (args.weather_longitude is None)
        or args.weather_latitude is not None
        and not (
            -90 <= args.weather_latitude <= 90 and -180 <= args.weather_longitude <= 180
        )
    ):
        parser.error("Weather needs both valid latitude and longitude")
    if args.live_lights and not (args.journal and args.expected_master and sys.platform.startswith("linux")):
        parser.error("Live lights need Linux, --journal and --expected-master")
    return args


def main(argv=None):
    args = arguments(argv)
    os.environ["TZ"] = args.timezone
    if hasattr(time, "tzset"):
        time.tzset()
    panel = Panel(args)
    signal.signal(
        signal.SIGTERM, lambda signum, frame: panel.close("signal_%d" % signum)
    )
    signal.signal(
        signal.SIGINT, lambda signum, frame: panel.close("signal_%d" % signum)
    )
    try:
        panel.root.mainloop()
    finally:
        if not panel.closed:
            if panel.worker:
                panel.worker.stdin.close()
                panel.worker.wait()
            panel.journal.close()
            panel.journal.thread.join(timeout=2)
            panel.finish_close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
