"""Room tour: an isometric digital twin of the room drawn on one Tk canvas.

The lights show their confirmed colour; the layer a tour stop is about pulses gently.
Positions are a snapshot from Project-X (room_twin.json); nothing here reads sensors.
"""

import json
import math
from pathlib import Path
import tkinter as tk

from panel_common import CHANNEL_COLOURS

TWIN = json.loads(Path(__file__).with_name("room_twin.json").read_text(encoding="utf-8"))
LAYERS = ("lights", "combo", "irma", "colour", "kinects", "air")
LAYER_COLOURS = {"combo": "#e0823d", "irma": "#b46ad6", "colour": "#3fb5a6",
                 "kinects": "#5b9bd5", "air": "#8cc152"}


def mix(values):
    """Approximate colour of a light from its eight channel levels (0-100)."""
    total = sum(values) or 1
    rgb = [0.0, 0.0, 0.0]
    for value, colour in zip(values, CHANNEL_COLOURS):
        for i in range(3):
            rgb[i] += int(colour[1 + 2 * i:3 + 2 * i], 16) * value / total
    peak = max(rgb) or 1
    level = 0.35 + 0.65 * min(1.0, max(values) / 100)
    return "#%02x%02x%02x" % tuple(int(min(255, c / peak * 255 * level)) for c in rgb)


def kelvin(cct, level):
    """Rough white-point colour for a colour temperature."""
    warm = max(0.0, min(1.0, (cct - 2000) / 5000))
    r, g, b = 255, 190 + 55 * warm, 120 + 135 * warm
    k = 0.35 + 0.65 * min(1.0, level / 1900)
    return "#%02x%02x%02x" % (int(r * k), int(g * k), int(b * k))


