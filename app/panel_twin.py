"""Room tour: a live 3D picture of the room on one Tk canvas.

A light schematic: the long side runs left to right, depth recedes up and to the right.
Lights show their confirmed colour. Each sensor stop shades a plane at seated head height by
how many sensors of that kind see it, so coverage and overlap read at a glance. Positions are a Project-X
snapshot (room_twin.json); fields of view are nominal datasheet angles.
"""

import functools
import json
import math
from pathlib import Path
import tkinter as tk

from panel_common import CHANNEL_COLOURS

TWIN = json.loads(Path(__file__).with_name("room_twin.json").read_text(encoding="utf-8"))
LAYER_COLOURS = {"combo": "#f08a3c", "irma": "#b779e0", "colour": "#39c0b0", "kinects": "#5aa2ea", "air": "#8fd14f"}
H = TWIN["room"]["height"]
PLANE = 1.1   # seated head height (m): where the sensors need to see people
STEP = 0.2    # cell of the coverage map (m)
SHADES = (0, 0.16, 0.42, 0.80)  # how strongly 0, 1, 2 and 3+ sensors shade a cell (panel and website)
# Half-width of each ceiling sensor's view at the plane (m), from its field of view.
REACH = {"combo": ((H - PLANE) * math.tan(math.radians(24.3)),) * 2,   # 65° diagonal, square 8 × 8
         "irma": ((H - PLANE) * math.tan(math.radians(26)), (H - PLANE) * math.tan(math.radians(20)))}  # 52° × 40°
KINECT_HALF = (math.radians(37.5), math.radians(32.5))  # depth view, about 75° × 65°


def kinect_rays(kinect):
    """The four corner directions of a Kinect's view, from its position and look direction."""
    look = kinect["look"]
    right = (look[1], -look[0], 0.0)
    norm = math.hypot(*right[:2]) or 1
    right = tuple(c / norm for c in right)
    up = (right[1] * look[2] - right[2] * look[1], right[2] * look[0] - right[0] * look[2],
          right[0] * look[1] - right[1] * look[0])
    th, tv = (math.tan(a) for a in KINECT_HALF)
    return [tuple(l + sx * th * r + sy * tv * u for l, r, u in zip(look, right, up))
            for sx, sy in ((-1, -1), (1, -1), (1, 1), (-1, 1))]


def sees(kinect, x, y, z):
    """Whether a point is inside a Kinect's view pyramid."""
    look = kinect["look"]
    d = [a - b for a, b in zip((x, y, z), kinect["at"])]
    ahead = sum(a * b for a, b in zip(d, look))
    if ahead <= 0:
        return False
    rays = kinect_rays(kinect)
    right = [(r1 - r0) / 2 for r0, r1 in zip(rays[0], rays[1])]
    up = [(r3 - r0) / 2 for r0, r3 in zip(rays[0], rays[3])]
    ok = True
    for axis in (right, up):
        size = math.sqrt(sum(c * c for c in axis))
        ok &= abs(sum(a * b for a, b in zip(d, axis)) / size) <= ahead * size
    return ok


def kinect_footprint(kinect):
    """Where a Kinect's four view edges meet the head-height plane, kept inside the room."""
    (x, y, z), L, W = kinect["at"], TWIN["room"]["length"], TWIN["room"]["width"]
    corners = []
    for rx, ry, rz in kinect_rays(kinect):
        reach = (z - PLANE) / -rz if rz < 0 else 6
        corners.append((min(L, max(0, x + rx * reach)), min(W, max(0, y + ry * reach)), PLANE))
    return corners


