"""What each page says and offers, once, as plain data. Nothing here knows how it looks.

The touch panel draws these with panel_painter.py and the website with browser/js/painter.js, so both
always say and do the same. A new page, or a new part of the room, is a function here that returns blocks:

    card(blocks, title, side)    the box everything sits in; `side` is at the right of its title
    text(words, tone, size)      a paragraph; tones: "", "muted", "good", "warning"
    values(rows), figures(rows)  (name, value, tone) lines; two or three (value, name) numbers side by side
    page.button(...)             something to press: a command from panel_remote.COMMANDS
    link(words, address)         something that opens another page
    buttons(items, columns)      several of those side by side
    tiles(items), tabs(items)    looks to choose from, each with a picture; parts of a page
    choice(title, now, options)  one of several; the current one is shown
    row(title, text, items)      words on the left, what to press about them on the right
    ends(items)                  quiet buttons at the two ends of a line
    steps(items)                 numbered things to do, some with a button that does it
    page.slider(...)             a value to drag
    columns(parts), code(text), chart(data), picture(name), and three that have their own drawing:
    the clock, the weather and the tour's room

Any block may also say foot=True (kept at the bottom of the page) or fill=True (takes the space that is
left), and a button icon="..." or current=True.

A page's address is the same everywhere: "home", "lights", "tour/Kinect", "settings/power". Every page
with more than one part has tabs, from TABS below.
"""

from time import monotonic

from panel_common import CHANNELS, CHANNEL_COLOURS, ago, clock_time
from help_reference import reference
from panel_guides import EVERYDAY, HELP, LIGHTS_HELP, SUPPORT, TOUR
from panel_icons import weather_kind
from panel_twin import gradient_colours
from panel_remote import COMMANDS, blockers
from panel_version import BUILD_COMMIT, VERSION
import weather as forecast
from preferences import SETTINGS, shown
from room_actions import FIX_NOTE, OUTLETS, RESTART_NAMES, RESTART_NOTES
from room_controls import (
    BLIND_ACTIONS, BRIGHTNESS, WARMTH, GRADIENT, PRESETS, PREVIOUS_ON, PROGRAMMES, ROOM_NETWORK_NAME,
    ROOM_NETWORK_PASSWORD, SCENES, WEBSITE_URL, WHITE_LIGHT,
)

STUCK = "Use Legacy, the original app, or ask at the CSCMS Suite (CII 7015)."
QUIET = "Nobody is recording or running an experiment"  # the box to tick before something that would interrupt them
TOUCH_ONLY = "legacy", "blank", "saver"  # places that exist only on the touch panel
EVERYDAY_USE = "Everyday use"  # the first help tab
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
READINGS_BACK = " If their readings do not come back afterwards, use Restart room software."


def card(blocks, title="", side=(), **more):
    return dict({"is": "card", "title": title, "side": list(side), "blocks": blocks}, **more)


def text(words, tone="", size="body", **more):
    return dict({"is": "text", "text": words, "tone": tone, "size": size}, **more)


def values(rows):
    return {"is": "values", "items": [dict(zip(("name", "value", "tone"), tuple(row) + ("",))) for row in rows]}


def figures(rows, columns=3):
    return {"is": "figures", "items": [dict(zip(("value", "name"), row)) for row in rows], "columns": columns}


def buttons(items, columns=0, **more):
    return dict({"is": "buttons", "items": items, "columns": columns or len(items)}, **more)


def tiles(items, columns=2):
    return {"is": "tiles", "items": items, "columns": columns}


def tabs(items):
    """(words, address, whether it is the open one)"""
    return {"is": "tabs", "items": [dict(link(words, address), current=current) for words, address, current in items]}


def ends(items):
    return {"is": "ends", "items": items}


def steps(items):
    """(what to do, the button that does it or None)"""
    return {"is": "steps", "items": [{"text": words, "button": item} for words, item in items]}


def code(words):
    return {"is": "code", "text": words}


def link(words, address, note="", why="", **more):
    return dict({"is": "button", "text": words, "go": address, "why": why, "note": note, "tone": "muted",
                 "touch_only": address in TOUCH_ONLY}, **more)


