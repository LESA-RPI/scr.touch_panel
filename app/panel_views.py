"""Opening pages by their address, such as "help/Lights don't respond". What a page says is in panel_pages.py."""

from panel_pages import START


class PanelViews:
    def address(self):
        """Where the panel is, as both front ends write it."""
        part = self.parts.get(self.page) or START.get(self.page)
        return self.page + ("/" + part if part else "")

    def showing(self, address):
        return self.address().startswith(address)

    def go(self, address):
        """Open a page. Without a part it opens at the tab last seen there."""
        page, _, part = address.partition("/")
        if page != self.page:
            if not self.handoff_busy():
                self.parts = dict(self.parts, **{page: part or self.parts.get(page, "").partition("/")[0]})
                self.show(page)
        elif part and address != self.address():
            self.cancel_intent()
            self.parts = dict(self.parts, **{page: part})
            self.render()

    def open_home(self):
        self.go("home")

    def page_view(self):
        self.painting = self.paint(self.body, self.describe(self.address()))
        self.painting.frame.pack(fill="both", expand=True)
