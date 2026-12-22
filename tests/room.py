"""Press buttons on the real panel, in an empty room, and bring back pictures.

    python tests/room.py HOST "Tour > Combo" "Settings > Power"    press these, one picture each -> room-pictures/
    python tests/room.py HOST --fit                               open every page and list text that is cut off
    python tests/room.py HOST --lights                            try every light control, then put the lights back

Runs from the version installed on HOST. Real touches go through the screen, so this tests what a finger does.
"""
import ctypes
import os
from pathlib import Path
import shlex
import subprocess
import sys
import tarfile
import time

FIND = r"""proc find_text {w text} {
  if {[winfo ismapped $w] && ![catch {$w cget -text} t] && [string trim $t] eq $text && [winfo class $w] eq "Button"} {
    return [list [expr {[winfo rootx $w]+[winfo width $w]/2}] [expr {[winfo rooty $w]+[winfo height $w]/2}] [$w cget -state]]}
  # A dialog first, then from the top of the page: two sliders both have a "+".
  foreach dialog {1 0} { foreach c [winfo children $w] {
    if {([winfo class $c] eq "Toplevel") == $dialog} { set f [find_text $c $text]; if {$f ne ""} {return $f} } } }
  return ""}
# Not in the rail: the tour has a "Lights" of its own.
proc find_in_page {text} {
  foreach c [lreverse [winfo children .]] {set f [find_text $c $text]; if {$f ne ""} {return $f}}
  return ""}"""
# Every text and drawing that does not fit its place: too small a box, outside a parent, or no room at all.
CUT_OFF = r"""proc cut_off {w box} {
  set class [winfo class $w]; set text ""
  if {$class in {Label Button Menubutton}} {set text [string range [string map {\n " "} [$w cget -text]] 0 59]}
  if {![winfo ismapped $w]} {
    # Placed on the page but not shown: no space was left for it, or for the part it is in.
    if {[winfo manager $w] eq "" || [winfo manager $w] eq "wm"} {return {}}
    if {$text ne ""} {return [list "no room: $text"]}
    set found {}
    foreach c [winfo children $w] {lappend found {*}[cut_off $c $box]}
    return $found}
  lassign $box left top right bottom
  set x [winfo rootx $w]; set y [winfo rooty $w]; set x2 [expr {$x+[winfo width $w]}]; set y2 [expr {$y+[winfo height $w]}]
  set scrolls [expr {$class eq "Canvas" && [$w cget -yscrollcommand] ne ""}]
  set found {}
  if {$text ne "" || ($class eq "Canvas" && !$scrolls)} {
    set name [expr {$text ne "" ? $text : "drawing $w"}]
    # A button may lose some of its side padding, never its words.
    set spare [expr {$class eq "Button" ? max(1, 2*[winfo pixels $w [$w cget -padx]]-8) : 1}]
    if {[winfo reqwidth $w] > [winfo width $w]+$spare || [winfo reqheight $w] > [winfo height $w]+1} {
      lappend found "needs [winfo reqwidth $w]x[winfo reqheight $w], has [winfo width $w]x[winfo height $w]: $name"
    } elseif {$x < $left-1 || $y < $top-1 || $x2 > $right+1 || $y2 > $bottom+1} {lappend found "outside its place: $name"}}
  if {$class eq "Text" && [lindex [$w xview] 1] < 1} {lappend found "a line runs off: [string range [$w get 1.0 end] 0 40]"}
  if {$class eq "Canvas" && !$scrolls} {foreach item [$w find all] {
    if {[$w type $item] eq "text" && [$w itemcget $item -state] ne "hidden" && [$w itemcget $item -text] ne ""} {
      lassign [$w bbox $item] a b c d
      if {$a < -2 || $b < -2 || $c > [winfo width $w]+2 || $d > [winfo height $w]+2} {lappend found "outside its drawing: [$w itemcget $item -text]"}}}}
  if {$class eq "Canvas"} {  # two texts of one drawing on top of each other
    set texts {}
    foreach item [$w find all] {if {[$w type $item] eq "text" && [$w itemcget $item -state] ne "hidden"} {lappend texts $item}}
    foreach one $texts {foreach two $texts {if {$one < $two} {
      lassign [$w bbox $one] a b c d; lassign [$w bbox $two] e f g h
      if {$a ne "" && $e ne "" && $a < $g-2 && $e < $c-2 && $b < $h-2 && $f < $d-2} {
        lappend found "over each other: [$w itemcget $one -text] / [$w itemcget $two -text]"}}}}}
  if {$scrolls} {set box {-99999 -99999 99999 99999}} else {
    set box [list [expr {max($x,$left)}] [expr {max($y,$top)}] [expr {min($x2,$right)}] [expr {min($y2,$bottom)}]]}
  foreach c [winfo children $w] {if {[winfo toplevel $c] eq [winfo toplevel $w]} {lappend found {*}[cut_off $c $box]}}
  return $found}
proc all_cut_off {} {
  update idletasks
  set found [cut_off . {-99999 -99999 99999 99999}]
  foreach w [winfo children .] {if {[winfo class $w] eq "Toplevel" && [winfo ismapped $w]} {lappend found {*}[cut_off $w {-99999 -99999 99999 99999}]}}
  return $found}"""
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
        self.tk.tk.call("send", "tk", CUT_OFF)

    def tap(self, x, y):
        self.test.XTestFakeMotionEvent(self.display, -1, x, y, 0)
        for down in (1, 0):
            self.test.XTestFakeButtonEvent(self.display, 1, down, 0)
            self.x11.XFlush(self.display)
            time.sleep(0.08)
        time.sleep(0.5)

    def go(self, path):
        """Press one button after the other, as in "Tour > Lights"; after the first, those of the page come first."""
        for step, label in enumerate(path.split(" > ")):
            self.press(label, "find_in_page" if step else "find_text .")

    def press(self, label, find="find_text .", patience=8):
        """Press the button with this label, or the point "x,y"; waits while it is disabled."""
        if label.replace(",", "").isdigit():
            return self.tap(*map(int, label.split(",")))
        for _ in range(patience * 4):
            found = self.tk.tk.splitlist(self.tk.tk.call("send", "tk", "%s {%s}" % (find, label)))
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
    steps = [("Home > On", "on", "Fid"), ("−", "on", None), ("−", "on", None), ("+", "on", None),
             ("+", "on", "Fid"), ("Off", "off", "Off"), ("Undo", "on", None), ("Lights > Warm white", "on", None)]
    steps += [(name, "on", name) for name in ("Sat", "Dul", "Gradient", "Fid")]
    steps += [("Sun", None, None), ("Stop", "any", None), ("Circ", None, None), ("Stop", "any", None),
              ("Home > Off", "off", "Off")]
    for step, power, scene in steps:
        started = time.monotonic()
        finger.go(step)
        lights = lights_settled(read)
        wrong = (lights["state"] != "ready" or power and lights["confirmed_power"] not in ((power,) if power != "any" else ("on", "off"))
                 or scene and lights["scene"] != scene)
        print("%-28s %-7s %-9s %.1f s%s" % (step, lights["confirmed_power"],
                                            lights["scene"], time.monotonic() - started, "  WRONG" if wrong else ""), flush=True)
        failures += [step] if wrong else []
    if found["confirmed_power"] == "on":
        finger.press("On")
        print("Lights were on when we came; Fid now.")
    return failures


