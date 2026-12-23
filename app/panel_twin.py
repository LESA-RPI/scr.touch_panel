"""Room tour: a live 3D picture of the room, described once and drawn by both front ends.

scene() lists the room's shapes in metres, back to front; the panel paints them on a Tk canvas and
the website as SVG. Lights show their confirmed colour. Sensor stops shade the floor by how many
sensors see someone sitting there; touching a spot shows which ones. Positions are a Project-X snapshot
(room_twin.json); fields of view are nominal datasheet angles.
"""

import functools
import itertools
import json
import math
from pathlib import Path
import tkinter as tk

from panel_common import CHANNEL_COLOURS, alive
from scr_touch_panel_lights import GRADIENT

TWIN = json.loads(Path(__file__).with_name("room_twin.json").read_text(encoding="utf-8"))
LAYER_COLOURS = {"combo": "#f08a3c", "irma": "#b779e0", "colour": "#39c0b0", "kinects": "#5aa2ea", "air": "#8fd14f"}
H = TWIN["room"]["height"]
PLANE = 1.1   # seated head height (m): where the sensors need to see people
STEP = 0.2    # cell of the coverage map (m)
SHADES = (0, 0.16, 0.42, 0.80)  # how strongly 0, 1, 2 and 3+ sensors shade a cell (panel and website)
LINES = ("post", "leg", "door", "tile", "sash")
# How each kind of sensor is drawn, in the room and in the legend: (shape, left, top, right, bottom, inside another).
MARKS = {
    "combo": [("oval", -4, -4, 4, 4, 0)],
    "irma": [("box", -5, -3, 5, 3, 0)],
    "colour": [("oval", -5, -5, 5, 5, 0), ("oval", -2, -2, 2, 2, 1)],
    "kinects": [("box", -11, -5, 11, 5, 0), ("oval", -3, -3, 3, 3, 1)],  # a camera and its lens
    "air": [("box", -7, -9, 7, 9, 0)] + [("box", -4, y, 4, y + 1.5, 1) for y in (-5, -1, 3)],  # a wall unit with slots
}
CIRCLE = [math.tau * n / 24 for n in range(24)]
PROJECTION = (0.5, 0.42, 0.72)  # depth goes up and to the right: x per y, up per y, up per z
# The sensors that watch people: touching a spot shows which of them see it.
WATCHERS = {"combo": "combo sensors", "irma": "IRMA sensors", "kinects": "Kinect cameras"}
SEEN = "Someone sitting here is seen by %d of %d %s. Touch the floor to try another spot."
SPOT = (3.3, 1.7)  # a seat at the table, shown until someone touches another
# Half-width of each ceiling sensor's view at the plane (m), from its field of view.
REACH = {"combo": ((H - PLANE) * math.tan(math.radians(24.3)),) * 2,   # 65° diagonal, square 8 × 8
         "irma": ((H - PLANE) * math.tan(math.radians(26)), (H - PLANE) * math.tan(math.radians(20)))}  # 52° × 40°
KINECT_HALF = (math.radians(37.5), math.radians(32.5))  # depth view, about 75° × 65°


COUNTS = [(layer, len(TWIN[layer]), name) for layer, name in (
    ("combo", "combo"), ("irma", "IRMA"), ("colour", "colour"), ("kinects", "Kinect"), ("air", "air"))]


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


@functools.lru_cache(maxsize=None)
def coverage(focus):
    """Which of the stop's sensors would see a seated head above each cell of the floor."""
    if focus not in WATCHERS:
        return {}
    L, W = TWIN["room"]["length"], TWIN["room"]["width"]
    cells = {}
    for i in range(int(L / STEP)):
        for j in range(int(W / STEP)):
            x, y = (i + .5) * STEP, (j + .5) * STEP
            if focus == "kinects":
                found = [n for n, k in enumerate(TWIN["kinects"]) if sees(k, x, y, PLANE)]
            else:
                rx, ry = REACH[focus]
                found = [n for n, (sx, sy) in enumerate(TWIN[focus]) if abs(x - sx) <= rx and abs(y - sy) <= ry]
            if found:
                cells[i, j] = found
    return cells


