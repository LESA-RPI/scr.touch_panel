"""Put the committed version on the room panel, or go back by itself if that does not work.

    python deploy.py HOST              panel and website switch to the committed HEAD
    python deploy.py HOST --now        even if someone touched the panel in the last two minutes
    python deploy.py HOST --recover    the panel is stuck: replace it without asking it first

HOST is the SSH name of the panel computer. The lights are never changed: the panel is asked to close
(it releases the lights as they are), the `current` link moves, and the new panel reads the lights again.
The second half of this file runs on the panel computer, from inside the version being installed.
"""
import json
import os
from pathlib import Path
import re
import shutil
import signal
import socket
import subprocess
import sys
import time

PANEL, WEBSITE = Path.home() / "scr-panel", "scr-browser-status.service"
CACHE = Path.home() / ".cache/scr-panel"
KEEP = 5  # older versions stay for a quick way back; Git has the rest


# ---------- On the panel computer ----------

def read_panel():
    """What the running panel says, or {} when none answers."""
    try:
        with socket.socket(socket.AF_UNIX) as client:
            client.settimeout(4)
            client.connect(str(CACHE / "controller.sock"))
            client.sendall(b'{"op":"read"}\n')
            return json.loads(client.makefile("rb").readline())
    except (OSError, ValueError):
        return {}


def ready(state):
    """The panel answers and its lights are confirmed, with nothing under way."""
    return bool(state.get("available") and not state.get("busy") and state["lights"]["state"] == "ready")


def not_now(state):
    """Why this is a bad moment to replace the panel, or ""."""
    if state.get("page") in ("legacy", "blank"):
        return "Legacy is open or the screen is blank."
    if state.get("lights", {}).get("programme"):
        return "Sun or Circ is running."
    return "" if ready(state) else "The panel is busy or its lights need a check."


def running(script):
    """The process running this script: (pid, its environment), or None."""
    for entry in Path("/proc").glob("[0-9]*"):
        try:
            if any(part.endswith(script) for part in entry.joinpath("cmdline").read_text().split("\0")[:4]):
                pairs = entry.joinpath("environ").read_text().split("\0")
                return int(entry.name), dict(pair.split("=", 1) for pair in pairs if "=" in pair)
        except OSError:
            pass  # it ended while we looked


def wait(seconds, done):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        if done():
            return True
        time.sleep(0.3)
    return False


def switch(release, environment, stuck=False):
    """Close the panel, point `current` at this version and start it. True once its lights are confirmed.
    A `stuck` panel that does not close is ended; its light helper then ends by itself and leaves the lights alone."""
    panel = running("/scr_touch_panel.py")
    subprocess.run(["systemctl", "--user", "stop", WEBSITE], timeout=20)
    if panel:
        os.kill(panel[0], signal.SIGTERM)
    def closed():
        return not running("/scr_touch_panel.py") and not running("/scr_touch_panel_lights.py")

    if not wait(45, closed):
        panel = stuck and running("/scr_touch_panel.py")
        if panel:
            os.kill(panel[0], signal.SIGKILL)
        if not (panel and wait(45, closed)):
            subprocess.run(["systemctl", "--user", "start", WEBSITE], timeout=20)
            sys.exit("The panel did not close. Nothing was switched.")
    link = PANEL / ".next"
    link.unlink(missing_ok=True)
    link.symlink_to(release.relative_to(PANEL))
    link.replace(PANEL / "current")
    with open(CACHE / "launcher.log", "ab") as log:
        subprocess.Popen(["/bin/bash", str(PANEL / "current/app/start_panel.sh")], env=environment, stdin=subprocess.DEVNULL,
                         stdout=log, stderr=log, start_new_session=True)
    subprocess.run(["systemctl", "--user", "start", WEBSITE], timeout=20)
    return wait(90, lambda: ready(read_panel()) and read_panel().get("build_commit") == release.name[-7:])


def install(release, now, recover):
    before, panel = read_panel(), running("/scr_touch_panel.py")
    if not recover:
        log = max(CACHE.glob("panel-*/events.jsonl"), key=lambda path: path.stat().st_mtime)
        why = not_now(before) or ("" if now or time.time() - log.stat().st_mtime > 120 else
                                  "Someone used the panel in the last two minutes (--now skips this).")
        if why:
            sys.exit("Not now: " + why)
    environment = panel[1] if panel else dict(os.environ, DISPLAY=":0")
    old = (PANEL / "current").resolve()
    print("Replacing", old.name, flush=True)
    if not switch(release, environment, stuck=recover):
        back = switch(old, environment)  # before any word about it: the connection may be gone, and print would fail
        sys.exit("The new version was not ready within 90 s. Went back; the old version is " + ("ready." if back else "NOT READY."))
    after = read_panel()
    same = before.get("lights", {}).get("fixture_words") == after["lights"].get("fixture_words")
    print("Running", release.name, "| lights", "as before" if same else "read again (they differ from the last reading)")
    versions = sorted((path for path in (PANEL / "releases").iterdir() if re.fullmatch("release-[0-9a-f]{7}", path.name)),
                      key=lambda path: path.stat().st_mtime, reverse=True)
    for path in versions[KEEP:]:
        if path not in (release, old):
            shutil.rmtree(path)


# ---------- On your computer ----------

def main():
    if len(sys.argv) < 2 or sys.argv[1].startswith("-h") or sys.argv[1] == "--help":
        sys.exit(__doc__)
    host, options = sys.argv[1], sys.argv[2:]

    def git(*arguments):
        return subprocess.run(("git",) + arguments, check=True, capture_output=True, cwd=Path(__file__).parent).stdout

    if git("status", "--porcelain", "--untracked-files=no").strip():
        print("Uncommitted changes stay here; installing the committed version.")
    commit = git("rev-parse", "HEAD").decode().strip()
    name = "release-" + commit[:7]
    unpack = ("set -e; cd ~/scr-panel/releases; rm -rf {0}.tmp; mkdir {0}.tmp; tar -xf - -C {0}.tmp; echo {1} > {0}.tmp/DEPLOYED_COMMIT; "
              "test -e {0} && rm -rf {0}.tmp || mv {0}.tmp {0}").format(name, commit)
    subprocess.run(["ssh", host, unpack], input=git("archive", "--format=tar", commit), check=True)
    return subprocess.run(["ssh", host, "python3 -B ~/scr-panel/releases/%s/deploy.py --install %s %s"
                           % (name, name, " ".join(options))]).returncode


if __name__ == "__main__":
    if "--install" in sys.argv:
        install(PANEL / "releases" / sys.argv[2], "--now" in sys.argv, "--recover" in sys.argv)
    else:
        sys.exit(main())
