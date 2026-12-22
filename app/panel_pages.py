"""What each page says and offers, once, as plain data. Nothing here knows how it looks.

The touch panel draws these with panel_painter.py and the website with browser/js/painter.js, so both
always say and do the same. A new page, or a new part of the room, is a function here that returns blocks:

    group(title, blocks, side)   a titled part; `side` sits at the right of the title
    text(words, tone, size)      a paragraph; tones: "", "muted", "good", "warning"
    values(rows)                 (name, value, tone) lines
    page.button(...)             something to press: a command from panel_remote.COMMANDS
    link(words, path)            something that opens another page
    buttons(items, columns)      several of those side by side
    choice(title, now, options)  one of several; the current one is shown
    chart(data), picture(name), columns(parts)
"""

import time
from time import monotonic

from panel_common import ago
from panel_guides import DEMO, SUPPORT
from panel_remote import COMMANDS, blockers
from panel_version import BUILD_COMMIT, VERSION
from preferences import SETTINGS, shown
from room_actions import OUTLETS, RESTART_NAMES, RESTART_NOTES
from room_controls import ROOM_NETWORK_NAME, ROOM_NETWORK_PASSWORD, WEBSITE_URL

STUCK = "Still stuck? Open Legacy on the touch panel, or ask at the CSCMS Suite (CII 7015)."
QUIET = "Nobody is recording or running an experiment"  # the box to tick before something that would interrupt them
TOUCH_ONLY = "legacy", "blank", "saver"  # places that exist only on the touch panel
POWER_ASKS = {
    "reboot": ("Restart panel", "This screen and the room website restart, about 1 minute. The lights stay as they are."),
    "shutdown": ("Shut down panel", "This screen and the room website turn off until the panel is unplugged and "
                                    "plugged back in. The lights stay as they are."),
}
OUTLET_NOTES = {
    "TOF sensors": ("The sensors that tell where people are lose power until they are switched on again.",
                    "The sensors that tell where people are get power again."),
    "HVAC": ("Everything on the HVAC outlet loses power until it is switched on again. "
             "Heating, cooling and air readings may stop.",
             "Everything on the HVAC outlet gets power again."),
}
READINGS_BACK = " If their readings do not come back afterwards, use Restart room services."


def group(title, blocks, side=()):
    return {"is": "group", "title": title, "blocks": blocks, "side": list(side)}


def text(words, tone="", size="body"):
    return {"is": "text", "text": words, "tone": tone, "size": size}


def values(rows):
    return {"is": "values", "items": [dict(zip(("name", "value", "tone"), tuple(row) + ("",))) for row in rows]}


def buttons(items, columns=0):
    return {"is": "buttons", "items": items, "columns": columns or len(items)}


def link(words, path, note="", why=""):
    return {"is": "button", "text": words, "go": path, "why": why, "note": note, "tone": "muted",
            "touch_only": path in TOUCH_ONLY}


def choice(title, now, options, note=""):
    return {"is": "choice", "title": title, "now": now, "items": options, "note": note}


def chart(data):
    return dict(data, **{"is": "chart"})


def picture(name):
    return {"is": "picture", "name": name}


def columns(parts, widths=()):
    return {"is": "columns", "items": parts, "widths": list(widths) or [1] * len(parts)}