def window(a, b, low, high):
    """A window between two points of the floor plan: its frame and the one upright bar in the middle."""
    middle = [(p + q) / 2 for p, q in zip(a, b)]
    return [("window", [(*a, low), (*b, low), (*b, high), (*a, high)]), ("sash", [(*middle, low), (*middle, high)])]


def rect(x0, y0, x1, y1, z):
    return [(x0, y0, z), (x1, y0, z), (x1, y1, z), (x0, y1, z)]


@functools.lru_cache(maxsize=None)
def scene(focus):
    """The room for one tour stop: (role, points in metres), painted in this order.
    Seen from the front right and above, so the floor and the far and left walls come first, then
    what stands in the room, the ceiling, the open right side, and last the sensor marks.
    Roles in LINES are open lines, "pool" and "glow" are soft patches of light on the floor,
    one-point roles are marks, the rest are filled shapes."""
    room, tiles = TWIN["room"], TWIN["tiles"]
    L, W = room["length"], room["width"]
    shapes = [("floor", rect(0, 0, L, W, 0))]
    if focus in (None, "lights"):
        shapes.append(("pool", [(x, y, 0) for x, y in TWIN["fixtures"]]))
    if focus == "colour":
        shapes.append(("glow", [(x, y, 0) for x, y in TWIN["colour"]]))
    cells = coverage(focus)
    for j in range(int(W / STEP)):  # neighbouring cells seen by as many sensors are one shape
        for n, run in itertools.groupby(range(int(L / STEP)), lambda i: min(3, len(cells.get((i, j), ())))):
            run = list(run)
            if n:
                shapes.append(("seen%d" % n, rect(run[0] * STEP, j * STEP, (run[-1] + 1) * STEP, (j + 1) * STEP, 0)))
    shapes += [("wall", [(0, W, 0), (L, W, 0), (L, W, H), (0, W, H)]),
               ("wall", [(0, 0, 0), (0, W, 0), (0, W, H), (0, 0, H)])]
    right = []
    for item in TWIN["furniture"]:
        (x0, x1), (y0, y1), (z0, z1) = item["box"]
        if item["kind"] == "whiteboard":
            shapes.append(("whiteboard", [(0, y0, z0), (0, y1, z0), (0, y1, z1), (0, y0, z1)]))
        elif x1 - x0 >= .2:
            shapes += window((x0, W), (x1, W), z0, z1)
        else:
            right += window((L, y0), (L, y1), z0, z1)
    (x0, x1), (y0, y1), top = room["table"]["x"], room["table"]["y"], room["table"]["top"]
    shapes += [("leg", [(x, y, 0), (x, y, top)]) for y in (y1 - .1, y0 + .1) for x in (x0 + .15, x1 - .15)]
    shapes.append(("outline" if cells or focus == "colour" else "table", rect(x0, y0, x1, y1, top)))
    d0, d1 = room["door"]
    right += [("door", [(d0, 0, 0), (d0, 0, 2.1), (d1, 0, 2.1), (d1, 0, 0), (d0, 0, 0)]),
              ("door", [(d1 - .12, 0, .95), (d1 - .12, 0, 1.15)])]  # its handle
    gx, gy, gw, gd = tiles["x"], tiles["y"], tiles["width"], tiles["depth"]
    gx1, gy1 = gx + tiles["columns"] * gw, gy + tiles["rows"] * gd
    shapes += [("tile", [(gx + i * gw, gy, H), (gx + i * gw, gy1, H)]) for i in range(tiles["columns"] + 1)]
    shapes += [("tile", [(gx, gy + j * gd, H), (gx1, gy + j * gd, H)]) for j in range(tiles["rows"] + 1)]
    hw, hd = gw / 2 - .02, gd / 2 - .02
    shapes += [("light", rect(x - hw, y - hd, x + hw, y + hd, H)) for x, y in TWIN["fixtures"]]
    if focus == "air":
        shapes += [("vent", rect(x - .25, y - .25, x + .25, y + .25, H)) for x, y in TWIN["vents"]]
    shapes += [("ceiling", rect(0, 0, L, W, H)), ("post", [(L, 0, 0), (L, 0, H)]), ("post", [(L, W, 0), (L, W, H)])]
    shapes += right
    for layer in LAYER_COLOURS if focus is None else (focus,):
        if layer in ("kinects", "air"):
            places = [k["at"] for k in TWIN["kinects"]] if layer == "kinects" else TWIN["air"]
            shapes += [("device-" + layer, [tuple(at)]) for at in sorted(places, key=lambda at: -at[1])]
        elif layer in TWIN:
            shapes += [("sensor-" + layer, [(x, y, H)]) for x, y in TWIN[layer]]
    return shapes