def try_fit(finger):
    """Every page in the app's own lists, on this screen and in its font."""
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "app"))
    from panel_pages import TABS
    found = 0
    for path in ["Home", "Lights"] + [page.capitalize() + " > " + tab[0] for page, tabs in TABS.items() for tab in tabs] + ["Home"]:
        finger.go(path)
        time.sleep(0.6)
        problems = finger.tk.tk.splitlist(finger.tk.tk.call("send", "tk", "all_cut_off"))
        found += len(problems)
        print("%-32s %s" % (path, "; ".join(problems) or "fits"), flush=True)
    return found


def here(arguments):
    from PIL import ImageGrab
    root = Path(__file__).resolve().parents[1]
    sys.path.insert(0, str(root))
    from deploy import read_panel
    finger = Finger()
    if arguments == ["--lights"]:
        return 1 if try_lights(finger, read_panel) else 0
    if arguments == ["--fit"]:
        return 1 if try_fit(finger) else 0
    os.makedirs(SHOTS, exist_ok=True)
    for old in Path(SHOTS).glob("*.png"):
        old.unlink()
    for number, path in enumerate(arguments):
        finger.go(path)
        time.sleep(0.8)
        ImageGrab.grab(xdisplay=":0").save("%s/%02d %s.png" % (SHOTS, number, path.replace(" > ", " - ")))
    finger.press("Home")
    return 0


def main(host, arguments):
    quoted = " ".join(map(shlex.quote, arguments))
    code = subprocess.call(["ssh", host, "DISPLAY=:0 python3 -B ~/scr-panel/current/tests/room.py --here " + quoted])
    if code or arguments[0].startswith("--"):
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
