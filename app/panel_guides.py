"""Short display-only room guides. No command execution or hardware access."""

from help_reference import commands as reference_commands
import json
from pathlib import Path

GUIDE_SECTIONS = (("How to", "use"), ("Something wrong?", "help"), ("Room tour", "room"))

# Help topics are numbered steps. A step's action is a page or a fixed panel action,
# so the button next to it does exactly that step.
DEMO = (
    {
        "section": "use",
        "title": "Turn the lights on or off",
        "icon": "on",
        "caption": "Everyday lighting",
        "steps": [
            ["Go to Home.", "home"],
            ["Tap Lights on for everyday lighting, or Lights off.", None],
            ["The line under the buttons says when the lights confirmed it.", None],
        ],
    },
    {
        "section": "use",
        "title": "Change colour or brightness",
        "icon": "scenes",
        "caption": "White light, scenes, programmes",
        "steps": [
            ["Go to Lights.", "lights"],
            ["White light: drag warmth and brightness. The lights change when you let go.", None],
            ["Scenes: tap one. Fid is everyday light; Gradient spreads colour across the room.", None],
            ["Programmes such as Sun change the lights slowly until you press Stop.", None],
        ],
    },
    {
        "section": "use",
        "title": "Move the blinds",
        "icon": "blinds",
        "caption": "Lift, open or close",
        "steps": [
            ["Go to Home and use the blind buttons.", "home"],
            ["The panel cannot see the blinds. Look at them before pressing again.", None],
            ["No blind buttons? Blind movement is locked in Settings → Screen.", "screen"],
        ],
    },
    {
        "section": "use",
        "title": "Use your phone",
        "icon": "about",
        "caption": "The room website",
        "steps": [
            ["Join the room Wi-Fi. Its name and key are in Settings → About.", "about"],
            ["Scan the code there. The website controls the same lights.", None],
        ],
    },
    {
        "section": "help",
        "title": "Lights don't respond",
        "icon": "health",
        "caption": "Gentlest fix first",
        "steps": [
            ["Top right says Checking or Sending? Wait a few seconds.", None],
            ["Read the lights again. This changes nothing.", "check"],
            ["Restart the light software. Lights stay on, 30 seconds.", "restart-lights"],
            ["Restart all room software. About 2 minutes.", "restart-services"],
            ["A light still missing? Switch them off and on. Dark for 1 minute.", "power-cycle-lights"],
            ["Still stuck? Open Legacy, the original app, or ask at the CSCMS Suite (CII 7015).", "legacy"],
        ],
    },
    {
        "section": "help",
        "title": "Screen black or stuck",
        "icon": "screen",
        "caption": "Wake or restart this panel",
        "steps": [
            ["Black screen? It is resting. Touch and hold for 2 seconds.", None],
            ["Screen ignores touches? On a phone, open the room website and press Restart panel.", None],
            ["Here, the same button is in Settings → System.", "system"],
            ["Nothing works? Ask at the CSCMS Suite (CII 7015) to unplug the panel for 10 seconds.", None],
        ],
    },
    {
        "section": "help",
        "title": "Website not working",
        "icon": "link-off",
        "caption": "Phone and Wi-Fi",
        "steps": [
            ["Check your phone is on the room Wi-Fi.", "about"],
            ["Website says Offline? The panel may be restarting. Wait a minute and reload.", None],
            ["Still offline? Restart the panel in Settings → System.", "system"],
        ],
    },
    {
        "section": "room",
        "title": "A room that senses itself",
        "icon": "home",
        "caption": "One room, one living picture",
        "twin": None,
        "text": "A working 10.5 × 5 m meeting room at LESA, the Lighting Enabled Systems & Applications Center at Rensselaer. "
        "Tunable lights, ceiling sensors, depth cameras and air monitors all feed one picture of the room.",
    },
    {
        "section": "room",
        "title": "Light you can tune",
        "icon": "on",
        "caption": "Ten lights, eight colour channels",
        "twin": "lights",
        "actions": True,
        "text": "Ten ceiling lights mix eight colour channels, from deep blue to red, into any white or colour. "
        "The room in the picture shows the lights as they are now.",
    },
    {
        "section": "room",
        "title": "40 sensor boards",
        "icon": "sensors",
        "caption": "Distance and colour from the ceiling",
        "twin": "combo",
        "text": "Each small board times reflected light across an 8 × 8 grid to measure distance, and reads the colour of the light. "
        "They see shapes and heights, never pictures of faces.",
    },
    {
        "section": "room",
        "title": "Depth sensors",
        "icon": "sensors",
        "caption": "18 IRMA Matrix sensors",
        "twin": "irma",
        "text": "Eighteen IRMA Matrix sensors measure depth across 25 × 20 points each, up to 5 m away, "
        "a sharper view of where people stand and sit.",
    },
    {
        "section": "room",
        "title": "The colour of light",
        "icon": "scenes",
        "caption": "One colour sensor per ceiling tile",
        "twin": "colour",
        "text": "A colour sensor above almost every ceiling tile has watched the room's light since 2015. "
        "Together they show how light and people change the room.",
    },
    {
        "section": "room",
        "title": "Cameras as teachers",
        "icon": "screen",
        "caption": "Four Azure Kinect depth cameras",
        "twin": "kinects",
        "text": "Four Azure Kinect depth cameras sit high in the corners and track body positions. "
        "Researchers use them to check what the low-cost ceiling boards get right.",
    },
    {
        "section": "room",
        "title": "Air and comfort",
        "icon": "health",
        "caption": "CO₂, temperature, humidity",
        "twin": "air",
        "text": "Six wall monitors read CO₂, temperature and humidity: two by the whiteboard, two by the window, "
        "one on the long wall and one by the rack door. Motion sensors, door contacts and the power strip complete the picture.",
    },
    {
        "section": "room",
        "title": "The big question",
        "icon": "about",
        "caption": "What the room is for",
        "twin": None,
        "text": "Can low-cost ceiling sensors count and locate people in a real room, and how would we know? "
        "About ten hours of real meetings have been recorded so far, from one person to a crowd of fifteen.",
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