class Page:
    """What a page function works with: the panel, who will see the page, and why each command cannot run now."""

    def __init__(self, panel, web=False):
        self.panel, self.web = panel, web
        self.why = blockers(panel, touch=not web)

    def button(self, words, do, args=None, note="", tone="muted", why="", ask=None):
        """`ask` is (title, text) or (title, text, box to tick): the question before it happens."""
        entry, args = COMMANDS[do], args or {}
        return {"is": "button", "text": words, "do": do, "args": args, "why": why or self.why[entry.needs],
                "note": note, "tone": tone, "touch_only": bool(entry.valid and not entry.valid(args)),
                "ask": ask and dict(zip(("title", "text", "tick"), tuple(ask) + ("",)))}

    def restart(self, verb, note, why="", tick="", tone="muted"):
        name, busy = RESTART_NAMES[verb], self.panel.restart_in_progress() and self.panel.restart_verb == verb
        return self.button("Restarting…" if busy else name, "restart", {"verb": verb, "confirmed": True}, note, tone, why,
                           ask=(name, RESTART_NOTES[verb], tick))

    def power(self, operation, note):
        name, words = POWER_ASKS[operation]
        why = "" if self.panel.power_snapshot()["actions"][operation] else "Not available on this panel."
        return self.button(name, "power", {"operation": operation, "confirmed": True, "acknowledged": True}, note,
                           why=why, ask=(name, words, QUIET))

    def step(self, action):
        """The button beside a help step."""
        words = {"home": ("Go to Home", "home"), "lights": ("Go to Lights", "lights/white"), "legacy": ("Open Legacy", "legacy"),
                 "system": ("Open System", "settings/system"), "screen": ("Open Screen", "settings/screen"),
                 "about": ("Open About", "settings/about")}
        if action in words:
            return link(*words[action])
        return self.button("Check connection", "check_connection") if action == "check" else self.restart(action, "")

    def settings(self, name):
        """The saved settings of one page (preferences.SETTINGS)."""
        panel, trouble = self.panel, self.panel.preference_summary()
        return [choice(SETTINGS[key].title, next(label for label, value in SETTINGS[key].choices if value == panel.settings[key]),
                       [self.button(label, "setting", {"key": key, "value": value}) for label, value in SETTINGS[key].choices],
                       SETTINGS[key].note)
                for key in shown(panel.settings, name, panel.blind_state()["connected"])] + (
                    [text(trouble, "warning", "small")] if trouble else [])


# ---------- Settings pages ----------

def screen(page):
    return page.settings("screen") + [
        buttons([link("Blank screen", "blank", "The backlight stays on. Hold 2 seconds to return."),
                 link("Preview screen saver", "saver", "Touch anywhere to return.")])]


def appearance(page):
    return page.settings("appearance") + (
        [text("The website follows your device's light or dark setting.", "muted", "small")] if page.web else [])


def clock(page):
    panel, weather = page.panel, page.panel.weather_reading
    age = None if panel.weather_good is None else max(0, monotonic() - panel.weather_good)
    if panel.args.weather_latitude is None and not weather:
        rows = [("Weather", "No place is set", "muted")]
    elif not weather:
        rows = [("Weather", "Not available. Room controls still work.", "warning")]
    else:
        rows = [("Weather for", panel.args.weather_name), ("Now", weather["condition"]),
                ("Read", ago(age), "warning" if panel.weather_is_earlier() else ""),
                ("Source", "Open-Meteo, model " + weather["model_time"].replace("T", " "))]
    return ([text(time.strftime("%A, %d %B %Y") + " · " + panel.args.timezone, "muted")]
            + page.settings("clock") + [values(rows)])


def system(page):
    panel, room, health = page.panel, page.panel.room_diagnostics(), page.panel.health_cache
    checked = (("Checking now", "muted") if room["checking"] else (room["detail"], "warning") if room["detail"]
               else ("Not checked yet", "muted") if room["age_s"] is None else ("Checked " + ago(room["age_s"]), "muted"))
    rows = [(row["name"], row.get("text") or ("OK" if row["state"] == "listed" else "Missing"),
             "good" if row["state"] == "listed" else "warning") for row in room["services"]]
    if not health or "error" in health:
        rows.append(("This panel", "Reading unavailable" if health else "Checking…", "muted"))
    else:
        weak = health.get("power_warning")
        rows.append(("This panel", "%s%d MB memory free · %.0f GB disk free · %.0f °C" % (
            "Low power supply · " if weak else "", health["ram_available"], health["disk_available"], health["temperature"]),
            "warning" if weak else "muted"))
    blinds = panel.blind_state()
    rows.append(("Blinds", blinds["detail"] if blinds["available"] else blinds["reason"],
                 "warning" if blinds["blocked"] else "muted"))
    problem, checking = panel.problem_text(), panel.recovery_snapshot(ignore_touch=True)["status"] == "checking"
    return [
        group("Room health", [values(rows)], [text(*checked, size="small"), page.button("Check now", "refresh_status")]),
        group("Fix a problem", [
            buttons([page.button("Checking…" if checking else "Check connection", "check_connection", note="Light levels stay."),
                     page.restart("restart-lights", "Lights stay on. 30 s."),
                     page.restart("restart-services", "All room software. 2 min."),
                     page.restart("power-cycle-lights", "Dark for about 1 min."),
                     page.power("reboot", "This screen. 1 min."),
                     page.power("shutdown", "Before unplugging it.")], 3),
            # A problem takes over this line, under the buttons, so no touch target ever moves.
            text(problem or STUCK, "warning" if problem else "muted", "small")],
            [choice("", "Help topics", [link(title, "settings/help/" + title) for title, *_ in SUPPORT]),
             link("Opening…" if panel.release_target in ("legacy", "legacy_save") else "Legacy", "legacy", why="Wait a moment." if panel.handoff_busy() else panel.legacy_entry_blocker() or "")]),
    ]


