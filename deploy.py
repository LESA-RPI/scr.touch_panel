"""Put the committed version on the room panel, or go back by itself if that does not work.

    python deploy.py HOST              panel and website switch to the committed HEAD
    python deploy.py HOST --now        even if someone touched the panel in the last two minutes
    python deploy.py HOST --recover    the panel is stuck or not running: do not ask it first

HOST is the SSH name of the panel computer. The lights are never changed: the panel is asked to close
(it releases the lights as they are), the `current` link moves, and the new panel reads the lights again.
The second half of this file runs on the panel computer, from inside the version being installed.
"""
import json
from pathlib import Path
import re
import shutil
import socket
import subprocess
import sys
import time

PANEL, SERVICE, WEBSITE = Path.home() / "scr-panel", "scr-panel.service", "scr-browser-status.service"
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


def systemctl(*arguments):
    return subprocess.run(("systemctl", "--user") + arguments, timeout=120).returncode == 0


def wait(seconds, done):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        if done():
            return True
        time.sleep(0.3)
    return False


def switch(release):
    """Close the panel, point `current` at this version and start it. True once its lights are confirmed.
    systemd ends a panel that does not close; its light helper then lets go by itself and leaves the lights alone."""
    # Whatever needs room on the card comes first, while the panel still runs.
    link, unit, installed = PANEL / ".next", release / "app" / SERVICE, Path.home() / ".config/systemd/user" / SERVICE
    link.unlink(missing_ok=True)
    link.symlink_to(release.relative_to(PANEL))
    if unit.exists():  # versions from before this file run under the one already installed
        shutil.copy(unit, installed.with_suffix(".next"))
    systemctl("stop", WEBSITE, SERVICE)
    if not wait(45, lambda: subprocess.run(["pgrep", "-f", "/scr_touch_panel_lights.py"], capture_output=True).returncode):
        systemctl("start", SERVICE, WEBSITE)
        sys.exit("The light controls did not close. Nothing was switched.")
    link.replace(PANEL / "current")
    if unit.exists():
        installed.with_suffix(".next").replace(installed)
        systemctl("daemon-reload")
    systemctl("start", SERVICE, WEBSITE)
    return wait(90, lambda: ready(read_panel()) and read_panel().get("build_commit") == release.name[-7:])


def install(release, now, recover):
    before = read_panel()
    if not recover:
        log = max(CACHE.glob("panel-*/events.jsonl"), key=lambda path: path.stat().st_mtime)
        why = not_now(before) or ("" if now or time.time() - log.stat().st_mtime > 120 else
                                  "Someone used the panel in the last two minutes (--now skips this).")
        if why:
            sys.exit("Not now: " + why)
    old = (PANEL / "current").resolve()
    print("Replacing", old.name, flush=True)
    if not switch(release):
        back = switch(old)  # before any word about it: the connection may be gone, and print would fail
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