def choice(title, now, options, note=""):
    return {"is": "choice", "title": title, "now": now, "items": options, "note": note}


def chart(data):
    return dict(data, **{"is": "chart"})


def picture(name):
    return {"is": "picture", "name": name}


def columns(parts, widths=(), **more):
    return dict({"is": "columns", "items": parts, "widths": list(widths) or [1] * len(parts)}, **more)


def row(title, words, items=(), tone="", **more):
    return dict({"is": "row", "title": title, "text": words, "items": list(items), "tone": tone}, **more)


class Page:
    """What a page function works with: the panel, who will see the page, and why each command cannot run now."""

    def __init__(self, panel, web=False):
        self.panel, self.web = panel, web  # no panel: the page as the website shows it while none answers
        self.why = blockers(panel, touch=not web) if panel else dict.fromkeys(entry.needs for entry in COMMANDS.values())

    def button(self, words, do, args=None, note="", tone="muted", why="", ask=None, **more):
        """`ask` is (title, text) or (title, text, box to tick): the question before it happens."""
        entry, args = COMMANDS[do], args or {}
        return dict({"is": "button", "text": words, "do": do, "args": args, "why": why or self.why[entry.needs] or "",
                     "note": note, "tone": tone, "touch_only": bool(entry.valid and not entry.valid(args)),
                     "ask": ask and dict(zip(("title", "text", "tick"), tuple(ask) + ("",)))}, **more)

    def restart(self, verb, note, why="", tick="", tone="muted"):
        name, busy = RESTART_NAMES[verb], self.panel and self.panel.restarting() == verb
        return self.button("Restarting…" if busy else name, "restart", {"verb": verb, "confirmed": True}, note, tone, why,
                           ask=(name, RESTART_NOTES[verb], tick))

    def power(self, operation, note):
        name, words = POWER_ASKS[operation]
        why = "" if self.panel.power_snapshot()["actions"][operation] else "Not available on this panel."
        return self.button(name, "power", {"operation": operation, "confirmed": True, "acknowledged": True}, note,
                           why=why, ask=(name, words, QUIET))

    def check(self, note=""):
        checking = self.panel and self.panel.recovery_snapshot(ignore_touch=True)["status"] == "checking"
        return self.button("Checking…" if checking else "Check connection", "check_connection", note=note)

    def fix(self):
        """The one button for somebody who just wants light."""
        name = "Fix the lights"
        return self.button(name if self.panel.fixing is None else "Fixing…", "fix", {"confirmed": True}, ask=(name, FIX_NOTE))

    def slider(self, item, do, args, field, nudge=0, colour="", shown=""):
        """Changes `field` of the whole command `args`; the light follows when it is let go.
        `shown` says what there is instead of a value."""
        return {"is": "slider", "name": item["label"], "unit": item["unit"], "low": item["low"], "high": item["high"],
                "step": item["step"], "nudge": nudge or item.get("nudge", item["step"]), "per": item.get("per", 1), "colour": colour, "do": do, "args": args, "shown": shown,
                "words": item.get("words", []), "track": item.get("track", []),
                "field": field, "value": (args["values"] if do == "channels" else args)[field],
                "why": self.why[COMMANDS[do].needs]}

    def undo(self):
        return [self.button("Undo", "undo", icon="undo")] if self.panel.undo_available() else []

    def lights(self, extra=(), **more):
        """What the lights are doing, and what helps when that is not right."""
        panel, state = self.panel, self.panel.recovery_snapshot(ignore_touch=True)
        title, words, tone = panel.lights_said()
        items = list(extra) + self.undo()
        if panel.lights_in_trouble() and (state["can_check"] or state["status"] == "checking"):
            items.append(self.check())
        if panel.restart_lights_available(state):
            items.append(self.restart("restart-lights", ""))
        return row(title, words, items, tone, live=True, **more)

    def switch(self, power, **more):
        """Lights on or Lights off."""
        words = power.capitalize()
        return self.button(words, power, icon=power, current=self.panel.current_power() == power, label="Lights " + power, **more)

    def legacy(self):
        """Open the original app: only on the panel, and not while it would take the lights away from something."""
        panel = self.panel
        opening = panel and panel.release_target in ("legacy", "legacy_save")
        return link("Opening…" if opening else "Open Legacy", "legacy", why="" if not panel else
                    "Wait a moment." if panel.handoff_busy() else panel.legacy_entry_blocker() or "")

    def step(self, action):
        """The button beside a help step, or None."""
        words = {"home": ("Go to Home", "home"), "lights": ("Go to Lights", "lights"),
                 "system": ("Open System", "settings/system"), "preferences": ("Preferences", "settings/preferences"),
                 "tour": ("Room tour", "tour"), "phone": ("Show the Wi-Fi", "help/" + EVERYDAY_USE)}
        if action == "phone" and self.web:
            return None  # who reads this on a phone needs the step below it
        if action == "legacy":
            return self.legacy()
        if action in words:
            return link(*words[action])
        return action and (self.check() if action == "check" else self.restart(action, ""))

    def settings(self, name):
        """The saved settings of one group (preferences.SETTINGS)."""
        panel = self.panel
        return [choice(SETTINGS[key].title, next(label for label, value in SETTINGS[key].choices if value == panel.settings[key]),
                       [self.button(label, "setting", {"key": key, "value": value}) for label, value in SETTINGS[key].choices],
                       SETTINGS[key].note)
                for key in shown(panel.settings, name, panel.blind_state()["connected"])]


