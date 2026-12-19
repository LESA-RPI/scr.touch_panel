"""Short display-only room guides. No command execution or hardware access."""

from help_reference import commands as reference_commands
import json
from pathlib import Path

GUIDE_SECTIONS = (("Use the room", "use"), ("Something wrong?", "help"), ("About this room", "room"))

DEMO = (
    {
        "section": "use",
        "title": "Lights on or off",
        "icon": "on",
        "caption": "Everyday lighting",
        "links": [{"label": "Open Home", "page": "home"}],
        "text": "On Home, tap Lights on for everyday lighting, or Lights off.\n\n"
        "The button that matches the room is filled in. The line under it says when the lights last confirmed it.",
    },
    {
        "section": "use",
        "title": "Colour and brightness",
        "icon": "scenes",
        "caption": "White light, scenes, programmes",
        "links": [{"label": "Open Lights", "page": "lighting"}],
        "text": "Open Lights. White light sets warmth and brightness; the lights change when you let go of a slider.\n\n"
        "Scenes are saved mixes. Fid is everyday lighting; Sat and Dul are colour mixtures; Gradient spreads colour across the room.\n\n"
        "Programmes (Sun, Circ) change the lights slowly by themselves until you press Stop programmes. Channels set the eight colours directly.",
    },
    {
        "section": "use",
        "title": "Blinds",
        "icon": "home",
        "caption": "Lift, open or close",
        "links": [{"label": "Open Home", "page": "home"}, {"label": "Open Screen settings", "page": "screen"}],
        "text": "On Home: Lift blinds raises them, Open slats tilts them open, Close & lower closes them.\n\n"
        "The panel cannot see where the blinds are, so look at them before pressing again.\n\n"
        "No blind buttons on Home? Blind movement is locked in Settings → Screen, or the blinds are not connected.",
    },
    {
        "section": "use",
        "title": "Use your phone",
        "icon": "about",
        "caption": "The room website",
        "links": [{"label": "Open About", "page": "about"}],
        "text": "Join the room Wi-Fi, then scan the code in Settings → About. The room website controls the same lights as this panel.",
    },
    {
        "section": "help",
        "title": "Lights don't respond",
        "icon": "health",
        "caption": "Steps to try, gentlest first",
        "links": [{"label": "Open System", "page": "system"}],
        "text": "1. Look at the top right. Checking or Sending means wait a few seconds.\n\n"
        "2. Settings → System → Check connection. It reads the lights and changes nothing.\n\n"
        "3. Restart lights (lights stay on, 30 s), then Restart room services (2 min).\n\n"
        "4. A light still missing: Power-cycle lights. The room is dark for about a minute.\n\n"
        "5. Still stuck: Settings → System → Legacy, or ask the room host.",
    },
    {
        "section": "help",
        "title": "Screen black or stuck",
        "icon": "screen",
        "caption": "Wake or restart this panel",
        "links": [{"label": "Open System", "page": "system"}],
        "text": "A black screen is resting: hold your finger on it for 2 seconds.\n\n"
        "If the screen ignores touches, open the room website on a phone and press Restart panel. Here it is in Settings → System.\n\n"
        "If nothing works, ask the room host to unplug the panel for 10 seconds.",
    },
    {
        "section": "help",
        "title": "Website not working",
        "icon": "link-off",
        "caption": "Phone and Wi-Fi",
        "links": [{"label": "Open About", "page": "about"}],
        "text": "Your phone must be on the room Wi-Fi; the name and key are in Settings → About.\n\n"
        "If the website says Offline, the panel may be restarting. Wait a minute, then reload the page.",
    },
    {
        "section": "room",
        "title": "A room for research",
        "icon": "home",
        "caption": "Lighting, sensing and shared space",
        "text": "The Smart Conference Room brings lighting and several kinds of sensors into one shared space. Researchers compare their different views to study presence, movement and the room environment.\n\n"
        "Ceiling sensors measure distance or light colour. Four Azure Kinect cameras provide colour, depth and infrared reference views for comparing sensors.\n\n"
        "This tour starts no equipment or recording. A sensor appearing on the map does not mean it is currently connected or recording.",
        "links": [],
    },
    {
        "section": "room",
        "title": "Lighting & colour",
        "visual": "channels",
        "actions": True,
        "icon": "on",
        "caption": "Ten lights, eight channels",
        "text": "Ten lights mix eight channels into white light and colour scenes. Gradient spreads colour across the room. Values are drive settings, not measured brightness.",
        "links": [{"label": "Open Lighting", "page": "lighting"}],
    },
    {
        "section": "room",
        "title": "Sensors",
        "visual": "distance",
        "icon": "sensors",
        "caption": "COMBO, IRMA and Color",
        "text": "COMBO combines a coarse 8 × 8 distance grid with light-colour sensing. It times reflected light to estimate distance.\n\n"
        "IRMA Matrix gives a denser 25 × 20 distance view and reflected-signal strength. It measures distance, not body heat.\n\n"
        "Color sensors track light-colour changes without taking a photograph. Raw values need calibration for absolute measurements.",
        "links": [],
    },
    {
        "section": "room",
        "title": "Ceiling map",
        "icon": "sensors",
        "caption": "Explore the sensor families",
        "text": "Select a sensor family to see its registered ceiling positions.",
        "map": True,
        "links": [],
    },
)

# A small reference snapshot; Project-X remains the owner of geometry and capture.
CEILING_MAP = json.loads(Path(__file__).with_name("ceiling_map.json").read_text(encoding="utf-8"))

SUPPORT = (
    (
        "Lighting",
        "room",
        "Check connection reads current settings without changing the lights. If a change cannot be confirmed, the panel reads the lights again; press the control again if needed.",
        "",
    ),
    (
        "Power",
        "on",
        "Low supply voltage can slow the Pi and affect storage reliability. Check its supply, cable and connector; a separately powered LCD does not rule out a Pi power problem.\n\n"
        "Open the reference to distinguish current warnings from earlier ones. Do not hide warnings or repeatedly power-cycle. Shut down normally before changing power.",
        reference_commands("Power"),
    ),
    (
        "Ubuntu checks",
        "health",
        "Use a Terminal on the Ubuntu room computer. These commands inspect state; they do not start devices.\n\n"
        "ROS owns room controls. Status owns the TV display and its clients. Session presence alone does not prove health.",
        reference_commands("Ubuntu checks"),
    ),
    (
        "Start services",
        "health",
        "Room host only: stop experiments and check tmux sessions first. "
        "startROS.py replaces the ROS session; startStatus.py replaces Status. Do not use them as a quick connection fix.\n\n"
        "Installed paths below are instructions only, not automatic recovery.",
        reference_commands("Start services"),
    ),
    (
        "Restart computer",
        "off",
        "Room host only: stop recordings and coordinate with other room users. Restarting interrupts shared controls and feeds.\n\n"
        "Use the Ubuntu Restart action or its Terminal command below. After the desktop and network return, check ROS and Status; service autostart is not verified.",
        reference_commands("Restart computer"),
    ),
)


def connection(state, live=True):
    """Adapter state only; no claim of continuous or physical device health."""
    if not live:
        return "Preview", "link-off", "neutral"
    return {
        "ready": ("Ready", "link-ok", "good"),
        "applying": ("Sending", "clock", "waiting"),
        "connecting": ("Checking", "clock", "waiting"),
        "failed": ("Check needed", "link-off", "warning"),
    }.get(state, ("Offline", "link-off", "neutral"))
