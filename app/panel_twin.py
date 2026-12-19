"""Room tour: a live 3D picture of the room on one Tk canvas.

The long side of the room runs left to right, depth recedes up and to the right.
Lights show their confirmed colour; the layer being explained glows and breathes.
Positions are a Project-X snapshot (room_twin.json); nothing here reads sensors.
"""

import json
import math
from pathlib import Path
import tkinter as tk

from panel_common import CHANNEL_COLOURS

TWIN = json.loads(Path(__file__).with_name("room_twin.json").read_text(encoding="utf-8"))
LAYER_COLOURS = {"combo": "#f08a3c", "irma": "#b779e0", "colour": "#39c0b0",
                 "kinects": "#5aa2ea", "air": "#8fd14f"}


def rgb(colour):
    return [int(colour[i:i + 2], 16) for i in (1, 3, 5)]


def blend(a, b, t):
    """Colour t of the way from a to b (Tk has no transparency)."""
    return "#%02x%02x%02x" % tuple(round(x + (y - x) * t) for x, y in zip(rgb(a), rgb(b)))


def mix(values):
    """Approximate colour of a light from its eight channel levels (0-100)."""
    total = sum(values) or 1
    out = [sum(rgb(c)[i] * v for v, c in zip(values, CHANNEL_COLOURS)) / total for i in range(3)]
    peak = max(out) or 1
    level = 0.45 + 0.55 * min(1.0, max(values) / 100)
    return "#%02x%02x%02x" % tuple(int(min(255, c / peak * 255 * level)) for c in out)


def kelvin(cct, level):
    warm = max(0.0, min(1.0, (cct - 2000) / 5000))
    k = 0.45 + 0.55 * min(1.0, level / 1900)
    return "#%02x%02x%02x" % (int(255 * k), int((190 + 55 * warm) * k), int((120 + 135 * warm) * k))


