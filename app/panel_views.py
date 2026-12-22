"""Opening pages, and the frame around them. What a page says is in panel_pages.py."""

import tkinter as tk

from panel_common import SETTINGS_PAGES
from room_controls import LIGHTING_TABS


class PanelViews:
    def page_view(self):
        """Any page described in panel_pages.py."""
        self.painting = self.paint(self.body, self.describe(self.page))
        self.painting.frame.pack(fill="both", expand=True, pady=(14, 8) if self.page == "home" else 0)

    home_view = lights_view = page_view

    def settings_view(self):
        """Every settings page has the list of pages beside it."""
        whole = self.body
        sidebar = self.fixed(whole, 240, side="left", fill="y", padx=(0, 28))
        for label, name in SETTINGS_PAGES:
            button = self.button(sidebar, label, lambda name=name: self.open_page(name), name == self.page)
            button.config(anchor="w", padx=14, compound="left", image=self.icon(
                "date" if name == "clock" else name, self.selected_ink if name == self.page else self.ink, 24))
            button.pack(fill="x", pady=(0, 8))
        self.body = tk.Frame(whole, bg=self.bg)
        self.body.pack(side="left", fill="both", expand=True)
        try:
            if self.page == "system" and self.support_open:
                self.support_topic_contents()
            else:
                self.page_view()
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
