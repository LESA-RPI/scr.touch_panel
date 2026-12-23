"""Fixed room-computer actions over the panel's restricted SSH key.

The room computer forces every connection with this key into room/room_action.py,
so the panel can only ask for the verbs below. One process runs at a time; its
JSON lines are read without blocking the Tk thread.
"""

import json
import os
import subprocess
from time import monotonic

VERBS = {"status": 30, "restart-lights": 330, "power-cycle-lights": 330, "restart-services": 480,
         "restart-computer": 60}  # seconds
OUTLETS = {"TOF sensors": "tof", "HVAC": "hvac"}  # the ones a person may switch: name on the strip, name in the verb
VERBS.update(("outlet-%s-%s" % (name, word), 60) for name in OUTLETS.values() for word in ("on", "off"))
RESTART_NAMES = {"restart-lights": "Restart lights", "power-cycle-lights": "Reset light power",
                 "restart-services": "Restart room software", "restart-computer": "Restart room computer"}
RESTART_NOTES = {
    "restart-lights": "The light software restarts and the panel checks all ten lights, about 30 seconds. The lights stay on. If a light is not answering, they are also switched off and on, and the room is dark for about a minute.",
    "power-cycle-lights": "The ceiling lights are switched off and on at the power strip. The room is dark for about a minute, then the panel checks all ten lights. Use this when a light is still missing after Restart lights.",
    "restart-services": "All the room computer's software restarts: lights, blinds, sensors, Sun/Circ and the TV display. The lights stay as they are; controls pause for about 2 minutes. Use this when the room feels slow or Room health asks for it.",
    "restart-computer": "The room computer switches off and on, then starts the room software again, about 5 minutes. The lights stay as they are; controls pause. Anything else open on that computer is closed. Use this when Restart room software did not help.",
}
FIX_NOTE = ("The panel reads the lights. If they do not all answer, it restarts their software, and then all the room "
            "software if that was not enough. This can take a few minutes, and the room may be dark for one of them.")
RESTARTS = tuple(RESTART_NAMES)
COMPUTER_BACK_S, COMPUTER_LOOK_S = 600, 40  # a restarted room computer answers well before this; look this often
WEBSITE_RESTARTS = ("restart-lights", "restart-services")  # the room stays lit: may be asked from a phone
STATUS_EVERY_S = 300


class RoomActions:
    def __init__(self, host, key, popen=subprocess.Popen, clock=monotonic):
        self.host, self.key, self.popen, self.clock = host, key, popen, clock
        self.process = self.verb = None
        self.buffer = ""
        self.started = 0.0
        self.status = None        # last good status reply
        self.status_at = None     # clock() of the last status attempt
        self.status_seen = None    # clock() of the last good reply
        self.reachable = None     # did the last status attempt answer?
        self.progress = ""        # latest step text of a running action
        self.result = None        # last finished action's result line
        self.lost = None          # (verb, until): contact lost; the room may still be working

    @property
    def configured(self):
        return bool(self.host and self.key and os.path.exists(self.key))

    @property
    def running(self):
        if self.process is not None:
            return self.verb
        if self.lost and self.clock() < self.lost[1]:
            return self.lost[0]
        return None

    def start(self, verb):
        if verb not in VERBS or not self.configured or self.running is not None:
            return False
        command = ["ssh", "-i", self.key, "-o", "BatchMode=yes", "-o", "IdentitiesOnly=yes",
                   "-o", "StrictHostKeyChecking=yes", "-o", "ConnectTimeout=5", self.host, verb]
        try:
            self.process = self.popen(command, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                                      stderr=subprocess.DEVNULL, close_fds=True)
        except OSError:
            self.process = None
            return False
        os.set_blocking(self.process.stdout.fileno(), False)
        self.verb, self.buffer, self.started = verb, "", self.clock()
        self.progress = "Contacting the room computer." if verb != "status" else ""
        if verb != "status":
            self.result = None
        return True

    def due(self, every=STATUS_EVERY_S):
        return (self.configured and self.process is None
                and (self.status_at is None or self.clock() - self.status_at > every))

    def look_soon(self):
        self.status_at = self.status_at and self.status_at - 3600

    def poll(self):
        """Read new lines; return the finished verb's result line, or None."""
        if self.process is None:
            return None
        try:
            chunk = self.process.stdout.read()
        except (OSError, ValueError):
            chunk = None
        if chunk:
            self.buffer = (self.buffer + chunk.decode("utf-8", "replace"))[-65536:]
        finished = None
        while "\n" in self.buffer:
            line, self.buffer = self.buffer.split("\n", 1)
            try:
                item = json.loads(line)
            except ValueError:
                continue
            if not isinstance(item, dict):
                continue
            if "result" in item:
                finished = item
            elif isinstance(item.get("detail"), str):
                self.progress = item["detail"][:200]
        timed_out = self.clock() - self.started > VERBS[self.verb]
        if finished is None and self.process.poll() is None and not timed_out:
            return None
        if self.process.poll() is None:
            self.process.kill()
        self.process.wait()
        self.process.stdout.close()
        verb, self.process, self.verb = self.verb, None, None
        if finished is None and verb != "status" and not timed_out:
            self.lost = verb, self.started + VERBS[verb]
            self.progress = "Lost contact with the room computer. Waiting until it must have finished."
        if finished is None:
            finished = {"result": "failed",
                        "detail": "The room computer did not answer." if not timed_out
                        else "The room computer took too long to answer."}
        finished["verb"] = verb
        if verb == "status":
            self.status_at, self.reachable = self.clock(), finished.get("result") == "status"
            if self.reachable:
                self.status = finished
                self.status_seen = self.status_at
        else:
            self.result = finished
            if not self.running:  # after lost contact it says so until the time is up
                self.progress = ""
        return finished

    def rows(self):
        """Plain-language rows from the last status reply."""
        if self.reachable is False:
            return [{"name": "Room computer", "state": "missing",
                     "text": "Not reachable · lighting may still work"}]
        status = self.status
        if not status:
            return []
        memory = status.get("memory") or {}
        free = memory.get("available_mb")
        low = isinstance(free, int) and (free < 1500 or memory.get("swap_used_mb", 0) > 2000)
        lights = status.get("lights_answering")
        stopped = [name for name, key in (("Light service", "light_service"), ("Sun/Circ and TV display", "status_service"))
                   if not status.get(key)]
        days = status.get("services_age_days")
        since = "" if not isinstance(days, int) else " · restarted " + (
            "today" if days == 0 else "yesterday" if days == 1 else "%d days ago" % days)
        rows = [
            ("Ceiling lights", "%s of 10 answering" % lights, lights == 10),
            ("Room software", ", ".join(stopped) + " stopped" if stopped else "Running" + since, not stopped),
            ("Room computer memory",
             "%.1f GB free" % (free / 1024.0) + (" · press Restart room software" if low else "")
             if isinstance(free, int) else "Unknown", not low),
        ]
        power = status.get("power")
        if isinstance(power, dict) and isinstance(power.get("outlets"), dict):
            off = sorted(name for name, on in power["outlets"].items() if not on)
            rows.append(("Power strip", "All on" if not off else "Off: " + ", ".join(off), not off))
        return [{"name": name, "state": "listed" if ok else "missing", "text": text}
                for name, text, ok in rows]
