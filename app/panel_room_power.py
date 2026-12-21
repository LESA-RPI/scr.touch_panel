"""The Power page: what the room's power strip uses, its outlets, and the room computer."""

import datetime
import json
from time import monotonic, time
import tkinter as tk

from panel_common import GAP, Job, ago, alive, clock_time, enabled, update
from preferences import write_json
from room_actions import OUTLETS

STEP_S = 900               # one point per quarter hour, the average of its readings
KEEP = 7 * 24 * 4          # points: a week
PERIODS = (("Last 24 hours", 24 * 4, 1, ("24 h ago", "12 h ago", "Now")),   # title, points, quarter hours
           ("Last 7 days", 7 * 24, 4, ("7 days ago", "Now")))               # per point, labels underneath
TOPS = (50, 100, 200, 300, 400, 600, 800, 1000, 1500, 2000, 3000, 5000)
OUTLET_NOTES = {
    "TOF sensors": ("The sensors that tell where people are lose power until they are switched on again.",
                    "The sensors that tell where people are get power again."),
    "HVAC": ("Everything on the HVAC outlet loses power until it is switched on again. "
             "Heating, cooling and air readings may stop.",
             "Everything on the HVAC outlet gets power again."),
}
FAULTS = ("Ceiling lights", "Room software", "Room computer")  # Room health rows that Home mentions when they stay down
FAULT_AFTER_S = 15 * 60
READINGS_BACK = " If their readings do not come back afterwards, use Restart room services."


