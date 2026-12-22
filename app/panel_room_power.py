"""The Power page: what the room's power strip uses, its outlets, and the room computer."""

import datetime
import json
from time import monotonic, time

from panel_common import Job, clock_time
from preferences import write_json
from room_actions import OUTLETS

STEP_S = 900               # one point per quarter hour, the average of its readings
KEEP = 7 * 24 * 4          # points: a week
PERIODS = (("Last 24 hours", 24 * 4, 1, ("24 h ago", "12 h ago", "Now")),   # title, points, quarter hours
           ("Last 7 days", 7 * 24, 4, ("7 days ago", "Now")))               # per point, labels underneath
TOPS = (50, 100, 200, 300, 400, 600, 800, 1000, 1500, 2000, 3000, 5000)
FAULTS = ("Ceiling lights", "Room software", "Room computer")  # Room health rows that Home mentions when they stay down
FAULT_AFTER_S = 15 * 60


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
    faults = {}  # Room health row: (what it says, down since)

    def power_reading(self, status):
        watts = (status.get("power") or {}).get("watts")
        if isinstance(watts, int):
            self.power_history.add(watts)

    def climate(self):
        """The air in this room as (value, name) pairs, only what is known. Of the five temperature sensors
        some read far off, so the middle one counts and only when most are near it."""
        actions, found = self.room_actions, []
        air = (actions.status or {}).get("climate") if actions.reachable else None
        readings = sorted((air or {}).get("temperatures_c") or [])
        if readings:
            middle = readings[len(readings) // 2]
            if 5 < middle < 45 and sum(abs(value - middle) <= 2 for value in readings) >= 3:
                middle = middle * 1.8 + 32 if self.settings["temperature_unit"] == "f" else middle
                found.append(("%d°" % round(middle), "Temp °" + self.settings["temperature_unit"].upper()))
        for key, low, high, form, name in (("humidity", 5, 100, "%d%%", "Humidity"), ("co2_ppm", 300, 5000, "%d", "CO₂ ppm")):
            value = (air or {}).get(key)
            if value is not None and low <= value <= high:
                found.append((form % round(value), name))
        return found

    def note_faults(self):
        """After each look at the room: since when is something down?"""
        down = {row["name"]: row["text"] for row in self.room_actions.rows()
                if row["state"] == "missing" and row["name"] in FAULTS}
        self.faults = {name: (text, self.faults.get(name, (text, time()))[1]) for name, text in down.items()}

    def fault_text(self):
        """What has been down for a while; "" when all is well."""
        lines = []
        for name, (text, since) in self.faults.items():
            if time() - since >= FAULT_AFTER_S:
                then = datetime.datetime.fromtimestamp(since)
                day = "" if then.date() == datetime.date.today() else then.strftime("%A ")
                lines.append("%s: %s since %s%s." % (name, text.split(" · ")[0], day,
                                                     clock_time(then, self.settings["clock_format"])))
        return " ".join(lines)

    def lights_down(self):
        """Such as "8 of 10 lights answering", when some have been out for a while."""
        text, since = self.faults.get("Ceiling lights", ("", 0))
        return text.split(" · ")[0].replace(" answering", " lights answering") if text and time() - since >= FAULT_AFTER_S else ""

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

    def outlet_blocker(self):
        actions = self.room_actions
        return (self.restart_interlock() or ("Not set up on this panel." if not actions.configured else
                "The room computer is busy. Try again in a moment." if actions.running else ""))

    def switch_outlet(self, name, on):
        verb = "outlet-%s-%s" % (OUTLETS[name], "on" if on else "off")
        if not self.room_actions.start(verb):
            raise RuntimeError("The room computer could not be reached.")
        self.emit("room_action", verb=verb)
