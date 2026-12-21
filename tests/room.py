"""Press buttons on the real panel, in an empty room, and bring back pictures.

    python tests/room.py HOST "Tour > Combo" "Lights > Scenes"    press these, one picture each -> room-pictures/
    python tests/room.py HOST --lights                            try every light control, then put the lights back

Runs from the version installed on HOST. Real touches go through the screen, so this tests what a finger does.
"""
import ctypes
import os
from pathlib import Path
import subprocess
import sys
import tarfile
import time

FIND = r"""proc find_text {w text} {
  if {[winfo ismapped $w] && ![catch {$w cget -text} t] && $t eq $text && [winfo class $w] eq "Button"} {
    return [list [expr {[winfo rootx $w]+[winfo width $w]/2}] [expr {[winfo rooty $w]+[winfo height $w]/2}] [$w cget -state]]}
  foreach c [lreverse [winfo children $w]] { set f [find_text $c $text]; if {$f ne ""} {return $f} }
  return ""}"""
SHOTS = "/tmp/room-pictures"


class Finger:
    def __init__(self):
        import tkinter
        self.x11, self.test = ctypes.CDLL("libX11.so.6"), ctypes.CDLL("libXtst.so.6")
        self.x11.XOpenDisplay.restype = ctypes.c_void_p
        self.display = ctypes.c_void_p(self.x11.XOpenDisplay(b":0"))
        self.tk = tkinter.Tk()
        self.tk.withdraw()
        self.tk.tk.call("send", "tk", FIND)

    def tap(self, x, y):
        self.test.XTestFakeMotionEvent(self.display, -1, x, y, 0)
        for down in (1, 0):
            self.test.XTestFakeButtonEvent(self.display, 1, down, 0)
            self.x11.XFlush(self.display)
            time.sleep(0.08)
        time.sleep(0.5)

    def press(self, label, patience=8):
        """Press the button with this label, or the point "x,y"; waits while it is disabled."""
        if label.replace(",", "").isdigit():
            return self.tap(*map(int, label.split(",")))
        for _ in range(patience * 4):
            found = self.tk.tk.splitlist(self.tk.tk.call("send", "tk", "find_text . {%s}" % label))
            if found and str(found[2]) != "disabled":
                return self.tap(int(found[0]), int(found[1]))
            time.sleep(0.25)
        raise SystemExit("No button to press: " + label)


def lights_settled(read, seconds=40):
    """The lights once nothing is under way."""
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        state = read()
        if state.get("available") and not state["busy"] and state["lights"]["state"] in ("ready", "failed"):
            return state["lights"]
        time.sleep(0.3)
    raise SystemExit("The lights did not settle in %d s" % seconds)


def try_lights(finger, read):
    """Every light control by touch, each confirmed by the room; ends with the lights as they were."""
    found, failures = lights_settled(read), []
    steps = [("Home > Lights on", "on", "Fid"), ("Dimmer", "on", None), ("Dimmer", "on", None), ("Brighter", "on", None),
             ("Brighter", "on", "Fid"), ("Home > Lights off", "off", "Off"), ("Undo", "on", None),
             ("Lights > Scenes", None, None)]
    steps += [((270 + 540 * (n % 2), 304 + 146 * (n // 2)), "on", name) for n, name in enumerate(("Fid", "Sat", "Dul", "Gradient"))]
    steps += [("Programmes > Start Sun", None, None), ("Stop programmes", None, None), ("Start Circ", None, None),
              ("Stop programmes", None, None), ("Home > Lights off", "off", "Off")]
    for step, power, scene in steps:
        started = time.monotonic()
        for label in (step.split(" > ") if isinstance(step, str) else ["%d,%d" % step]):
            finger.press(label)
        lights = lights_settled(read)
        wrong = (lights["state"] != "ready" or power and lights["confirmed_power"] != power
                 or scene and lights["scene"] != scene)
        print("%-28s %-7s %-9s %.1f s%s" % (step if isinstance(step, str) else scene, lights["confirmed_power"],
                                            lights["scene"], time.monotonic() - started, "  WRONG" if wrong else ""), flush=True)
        failures += [step] if wrong else []
    if found["confirmed_power"] == "on":
        finger.press("Lights on")
        print("Lights were on when we came; Fid now.")
    return failures


def here(arguments):
    from PIL import ImageGrab
    root = Path(__file__).resolve().parents[1]
    sys.path.insert(0, str(root))
    from deploy import read_panel
    finger = Finger()
    if arguments == ["--lights"]:
        return 1 if try_lights(finger, read_panel) else 0
    os.makedirs(SHOTS, exist_ok=True)
    for old in Path(SHOTS).glob("*.png"):
        old.unlink()
    for number, path in enumerate(arguments):
        for label in path.split(" > "):
            finger.press(label)
        time.sleep(0.8)
        ImageGrab.grab(xdisplay=":0").save("%s/%02d %s.png" % (SHOTS, number, path.replace(" > ", " - ")))
    finger.press("Home")
    return 0


def main(host, arguments):
    quoted = " ".join("'%s'" % value.replace("'", "") for value in arguments)
    code = subprocess.call(["ssh", host, "DISPLAY=:0 python3 -B ~/scr-panel/current/tests/room.py --here " + quoted])
    if code or arguments == ["--lights"]:
        return code
    from io import BytesIO
    pictures = subprocess.run(["ssh", host, "tar -cC %s ." % SHOTS], check=True, capture_output=True).stdout
    with tarfile.open(fileobj=BytesIO(pictures)) as archive:
        archive.extractall("room-pictures", filter="data")
    print("Pictures are in room-pictures/")
    return 0


if __name__ == "__main__":
    if len(sys.argv) < 3:
        sys.exit(__doc__)
    sys.exit(here(sys.argv[2:]) if sys.argv[1] == "--here" else main(sys.argv[1], sys.argv[2:]))