class PowerHistory:
    """Quarter-hour averages of the power strip for a week, kept across restarts in a small file."""

    def __init__(self, path, clock=time):
        self.path, self.clock, self.save = path, clock, Job(write_json)
        self.points = {}  # quarter hours since 1970: [average watts, readings]
        try:
            with open(path, encoding="utf-8") as stream:
                self.points = {int(slot): [float(watts), int(count)] for slot, (watts, count) in json.load(stream).items()}
        except (OSError, TypeError, ValueError, AttributeError):
            pass  # the first run, or a damaged file: start again

    def add(self, watts):
        slot = int(self.clock() // STEP_S)
        new = slot not in self.points
        if new:
            self.points = {at: point for at, point in self.points.items() if at > slot - KEEP}
        average, count = self.points.get(slot, (0.0, 0))
        self.points[slot] = [(average * count + watts) / (count + 1), count + 1]
        if new and self.path:
            self.save.start(self.path, dict(self.points), ".power-")

    def charts(self):
        """Both charts as the panel and the website draw them; None marks a time without readings."""
        now, charts = int(self.clock() // STEP_S), []
        for title, count, width, labels in PERIODS:
            groups = [[] for _ in range(count)]
            for slot, (watts, _) in self.points.items():
                index = slot // width - now // width + count - 1
                if 0 <= index < count:
                    groups[index].append(watts)
            points = [round(sum(group) / len(group)) if group else None for group in groups]
            known = [value for value in points if value is not None]
            highest = max(known, default=0)
            charts.append({
                "title": title, "points": points, "labels": labels, "hours_each": width / 4,
                "top": next((top for top in TOPS if top >= highest), highest),
                "summary": "No readings yet. One arrives every 5 minutes." if not known
                else "%d W" % highest if min(known) == highest
                else "%d to %d W, average %d W" % (min(known), highest, round(sum(known) / len(known)))})
        return charts


class PanelRoomPower:
    power_history = PowerHistory(None)
    power_now = computer_button = None
    faults = {}  # Room health row: (what it says, down since)
    power_canvases, outlet_buttons, power_drawn = (), (), None

    def power_reading(self, status):
        watts = (status.get("power") or {}).get("watts")
        if isinstance(watts, int):
            self.power_history.add(watts)

    def climate_text(self):
        """The air in this room in a few words, or "" when it is not known. Of the five temperature sensors
        some read far off, so the middle one counts and only when most are near it."""
        actions, words = self.room_actions, []
        air = (actions.status or {}).get("climate") if actions.reachable else None
        readings = sorted((air or {}).get("temperatures_c") or [])
        if readings:
            middle = readings[len(readings) // 2]
            if 5 < middle < 45 and sum(abs(value - middle) <= 2 for value in readings) >= 3:
                fahrenheit = self.settings["temperature_unit"] == "f"
                words.append("%d °%s" % (round(middle * 1.8 + 32 if fahrenheit else middle), "F" if fahrenheit else "C"))
        for key, low, high, text in (("humidity", 5, 100, "%d%% humidity"), ("co2_ppm", 300, 5000, "CO₂ %d ppm")):
            value = (air or {}).get(key)
            if value is not None and low <= value <= high:
                words.append(text % round(value))
        return "Room " + " · ".join(words) if words else ""

    def note_faults(self):
        """After each look at the room: since when is something down?"""
        down = {row["name"]: row["text"] for row in self.room_actions.rows()
                if row["state"] == "missing" and row["name"] in FAULTS}
        self.faults = {name: (text, self.faults.get(name, (text, time()))[1]) for name, text in down.items()}

    def fault_text(self):
        """What has been down for a while, for Home on both front ends; "" when all is well."""
        lines = []
        for name, (text, since) in self.faults.items():
            if time() - since >= FAULT_AFTER_S:
                then = datetime.datetime.fromtimestamp(since)
                day = "" if then.date() == datetime.date.today() else then.strftime("%A ")
                lines.append("%s: %s since %s%s." % (name, text.split(" · ")[0], day,
                                                     clock_time(then, self.settings["clock_format"])))
        return " ".join(lines + ["See Settings → System."]) if lines else ""

    def room_power(self):
        """The Power page as both front ends show it."""
        actions = self.room_actions
        status = actions.status if actions.reachable else None
        power, days = (status or {}).get("power") or {}, (status or {}).get("uptime_days")
        observed = actions.status_observation
        return {
            "now": "%d W now" % power["watts"] if isinstance(power.get("watts"), int) else "Not known now",
            "age_s": max(0, monotonic() - observed[0]) if observed else None,
            "outlets": [{"name": name, "on": on} for name, on in sorted((power.get("outlets") or {}).items())],
            "computer": "" if not isinstance(days, int) else "On since today" if days == 0
            else "On for %d day%s" % (days, "" if days == 1 else "s"),
            "charts": self.power_history.charts(),
        }

    def power_contents(self):
        use = self.section(self.body, "Power use")
        self.power_now = self.label(use.header, size="small", muted=True)
        self.power_now.pack(side="right", anchor="s")
        row = tk.Frame(use, bg=self.bg)
        row.pack(fill="x")
        self.power_canvases, self.power_drawn = [], None
        for index, chart in enumerate(self.power_history.charts()):
            row.columnconfigure(index, weight=1, uniform="charts")
            cell = tk.Frame(row, bg=self.bg)
            cell.grid(row=0, column=index, sticky="nsew", padx=(0 if index == 0 else 3 * GAP, 0))
            self.label(cell, chart["title"]).pack(anchor="w")
            canvas = tk.Canvas(cell, height=180, width=10, bg=self.bg, bd=0, highlightthickness=0)
            canvas.pack(fill="x", pady=(GAP, 0))
            canvas.bind("<Configure>", lambda event: self.draw_power_charts())
            self.power_canvases.append((canvas, self.note(cell)))
        switches = self.section(self.body, "Switch on or off")
        buttons = self.action_grid(switches, [(name, lambda name=name: self.outlet_pressed(name), " ")
                                              for name in OUTLETS]
                                   + [("Restart room computer", lambda: self.restart_lights_pressed("restart-computer"), " ")], 3)
        notes = [button.master.winfo_children()[1] for button in buttons]
        self.outlet_buttons = list(zip(OUTLETS, buttons, notes))
        self.computer_button = buttons[-1], notes[-1]
        self.settings_contents(self.body, "power")
        self.update_power_page()

    def draw_power_charts(self):
        """One thin line per chart on three quiet rules, with a gap where nothing was read."""
        for (canvas, note), chart in zip(self.power_canvases, self.power_history.charts()):
            if not alive(canvas):
                return
            canvas.delete("all")
            left, right, top, bottom = 64, canvas.winfo_width() - 5, 12, 150
            font = (self.font_family, 13)
            for part in (0, 0.5, 1):
                y = bottom - (bottom - top) * part
                canvas.create_line(left, y, right, y, fill=self.border)
                canvas.create_text(left - 8, y, text="%d W" % (chart["top"] * part), anchor="e", fill=self.muted, font=font)
            for index, text in enumerate(chart["labels"]):
                part = index / (len(chart["labels"]) - 1)
                canvas.create_text(left + (right - left) * part, bottom + 16, text=text, fill=self.muted, font=font,
                                   anchor="w" if part == 0 else "e" if part == 1 else "center")
            run, step = [], (right - left) / (len(chart["points"]) - 1)
            for index, watts in enumerate(chart["points"] + [None]):
                if watts is not None:
                    run += [left + index * step, bottom - (bottom - top) * watts / chart["top"]]
                elif run:
                    if len(run) == 2:  # one reading alone is a dot
                        canvas.create_oval(run[0] - 4, run[1] - 4, run[0] + 4, run[1] + 4, fill=self.accent, width=0)
                    else:
                        canvas.create_line(*run, fill=self.accent, width=2, capstyle="round", joinstyle="round")
                    run = []
            update(note, text=chart["summary"])

    def update_power_page(self):
        if self.page != "power" or not alive(self.power_now):
            return
        room, actions = self.room_power(), self.room_actions
        blocker = self.outlet_blocker()
        update(self.power_now, text=room["now"] + ("" if room["age_s"] is None else " · read " + ago(room["age_s"])))
        state = {item["name"]: item["on"] for item in room["outlets"]}
        for name, button, note in self.outlet_buttons:
            switching = (actions.running or "").startswith("outlet-%s-" % OUTLETS[name])
            on = state.get(name)
            update(button, text="Switching…" if switching else name if on is None
                   else "Turn %s %s" % (name, "off" if on else "on"), state=enabled(on is not None and not blocker))
            update(note, text="Not known now" if on is None else "On now" if on else "Off now",
                   fg=self.warning if on is False else self.muted)
        button, note = self.computer_button
        allowed = bool((actions.status or {}).get("can_restart_computer"))
        update(button, state=enabled(allowed and not self.restart_lights_blocker()))
        update(note, text=room["computer"] if allowed else "Not set up")
        points = [chart["points"] for chart in room["charts"]]
        if points != self.power_drawn:
            self.power_drawn = points
            self.draw_power_charts()

    def outlet_blocker(self):
        actions = self.room_actions
        return (self.restart_interlock() or ("Not set up on this panel." if not actions.configured else
                "The room computer is busy. Try again in a moment." if actions.running else ""))

    def outlet_pressed(self, name):
        on = {item["name"]: item["on"] for item in self.room_power()["outlets"]}.get(name)
        if on is None or self.outlet_blocker() or self.dialog_open():
            return
        word = "off" if on else "on"
        title = "Turn %s %s" % (name, word)

        def switch(close, say):
            blocker = self.outlet_blocker()
            verb = "outlet-%s-%s" % (OUTLETS[name], word)
            if blocker or not self.room_actions.start(verb):
                return say(blocker or "The room computer could not be reached.")
            self.emit("room_action", verb=verb)
            close()
            self.update_power_page()

        self.confirmation_dialog(title + "?", OUTLET_NOTES[name][0 if on else 1] + ("" if on else READINGS_BACK), title, switch)