def web_twin():
    """The same room, coverage and Kinect views for the website's tour."""
    return {key: TWIN[key] for key in ("room", "fixtures", "tiles", "furniture", "air", "vents", "combo", "irma", "colour")} | {
        "plane": PLANE, "step": STEP, "shades": SHADES, "colours": LAYER_COLOURS,
        "kinects": [{"at": k["at"], "corners": [[round(c, 3) for c in corner] for corner in kinect_footprint(k)]}
                    for k in TWIN["kinects"]],
        # One string per row of the plane, one digit per cell: sensors seeing it (0-3, 3 meaning 3+).
        "coverage": {focus: ["".join(str(min(3, coverage(focus).get((i, j), 0))) for i in range(int(TWIN["room"]["length"] / STEP)))
                             for j in range(int(TWIN["room"]["width"] / STEP))]
                     for focus in ("combo", "irma", "kinects")},
    }


@functools.lru_cache(maxsize=None)
def coverage(focus):
    """How many sensors of the stop's kind see each cell of the head-height plane."""
    L, W = TWIN["room"]["length"], TWIN["room"]["width"]
    cells = {}
    for i in range(int(L / STEP)):
        for j in range(int(W / STEP)):
            x, y = (i + .5) * STEP, (j + .5) * STEP
            if focus in ("combo", "irma"):
                rx, ry = REACH[focus]
                n = sum(1 for sx, sy in TWIN[focus] if abs(x - sx) <= rx and abs(y - sy) <= ry)
            elif focus == "kinects":
                n = sum(sees(k, x, y, PLANE) for k in TWIN["kinects"])
            else:
                return {}
            if n:
                cells[i, j] = n
    return cells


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
        """One colour per light from what the room last confirmed: None when off, [] when not yet read.
        Fixture readings are averaged: which reading belongs to which ceiling position is not recorded."""
        count = len(TWIN["fixtures"])
        power = getattr(self, "confirmed_power", None)
        if power == "off":
            return [None] * count
        if power != "on":
            return []
        words = [w for _, w in getattr(self, "confirmed_fixture_words", None) or [] if w]
        if words:
            return [mix([sum(w[c] for w in words) * 100 / 65535 / len(words) for c in range(8)])] * count
        intent = getattr(self, "room_intent", None)
        if intent and intent[0] == "channels":
            return [mix(intent[1]["values"])] * count
        if intent and intent[0] == "cct":
            return [kelvin(intent[1]["cct"], intent[1]["intensity"])] * count
        return []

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
        return "  ·  ".join(parts) or "Waiting for the first reading"

    def twin_view(self, parent, focus, height=380):
        """Draw the room; `focus` is the stop's layer (None or "lights": just the room and lights)."""
        canvas = tk.Canvas(parent, height=height, bg=self.bg, highlightthickness=0, bd=0)
        canvas.pack(fill="x")
        room = TWIN["room"]
        L, W = room["length"], room["width"]
        DX, DY, DZ = 0.5, 0.42, 0.72  # oblique projection: depth goes up-right
        cells = coverage(focus)  # cached: the Pi computes each map once

        def draw(event=None):
            width = canvas.winfo_width()
            if width < 200:
                return
            canvas.delete("all")
            s = min((width - 24) / (L + W * DX), (height - 64) / (W * DY + H * DZ))
            ox = (width - (L + W * DX) * s) / 2
            oy = height - 26

            def p(x, y, z=0.0):
                return ox + s * (x + y * DX), oy - s * (y * DY + z * DZ)

            def poly(points, **style):
                return canvas.create_polygon([c for q in points for c in p(*q)], **style)

            def text(x, y, z, words, colour=None, size=11, **style):
                canvas.create_text(*p(x, y, z), text=words, fill=colour or self.muted,
                                   font=(self.font_family, size), **style)

            edge = self.border
            floor = blend(self.bg, self.ink, 0.06)
            wall = blend(self.bg, self.ink, 0.03)
            live = self.twin_live()
            if live:
                canvas.create_oval(14, 10, 24, 20, fill=self.good, outline="")
                canvas.create_text(32, 15, text="Live  " + live, anchor="w", fill=self.ink,
                                   font=(self.font_family, 13))
            # Shell: floor, far and whiteboard walls, ceiling outline.
            poly([(0, 0), (L, 0), (L, W), (0, W)], fill=floor, outline=edge)
            poly([(0, W, 0), (L, W, 0), (L, W, H), (0, W, H)], fill=wall, outline=edge)
            poly([(0, 0, 0), (0, W, 0), (0, W, H), (0, 0, H)], fill=wall, outline=edge)
            poly([(0, 0, H), (L, 0, H), (L, W, H), (0, W, H)], fill="", outline=edge, dash=(2, 4))
            for x, y in ((L, 0), (L, W)):
                canvas.create_line(*p(x, y), *p(x, y, H), fill=edge, dash=(2, 4))
            for item in TWIN["furniture"]:
                (x0, x1), (y0, y1), (z0, z1) = item["box"]
                whiteboard = item["kind"] == "whiteboard"
                fill = blend(wall, self.ink, 0.30) if whiteboard else ""  # windows: a light frame only
                if x1 - x0 < .2:
                    x = 0 if x0 < 1 else L
                    poly([(x, y0, z0), (x, y1, z0), (x, y1, z1), (x, y0, z1)], fill=fill,
                         outline=edge if whiteboard else "#7fb2e0")
                else:
                    poly([(x0, W, z0), (x1, W, z0), (x1, W, z1), (x0, W, z1)], fill=fill,
                         outline=edge if whiteboard else "#7fb2e0")
            # Coverage: floor shaded by how many sensors see it (overlap gets stronger).
            colour = LAYER_COLOURS.get(focus)
            shades = {n: blend(floor, colour, SHADES[n]) for n in (1, 2, 3)} if colour else {}
            for (i, j), n in cells.items():
                x, y = i * STEP, j * STEP
                poly([(x, y, PLANE), (x + STEP, y, PLANE), (x + STEP, y + STEP, PLANE), (x, y + STEP, PLANE)],
                     outline="", fill=shades[min(n, 3)])

            # Colour sensors see a soft, narrow patch of light: shown as glows, not hard edges.
            if focus == "colour":
                for x, y in TWIN["colour"]:
                    for r, t in ((0.62, 0.10), (0.5, 0.18), (0.38, 0.30), (0.26, 0.45), (0.14, 0.65)):
                        canvas.create_oval(*p(x - r, y - r), *p(x + r, y + r), outline="",
                                           fill=blend(floor, colour, t))
            # The meeting table: a light top on legs; an outline over coverage so the map reads through.
            t = room["table"]
            (x0, x1), (y0, y1), top = t["x"], t["y"], t["top"]
            legs = blend(self.bg, self.ink, 0.35)
            for x, y in ((x0 + .15, y0 + .1), (x1 - .15, y0 + .1), (x1 - .15, y1 - .1)):
                canvas.create_line(*p(x, y), *p(x, y, top), fill=legs, width=2)
            tabletop = blend(self.bg, self.ink, 0.22 if cells else 0.28)
            seen = bool(cells) or focus == "colour"
            poly([(x0, y0, top), (x1, y0, top), (x1, y1, top), (x0, y1, top)],
                 fill="" if seen else tabletop, outline=self.ink if seen else legs, width=2 if seen else 1)
            text((x0 + x1) / 2, (y0 + y1) / 2, top, "Meeting table", self.ink, 12)
            d0, d1 = room["door"]
            canvas.create_line(*p(d0, 0), *p(d1, 0), fill=self.ink, width=3)
            text((d0 + d1) / 2, 0, 0, "Door", self.ink, 12, anchor="n")
            # Ceiling tiles, and each light filling one tile in its confirmed colour.
            g = TWIN["tiles"]
            gx, gy, gw, gd = g["x"], g["y"], g["width"], g["depth"]
            grid = blend(wall, self.ink, 0.10)
            for i in range(g["columns"] + 1):
                canvas.create_line(*p(gx + i * gw, gy, H), *p(gx + i * gw, gy + g["rows"] * gd, H), fill=grid)
            for j in range(g["rows"] + 1):
                canvas.create_line(*p(gx, gy + j * gd, H), *p(gx + g["columns"] * gw, gy + j * gd, H), fill=grid)
            hw, hd = gw / 2 - .02, gd / 2 - .02
            dim = focus not in (None, "lights")
            for (x, y), light in zip(TWIN["fixtures"], self.twin_colours() or [None] * len(TWIN["fixtures"])):
                fill = light or blend(self.bg, self.ink, 0.15)
                poly([(x - hw, y - hd, H), (x + hw, y - hd, H), (x + hw, y + hd, H), (x - hw, y + hd, H)],
                     fill=blend(self.bg, fill, 0.35) if dim else fill, outline=edge)
            # The stop's own sensors, where they really are.
            for layer in (focus,) if focus in ("combo", "irma", "colour") else ():
                for x, y in TWIN[layer]:
                    cx, cy = p(x, y, H)
                    canvas.create_oval(cx - 3, cy - 2, cx + 3, cy + 2, fill=colour, outline="")
            if focus == "kinects":
                # Each camera's view: four edges down to the head-height plane, and its outline there.
                for k in TWIN["kinects"]:
                    x, y, z = k["at"]
                    corners = kinect_footprint(k)
                    for corner in corners:
                        canvas.create_line(*p(x, y, z), *p(*corner), fill=blend(self.bg, colour, 0.3))
                    poly(corners, fill="", outline=colour, width=2)
                    cx, cy = p(x, y, z)
                    canvas.create_rectangle(cx - 8, cy - 5, cx + 8, cy + 5, fill=colour, outline=self.ink)
            if focus == "air":
                for x, y in TWIN["vents"]:  # ceiling air vents
                    poly([(x - .25, y - .25, H), (x + .25, y - .25, H), (x + .25, y + .25, H), (x - .25, y + .25, H)],
                         fill=blend(self.bg, self.ink, 0.35), outline=self.ink)
                for x, y, z in TWIN["air"]:
                    cx, cy = p(x, y, z)
                    canvas.create_rectangle(cx - 8, cy - 8, cx + 8, cy + 8, fill=colour, outline=self.ink)
                x = width - 16
                canvas.create_text(x, 15, text="Wall monitor: CO₂, temperature, humidity    ▢ Ceiling air vent",
                                   anchor="e", fill=self.ink, font=(self.font_family, 12))
            if cells:  # legend: what the shading means
                x = width - 16
                for n, label in ((3, "3+"), (2, "2"), (1, "1")):
                    canvas.create_text(x, 15, text=label, anchor="e", fill=self.ink, font=(self.font_family, 12))
                    x -= 22
                    canvas.create_rectangle(x - 14, 8, x, 22, fill=shades[n], outline="")
                    x -= 22
                canvas.create_text(x, 15, text="At head height, seen by", anchor="e", fill=self.muted,
                                   font=(self.font_family, 12))

            # Labels last, so nothing covers them.
            text(0, W / 2, -0.25, "Whiteboard", self.ink)
            text(L, W / 2, -0.25, "Windows", self.ink)
            if focus is None:
                canvas.create_text(width - 16, 15, anchor="e", fill=self.muted, font=(self.font_family, 12),
                                   text="10 lights · 40 combo · 18 IRMA · %d colour · 4 Kinect · 6 air"
                                   % len(TWIN["colour"]))

        canvas.bind("<Configure>", draw)
        canvas._draw, canvas._colours = draw, None
        self.twin_canvas = canvas
        return canvas

    def twin_refresh(self):
        """Redraw when the confirmed lights or live readings change, so the picture stays true."""
        canvas = getattr(self, "twin_canvas", None)
        if canvas is None or not canvas.winfo_exists():
            return
        colours = (self.twin_live(), tuple(self.twin_colours()))
        if colours != canvas._colours:
            canvas._colours = colours
            canvas._draw()