class PanelTwin:
    def twin_colours(self):
        """One colour per fixture from the confirmed room lighting."""
        fixtures = TWIN["fixtures"]
        if getattr(self, "confirmed_power", None) == "off":
            return ["#2a2a2a"] * len(fixtures)
        intent = getattr(self, "room_intent", None)
        if getattr(self, "confirmed_scene", None) == "Gradient" or (intent and intent[0] == "gradient"):
            length = TWIN["room"]["length"]
            return ["#%02x%02x%02x" % tuple(int(127 + 127 * math.sin(x / length * 6.2 + p)) for p in (0, 2.1, 4.2))
                    for x, _ in fixtures]
        if intent and intent[0] == "channels":
            return [mix(intent[1]["values"])] * len(fixtures)
        if intent and intent[0] == "cct":
            return [kelvin(intent[1]["cct"], intent[1]["intensity"])] * len(fixtures)
        return ["#ffd9a0"] * len(fixtures)  # confirmed on, colour unknown: warm white

    def twin_view(self, parent, focus, height=430):
        """Draw the room; `focus` is the layer this stop is about (or None for all)."""
        canvas = tk.Canvas(parent, height=height, bg=self.bg, highlightthickness=0, bd=0)
        canvas.pack(fill="x")
        room = TWIN["room"]
        L, W, H = room["length"], room["width"], room["height"]
        state = {"pulse": 0, "job": None}

        def draw(event=None):
            width = canvas.winfo_width()
            if width < 200:
                return
            canvas.delete("all")
            s = min((width - 40) / (L * 0.92 + W * 0.5), (height - 30) / (L * 0.12 + W * 0.42 + H * 0.8))
            ox = (width - (L * 0.92 + W * 0.5) * s) / 2
            oy = 12 + (L * 0.12 + W * 0.42 + H * 0.8) * s

            def p(x, y, z=0.0):
                return ox + s * (x * 0.92 + y * 0.5), oy - s * (x * 0.12 + y * 0.42 + z * 0.8)

            def poly(points, **style):
                return canvas.create_polygon([c for q in points for c in p(*q)], **style)

            quiet = self.border
            # Floor, the two far walls, ceiling outline.
            poly([(0, 0), (L, 0), (L, W), (0, W)], fill=self.surface, outline=quiet)
            poly([(0, W, 0), (L, W, 0), (L, W, H), (0, W, H)], fill=self.bg, outline=quiet)
            poly([(0, 0, 0), (0, W, 0), (0, W, H), (0, 0, H)], fill=self.bg, outline=quiet)
            for corner in ((L, 0), (L, W), (0, 0)):
                canvas.create_line(*p(*corner), *p(*corner, H), fill=quiet, dash=(3, 4))
            canvas.create_line(*p(0, 0, H), *p(L, 0, H), *p(L, W, H), fill=quiet, dash=(3, 4))
            # Door gap on the near wall and the long table.
            d0, d1 = room["door"]
            canvas.create_line(*p(d0, 0), *p(d1, 0), fill=self.bg, width=5)
            canvas.create_text(*p((d0 + d1) / 2, -0.35), text="Door", fill=self.muted,
                               font=(self.font_family, 12))
            t = room["table"]
            (x0, x1), (y0, y1), top = t["x"], t["y"], t["top"]
            poly([(x0, y0, top), (x1, y0, top), (x1, y1, top), (x0, y1, top)], fill=self.control, outline=quiet)
            for x, y in ((x0, y0), (x1, y0)):
                canvas.create_line(*p(x, y, 0), *p(x, y, top), fill=quiet)
            # Lights: ceiling tiles in their confirmed colour, a soft cone below when on.
            on = getattr(self, "confirmed_power", None) != "off"
            for (x, y), colour in zip(TWIN["fixtures"], self.twin_colours()):
                if on and focus in (None, "lights"):
                    poly([(x - .3, y - .3, H), (x + .3, y - .3, H), (x + .9, y + .5, 0), (x - .9, y - .5, 0)],
                         fill=colour, outline="", stipple="gray12")
                poly([(x - .3, y - .3, H), (x + .3, y - .3, H), (x + .3, y + .3, H), (x - .3, y + .3, H)],
                     fill=colour, outline=quiet, tags="lights")
            # Sensors: the focused layer is bright and breathing; the rest are faint dots.
            grow = 1 + 0.35 * math.sin(state["pulse"] / 3)
            for layer in ("combo", "irma", "colour"):
                lit = focus in (None, layer)
                r = (4 if lit else 2) * (grow if focus == layer else 1)
                for x, y in TWIN[layer]:
                    cx, cy = p(x, y, H)
                    canvas.create_oval(cx - r, cy - r * .6, cx + r, cy + r * .6,
                                       fill=LAYER_COLOURS[layer] if lit else quiet, outline="", tags=layer)
                    if focus == layer and layer != "colour":
                        half = 0.9 if layer == "combo" else 1.2
                        poly([(x - half, y - half * .6, 0), (x + half, y - half * .6, 0),
                              (x + half, y + half * .6, 0), (x - half, y + half * .6, 0)],
                             outline=LAYER_COLOURS[layer], fill="", dash=(2, 3))
            for kinect in TWIN["kinects"]:
                (x, y, z), (dx, dy, dz) = kinect["at"], kinect["look"]
                lit = focus in (None, "kinects")
                cx, cy = p(x, y, z)
                canvas.create_rectangle(cx - 6, cy - 4, cx + 6, cy + 4,
                                        fill=LAYER_COLOURS["kinects"] if lit else quiet, outline="")
                if focus == "kinects":
                    reach = 3.2 * grow / 1.2
                    for spread in (-0.45, 0.45):
                        ex, ey = dx - dy * spread, dy + dx * spread
                        canvas.create_line(cx, cy, *p(x + ex * reach, y + ey * reach, max(0, z + dz * reach)),
                                           fill=LAYER_COLOURS["kinects"], dash=(4, 3))
            for x, y, z in TWIN["air"]:
                lit = focus in (None, "air")
                r = (6 if lit else 3) * (grow if focus == "air" else 1)
                cx, cy = p(x, y, z)
                canvas.create_rectangle(cx - r, cy - r, cx + r, cy + r,
                                        fill=LAYER_COLOURS["air"] if lit else quiet, outline="")
                if focus == "air":
                    canvas.create_text(cx, cy - r - 10, text="CO₂ · °C · %", fill=self.ink,
                                       font=(self.font_family, 11))

        def animate():
            state["job"] = None
            if not canvas.winfo_exists():
                return
            state["pulse"] += 1
            draw()
            state["job"] = canvas.after(140, animate)

        canvas.bind("<Configure>", draw)
        canvas.bind("<Destroy>", lambda event: state["job"] and canvas.after_cancel(state["job"]))
        if focus not in (None, "lights"):
            state["job"] = canvas.after(140, animate)
        canvas._draw, canvas._colours = draw, None
        self.twin_canvas = canvas
        return canvas

    def twin_refresh(self):
        """Redraw when the confirmed lights change, so the picture stays true."""
        canvas = getattr(self, "twin_canvas", None)
        if canvas is None or not canvas.winfo_exists():
            return
        colours = (getattr(self, "confirmed_power", None), tuple(self.twin_colours()))
        if colours != canvas._colours:
            canvas._colours = colours
            canvas._draw()
