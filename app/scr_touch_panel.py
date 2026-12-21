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
import signal
import sys
import time
import tkinter as tk
import traceback
import uuid
import weather as weather_data
from design_tokens import THEMES
from event_journal import EventJournal
from io import BytesIO
from panel_common import (
    FONT, Job, alive, boot_identity, clock_time, enabled, health,
    scheduled_theme, set_changed, update,
)
from panel_guidance import PanelGuidance
from panel_helper import PanelHelper
from panel_lights import PanelLights
from panel_power import PanelPower, PowerActions
from panel_recovery import PanelRecovery
from panel_screensaver import PanelScreensaver
from panel_twin import PanelTwin
from panel_views import PanelViews
from panel_widgets import PanelWidgets
from preferences import Preferences, load as load_preferences, valid as valid_setting
from room_actions import RoomActions
from scr_touch_panel_lights import PRESETS
from time import monotonic
from tkinter.font import Font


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


class Panel(PanelWidgets, PanelLights, PanelHelper, PanelRecovery, PanelPower, PanelViews, PanelScreensaver, PanelGuidance, PanelTwin):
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
    weather_good = weather_last_text = None
    weather_reading = weather_rendered_minute = None
    weather_checked, weather_refresh_failed = -900, False
    health_at, health_cache = -10, {}
    # Widgets of the page on screen. update() and alive() ignore those of a page that is gone.
    root = page_title = legacy_home = guide_footer_navigation = footer_status = connection_badge = None
    diagnostics_rows = idle_lights = twin_canvas = feedback_message = light_feedback_card = home_blind_row = None
    legacy_button = recovery_label = blind_status_label = system_blind_status_label = None
    recovery_button = restart_button = services_button = power_cycle_button = None
    weather_symbol = weather_symbol_size = weather_symbol_key = weather_symbol_item = weather_notice = None
    daylight_label = daylight_canvas = daylight_drawn = None
    weather_metric_cells = weather_metric_values = ()
    programme_buttons = light_buttons = scene_marks = home_power_buttons = blind_buttons = power_buttons = ()
    navigation_buttons = rail_buttons = ()

    def __init__(self, args):
        self.args = args
        self.settings, self.preference_error = load_preferences(args.preferences)
        self.resources, self.forecast = Job(health), Job(weather_data.fetch)
        self.preferences = Preferences(args.preferences) if args.preferences else None
        self.started, self.run_id = monotonic(), uuid.uuid4().hex
        self.boot_id, self.last_touch = boot_identity(), self.started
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
        for child in self.root.winfo_children():
            if child != self.dock:
                child.destroy()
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
        self.footer = self.fixed(self.main, height=64, side="bottom", fill="x", padx=28, pady=(0, 6))
        status = self.label(self.footer, size=16, muted=True)
        self.footer_status = status
        status.config(textvariable=self.status_text)
        self.wrap_label(status)
        status.pack(side="left", fill="both", expand=True)
        self.body = tk.Frame(self.main, bg=self.bg)
        self.body.pack()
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

    def legacy_bar(self):
        """The strip over the original app's own 144 px banner: where you are, and the way back."""
        for child in self.dock.winfo_children():
            child.destroy()
        self.dock.configure(bg=self.bg)
        if self.artwork:
            tk.Label(self.dock, image=self.artwork, bg="white", bd=0, padx=8).pack(side="left", padx=(24, 0))
        words = tk.Frame(self.dock, bg=self.bg)
        words.pack(side="left", padx=24)
        self.label(words, "Legacy", 30).pack(anchor="w")
        self.label(words, "The original room app. Home checks the lights and returns to Beta.", 16, True).pack(anchor="w")
        self.legacy_home = self.button(self.dock, "Home", self.open_home, True)
        self.legacy_home.config(image=self.icon("home", self.selected_ink, 24), compound="left")
        self.legacy_home.pack(side="right", padx=24, ipadx=36, ipady=8)
        self.dock.geometry("1280x144+0+0")
        self.dock.deiconify()
        self.dock.lift()
        self.update_navigation_buttons()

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
        for button in self.navigation_buttons + [self.legacy_home]:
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
        """Draw the current page afresh. Nothing is kept, so a page can never show old values."""
        self.cancel_intent()
        if self.mode == "original":
            self.root.withdraw()
            self.legacy_bar()
            return
        self.dock.withdraw()
        if self.root.state() == "withdrawn":
            self.root.deiconify()
            self.root.lift()
        if alive(self.guide_footer_navigation):
            self.guide_footer_navigation.destroy()
        self.footer_status.pack(side="left", fill="both", expand=True)
        blank = self.mode == "black"
        if blank or self.idle_active:
            for part in (self.rail, self.rail_edge, self.banner, self.footer):
                part.pack_forget()
        elif not self.rail.winfo_manager():
            self.rail.pack(side="left", fill="y", before=self.main)
            self.rail_edge.pack(side="left", fill="y", before=self.main)
            self.banner.pack(fill="x", padx=28, pady=(12, 4), before=self.body)
            self.footer.pack(side="bottom", fill="x", padx=28, pady=(0, 6), before=self.body)
        previous, self.body = self.body, tk.Frame(self.main, bg="black" if blank else self.bg)
        self.light_buttons, self.home_power_buttons, self.blind_buttons = [], [], []
        self.programme_buttons, self.scene_marks, self.power_buttons = [], [], []
        try:
            (self.blank_view if blank else self.screensaver_view if self.idle_active else
             self.advanced_view if self.advanced_page else getattr(self, self.mode + "_view"))()
        except Exception:
            self.body.destroy()
            self.body = previous
            raise
        previous.destroy()
        self.body.pack(fill="both", expand=True, padx=0 if blank else 28)
        self.root.focus_set()
        if self.idle_active:
            self.install_wake_bindings()
        self.update_navigation_buttons()

    def blank_view(self):
        """Black pixels; holding still for two seconds brings the last page back."""
        hint = self.label(self.body, "Hold anywhere for 2 seconds to return", 13)
        hint.config(fg="#808080")
        hint.place(relx=0.5, rely=1, y=-18, anchor="s")
        for widget in (self.body, hint):
            widget.bind("<ButtonPress-1>", self.begin_hold)
            widget.bind("<ButtonRelease-1>", lambda event: self.cancel_hold())
            widget.bind("<B1-Motion>", self.move_hold)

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

    def preference_summary(self):
        error = (
            self.preferences.error if self.preferences else None
        ) or self.preference_error
        if error:
            return "Appearance settings could not be saved or loaded; current choices still work."
        # Saving is silent when it works; only a problem or a preview is worth a line.
        return "" if self.preferences else "Preview: choices last for this session only."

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
            clock_time(datetime.datetime.now(), self.settings["clock_format"]),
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