# ---------- Home, Lights, Help and Tour ----------

def surroundings(page):
    """How it is in the room and outside, for Home and the idle clock: (room blocks, what the weather is, its numbers)."""
    panel, data, now = page.panel, page.panel.weather_reading, page.panel.now()
    air = panel.climate()
    room = [figures(air) if air else text("No readings right now.", "muted")]
    if not data:
        return room, [text("The weather is not available right now.", "muted")], []
    unit, style = panel.settings["temperature_unit"], panel.settings["clock_format"]
    rise, sunset, earlier = forecast.local_time(data["sunrise"]), forecast.local_time(data["sunset"]), panel.weather_is_earlier()
    kind = weather_kind(data["code"], not rise <= now < sunset)
    if earlier and data["code"] in (0, 1, 2):
        kind = "circle-question-mark"  # an old reading cannot tell day from night
    # Today's forecast only counts as such while the reading is fresh.
    note = ("Read at %s, not newer" % clock_time(forecast.local_time(data["model_time"]), style) if earlier else
            "Feels like %.0f°" % data["feels_like_" + unit] if "feels_like_" + unit in data else "")
    return room, [{"is": "weather", "icon": kind, "text": data["condition"], "note": note,
                   "now": "%.0f°" % data["temperature_" + unit]}], (
        forecast.figures(data, unit, earlier) + ([] if earlier else [
            (clock_time(at, style).split()[0], name) for name, at in (("Sunrise", rise), ("Sunset", sunset))]))


def clock_now(page, **more):
    now = page.panel.now()
    return dict({"is": "clock", "time": clock_time(now, page.panel.settings["clock_format"]),
                 "date": "%s, %d %s" % (now.strftime("%A"), now.day, now.strftime("%B"))}, **more)


def home(page):
    panel, blinds = page.panel, page.panel.blind_state()
    trouble, down, (level, shown) = panel.lights_in_trouble(), panel.lights_down(), panel.brightness_now()
    kelvin_now, colour = panel.warmth_now()
    left = [card([
        buttons([page.switch("on"), page.switch("off")], big=True),
        page.slider(BRIGHTNESS, "level", {"percent": level}, "percent", 10, shown=shown),
    ] + ([page.lights(fill=True)] if trouble else [
        page.slider(WARMTH, "warmth", {"kelvin": kelvin_now}, "kelvin", 500, shown=colour),
        ends([link("Scenes, programmes and colours", "lights")] + page.undo())]),
        "Lights", [] if trouble else [text(down, "warning", "small") if down else
                                      text(panel.lights_brief(), "muted", "small", live=True)], fill=True)]
    if panel.settings["home_blinds"]:
        left.append(card(
            [buttons([page.button(label, "blind", {"name": name}, label="Blinds: " + label, icon="blinds-" + name) for name, label in BLIND_ACTIONS])]
            if blinds["connected"] else [], "Blinds",
            [text("Check needed" if blinds["blocked"] else "" if blinds["available"] else blinds["reason"], "muted", "small")]))
    room, weather, numbers = surroundings(page)
    return [columns([left, [card([clock_now(page)]), card(room, "Room"),
                            card(weather + ([figures(numbers)] if numbers else []), "Outside",
                                 [text(panel.args.weather_name, "muted", "small")], fill=True)]], (2, 1), fill=True)]