def power(page):
    panel, room = page.panel, page.panel.room_power()
    allowed = bool((panel.room_actions.status or {}).get("can_restart_computer"))
    state = {item["name"]: item["on"] for item in room["outlets"]}
    items = []
    for name in OUTLETS:
        on, word = state.get(name), "off" if state.get(name) else "on"
        switching = (panel.room_actions.running or "").startswith("outlet-%s-" % OUTLETS[name])
        items.append(page.button(
            "Switching…" if switching else name if on is None else "Turn %s %s" % (name, word),
            "outlet", {"name": name, "on": not on, "confirmed": True},
            "Not known now" if on is None else "On now" if on else "Off now", "warning" if on is False else "muted",
            "Not known now." if on is None else "",
            ("Turn %s %s" % (name, word), OUTLET_NOTES[name][0 if on else 1] + ("" if on else READINGS_BACK))))
    items.append(page.restart("restart-computer", room["computer"] if allowed else "Not set up",
                              "" if allowed else "Not set up.", QUIET))
    return [
        group("Power use", [columns([[chart(data)] for data in room["charts"]])],
              [text(room["now"] + ("" if room["age_s"] is None else " · read " + ago(room["age_s"])), "muted", "small")]),
        group("Switch on or off", [buttons(items)] if not page.web else [
            values([(item["name"], "On" if item["on"] else "Off", "" if item["on"] else "warning") for item in room["outlets"]]
                   + [("Room computer", room["computer"] or "Not known now")]),
            text("Switch them on the touch panel: Settings → Power.", "muted", "small")]),
    ] + page.settings("power")


def about(page):
    facts = values([("Version", VERSION), ("Build", BUILD_COMMIT or "Not a release"), ("Built by", "Diyanko Bhowmik"),
                    ("Source", "github.com/LESA-RPI/scr.touch_panel"), ("Icons", "Lucide · lucide.dev")])
    credit = text("LESA Smart Conference Room. The original contributors are in the project's Git history.", "muted", "small")
    if page.web:
        return [facts, credit]
    return [columns([[facts, credit], [
        text("1. Join Wi-Fi: " + ROOM_NETWORK_NAME if ROOM_NETWORK_NAME else "1. Join the room network"),
        text("Wi-Fi key: " + ROOM_NETWORK_PASSWORD if ROOM_NETWORK_PASSWORD
             else "Need the Wi-Fi key? Ask at the CSCMS Suite (CII 7015).", "muted", "small"),
        picture("website-qr"), text("2. Scan for the website"),
        text(WEBSITE_URL.split("//")[1].rstrip("/"), "muted", "small")]], (7, 3))]


PAGES = {"screen": screen, "appearance": appearance, "clock": clock, "system": system, "power": power, "about": about}


class PanelPages:
    def describe(self, name, web=False):
        return PAGES[name](Page(self, web))

    def web_pages(self):
        """Every described page, for the website."""
        page = Page(self, web=True)
        actions = {action for topic in DEMO for _, action in topic.get("steps", ()) if action}
        return dict({name: draw(page) for name, draw in PAGES.items()},
                    steps={action: page.step(action) for action in sorted(actions)})
