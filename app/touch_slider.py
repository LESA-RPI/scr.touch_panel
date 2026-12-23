"""Flat touch slider: a line with a round handle, or, upright, a bar as high as its value."""

import tkinter as tk


def selected_value(fraction, start, end, step):
    low, high = sorted((start, end))
    raw = start + max(0, min(1, fraction)) * (end - start)
    return max(low, min(high, low + int((raw - low) / step + 0.5) * step))


def along(colours, fraction):
    """The colour this far along a row of colours."""
    at = fraction * (len(colours) - 1)
    first, second = colours[int(at)], colours[min(int(at) + 1, len(colours) - 1)]
    return "#" + "".join("%02x" % round(int(first[i:i + 2], 16) * (1 - at % 1) + int(second[i:i + 2], 16) * (at % 1)) for i in (1, 3, 5))


class TouchSlider(tk.Canvas):
    def __init__(
        self,
        parent,
        variable,
        from_,
        to,
        resolution,
        orient,
        background,
        track,
        accent,
        thumb,
        colours=(),
        edge="black",
        length=200,
    ):
        vertical = orient == "vertical"
        super().__init__(
            parent,
            width=48 if vertical else length,
            height=length if vertical else 48,
            bg=background,
            highlightthickness=0,
            bd=0,
            takefocus=True,
        )
        self.variable, self.start, self.end, self.step = variable, from_, to, resolution
        self.vertical, self.track, self.accent = vertical, track, accent
        self.thumb, self.colours = thumb, colours  # thumb(state) is a picture; colours are drawn along the line
        self.edge = edge
        self.command = self.on_start = self.on_end = lambda *args: None
        self.pressed = False
        self.drawn = None
        self.trace = variable.trace_add("write", lambda *args: self.draw())
        self.bind("<Configure>", lambda event: self.draw())
        self.bind("<ButtonPress-1>", self.press)
        self.bind("<B1-Motion>", self.move)
        self.bind("<ButtonRelease-1>", self.release)
        self.bind("<FocusIn>", lambda event: self.draw())
        self.bind("<FocusOut>", lambda event: self.draw())
        self.bind("<KeyPress>", self.key)
        self.bind("<Destroy>", self.cleanup, add="+")

    def configure(self, cnf=None, **options):
        if "command" in options:
            self.command = options.pop("command")
        if options.get("state") == self.cget("state"):
            options.pop("state")
        result = super().configure(cnf, **options)
        if options and hasattr(self, "variable"):
            self.draw()
        return result

    config = configure

    def draw(self):
        width, height = self.winfo_width(), self.winfo_height()
        if min(width, height) < 2:
            return
        disabled = self.cget("state") == "disabled"
        state = "off" if disabled else "pressed" if self.pressed else "focus" if self.focus_get() == self else ""
        now = (width, height, self.variable.get(), state, self.cget("bg"))
        if now == self.drawn:
            return
        moved_only = self.drawn is not None and self.drawn[:2] == now[:2] and self.drawn[4] == now[4]
        self.drawn = now
        fraction = max(0, min(1, (self.variable.get() - self.start) / float(self.end - self.start)))
        low, high = 26, max(27, (height if self.vertical else width) - 26)
        position = low + (high - low) * fraction
        if self.vertical:
            return self.draw_bar(position, state)

        def line(a, b, colour):
            return self.create_line(a, height / 2, b, height / 2, fill=colour, width=8)

        if not moved_only:
            self.delete("all")
            line(low, high, self.track)
            parts = 40 if self.colours else 0
            for index in range(parts):
                line(low + (high - low) * index / parts, low + (high - low) * (index + 1) / parts + 1,
                     along(self.colours, (index + 0.5) / parts))
        self.delete("moving")
        if not (disabled or self.colours) and position != low:
            self.itemconfigure(line(low, position, self.accent), tags="moving")
        self.create_image(position, height / 2, image=self.thumb(state), tags="moving")

    def draw_bar(self, top, state):
        """The bar is the value: it stands on the bottom and its white grip is what a finger pulls."""
        width, height = self.winfo_width(), self.winfo_height()
        fill, grip, edge = (self.track, self.track, self.cget("bg")) if state == "off" else (
            self.accent, self.cget("bg") if state != "pressed" else self.accent, self.edge)
        self.delete("all")
        self.create_rectangle(0, 14, width, height - 14, fill=self.track, width=0)
        self.create_rectangle(0, top, width, height - 14, fill=fill, width=0)
        self.create_rectangle(2, top - 10, width - 2, top + 10, fill=grip, outline=edge, width=4 if state == "focus" else 3)

    def set_pointer(self, event):
        length = self.winfo_height() if self.vertical else self.winfo_width()
        point = event.y if self.vertical else event.x
        value = selected_value(
            (point - 26) / float(max(1, length - 52)), self.start, self.end, self.step
        )
        if value != self.variable.get():
            self.variable.set(value)
        self.command(str(value))

    def press(self, event):
        if self.cget("state") == "disabled":
            return "break"
        self.focus_set()
        self.pressed = True
        self.on_start()
        self.set_pointer(event)
        self.draw()

    def move(self, event):
        if self.pressed and self.cget("state") != "disabled":
            self.set_pointer(event)

    def release(self, event):
        if self.pressed:
            self.pressed = False
            if self.cget("state") != "disabled":
                self.set_pointer(event)
                self.on_end()
            self.draw()

    def key(self, event):
        if (
            not self.winfo_ismapped()
            or self.cget("state") == "disabled"
            or event.keysym not in ("Left", "Right", "Up", "Down", "Home", "End")
        ):
            return
        low, high = sorted((self.start, self.end))
        value = (
            low
            if event.keysym == "Home"
            else (
                high
                if event.keysym == "End"
                else (
                    self.variable.get()
                    + self.step * (1 if event.keysym in ("Right", "Up") else -1)
                )
            )
        )
        self.on_start()
        self.variable.set(max(low, min(high, value)))
        self.command(str(self.variable.get()))
        self.on_end()
        return "break"

    def cleanup(self, event):
        if event.widget == self:
            self.variable.trace_remove("write", self.trace)
