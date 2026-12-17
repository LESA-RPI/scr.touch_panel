"""Room, lighting and settings views for the Tk owner."""

from room_controls import BLIND_ACTIONS
from panel_version import BUILD_COMMIT
from room_controls import LIGHTING_TABS
from room_controls import UNAVAILABLE_LIGHTING, BLINDS_UNAVAILABLE
from room_controls import SCENES, GRADIENT, PROGRAMMES, WEBSITE_URL, PREVIOUS_ON
from room_controls import ROOM_NETWORK_NAME, ROOM_NETWORK_PASSWORD
from touch_slider import TouchSlider
from panel_version import VERSION
import os
import time
import tkinter as tk
from panel_common import ADVANCED_PAGES, SETTINGS_PAGES, CHANNELS, CHANNEL_COLOURS


class PanelViews:
    def room_view(self):
        """Home: lights first, room state in words, clock and weather beside."""
        self.blind_buttons = []
        row = tk.Frame(self.body, bg=self.bg)
        row.pack(fill="both", expand=True, pady=(14, 8))
        row.columnconfigure(0, weight=58, uniform="home")
        row.columnconfigure(1, weight=42, uniform="home")
        row.rowconfigure(0, weight=1)
        left, right = tk.Frame(row, bg=self.bg), tk.Frame(row, bg=self.bg)
        left.grid(row=0, column=0, sticky="nsew", padx=(0, 36))
        right.grid(row=0, column=1, sticky="nsew")
        self.label(left, "Lights", 25).pack(anchor="w", pady=(0, 12))
        power = tk.Frame(left, bg=self.bg, height=150)
        power.pack(fill="x")
        power.grid_propagate(False)
        power.rowconfigure(0, weight=1)
        for column, (title, action, kind) in enumerate((
            ("Lights on", self.lights_on, "on"),
            ("Lights off", lambda: self.preset("Off"), "off"),
        )):
            power.columnconfigure(column * 2, weight=1, uniform="power")
            if column:
                power.columnconfigure(1, minsize=16)
            button = self.button(power, title, action)
            button.config(font=(self.font_family, 24), compound="top", pady=18,
                          image=self.icon(kind, self.icon_colour, 40))
            button.grid(row=0, column=column * 2, sticky="nsew")
            self.light_buttons.append(button)
            self.home_power_buttons.append((button, kind, title))
        self.feedback_card(left, padding=14)
        more = self.button(left, "More light settings  ›", lambda: self.open_advanced("lighting"))
        more.config(font=(self.font_family, 17), anchor="w", bg=self.bg, highlightbackground=self.bg,
                    activebackground=self.pressed_colour(), padx=0, pady=10)
        more.pack(anchor="w", pady=(8, 0))
        self.light_buttons.append(more)
        if self.blinds_display == "disabled":
            blinds = tk.Frame(left, bg=self.bg)
            blinds.pack(fill="x", side="bottom")
            heading = tk.Frame(blinds, bg=self.bg)
            heading.pack(fill="x")
            self.label(heading, "Blinds", 21).pack(side="left")
            caption = self.label(heading, self.blind_state()["detail"], 16, True)
            caption.pack(side="left", padx=(14, 0))
            self.blind_status_label = caption
            # Built always; shown only while the blind controls are connected.
            buttons = tk.Frame(blinds, bg=self.bg, height=68)
            self.home_blind_row = buttons
            buttons.grid_propagate(False)
            if True:
                buttons.rowconfigure(0, weight=1)
                for column, (name, label) in enumerate(BLIND_ACTIONS):
                    buttons.columnconfigure(column * 2, weight=1, uniform="blinds")
                    if column:
                        buttons.columnconfigure(column * 2 - 1, minsize=12)
                    button = self.button(buttons, label, lambda name=name: self.blind_command(name))
                    button.config(font=(self.font_family, 18))
                    button.grid(row=0, column=column * 2, sticky="nsew")
                    self.blind_buttons.append(button)
        side = tk.Frame(right, bg=self.surface, highlightthickness=1, highlightbackground=self.border)
        side.pack(fill="both", expand=True)
        inner = tk.Frame(side, bg=self.surface)
        inner.pack(fill="both", expand=True, padx=24, pady=20)
        place = self.label(inner, getattr(self.args, "weather_name", "Local time"), 16, True)
        place.config(bg=self.surface)
        place.pack(anchor="w")
        clock = self.label(inner, size=64)
        clock.config(textvariable=self.visitor_time, bg=self.surface)
        clock.pack(anchor="w", pady=(4, 0))
        date = self.label(inner, size=21)
        date.config(textvariable=self.visitor_date, bg=self.surface)
        self.wrap_label(date).pack(fill="x", pady=(0, 14))
        self.weather_contents(inner, compact=True)
        self.update_light_buttons()
        if self.ownership_blocked():
            self.status_text.set("Lighting ownership needs to return before these controls can be used.")

    def advanced_view(self):
        shell = self.body
        self.advanced_shell = shell
        self.advanced_sidebar_buttons = []
        self.advanced_detail = None
        self.advanced_detail_key = None
        sidebar = tk.Frame(shell, bg=self.bg, width=250)
        self.advanced_sidebar = sidebar
        sidebar.pack_propagate(False)
        sidebar.grid_propagate(False)
        sidebar.columnconfigure(0, weight=1)
        for index, (label, page) in enumerate(SETTINGS_PAGES):
            button = self.button(
                sidebar,
                label,
                lambda page=page: self.open_advanced(page),
                self.advanced_page == page,
            )
            button.config(
                font=(self.font_family, 17, "bold" if self.advanced_page == page else "normal"),
                anchor="w",
                padx=14,
                pady=14,
                image=self.icon(
                    "date" if page == "clock" else page,
                    self.ink,
                    24,
                ),
                compound="left",
            )
            button.grid(row=index, column=0, sticky="ew", pady=(0, 8))
            self.advanced_sidebar_buttons.append((button, page))
        self.rebuild_advanced_detail()

    def rebuild_advanced_detail(self):
        """Keep the sidebar mapped while replacing only the selected tool."""
        shell = self.body
        previous = self.advanced_detail
        old_key = self.advanced_detail_key
        self.remember_detail()
        sidebar = self.advanced_sidebar
        if self.advanced_page == "lighting":
            sidebar.pack_forget()
        elif not sidebar.winfo_manager():
            if previous is not None and previous.winfo_manager():
                sidebar.pack(side="left", fill="y", padx=(0, 28), pady=(10, 0), before=previous)
            else:
                sidebar.pack(side="left", fill="y", padx=(0, 28), pady=(10, 0))
        for button, page in self.advanced_sidebar_buttons:
            selected = self.advanced_page == page
            if getattr(button, "_tool_current", None) != selected:
                button._tool_current = selected
                fg, bg = (self.bg, self.ink) if selected else (self.ink, self.control)
                button.config(
                    font=(self.font_family, 17, "bold" if selected else "normal"),
                    bg=bg,
                    fg=fg,
                    highlightbackground=bg,
                    activebackground=self.pressed_colour(),
                    activeforeground=fg,
                    image=self.icon(
                        "date" if page == "clock" else page,
                        fg,
                        24,
                    ),
                )
        # Every page is built once and kept; a preference change rebuilds it, so the
        # selectors never show an old value (the website can change them too).
        key = (self.lighting_tab if self.advanced_page == "lighting"
               else None if getattr(self, "support_open", False)  # help topics rebuild
               else (self.advanced_page, self.preference_signature()))
        for stale in [k for k in self.detail_cache
                      if isinstance(k, tuple) and k[0] == self.advanced_page and k != key]:
            self.detail_cache.pop(stale)[0].destroy()
        if key is not None and key == old_key:
            self.detail_cache.pop(key, None)
            self.refresh_page()
            return
        cached = (
            self.detail_cache.pop(key, None)
            if key is not None and key != old_key
            else None
        )
        if cached:
            detail, references = cached
            self.__dict__.update(references)
            self.refresh_page()
            if previous is not None:
                previous.pack_forget()
            self.root.focus_set()
            detail.pack(side="left", fill="both", expand=True, pady=(10, 0))
            self.advanced_detail, self.advanced_detail_key = detail, key
            if old_key is None and previous is not None:
                previous.destroy()
            return
        self.clear_page_references()
        detail = tk.Frame(shell, bg=self.bg)
        self.body = detail
        try:
            page = self.advanced_page
            if page == "lighting":
                self.lighting_contents()
            elif page == "system":
                self.system_contents()
            elif page == "about":
                self.about_contents(detail)
            else:
                self.settings_category = page
                self.settings_contents(detail)
                saved = self.label(detail, size=15, muted=True)
                saved.config(textvariable=self.preference_text)
                self.wrap_label(saved).pack(fill="x", pady=(8, 0))
        finally:
            self.body = shell
        if previous is not None:
            previous.pack_forget()
        self.root.focus_set()
        detail.pack(side="left", fill="both", expand=True, pady=(10, 0))
        self.advanced_detail = detail
        self.advanced_detail_key = key
        if previous is not None and (old_key is None or old_key == key):
            self.detail_cache.pop(old_key, None)
            previous.destroy()

    def open_advanced(self, page=None):
        page = page or self.last_advanced_page
        tab = None
        if page in ("white", "scenes", "programmes", "channels"):
            tab = "channels" if page == "scenes" else page
            page = "lighting"
        if page not in dict((key, label) for label, key in ADVANCED_PAGES):
            return
        target = (
            "room" if page == "lighting" else
            "health" if page == "system" else
            "about" if page == "about" else "settings"
        )
        if self.release_target or self.closing:
            return
        if (
            getattr(self, "mode", None) == target
            and getattr(self, "advanced_page", None) == page
        ):
            if tab is not None and tab != self.lighting_tab:
                self.choose_lighting_tab(tab)
            return
        if tab is not None:
            self.lighting_tab = tab
        if page == "system" and getattr(self, "advanced_page", None) != "system":
            self.support_open = self.support_commands_visible = False
        self.last_advanced_page = page
        if page != "lighting":
            self.last_settings_page = page
        self.show(target, advanced_page=page)

    def open_home(self):
        if self.mode != "room" or getattr(self, "advanced_page", None):
            self.show("room")

    def open_lighting(self):
        self.open_advanced("white")

    def choose_lighting_tab(self, tab):
        if tab not in dict((key, label) for label, key in LIGHTING_TABS):
            return
        self.cancel_intent()
        self.lighting_tab = tab
        self.rebuild_advanced_detail()

    def lighting_contents(self):
        # The page header already says Lights: tabs first, then one line on how they behave.
        tabs = self.row_buttons(
            self.body,
            [
                (
                    label,
                    lambda key=key: self.choose_lighting_tab(key),
                    self.lighting_tab == key,
                )
                for label, key in LIGHTING_TABS
            ],
            height=54,
        )
        for button, (label, key) in zip(tabs, LIGHTING_TABS):
            current = self.lighting_tab == key
            fg, bg = (self.bg, self.ink) if current else (self.ink, self.control)
            button.config(font=(self.font_family, 17, "bold" if current else "normal"),
                          fg=fg, bg=bg, highlightbackground=bg, activeforeground=fg)
        if self.lighting_tab == "white":
            self.label(self.body, "Whole room · changes apply when you let go.", 16, True).pack(anchor="w", pady=(0, 6))
        if self.lighting_tab == "white":
            row = tk.Frame(self.body, bg=self.surface)
            row.pack(fill="x", pady=(2, 6))
            preset = self.label(row, PREVIOUS_ON["label"], 17)
            preset.config(font=(self.font_family, 17, "bold"))
            preset.pack(side="left", padx=(16, 12), pady=6)
            self.label(
                row, PREVIOUS_ON["detail"], 14, True
            ).pack(side="left")
            button = self.button(row, "Apply " + PREVIOUS_ON["label"], self.previous_on)
            button.config(font=(self.font_family, 17), pady=6)
            button.pack(side="right", padx=12, pady=4)
            self.light_buttons.append(button)
            self.slider_group(
                self.body,
                "Colour temperature",
                self.cct,
                1600,
                10000,
                100,
                "K",
                compact=True,
            )
            self.slider_group(
                self.body,
                "Light level",
                self.intensity,
                0,
                1900,
                25,
                "of 1,900",
                compact=True,
            )
            self.feedback_card(self.body)
            self.light_feedback_card.pack_configure(side="bottom", before=row)
        elif self.lighting_tab == "scenes":
            self.label(
                self.body, "Choose a room lighting scene.", 16, True
            ).pack(anchor="w", pady=(2, 8))
            grid = tk.Frame(self.body, bg=self.bg)
            grid.pack(fill="x")
            for index, scene in enumerate(SCENES + (GRADIENT,)):
                grid.columnconfigure(index % 2, weight=1, uniform="scene")
                card = tk.Frame(
                    grid,
                    bg=self.surface,
                    highlightthickness=1,
                    highlightbackground=self.border,
                )
                card.grid(
                    row=index // 2,
                    column=index % 2,
                    sticky="nsew",
                    padx=(0, 10) if index % 2 == 0 else 0,
                    pady=(0, 10),
                )
                self.label(card, scene["label"], 20).pack(
                    anchor="w", padx=16, pady=(4, 0)
                )
                note = self.label(card, scene["detail"], 14, True)
                self.wrap_label(note).pack(fill="x", padx=16, pady=(0, 6))
                button = self.button(
                    card, "Apply scene", lambda name=scene["id"]: self.preset(name)
                )
                button.config(font=(self.font_family, 15), pady=5)
                button.pack(fill="x", padx=16, pady=(0, 8), ipady=3)
                button._scene_label = "Apply scene"
                button._gradient = scene["id"] == "Gradient"
                self.light_buttons.append(button)
                self.scene_buttons.append((button, scene["id"]))
            self.feedback_card(self.body)
            self.light_feedback_card.pack_configure(side="bottom", before=grid)
        elif self.lighting_tab == "programmes":
            self.programme_buttons = []
            grid = tk.Frame(self.body, bg=self.bg)
            grid.pack(fill="x", pady=(4, 8))
            for column, programme in enumerate(PROGRAMMES):
                grid.columnconfigure(column, weight=1, uniform="programme")
                card = tk.Frame(
                    grid, bg=self.surface, highlightthickness=1,
                    highlightbackground=self.border,
                )
                card.grid(
                    row=0, column=column, sticky="nsew",
                    padx=(0, 10) if column == 0 else 0,
                )
                self.label(card, programme["label"], 20).pack(
                    anchor="w", padx=16, pady=(10, 4)
                )
                self.wrap_label(self.label(card, programme["detail"], 14, True)).pack(
                    fill="x", padx=16, pady=(0, 10)
                )
                button = self.button(
                    card, "Start " + programme["label"],
                    lambda name=programme["id"]: self.programme_command(name),
                )
                button.config(font=(self.font_family, 17), pady=8)
                button.pack(fill="x", padx=16, pady=(0, 12))
                button._programme = programme["id"]
                self.programme_buttons.append(button)
            stop = self.row_buttons(
                self.body,
                [("Stop programmes", lambda: self.programme_command("Stop"), False)],
                height=64,
            )[0]
            stop._programme = "Stop"
            self.programme_buttons.append(stop)
            self.wrap_label(self.label(
                self.body,
                "Live programme status is unavailable. Manual lighting stops programmes before applying.",
                16, True,
            )).pack(fill="x", pady=(12, 8))
            self.feedback_card(self.body)
            self.light_feedback_card.pack_configure(side="bottom", before=grid)
        else:
            self.channels_view(embedded=True)
        self.update_light_buttons()

    def slider_group(
        self, parent, title, variable, low, high, step, unit, compact=False
    ):
        group = tk.Frame(
            parent,
            bg=self.surface,
            highlightbackground=self.border,
            highlightthickness=1,
        )
        group.pack(fill="x", pady=(0, 6 if compact else 8))
        if not compact:
            self.label(group, title, 18).pack(anchor="w", padx=20, pady=(6, 0))
        row = tk.Frame(group, bg=self.surface, height=60 if compact else 56)
        row.pack(fill="x", padx=20, pady=(6, 0) if compact else (8, 0))
        row.pack_propagate(False)
        minus_area, plus_area = tk.Frame(row, width=64), tk.Frame(row, width=64)
        plus_area.pack(side="right", fill="y")
        minus_area.pack(side="right", fill="y", padx=(8, 8))
        minus_area.pack_propagate(False)
        plus_area.pack_propagate(False)
        minus = self.button(
            minus_area, "-", lambda: self.step_slider(variable, low, high, -step)
        )
        plus = self.button(
            plus_area, "+", lambda: self.step_slider(variable, low, high, step)
        )
        for button in (minus, plus):
            button.config(pady=8)
        minus.pack(fill="both", expand=True)
        plus.pack(fill="both", expand=True)
        if compact:
            caption = tk.Frame(row, bg=self.surface)
            caption.pack(side="left", padx=(0, 20))
            self.label(caption, title, 17).pack(anchor="w")
            self.label(
                caption, "Min {:,} · Max {:,} {}".format(low, high, unit), 13, True
            ).pack(anchor="w")
        value = self.label(row, size=30 if compact else 33)
        value.config(textvariable=variable)
        value.pack(side="left")
        self.label(row, unit, 16, True).pack(side="left", padx=10, anchor="s", pady=12)
        scale = TouchSlider(
            group,
            variable=variable,
            from_=low,
            to=high,
            resolution=step,
            orient="horizontal",
            background=self.surface,
            track=self.control,
            accent=self.accent,
            border=self.border,
            ink=self.ink,
        )
        scale.pack(fill="x", padx=20, pady=(4, 0))
        if not compact:
            limits = tk.Frame(group, bg=self.surface)
            limits.pack(fill="x", padx=20, pady=(4, 8))
            self.label(limits, "Min {:,} {}".format(low, unit), 13, True).pack(side="left")
            self.label(limits, "Max {:,} {}".format(high, unit), 13, True).pack(side="right")
        self.bind_slider(scale, "cct")
        self.light_buttons.extend([minus, plus, scale])

    def channel_view(self):
        self.open_advanced("scenes")

    def channels_view(self, embedded=False):
        if not embedded:
            self.label(self.body, "Lighting channels", 27).pack(anchor="w")
        self.label(
            self.body, "Eight room-wide channel percentages · changes apply automatically.", 16, True
        ).pack(anchor="w", pady=(4, 8))
        editor = tk.Frame(self.body, bg=self.bg)
        editor.pack(fill="both", expand=True, pady=14)
        editor.rowconfigure(0, weight=1)
        for index, (name, value) in enumerate(zip(CHANNELS, self.channel_values)):
            editor.columnconfigure(index, weight=1, uniform="channel")
            cell = tk.Frame(editor, bg=self.bg)
            cell.grid(row=0, column=index, sticky="nsew", padx=4)
            self.label(cell, name, 15).pack()
            tk.Frame(cell, height=8, bg=CHANNEL_COLOURS[index]).pack(fill="x", pady=8)
            number = self.label(cell, size=16)
            number.config(textvariable=value)
            number.pack()
            scale = TouchSlider(
                cell,
                variable=value,
                from_=100,
                to=0,
                resolution=1,
                orient="vertical",
                background=self.bg,
                track=self.control,
                accent=self.accent,
                border=self.border,
                ink=self.ink,
                length=200,
            )
            scale.pack(fill="both", expand=True)
            self.bind_slider(scale, "channels")
            self.light_buttons.append(scale)
        self.feedback_card(self.body)
        self.light_feedback_card.pack_configure(side="bottom", before=editor)
        self.update_light_buttons()

    def preference_menu(self, parent, title, choices, current, choose):
        # One current-value selector for every saved preference (AGENTS.md design rule).
        row = tk.Frame(parent, bg=parent.cget("bg"))
        row.pack(fill="x", pady=(8, 8))
        self.label(row, title, 19).pack(side="left")
        values = dict(choices)
        selected = tk.StringVar(
            master=self.root,
            value=next(label for label, value in choices if value == current),
        )
        menu = tk.OptionMenu(row, selected, *values, command=lambda label: choose(values[label]))
        menu._preference_value = selected
        menu.config(
            font=(self.font_family, 18), bg=self.control, fg=self.ink,
            activebackground=self.pressed_colour(), activeforeground=self.ink,
            highlightthickness=1, highlightbackground=self.border, highlightcolor=self.ink,
            bd=0, padx=14, pady=10, width=240,
            image=self.icon("dropdown", self.ink, 24), compound="right", indicatoron=False,
        )
        menu["menu"].config(
            font=(self.font_family, 20), bg=self.control, fg=self.ink,
            activebackground=self.pressed_colour(), activeforeground=self.ink,
            activeborderwidth=5,
        )
        menu.pack(side="right")
        return menu

    def settings_contents(self, content):
        key = self.settings_category
        if key == "appearance":
            self.label(content, "Appearance", 25).pack(anchor="w", pady=(0, 6))
            self.label(content, "Choose how this panel looks.", 18, True).pack(
                anchor="w", pady=(0, 8)
            )
            self.preference_menu(
                content, "Theme", [("Light", "light"), ("Dark", "dark"), ("Automatic", "auto")],
                self.theme_choice, self.choose_theme,
            )
            if self.theme_choice == "auto":
                self.label(content, "Automatic schedule", 21).pack(anchor="w", pady=(18, 4))
                schedule = "Light from %02d:%02d · Dark from %02d:%02d" % (
                    divmod(self.args.light_at, 60) + divmod(self.args.dark_at, 60)
                )
                self.label(content, schedule, 20).pack(anchor="w", pady=(0, 6))
                self.row_buttons(
                    content,
                    [(text, lambda field=field, delta=delta: self.adjust_schedule(field, delta), False)
                     for text, field, delta in [
                         ("Light −1 h", "light_at", -60), ("Light +1 h", "light_at", 60),
                         ("Dark −1 h", "dark_at", -60), ("Dark +1 h", "dark_at", 60),
                     ]],
                )
                self.wrap_label(self.label(
                    content, "Auto waits for idle time.", 17, True
                )).pack(fill="x", pady=(8, 0))
            self.preference_menu(
                content, "Touch explanations", [("On", True), ("Off", False)],
                self.help_on, self.choose_tips,
            )
        elif key == "clock":
            self.label(content, "Date & weather", 25).pack(anchor="w", pady=(0, 8))
            self.label(content, time.strftime("%A, %d %B %Y"), 23).pack(
                anchor="w", pady=(0, 6)
            )
            self.label(
                content, getattr(self.args, "timezone", "System timezone"), 18, True
            ).pack(anchor="w", pady=(0, 10))
            self.preference_menu(
                content, "Time format", [("12-hour", "12"), ("24-hour", "24")],
                "24" if self.clock_24 else "12", self.choose_clock,
            )
            self.preference_menu(
                content, "Temperature", [("Celsius (°C)", "c"), ("Fahrenheit (°F)", "f")],
                self.temperature_unit, self.choose_temperature,
            )
            self.label(
                content, "Display units only. No room settings change.", 17, True
            ).pack(anchor="w", pady=8)
            source = self.label(content, size=16, muted=True)
            source.config(textvariable=self.weather_text, height=3)
            self.wrap_label(source).pack(fill="x", pady=(12, 0))
        elif key == "screen":
            self.label(content, "Screen", 25).pack(anchor="w", pady=(0, 4))
            self.preference_menu(
                content, "Screen saver", [("Off", 0), ("1 minute", 60), ("5 minutes", 300), ("15 minutes", 900)],
                self.idle_timeout, self.choose_idle,
            )
            self.label(
                content,
                "First touch opens Home. Pauses during commands.",
                14,
                True,
            ).pack(anchor="w", pady=(0, 6))
            self.label(content, "Display", 19).pack(anchor="w", pady=(18, 2))
            self.row_buttons(
                content,
                [
                    ("Blank screen", lambda: self.show("black"), False),
                    ("Preview screen saver", lambda: self.show("visitor"), False),
                ],
                height=50,
            )
            self.label(
                content,
                "Blank keeps the backlight on. Hold 2 seconds to return.",
                14,
                True,
            ).pack(anchor="w", pady=(0, 6))
            self.label(content, "Blind controls", 19).pack(anchor="w", pady=(18, 2))
            if self.blind_state()["connected"]:
                permission = self.button(
                    content,
                    "Lock blind movement" if self.blinds_enabled else "Unlock blind movement",
                    lambda: self.choose_blinds_enabled(not self.blinds_enabled)
                    if self.blind_state()["connected"] else None,
                )
                permission.config(font=(self.font_family, 17), pady=10)
                permission.pack(anchor="w", pady=(6, 8))
            self.wrap_label(
                self.label(
                    content,
                    (
                        BLINDS_UNAVAILABLE
                        if not self.blind_state()["connected"]
                        else self.blind_state()["reason"]
                    ),
                    14,
                    True,
                )
            ).pack(fill="x", pady=(0, 6))
            self.preference_menu(
                content, "Blinds on Home", [("Shown", "disabled"), ("Hidden", "hidden")],
                self.blinds_display, self.choose_blinds_display,
            )
        else:
            self.about_contents(content)

    def about_contents(self, parent):
        self.label(parent, "Smart Conference Room", 27).pack(anchor="w", pady=(0, 8))
        self.label(parent, "Touch panel · " + VERSION, 20, True).pack(
            anchor="w", pady=(0, 28)
        )
        if BUILD_COMMIT:
            self.label(parent, "Build " + BUILD_COMMIT, 15, True).pack(
                anchor="w", pady=(0, 16)
            )
        self.label(parent, "Built by Diyanko Bhowmik", 21).pack(
            anchor="w", pady=(0, 10)
        )
        note = self.label(
            parent,
            "Original contributors are credited in the repository history.",
            17,
            True,
        )
        self.wrap_label(note).pack(fill="x", pady=(0, 22))
        self.label(
            parent, "Source: github.com/LESA-RPI/scr.touch_panel", 18, True
        ).pack(anchor="w", pady=(0, 20))
        self.label(parent, "Icons: Lucide · lucide.dev", 17, True).pack(anchor="w")
        self.website_qr(parent)

    def website_qr(self, parent):
        """QR code for the room website, so visitors can open it on a phone."""
        path = os.path.join(
            os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
            "assets",
            "website-qr.png",
        )
        try:
            image = self.icon_cache.get("website-qr") or tk.PhotoImage(file=path)
        except tk.TclError:
            image = None
        card = tk.Frame(parent, bg=parent.cget("bg"))
        card.place(relx=1.0, rely=0.0, anchor="ne")
        network = self.label(
            card,
            "1. Join Wi-Fi: " + ROOM_NETWORK_NAME if ROOM_NETWORK_NAME
            else "1. Join the room network",
            15,
        )
        network.config(wraplength=232)
        network.pack(anchor="e", pady=(0, 6))
        access = self.label(
            card,
            "Wi-Fi key: " + ROOM_NETWORK_PASSWORD if ROOM_NETWORK_PASSWORD
            else "Need the Wi-Fi key?\nAsk the room host.",
            14,
            True,
        )
        access.config(wraplength=232)
        access.pack(anchor="e", pady=(0, 12))
        # A white border keeps the code scannable in the dark theme too.
        if image is not None:
            self.icon_cache["website-qr"] = image
            tk.Label(card, image=image, bg="#ffffff", bd=0, padx=8, pady=8).pack(anchor="e")
        scan = self.label(card, "2. Scan for room website", 17)
        scan.config(wraplength=232)
        scan.pack(anchor="e", pady=(12, 2))
        address = WEBSITE_URL.split("//")[1].rstrip("/")
        self.label(card, address, 15, True).pack(anchor="e")