def saver(page):
    """The idle clock: to read from across the room, so no boxes and few words."""
    room, weather, numbers = surroundings(page)
    lights = {"on": "Lights on", "off": "Lights off"}.get(page.panel.current_power(), "")
    return [columns([[clock_now(page, large=True), text(lights, "muted")], [dict(weather[0], large=True)]], (3, 2), fill=True),
            columns([[text("Room", "muted")] + room,
                     [text("Outside, " + page.panel.args.weather_name, "muted"), figures(numbers[1:], 5)] if numbers else []], (3, 5))]


def lights(page):
    """One instrument: a scene is a setting of the colour bars, so it is where you start and the bars are how you change it."""
    power = page.panel.current_power()
    now = page.panel.confirmed_scene if power == "on" else None
    colour = page.panel.warmth_now()[1]  # what there is instead of plain white
    other = {"on": "off", "off": "on"}.get(power)
    switch = [page.button("Lights " + other, other, icon=other)] if other else []
    white = {"cct": page.panel.cct.get(), "intensity": page.panel.intensity.get()}
    mix = {"values": [value.get() for value in page.panel.channel_values]}
    return [columns([[card([
        tiles([page.button(scene["label"], "preset", {"name": scene["id"]}, scene["detail"], current=now == scene["id"],
                           picture=list(zip(PRESETS[scene["id"]], CHANNEL_COLOURS))) for scene in SCENES]
              + [page.button(GRADIENT["label"], "gradient", {}, GRADIENT["detail"], current=now == "Gradient",
                             picture=[(100, colour) for colour in gradient_colours()])], 4),
        {"is": "mixer", "fill": True, "items": [
            page.slider({"label": name, "low": 0, "high": 100, "step": 1, "unit": "%"}, "channels", mix, index, 5, colour)
            for index, (name, colour) in enumerate(zip(CHANNELS, CHANNEL_COLOURS))]}],
        "Colour", [text("Start from a scene, then pull the bars.", "muted", "small")], fill=True)], [
        card([page.slider(item, "cct", white, item["id"], shown=colour and (colour if item["id"] == "cct" else "–")) for item in WHITE_LIGHT], "White",
             [page.button(PREVIOUS_ON["label"], "cct", PREVIOUS_ON["arguments"])]),
        card([buttons([page.button(item["label"], "programme", {"name": item["id"]}, label="Start " + item["label"])
                       for item in PROGRAMMES] + [page.button("Stop", "stop", label="Stop programmes")]),
              text("Sun and Circ change the light by themselves until you press Stop or choose another light.", "muted", "small")], "Programmes", fill=True)]], (3, 2), fill=True),
        card([page.lights(switch, beside=True)], foot=True)]


def everyday(page):
    use = card([row(title, words, [page.step(action)]) for title, words, action in EVERYDAY], "In this room", fill=not page.web)
    if page.web:
        return [use]
    return [columns([[use], [card([
        text("1. Join the Wi-Fi: " + ROOM_NETWORK_NAME if ROOM_NETWORK_NAME else "1. Join the room network"),
        text("Wi-Fi key: " + ROOM_NETWORK_PASSWORD if ROOM_NETWORK_PASSWORD
             else "Need the key? Ask at the CSCMS Suite (CII 7015).", "muted", "small"),
        text("2. Scan for the website"), picture("website-qr"),
        text(WEBSITE_URL.split("//")[1].rstrip("/") + " controls the same lights and blinds.", "muted", "small")],
        "Use your phone", fill=True)]], (5, 3))]


