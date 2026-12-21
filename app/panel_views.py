"""Room, lighting and settings views for the Tk owner."""

from room_controls import BLIND_ACTIONS, WHITE_LIGHT
from panel_version import BUILD_COMMIT
from room_controls import LIGHTING_TABS
from preferences import shown
from room_controls import SCENES, GRADIENT, PROGRAMMES, WEBSITE_URL, PREVIOUS_ON
from room_controls import ROOM_NETWORK_NAME, ROOM_NETWORK_PASSWORD
from touch_slider import TouchSlider
from panel_version import VERSION
import os
import time
import tkinter as tk
from panel_common import GAP, SETTINGS_PAGES, CHANNELS, CHANNEL_COLOURS


class PanelViews:
    def home_view(self):
        """Home: lights first, room state in words, clock and weather beside."""
        row = tk.Frame(self.body, bg=self.bg)
        row.pack(fill="both", expand=True, pady=(14, 8))
        row.columnconfigure(0, weight=58, uniform="home")
        row.columnconfigure(1, weight=42, uniform="home")
        row.rowconfigure(0, weight=1)
        left, right = tk.Frame(row, bg=self.bg), tk.Frame(row, bg=self.bg)
        left.grid(row=0, column=0, sticky="nsew", padx=(0, 36))
        right.grid(row=0, column=1, sticky="nsew")
        header = tk.Frame(left, bg=self.bg)
        header.pack(fill="x", pady=(0, 6))
        self.label(header, "Lights", 25).pack(side="left")
        more = self.button(header, "More light settings  ›", lambda: self.open_page("lights"))
        more.config(font=(self.font_family, 17), bg=self.bg, highlightbackground=self.bg,
                    activebackground=self.pressed_colour(), padx=0)
        more.pack(side="right")
        self.light_buttons.append(more)
        power = self.row_buttons(left, [("Lights on", self.lights_on, False),
                                        ("Lights off", lambda: self.preset("Off"), False)], height=130, gap=16)
        power[0].master.pack_configure(pady=0)
        for button, kind in zip(power, ("on", "off")):
            button.config(font=(self.font_family, 24), compound="top", pady=18,
                          image=self.icon(kind, self.icon_colour, 40))
            self.light_buttons.append(button)
            self.home_power_buttons.append((button, kind, button.cget("text")))
        levels = self.row_buttons(left, [("Dimmer", lambda: self.nudge_level(-1), False),
                                         ("Brighter", lambda: self.nudge_level(1), False)], gap=104)
        self.level_label = self.label(levels[0].master, self.level_text(), 22)
        self.level_label.grid(row=0, column=1)
        levels[0].master.pack_configure(pady=(16, 0))
        self.level_buttons = list(zip(levels, (-1, 1)))
        self.feedback_card(left, padding=14)
        if self.settings["home_blinds"]:
            blinds = tk.Frame(left, bg=self.bg)
            blinds.pack(fill="x", side="bottom")
            heading = tk.Frame(blinds, bg=self.bg)
            heading.pack(fill="x")
            self.label(heading, "Blinds", 21).pack(side="left")
            caption = self.label(heading, self.blind_state()["detail"], 16, True)
            caption.pack(side="left", padx=(14, 0))
            self.blind_status_label = caption
            # Built always; shown only while the blind controls are connected.
            self.blind_buttons = self.row_buttons(blinds, [(label, lambda name=name: self.blind_command(name), False)
                                                           for name, label in BLIND_ACTIONS], height=68, gap=12)
            self.home_blind_row = self.blind_buttons[0].master
            self.home_blind_row.pack_forget()
            for button in self.blind_buttons:
                button.config(font=(self.font_family, 18))
        # Last, so it only gets space that is free: nothing else moves for it.
        self.fault_label = self.text(left, self.fault_text(), 16, pady=(12, 0))
        self.fault_label.config(fg=self.warning)
        side = self.card(right)
        side.pack(fill="both", expand=True)
        inner = tk.Frame(side, bg=self.surface)
        inner.pack(fill="both", expand=True, padx=24, pady=20)
        self.label(inner, self.args.weather_name, 16, True).pack(anchor="w")
        clock = self.label(inner, size=64)
        clock.config(textvariable=self.visitor_time)
        clock.pack(anchor="w", pady=(4, 0))
        self.text(inner, size=21).config(textvariable=self.visitor_date)
        self.climate_label = self.text(inner, self.climate_text(), "small", pady=(4, 12))
        self.weather_contents(inner)
        self.update_light_buttons()
        if self.ownership_blocked():
            self.status_text.set("The lights need a check before these buttons work.")

    def settings_view(self):
        """Every settings page has the list of pages beside it."""
        whole = self.body
        sidebar = self.fixed(whole, 240, side="left", fill="y", padx=(0, 28))
        for label, name in SETTINGS_PAGES:
            button = self.button(sidebar, label, lambda name=name: self.open_page(name), name == self.page)
            button.config(anchor="w", padx=14, pady=14, compound="left", image=self.icon(
                "date" if name == "clock" else name, self.selected_ink if name == self.page else self.ink, 24))
            button.pack(fill="x", pady=(0, 8))
        self.body = tk.Frame(whole, bg=self.bg)
        self.body.pack(side="left", fill="both", expand=True)
        try:
            if self.page == "system":
                self.system_contents()
            elif self.page == "power":
                self.power_contents()
            elif self.page == "about":
                self.about_contents(self.body)
            else:
                self.settings_contents(self.body, self.page)
                self.note(self.body).config(textvariable=self.preference_text)
        finally:
            self.body = whole

    def open_page(self, page):
        if page != self.page:
            self.show(page)

    def open_home(self):
        self.open_page("home")

    def open_settings(self):
        self.open_page(self.settings_page)

    def open_lighting(self, tab="white"):
        if self.page == "lights":
            if tab != self.lighting_tab:
                self.choose_lighting_tab(tab)
        elif not self.handoff_busy():
            self.lighting_tab = tab
            self.show("lights")

    def choose_lighting_tab(self, tab):
        if tab not in dict((key, label) for label, key in LIGHTING_TABS):
            return
        self.cancel_intent()
        self.lighting_tab = tab
        self.render()

    def lights_view(self):
        """The page header already says Lights: tabs first, then the tab, with the readback at the bottom."""
        self.row_buttons(self.body, [(label, lambda key=key: self.choose_lighting_tab(key), self.lighting_tab == key)
                                     for label, key in LIGHTING_TABS])
        first = {"white": self.white_light, "scenes": self.scene_cards,
                 "programmes": self.programme_cards, "channels": self.channels_view}[self.lighting_tab]()
        self.feedback_card(self.body)
        self.light_feedback_card.pack_configure(side="bottom", before=first)
        self.update_light_buttons()

    def white_light(self):
        self.label(self.body, "Whole room · changes apply when you let go.", 16, True).pack(anchor="w", pady=(0, 6))
        row = tk.Frame(self.body, bg=self.surface)
        row.pack(fill="x", pady=(2, 6))
        preset = self.label(row, PREVIOUS_ON["label"], 17)
        preset.config(font=(self.font_family, 17, "bold"))
        preset.pack(side="left", padx=(16, 12), pady=6)
        self.label(row, PREVIOUS_ON["detail"], 14, True).pack(side="left")
        button = self.button(row, "Apply " + PREVIOUS_ON["label"], self.previous_on)
        button.config(font=(self.font_family, 17), pady=6)
        button.pack(side="right", padx=12, pady=4)
        self.light_buttons.append(button)
        for item, variable in zip(WHITE_LIGHT, (self.cct, self.intensity)):
            self.slider_group(self.body, variable, item)
        return row

    def scene_cards(self):
        self.label(self.body, "Choose a room lighting scene.", 16, True).pack(anchor="w", pady=(2, 8))
        scenes = SCENES + (GRADIENT,)
        cards = self.card_grid(self.body, len(scenes), below=10)
        for card, scene in zip(cards, scenes):
            name = tk.Frame(card, bg=card.cget("bg"))
            name.pack(fill="x", padx=16, pady=(4, 0))
            self.label(name, scene["label"], 20).pack(side="left")
            mark = self.label(name, size=14)
            mark.pack(side="right")
            mark._scene = scene["id"]
            self.scene_marks.append(mark)
            self.text(card, scene["detail"], 14, True, padx=16, pady=(0, 6))
            button = self.button(card, "Apply scene", lambda name=scene["id"]: self.preset(name))
            button.config(font=(self.font_family, 15), pady=5)
            button.pack(fill="x", padx=16, pady=(0, 8), ipady=3)
            button._gradient = scene["id"] == "Gradient"
            self.light_buttons.append(button)
        return cards[0].master

    def programme_cards(self):
        cards = self.card_grid(self.body, len(PROGRAMMES), columns=len(PROGRAMMES))  # one row
        cards[0].master.pack_configure(pady=(4, 8))
        for card, programme in zip(cards, PROGRAMMES):
            self.label(card, programme["label"], 20).pack(anchor="w", padx=16, pady=(10, 4))
            self.text(card, programme["detail"], 14, True, padx=16, pady=(0, 10))
            button = self.button(card, "Start " + programme["label"],
                                 lambda name=programme["id"]: self.programme_command(name))
            button.config(font=(self.font_family, 17), pady=8)
            button.pack(fill="x", padx=16, pady=(0, 12))
            button._programme = programme["id"]
            self.programme_buttons.append(button)
        stop = self.row_buttons(self.body, [("Stop programmes", lambda: self.programme_command("Stop"), False)],
                                height=64)[0]
        stop._programme = "Stop"
        self.programme_buttons.append(stop)
        self.text(self.body, "Live programme status is unavailable. Manual lighting stops programmes before applying.",
                  16, True, pady=(12, 8))
        return cards[0].master

    def slider_group(self, parent, variable, item):
        low, high, step, unit = item["low"], item["high"], item["step"], item["unit"]
        group = self.card(parent)
        group.pack(fill="x", pady=(0, 6))
        row = self.fixed(group, height=60, fill="x", padx=20, pady=(6, 0))
        plus_area = self.fixed(row, 64, side="right", fill="y")
        minus_area = self.fixed(row, 64, side="right", fill="y", padx=(8, 8))
        for area, text, delta in ((minus_area, "-", -step), (plus_area, "+", step)):
            button = self.button(area, text, lambda delta=delta: self.step_slider(variable, low, high, delta))
            button.config(pady=8)
            button.pack(fill="both", expand=True)
            self.light_buttons.append(button)
        caption = tk.Frame(row, bg=self.surface)
        caption.pack(side="left", padx=(0, 20))
        self.label(caption, item["label"], 17).pack(anchor="w")
        self.label(caption, "{:,} to {:,}".format(low, high), 13, True).pack(anchor="w")
        value = self.label(row, size=30)
        value.config(textvariable=variable)
        value.pack(side="left")
        self.label(row, unit, 16, True).pack(side="left", padx=10, anchor="s", pady=12)
        scale = TouchSlider(group, variable=variable, from_=low, to=high, resolution=step, orient="horizontal",
                            background=self.surface, track=self.control, accent=self.accent,
                            border=self.border, ink=self.ink)
        scale.pack(fill="x", padx=20, pady=(4, 0))
        self.bind_slider(scale, "cct")
        self.light_buttons.append(scale)

    def channels_view(self):
        self.label(self.body, "Eight colours, each from 0 to 100% · changes apply by themselves.", 16, True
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
            scale = TouchSlider(cell, variable=value, from_=100, to=0, resolution=1, orient="vertical",
                                background=self.bg, track=self.control, accent=self.accent,
                                border=self.border, ink=self.ink, length=200)
            scale.pack(fill="both", expand=True)
            self.bind_slider(scale, "channels")
            self.light_buttons.append(scale)
        return editor

    def settings_contents(self, content, key):
        if key == "clock":
            self.label(content, time.strftime("%A, %d %B %Y") + " · " + self.args.timezone, "body", True
                       ).pack(anchor="w", pady=(0, 2 * GAP))
        for name in shown(self.settings, key, self.blind_state()["connected"]):
            self.setting(content, name)
        if key == "clock":
            self.note(content).config(textvariable=self.weather_text)
        elif key == "screen":
            display = self.section(content)
            self.row_buttons(display, [("Blank screen", lambda: self.show("blank"), False),
                                       ("Preview screen saver", lambda: self.show("saver"), False)])
            self.note(display, "Blank keeps the backlight on. Hold 2 seconds to return.")

    def about_contents(self, page):
        self.website_qr(page)
        parent = tk.Frame(page, bg=self.bg)
        parent.pack(side="left", fill="both", expand=True, anchor="n")
        self.label(parent, "Smart Conference Room", "title").pack(anchor="w")
        self.label(parent, "Touch panel · " + VERSION + (" · build " + BUILD_COMMIT if BUILD_COMMIT else ""),
                   "body", True).pack(anchor="w", pady=(0, 3 * GAP))
        for line in ("Built by Diyanko Bhowmik",
                     "Original contributors are credited in the repository history.",
                     "Source: github.com/LESA-RPI/scr.touch_panel",
                     "Icons: Lucide · lucide.dev"):
            self.text(parent, line, "body", line != "Built by Diyanko Bhowmik", pady=(0, GAP))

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
        card.pack(side="right", anchor="n", padx=(3 * GAP, 0))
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
            else "Need the Wi-Fi key?\nAsk at the CSCMS Suite (CII 7015).",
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