class PanelTwin:
    def twin_colours(self):
        """One colour per light from the confirmed room lighting."""
        fixtures = TWIN["fixtures"]
        if getattr(self, "confirmed_power", None) == "off":
            return [None] * len(fixtures)
        intent = getattr(self, "room_intent", None)
        if getattr(self, "confirmed_scene", None) == "Gradient" or (intent and intent[0] == "gradient"):
            length = TWIN["room"]["length"]
            return ["#%02x%02x%02x" % tuple(int(140 + 115 * math.sin(x / length * 6.2 + p)) for p in (0, 2.1, 4.2))
                    for x, _ in fixtures]
        if intent and intent[0] == "channels":
            return [mix(intent[1]["values"])] * len(fixtures)
        if intent and intent[0] == "cct":
            return [kelvin(intent[1]["cct"], intent[1]["intensity"])] * len(fixtures)
        return ["#ffdca8"] * len(fixtures)  # on, exact colour unknown: warm white

    def twin_live(self):
        """One line of what the room is doing now, from readings the panel already has."""
        parts = []
        power = getattr(self, "confirmed_power", None)
        if power in ("on", "off"):
            scene = getattr(self, "confirmed_scene", None)
            parts.append("Lights " + power + (" · " + scene if power == "on" and scene else ""))
        status = getattr(getattr(self, "room_actions", None), "status", None) or {}
        if isinstance(status.get("lights_answering"), int):
            parts.append("%d of 10 lights answering" % status["lights_answering"])
        watts = (status.get("power") or {}).get("watts") if isinstance(status.get("power"), dict) else None
        if isinstance(watts, (int, float)):
            parts.append("Room power %d W" % watts)
        return "  ·  ".join(parts)

    def twin_view(self, parent, focus, height=360):
        """Draw the room; `focus` is the layer being explained (None: everything, quietly)."""
        canvas = tk.Canvas(parent, height=height, bg=self.bg, highlightthickness=0, bd=0)
        canvas.pack(fill="x")
        room = TWIN["room"]
        L, W, H = room["length"], room["width"], room["height"]
        DX, DY, DZ = 0.5, 0.42, 0.72  # oblique projection: depth goes up-right
        state = {"pulse": 0.0, "job": None}

        def draw(event=None):
            width, height = canvas.winfo_width(), canvas.winfo_height()
            if width < 200 or height < 100:
                return
            canvas.delete("all")
            s = min((width - 24) / (L + W * DX), (height - 64) / (W * DY + H * DZ))
            ox = (width - (L + W * DX) * s) / 2
            oy = height - 26

            def p(x, y, z=0.0):
                return ox + s * (x + y * DX), oy - s * (y * DY + z * DZ)

            def poly(points, **style):
                return canvas.create_polygon([c for q in points for c in p(*q)], **style)

            bg, edge = self.surface, self.border
            live = self.twin_live()
            if live:
                canvas.create_oval(14, 10, 24, 20, fill=self.good, outline="")
                canvas.create_text(32, 15, text="Live  " + live, anchor="w", fill=self.ink,
                                   font=(self.font_family, 13))
            floor = blend(self.bg, self.ink, 0.06)
            wall = blend(self.bg, self.ink, 0.03)
            # Shell: floor, back and left walls, ceiling outline.
            poly([(0, 0), (L, 0), (L, W), (0, W)], fill=floor, outline=edge)
            poly([(0, W, 0), (L, W, 0), (L, W, H), (0, W, H)], fill=wall, outline=edge)
            poly([(0, 0, 0), (0, W, 0), (0, W, H), (0, 0, H)], fill=wall, outline=edge)
            poly([(0, 0, H), (L, 0, H), (L, W, H), (0, W, H)], fill="", outline=edge, dash=(2, 4))
            for x, y in ((L, 0), (L, W)):
                canvas.create_line(*p(x, y), *p(x, y, H), fill=edge, dash=(2, 4))
            colours = self.twin_colours()
            show_light = focus in (None, "lights")
            def box(x0, x1, y0, y1, z0, z1, top, side, line, fill=True):
                """A solid box: the faces this view sees are front, top and right."""
                faces = ([(x0, y0, z0), (x1, y0, z0), (x1, y0, z1), (x0, y0, z1)],
                         [(x1, y0, z0), (x1, y1, z0), (x1, y1, z1), (x1, y0, z1)],
                         [(x0, y0, z1), (x1, y0, z1), (x1, y1, z1), (x0, y1, z1)])
                for face, colour in zip(faces, (side, blend(side, bg, 0.4), top)):
                    poly(face, fill=colour if fill else "", outline=line)

            # Furniture and fittings from Project-X's room estimates, far ones first.
            furniture = sorted(TWIN["furniture"], key=lambda item: -item["box"][1][1])
            wood, steel = blend(bg, self.ink, 0.16), blend(bg, self.ink, 0.24)
            glass = blend(wall, "#7fb2e0", 0.30)
            t = room["table"]
            (tx0, tx1), (ty0, ty1), top = t["x"], t["y"], t["top"]
            table_drawn = False
            for item in furniture + [None]:
                (x0, x1), (y0, y1), (z0, z1) = item["box"] if item else ((0, 0), (-1, -1), (0, 0))
                if not table_drawn and y1 <= ty1:
                    # The meeting table: a light top on legs, so it reads at a glance.
                    for x, y in ((tx0 + .15, ty0 + .1), (tx1 - .15, ty0 + .1), (tx1 - .15, ty1 - .1)):
                        canvas.create_line(*p(x, y), *p(x, y, top - .05), fill=steel, width=2)
                    box(tx0, tx1, ty0, ty1, top - .05, top, blend(bg, self.ink, 0.30), steel, edge)
                    canvas.create_text(*p((tx0 + tx1) / 2, (ty0 + ty1) / 2, top), text="Meeting table",
                                       fill=self.ink, font=(self.font_family, 12))
                    table_drawn = True
                if not item:
                    continue
                kind = item["kind"]
                if kind in ("whiteboard", "window", "screen") and (x1 - x0 < .2 or y1 - y0 < .2):
                    fill = {"whiteboard": blend(wall, self.ink, 0.45), "window": glass,
                            "screen": blend(bg, "#000000", 0.5)}[kind]
                    if x1 - x0 < .2:  # on a west or east wall
                        x = 0 if x0 < 1 else L
                        poly([(x, y0, z0), (x, y1, z0), (x, y1, z1), (x, y0, z1)], fill=fill, outline=edge)
                    else:             # on the far or near wall
                        y = W if y0 > 1 else 0
                        poly([(x0, y, z0), (x1, y, z0), (x1, y, z1), (x0, y, z1)], fill=fill, outline=edge)
                elif kind == "closet" or kind == "pillar":
                    box(x0, x1, y0, y1, z0, z1, "", "", blend(bg, self.ink, 0.25), fill=False)
                else:
                    box(x0, x1, y0, y1, z0, z1, blend(wood, self.ink, 0.06), wood, edge)
            # Door in the near wall; wall names for orientation.
            d0, d1 = room["door"]
            canvas.create_line(*p(d0, 0), *p(d1, 0), fill=self.ink, width=3)
            canvas.create_text(*p((d0 + d1) / 2, 0), text="Door", anchor="n", fill=self.ink,
                               font=(self.font_family, 12))
            canvas.create_text(*p(0, W / 2, H + 0.15), text="Whiteboard", fill=self.muted,
                               font=(self.font_family, 11))
            canvas.create_text(*p(L, W / 2, H + 0.15), text="Windows", fill=self.muted,
                               font=(self.font_family, 11))
            # Ceiling: the 2 ft tile grid, and each light filling one tile.
            g = TWIN["tiles"]
            gx, gy, gw, gd = g["x"], g["y"], g["width"], g["depth"]
            grid = blend(wall, self.ink, 0.10)
            for i in range(g["columns"] + 1):
                canvas.create_line(*p(gx + i * gw, gy, H), *p(gx + i * gw, gy + g["rows"] * gd, H), fill=grid)
            for j in range(g["rows"] + 1):
                canvas.create_line(*p(gx, gy + j * gd, H), *p(gx + g["columns"] * gw, gy + j * gd, H), fill=grid)
            hw, hd = gw / 2 - .02, gd / 2 - .02
            for (x, y), colour in zip(TWIN["fixtures"], colours):
                fill = colour or blend(bg, self.ink, 0.15)
                poly([(x - hw, y - hd, H), (x + hw, y - hd, H), (x + hw, y + hd, H), (x - hw, y + hd, H)],
                     fill=fill if show_light else blend(bg, fill, 0.35), outline=edge)
            breathe = 0.5 + 0.5 * math.sin(state["pulse"])
            # Ceiling sensors: coverage on the floor, a dot on the ceiling.
            for layer, reach in (("combo", 0.64), ("irma", 1.0), ("colour", 0.0)):
                lit = focus == layer or (focus == "ceiling" and layer != "colour")
                colour = LAYER_COLOURS[layer]
                for x, y in TWIN[layer]:
                    if not lit:
                        continue  # each stop shows only its own sensors; the overview shows the room
                    if lit and reach:
                        poly([(x - reach, y - reach * .8), (x + reach, y - reach * .8),
                              (x + reach, y + reach * .8), (x - reach, y + reach * .8)],
                             fill=blend(floor, colour, 0.10 + 0.12 * breathe), outline=blend(floor, colour, 0.5))
                    cx, cy = p(x, y, H)
                    r = (3.5 + 2.5 * breathe) if lit else 2.5
                    canvas.create_oval(cx - r, cy - r * .7, cx + r, cy + r * .7, outline="",
                                       fill=colour if lit or focus is None else blend(bg, colour, 0.35))
            # Kinect cameras in the corners, with their view down to the floor.
            for kinect in TWIN["kinects"]:
                (x, y, z), (dx, dy, dz) = kinect["at"], kinect["look"]
                lit = focus == "kinects"
                colour = LAYER_COLOURS["kinects"]
                if not lit:
                    continue
                if lit:
                    reach = z / -dz
                    tx, ty = x + dx * reach, y + dy * reach
                    side = (-dy * 0.9, dx * 0.9)
                    poly([(x, y, z), (tx + side[0], ty + side[1]), (tx - side[0], ty - side[1])],
                         fill=blend(floor, colour, 0.08 + 0.08 * breathe), outline=blend(floor, colour, 0.45))
                cx, cy = p(x, y, z)
                fill = colour if lit or focus is None else blend(bg, colour, 0.35)
                canvas.create_rectangle(cx - 7, cy - 4, cx + 7, cy + 4, fill=fill, outline="")
            # Air monitors on the walls.
            for x, y, z in TWIN["air"]:
                lit = focus == "air"
                colour = LAYER_COLOURS["air"]
                if not lit:
                    continue
                cx, cy = p(x, y, z)
                r = (5 + 3 * breathe) if lit else 4
                if lit:
                    canvas.create_oval(cx - 3 * r, cy - 3 * r, cx + 3 * r, cy + 3 * r, outline=colour,
                                       width=1, dash=(2, 3))
                canvas.create_rectangle(cx - r, cy - r, cx + r, cy + r, outline="",
                                        fill=colour if lit or focus is None else blend(bg, colour, 0.35))

        def animate():
            state["job"] = None
            if canvas.winfo_exists():
                state["pulse"] += 0.6
                draw()
                state["job"] = self.root.after(250, animate)

        canvas.bind("<Configure>", draw)
        canvas.bind("<Destroy>", lambda event: state["job"] and self.root.after_cancel(state["job"]))
        if focus not in (None, "lights"):
            state["job"] = self.root.after(250, animate)
        canvas._draw, canvas._colours = draw, None
        self.twin_canvas = canvas
        return canvas

    def twin_refresh(self):
        """Redraw when the confirmed lights change, so the picture stays true."""
        canvas = getattr(self, "twin_canvas", None)
        if canvas is None or not canvas.winfo_exists():
            return
        colours = (self.twin_live(), tuple(self.twin_colours()))
        if colours != canvas._colours:
            canvas._colours = colours
            canvas._draw()