def trouble(topic):
    def draw(page):
        now = []
        if topic.get("lights") and page.panel:
            title, words, tone = page.panel.lights_said()
            now = [card([row(title, words, [page.fix()], tone, live=True)])]
        return now + [card([steps([(words, page.step(action)) for words, action in topic["steps"]])])]
    return draw


def tour(topic):
    return lambda page: [{"is": "twin", "focus": topic["twin"]}, card([text(topic["text"])], topic["title"], [
        page.button("Lights on", "on"), page.button("Show Gradient", "gradient"), link("Go to Lights", "lights")]
        if topic.get("actions") else [])]


# ---------- Settings pages ----------

def preferences(page):
    panel, weather, problem = page.panel, page.panel.weather_reading, page.panel.preference_summary()
    age = None if panel.weather_good is None else max(0, monotonic() - panel.weather_good)
    if not weather:
        source = "No place is set for the weather." if panel.args.weather_latitude is None else "The weather is not available right now."
    else:
        source = "Weather for %s from Open-Meteo, read %s." % (panel.args.weather_name, ago(age))
    device = [text("The website follows your device's light or dark setting.", "muted", "small")] if page.web else []
    return [columns([
        [card(page.settings("screen") + device + [
            buttons([link("Blank screen", "blank", "Hold 2 seconds to return."),
                     link("Idle clock", "saver", "Touch to return.")])], "Touch panel")],
        [card(page.settings("clock") + [text(source, "muted", "small")], "Clock and weather"),
         card(page.settings("blinds"), "Blinds")] + ([card([text(problem, "warning", "small")])] if problem else [])])]


def system(page, topic="", step=""):
    if topic:
        return staff_guide(topic, step)
    panel, room, health = page.panel, page.panel.room_diagnostics(), page.panel.health_cache
    checked = (("Checking now", "muted") if room["checking"] else (room["detail"], "warning") if room["detail"]
               else ("Not checked yet", "muted") if room["age_s"] is None else ("Checked " + ago(room["age_s"]), "muted"))
    rows = [(row["name"], row.get("text") or ("OK" if row["state"] == "listed" else "Missing"),
             "good" if row["state"] == "listed" else "warning") for row in room["services"]]
    if not health or "error" in health:
        rows.append(("This panel", "Reading unavailable" if health else "Checking…", "muted"))
    else:
        weak = health.get("power_warning")
        rows.append(("This panel", "Low power supply" if weak else "%d MB memory free, %.0f °C" % (
            health["ram_available"], health["temperature"]), "warning" if weak else "muted"))
    if panel.card_trouble():
        rows.append(("Memory card", "Cannot save", "warning"))
    blinds = panel.blind_state()
    rows.append(("Blinds", blinds["reason"],
                 "warning" if blinds["blocked"] else "muted"))
    return [columns([[
        card([values(rows), text(*checked, size="small")], "Room health", [page.button("Refresh", "refresh_status")]),
        card([choice("Staff guides", "Choose", [link(title, "settings/system/" + title) for title, *_ in SUPPORT],
                     "Commands for the people who look after the room.")])], [
        card([
            row("Lights or blinds", "What to try, the quickest first.", [link("Open Help", LIGHTS_HELP)]),
            row("This touch panel", "Restarting takes 1 minute. Shut it down before unplugging it.",
                [page.power("reboot", ""), page.power("shutdown", "")]),
            row("Still stuck?", STUCK, [
                page.legacy()])],
            "Fix a problem")]])]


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
        card([columns([[chart(data)] for data in room["charts"]])], "Power use",
             [text(room["now"] + ("" if room["age_s"] is None else " · read " + ago(room["age_s"])), "muted", "small")]),
        card(([buttons(items)] if not page.web else [
            values([(item["name"], "On" if item["on"] else "Off", "" if item["on"] else "warning") for item in room["outlets"]]
                   + [("Room computer", room["computer"] or "Not known now")]),
            text("Switch them on the touch panel: Settings → Power.", "muted", "small")]) + page.settings("power"), "Switch and restart"),
    ]