def labels():
    room = TWIN["room"]
    (x0, x1), (y0, y1) = room["table"]["x"], room["table"]["y"]
    return [("Meeting table", ((x0 + x1) / 2, (y0 + y1) / 2, room["table"]["top"])),
            ("Door", (sum(room["door"]) / 2, 0, -.3)),
            ("Whiteboard", (0, room["width"] / 2, 1.6)), ("Windows", (room["length"], 2.9, 1.7))]


def watchers(focus, spot):
    """Where the stop's sensors that see this spot are, and the sentence saying how many."""
    found = coverage(focus).get(tuple(int(v / STEP) for v in spot), ())
    places = [(*at, H) if focus != "kinects" else tuple(at["at"]) for at in TWIN[focus]]
    return [places[n] for n in found], SEEN % (len(found), len(places), WATCHERS[focus])


def web_twin():
    """The same scenes for the website, and which sensors see each spot (one character per sensor)."""
    columns, rows = int(TWIN["room"]["length"] / STEP), int(TWIN["room"]["width"] / STEP)
    short = lambda points: [[round(v, 3) for v in point] for point in points]
    return {
        "scenes": {str(focus or "overview"): [[role, short(points)] for role, points in scene(focus)]
                   for focus in (None, "lights") + tuple(LAYER_COLOURS)},
        "labels": [[words, *short([at])] for words, at in labels()], "projection": PROJECTION,
        "lines": LINES, "marks": MARKS, "colours": LAYER_COLOURS, "counts": COUNTS, "shades": SHADES,
        "room": [TWIN["room"]["length"], TWIN["room"]["width"], H], "plane": PLANE, "step": STEP,
        "spot": SPOT, "seen": SEEN, "watchers": WATCHERS,
        "places": {focus: short([(*at, H) if focus != "kinects" else at["at"] for at in TWIN[focus]])
                   for focus in WATCHERS},
        "sees": {focus: [["".join(chr(48 + n) for n in coverage(focus).get((i, j), ())) for i in range(columns)]
                         for j in range(rows)] for focus in WATCHERS},
    }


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


def gradient_colours():
    """The colour of each light in the Gradient scene."""
    return [mix(values) for _, values in sorted(GRADIENT.items())]