def about(page):
    return [columns([[card([values([
        ("Version", VERSION), ("Build", BUILD_COMMIT or "Not a release"), ("Built by", "Diyanko Bhowmik"),
        ("Source", "github.com/LESA-RPI/scr.touch_panel"), ("Icons", "Lucide · lucide.dev")])], "This app")], [card([
            text("The Smart Conference Room belongs to LESA, the Lighting Enabled Systems & Applications Center at Rensselaer."),
            text("The original contributors are in the project's Git history.", "muted"),
            text("Questions? Ask at the CSCMS Suite (CII 7015).", "muted")], "The room", [page.step("tour")])]])]


def staff_guide(title, step="", web=False):
    """Commands for the people who look after the room: to read, never run from here. The touch panel
    shows one step at a time, the website all of them."""
    _, _, words, commands = next(topic for topic in SUPPORT if topic[0] == title)
    here, guide = "settings/system/" + title, reference(title) if commands else {"steps": []}
    count, number = len(guide["steps"]), int(step or 0)

    def one(index):
        item = guide["steps"][index]
        return card([text(item["why"]), code(item["commands"]), text("Expect: " + item["expect"], "muted")],
                    item["title"], [text("Step %d of %d" % (index + 1, count), "muted", "small")])
    if number:
        return [text("%s. %s. Use the same Terminal for every step." % (guide["machine"], guide["effect"]), "muted", "small"),
                one(number - 1),
                buttons([link("Back", here + "/%d" % (number - 1) if number > 1 else here, icon="chevron-left"),
                         link("Next step", here + "/%d" % (number + 1), why="" if number < count else "This is the last step.")])]
    about = card([text(part) for part in words.split("\n\n")], title)
    back = link("System", "settings/system", icon="chevron-left")
    if web:
        return [ends([back]), about] + [one(index) for index in range(count)]
    return [about, buttons([back] + ([link("Command steps", here + "/1")] if count else []))]


# Pages with parts have a tab for each: (words, its address, what draws it).
TABS = {
    "help": [(EVERYDAY_USE, EVERYDAY_USE, everyday)] + [(topic["title"], topic["title"], trouble(topic)) for topic in HELP],
    "tour": [(topic["chip"], topic["chip"], tour(topic)) for topic in TOUR],
    "settings": [("Preferences", "preferences", preferences), ("System", "system", system), ("Power", "power", power),
                 ("About", "about", about)],
}
START = {name: parts[0][1] for name, parts in TABS.items()}  # the tab a page opens at
# Every page there is, for the website and for the checks.
ADDRESSES = ["home", "lights"] + [name + "/" + part for name, parts in TABS.items() for _, part, _ in parts]


def tabs_of(address):
    name, part = address.split("/")[:2]
    return tabs([(words, name + "/" + key, key == part) for words, key, _ in TABS[name]])


def offline_pages():
    """What the website can still show while the panel does not answer: Help, Tour and the staff guides."""
    pages = {name + "/" + part: draw(Page(None, web=True)) for name in ("help", "tour") for _, part, draw in TABS[name]}
    pages.update({"settings/system/" + topic[0]: staff_guide(topic[0], web=True) for topic in SUPPORT})
    return {address: [tabs_of(address)] + page for address, page in pages.items()}


class PanelPages:
    def describe(self, address, web=False):
        page, (name, *parts) = Page(self, web), address.split("/")
        if not parts:
            return {"home": home, "lights": lights, "saver": saver}[name](page)
        draw = next(draw for _, key, draw in TABS[name] if key == parts[0])
        return [tabs_of(address)] + draw(page, *parts[1:])

    def web_page(self, asked):
        """The page the website asks for. "help" is its first tab; what does not exist is Home."""
        address = asked + "/" + START[asked] if asked in START else asked
        staff = address.split("/")[2:3] if address.startswith("settings/system/") else []
        if staff and staff[0] in [topic[0] for topic in SUPPORT]:
            return [tabs_of(address)] + staff_guide(staff[0], web=True)
        return self.describe(address if address in ADDRESSES else "home", web=True)