class PanelTwin:
    twin_spot = SPOT

    def twin_colours(self):
        """One colour per light from what the room last confirmed: None when off, [] when not yet read.
        Fixture readings are averaged: which reading belongs to which ceiling position is not recorded."""
        count = len(TWIN["fixtures"])
        power = self.confirmed_power
        if power == "off":
            return [None] * count
        if power != "on":
            return []
        words = [w for _, w in self.confirmed_fixture_words or [] if w]
        if words:
            return [mix([sum(w[c] for w in words) * 100 / 65535 / len(words) for c in range(8)])] * count
        intent = self.room_intent
        if intent and intent[0] == "channels":
            return [mix(intent[1]["values"])] * count
        if intent and intent[0] == "cct":
            return [kelvin(intent[1]["cct"], intent[1]["intensity"])] * count
        return []

    def lights_now(self):
        """The confirmed lights in a few words, or "" when nothing current is known."""
        if self.confirmed_power not in ("on", "off") or self.light_state not in ("ready", "applying"):
            return ""
        scene = self.confirmed_scene if self.confirmed_power == "on" else None
        return "Lights " + self.confirmed_power + (" · " + scene if scene else "")

    def twin_live(self):
        """What the room is doing now, or "" when nothing current is known. Old readings are never "live"."""
        parts = [self.lights_now()] if self.lights_now() else []
        status = self.room_actions.status if self.room_actions.reachable else None
        answering = status.get("lights_answering") if status else None
        watts = (status.get("power") or {}).get("watts") if status and isinstance(status.get("power"), dict) else None
        if isinstance(answering, int) and answering < 10:  # one more thing at most: the legend is on the same line
            parts.append("%d of 10 lights answering" % answering)
        elif isinstance(watts, (int, float)):
            parts.append("Room power %d W" % watts)
        return "  ·  ".join(parts)

    def twin_styles(self, focus):
        """How each role of scene() looks in the current theme."""
        floor, wall = blend(self.bg, self.ink, 0.06), blend(self.bg, self.ink, 0.03)
        colour, glass = LAYER_COLOURS.get(focus, self.accent), blend(self.bg, "#7fb2e0", 0.8)
        styles = {
            "floor": dict(fill=floor, outline=self.border), "wall": dict(fill=wall, outline=self.border),
            "ceiling": dict(fill="", outline=self.border, dash=(2, 4)), "post": dict(fill=self.border, dash=(2, 4)),
            "whiteboard": dict(fill=blend(wall, self.ink, 0.30), outline=self.border),
            "window": dict(fill="", outline=glass, width=2), "sash": dict(fill=glass, width=2),
            "table": dict(fill=blend(self.bg, self.ink, 0.28), outline=blend(self.bg, self.ink, 0.35)),
            "outline": dict(fill="", outline=self.ink, width=2), "leg": dict(fill=blend(self.bg, self.ink, 0.35), width=2),
            "door": dict(fill=blend(self.bg, self.ink, 0.6), width=2), "tile": dict(fill=blend(wall, self.ink, 0.10)),
            "vent": dict(fill=blend(self.bg, self.ink, 0.35), outline=self.ink),
        }
        styles.update(("seen%d" % n, dict(fill=blend(floor, colour, SHADES[n]), outline="")) for n in (1, 2, 3))
        return styles, floor

    def twin_view(self, parent, focus, height):
        """Draw the room; `focus` is the stop's layer (None: everything; "lights": just the lights)."""
        canvas = tk.Canvas(parent, height=height, bg=self.bg, highlightthickness=0, bd=0)
        canvas.pack(fill="x")
        (L, W), (DX, DY, DZ) = (TWIN["room"]["length"], TWIN["room"]["width"]), PROJECTION
        frame = {}  # scale and origin of the last drawing

        def p(x, y, z):
            s, ox, oy = frame["at"]
            return ox + s * (x + y * DX), oy - s * (y * DY + z * DZ)

        def words(x, y, text, anchor="e", colour=None):
            return canvas.create_text(x, y, text=text, anchor=anchor, fill=colour or self.ink,
                                      font=self.font("small"))

        def mark(layer, x, y, size=1.0, tags=()):
            """The sign of one kind of sensor (MARKS), in the room or in the legend."""
            pixels = round(24 * size)

            def draw(on):
                for shape, *box, inside in MARKS[layer]:
                    (on.ellipse if shape == "oval" else on.rectangle)(
                        [(12 + c) * pixels / 6 for c in box], fill=self.bg if inside else LAYER_COLOURS[layer])
            canvas.create_image(x, y, image=self.drawn(("sign", layer, pixels, self.bg), pixels, draw), tags=tags)

        def soft(spots, radius, floor):
            """Round patches of light that melt into each other: every wide ring first, then the bright middles."""
            for size, t in ((1, 0.08), (.8, 0.15), (.6, 0.24), (.42, 0.35), (.22, 0.48)):
                for (x, y, z), colour in spots:
                    r = size * radius  # a circle on the floor, as flat as the floor is drawn
                    ring = [p(min(max(x + r * math.cos(a), 0), L), min(max(y + r * math.sin(a), 0), W), z)
                            for a in CIRCLE]  # light stops at the walls
                    canvas.create_polygon([c for q in ring for c in q], outline="", fill=blend(floor, colour, t))

        def draw(event=None):
            width = canvas.winfo_width()
            if width < 200:
                return
            canvas.delete("all")
            s = min((width - 24) / (L + W * DX), (height - 84) / (W * DY + H * DZ))
            frame["at"] = s, (width - (L + W * DX) * s) / 2, height - 48
            styles, floor = self.twin_styles(focus)
            colours = self.twin_colours() or [None] * len(TWIN["fixtures"])
            lights, dim = iter(colours), focus not in (None, "lights")
            for role, points in scene(focus):
                flat = [c for point in points for c in p(*point)]
                kind, _, layer = role.partition("-")
                if role == "light":
                    fill = next(lights) or blend(self.bg, self.ink, 0.15)
                    canvas.create_polygon(flat, fill=blend(self.bg, fill, 0.35) if dim else fill, outline=self.border)
                elif role == "pool":
                    soft([(at, light) for at, light in zip(points, colours) if light], 1.3, floor)
                elif role == "glow":
                    soft([(at, LAYER_COLOURS["colour"]) for at in points], .75, floor)
                elif kind in ("sensor", "device"):
                    mark(layer, *flat, 1 if kind == "device" or focus else .75)  # all at once, the ceiling stays calm
                elif role in LINES:
                    canvas.create_line(flat, **styles[role])
                else:
                    canvas.create_polygon(flat, **styles[role])
            for text, at in labels():
                words(*p(*at), text, "center")
            live = self.twin_live()
            canvas.create_oval(4, 9, 16, 21, fill=self.good if live else self.muted, outline="")
            words(24, 15, "Live  " + live if live else "Waiting for a current reading", "w")
            legend()
            show_spot()

        def legend():
            """What the colours mean, right to left along the top."""
            x, floor = canvas.winfo_width() - 4, self.twin_styles(focus)[1]
            if focus in WATCHERS:
                entries = [(blend(floor, LAYER_COLOURS[focus], SHADES[n]), text)
                           for n, text in ((1, "1"), (2, "2"), (3, "3 or more sensors"))]
            elif focus == "air":
                entries = [("air", "Air monitor"), (blend(self.bg, self.ink, 0.35), "Fresh-air vent")]
            elif focus is None:
                entries = [(layer, "%d %s" % (count, name)) for layer, count, name in COUNTS]
            else:
                entries = []
            for sign, text in reversed(entries):  # a kind of sensor, or the colour of an area
                x = canvas.bbox(words(x, 15, text))[0] - 6
                if sign in MARKS:
                    mark(sign, x - 9, 15)
                else:
                    canvas.create_rectangle(x - 14, 8, x, 22, fill=sign, outline="")
                x -= 34

        def show_spot():
            canvas.delete("spot")
            if focus not in WATCHERS:
                return
            seen_from, sentence = watchers(focus, self.twin_spot)
            at, foot = p(*self.twin_spot, PLANE), p(*self.twin_spot, 0)
            canvas.create_oval(foot[0] - 14, foot[1] - 5, foot[0] + 14, foot[1] + 5, outline=self.ink, width=2, tags="spot")
            canvas.create_line(*foot, *at, fill=self.ink, width=4, tags="spot")
            for place in seen_from:
                x, y = p(*place)
                canvas.create_line(x, y, *at, fill=self.ink, width=2, tags="spot")
                mark(focus, x, y, 1.3 if focus == "kinects" else 1.8, "spot")
            canvas.create_oval(at[0] - 9, at[1] - 9, at[0] + 9, at[1] + 9, fill=self.ink, outline=self.bg, width=2,
                               tags="spot")
            canvas.itemconfig(words(canvas.winfo_width() - 4, height - 14, sentence), tags="spot")

        def touched(event):
            if focus in WATCHERS and frame:
                s, ox, oy = frame["at"]
                y = (oy - event.y) / s / DY
                x = (event.x - ox) / s - y * DX
                if -.5 < x < L + .5 and -.5 < y < W + .5:
                    self.twin_spot = min(max(x, 0), L - STEP), min(max(y, 0), W - STEP)
                    show_spot()

        canvas.bind("<Configure>", draw)
        canvas.bind("<Button-1>", touched)
        canvas.bind("<B1-Motion>", touched)
        canvas._draw, canvas._colours = draw, None
        self.twin_canvas = canvas
        return canvas

    def twin_refresh(self):
        """Redraw when the confirmed lights or live readings change, so the picture stays true."""
        canvas = self.twin_canvas
        if not alive(canvas):
            return
        colours = (self.twin_live(), tuple(self.twin_colours()))
        if colours != canvas._colours:
            canvas._colours = colours
            canvas._draw()
