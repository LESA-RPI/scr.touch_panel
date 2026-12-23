"""Optional SCR light adapter. Author: Diyanko Bhowmik, with Codex assistance.

Uses the existing ROS owner. Releasing control keeps the current light settings.
"""

import argparse
import ast
import errno
import functools
import json
import math
import os
import queue
import signal
import socket
import sys
import threading
import time
from preferences import sync_directory
from time import monotonic as clock
from urllib.parse import urlparse
from urllib.request import Request, urlopen
from xmlrpc.client import ServerProxy

PRESETS = {
    "Fid": (39, 6, 25, 56, 57, 100, 3, 6),
    "Sat": (21, 14, 4, 73, 22, 100, 22, 4),
    "Dul": (41, 2, 25, 53, 38, 100, 2, 0),
    "Off": (0,) * 8,
}
COORDINATES = {(0, 0), (0, 2), (1, 1), (2, 0), (2, 2), (3, 0), (3, 2), (4, 1), (5, 0), (5, 2)}
# A fixture that answers with an empty reading is off the network: the room
# keeps working on the rest, but never on fewer than eight confirmed lights.
MAX_SILENT = 2
GRADIENT = dict(
    (xy, tuple(100 if channel == colour else 0 for channel in range(8)))
    for xy, colour in zip(sorted(COORDINATES), (0, 0, 1, 2, 3, 4, 5, 6, 7, 7))
)


class Refused(ValueError):
    """Nothing was sent, so the lights are as they were."""


class StatusOffline(Refused):
    """Status refused the connection, so no programme request was delivered."""


STATUS_OFFLINE = "The room service for Sun and Circ is offline."
FLAPPING = "A light answered one read and not the next; check its power and network cable."


class StatusProgrammes:
    """Use the existing Status owner; an HTTP acknowledgement is only acceptance."""

    def __init__(self, base_url, can_write=lambda: None, deadline=None):
        url = urlparse(base_url)
        if (url.scheme not in ("http", "https") or not url.hostname
                or url.username or url.password or url.query or url.fragment):
            raise ValueError("A configured Status HTTP address without credentials is required")
        self.base_url = base_url.rstrip("/")
        self.can_write, self.deadline = can_write, deadline

    def request(self, operation, name):
        if operation not in ("Run", "Kill") or name not in ("sun", "circ"):
            raise ValueError("Only original Sun/Circ programme requests are permitted")
        request = Request(
            self.base_url + "/Script_" + operation,
            json.dumps({"name": name}).encode("utf-8"),
            {"Content-Type": "application/json"},
        )
        self.can_write()
        if self.deadline is not None:
            remaining = self.deadline() - clock()
            if remaining <= 0:
                raise RuntimeError("Whole programme operation exceeded 30 seconds")
            signal.alarm(max(1, int(math.ceil(min(5, remaining)))))
        response = None
        try:
            try:
                response = urlopen(request, timeout=5)
            except (IOError, OSError) as error:
                # Only a refused connection proves nothing was sent; timeouts stay uncertain.
                if getattr(getattr(error, "reason", error), "errno", None) == errno.ECONNREFUSED:
                    raise StatusOffline(STATUS_OFFLINE)
                raise
            body = response.read(4097)
            if response.getcode() != 202 or len(body) > 4096:
                raise ValueError("Status did not accept the programme request")
            result = json.loads(body.decode("utf-8"))
            if not isinstance(result, dict) or result.get("name") != name:
                raise ValueError("Status programme acknowledgement did not match")
        finally:
            if self.deadline is not None:
                signal.alarm(0)
            if response is not None:
                response.close()

    def stop(self):
        self.request("Kill", "sun")
        self.request("Kill", "circ")

    def start(self, name):
        self.request("Run", {"Sun": "sun", "Circ": "circ"}[name])


def words(percent):
    if len(percent) != 8 or any(
        not 0 <= v <= 100 or math.isnan(v) or math.isinf(v) for v in percent
    ):
        raise ValueError("Eight finite channel percentages in 0..100 required")
    return tuple(int(round(v * 65535 / 100.0)) for v in percent)


def setter_words(percent):
    return tuple(int((float(v) / 100) * 65535) for v in percent)


class ReceiptJournal:
    """Bound each helper's recovery history to two private files."""

    def __init__(self, path):
        """A full or read-only card must never stop the lights, so a failed record is skipped."""
        self.path, self.stream = path, None
        try:
            self.stream = self.open()
            # Persist both the receipt's name and its newly created run directory.
            receipt_dir = os.path.dirname(os.path.abspath(path))
            for directory in (receipt_dir, os.path.dirname(receipt_dir)):
                sync_directory(directory)
        except OSError as error:
            print("Light receipt unavailable: %s" % error, file=sys.stderr)

    def open(self):
        return os.fdopen(os.open(self.path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "w")

    def append(self, value):
        if self.stream is None:
            return
        try:
            self.write(value)
        except (OSError, ValueError) as error:
            self.stream = None
            print("Light receipt stopped: %s" % error, file=sys.stderr)

    def write(self, value):
        line = json.dumps(value, sort_keys=True) + "\n"
        if self.stream.tell() + len(line) > 5 * 1024 * 1024:
            # The old file is already synced; rename it before creating the new one.
            self.stream.close()
            os.rename(self.path, self.path + ".1")
            self.stream = self.open()
            sync_directory(os.path.dirname(os.path.abspath(self.path)))
        # flush() survives a helper crash; fsync costs ~1 s per call on the panel's
        # SD card, so it runs once at close, not on every command.
        self.stream.write(line)
        self.stream.flush()

    def close(self):
        if self.stream is not None:
            try:
                self.stream.flush()
                os.fsync(self.stream.fileno())
                self.stream.close()
            except (OSError, ValueError):
                pass


def fixture_words(state):
    return [[list(xy), list(values)] for xy, values in sorted(state.items())]


def power(state):
    return "on" if any(any(values) for values in state.values()) else "off"


def preset_name(snapshot):
    """The named scene every light shows exactly, or None."""
    for name, values in PRESETS.items():
        if all(state == setter_words(values) for state in snapshot.values()):
            return name
    return None


def reading(state):
    """What the lights show, in the one form every reply uses."""
    result = {"baseline": preset_name(state), "power": power(state), "fixtures": 10, "fixture_words": fixture_words(state)}
    uniform = list(state.values())[0]  # read() guarantees at least eight lights
    if all(values == uniform for values in state.values()):
        result["words"] = list(uniform)
    if state == dict((xy, setter_words(GRADIENT[xy])) for xy in state):
        result["scene"] = "Gradient"
    return result


def uncertain(request):
    """A request that fails halfway leaves the lights unknown. Nothing more is sent: this process ends,
    and a new one reads the lights first."""
    @functools.wraps(request)
    def run(self, *arguments):
        try:
            return request(self, *arguments)
        except Refused:
            raise
        except Exception:
            self.failed = True
            raise
    return run


class Lights:
    def __init__(self, call, can_write=lambda: None, programmes=None, sleep=time.sleep,
                 blinds_connected=False, gradient_connected=True):
        self.call, self.can_write = call, can_write
        self.baseline = self.current = None
        self.failed = self.status_offline = False
        self.programmes, self.sleep = programmes, sleep
        self.programme = None
        # Sun/Circ may be running only when this helper started one or before its
        # first stop (a fresh helper cannot know). Otherwise skip the stop round trip.
        self.programmes_quiet = False
        self.blinds_connected, self.blinds_failed = blinds_connected, False
        self.gradient_connected = gradient_connected
        # Lights that answered the last read with nothing, and the light being
        # read when a read failed (named in the failure, then cleared).
        self.silent, self.reading = (), None

    def capabilities(self):
        """What this helper can do now: part of every reply."""
        return {
            "capabilities": {"gradient": self.gradient_connected, "programmes": bool(self.programmes)},
            "programme": self.programme,
            "blinds_connected": self.blinds_connected and not self.blinds_failed,
            "manual_blocked": self.failed or self.programme is not None or self.baseline is None,
            "silent": [list(xy) for xy in self.silent],
        }

    def coordinates(self):
        flat = list(self.call("get_lights").lights)
        coords = list(zip(flat[::2], flat[1::2]))
        if len(flat) != 20 or set(coords) != COORDINATES:
            raise ValueError("Installed fixture identities differ from the qualified ten")
        return sorted(coords)

    def read(self):
        """Read every light; an empty answer means that light is off the network.

        A hang or a malformed answer still fails the whole read, naming the light.
        """
        state, silent = {}, []
        for xy in self.coordinates():
            self.reading = xy
            values = list(self.call("get_sources", *xy).sources)
            if values:
                state[xy] = words(values)
            else:
                silent.append(xy)
        self.reading = None
        if len(silent) > MAX_SILENT:
            raise ValueError("%d of 10 lights are not answering; check the room light network."
                             % len(silent))
        self.silent = tuple(silent)
        return state

    def acquire(self):
        if self.baseline is not None:
            raise Refused("Lighting control already acquired")
        state = self.read()
        again = self.read()
        if again != state:
            return {"state": "ready", "baseline": None, "fixtures": 10,
                    "detail": (FLAPPING if set(again) != set(state) else
                               "Lights are changing. Stop the programme before manual control.")}
        self.baseline = self.current = state
        return dict(reading(state), state="ready")

    @uncertain
    def check(self):
        """Read every light twice and adopt what they show. While Sun or Circ runs, only see that all are there."""
        if self.failed:
            raise Refused("The earlier result is still uncertain")
        if self.programme:
            return {"state": "checked", "stable": False, "fixtures": len(self.coordinates()), "outcome_unknown": False,
                    "detail": "Ten fixtures listed; programme requested. Stop for a stable drive check. Running status is unverified."}
        first = self.read()
        self.sleep(0.25)
        state = self.read()
        stable, flapping = first == state, set(first) != set(state)
        if stable:
            self.current, self.baseline = state, self.baseline or state
        else:
            self.failed = True
        return dict(reading(state), state="checked" if stable else "failed", stable=stable,
                    changing=not stable and not flapping, outcome_unknown=self.failed,
                    detail=(FLAPPING if flapping else "Current settings read twice on 10 lights." if stable else
                            "Light settings are changing; connection is not confirmed."))

    @uncertain
    def return_legacy(self):
        """Stop original programmes, then acquire the current scene without a setter.

        The parent establishes that the original process has exited.
        A failed return ends this helper; retry requires a fresh helper.
        """
        if not self.programmes or self.failed or self.baseline is not None:
            raise ValueError("Legacy return requires a fresh persistent controller and Status programmes")
        self.can_write()
        self.request_stop()
        self.sleep(0.25)
        result = self.acquire()
        if self.baseline is None:
            raise ValueError("Legacy programmes stopped but light settings are still changing")
        return dict(result, detail="Legacy programmes stopped; current settings confirmed on 10 lights")

    def request_stop(self):
        """Ask Status to stop Sun/Circ; return False if Status is offline.

        Sun and Circ send a light command every few milliseconds, so the
        callers' two matching reads still show that no programme is running.
        """
        try:
            self.programmes.stop()
            return True
        except StatusOffline:
            return False

    def stop_programmes(self):
        """Qualify quiescent drive after stop acceptance, without claiming job health."""
        self.can_write()
        self.status_offline = not self.request_stop()
        self.sleep(0.25)
        state = self.read()
        self.sleep(0.25)
        if self.read() != state:
            raise ValueError(STATUS_OFFLINE + " Lights are changing, so they were left alone."
                             if self.status_offline else
                             "Programme stop accepted but lights are still changing")
        self.programme, self.programmes_quiet = None, True
        self.current, self.baseline = state, self.baseline or state

    @uncertain
    def run_programme(self, name):
        if name not in ("Sun", "Circ", "Stop") or not self.programmes or self.failed:
            raise Refused("Original programmes are unavailable")
        self.stop_programmes()
        if name == "Stop":
            return dict(reading(self.current), state="completed", detail=(
                STATUS_OFFLINE + " Lights are steady, so no programme is running."
                if self.status_offline else "Sun and Circ are stopped."))
        if self.status_offline:
            raise StatusOffline(STATUS_OFFLINE + " Lights unchanged.")
        self.can_write()
        self.current, self.programmes_quiet = None, False
        self.programmes.start(name)
        self.programme = name
        return {"state": "completed", "detail": name + " was asked to start. Press Stop programmes to end it."}

    def prepare_manual(self):
        if self.failed or (self.baseline is None and not self.programmes):
            raise Refused("Lighting control is unavailable")
        # A helper restart cannot know whether Sun/Circ is still running.
        if self.programmes and not self.programmes_quiet:
            self.stop_programmes()
        self.can_write()
        self.current = None  # unknown until a matching readback arrives

    def confirm(self, expected):
        """A change is done once every light that answers reads back what was sent."""
        actual = self.read()
        if any(values != expected[xy] for xy, values in actual.items()):
            raise ValueError("Fixture drive readback differs from the command")
        self.current = actual
        return dict(reading(actual), state="completed", detail="Drive settings confirmed on 10 lights")

    @uncertain
    def apply_gradient(self):
        if not self.gradient_connected:
            raise Refused("Gradient service is unavailable")
        self.prepare_manual()
        for xy, values in sorted(GRADIENT.items()):
            if xy not in self.silent:  # a silent light can block a per-light write
                self.can_write()
                self.call("sources", *values, *xy)
        return self.confirm({xy: setter_words(values) for xy, values in GRADIENT.items()})

    @uncertain
    def apply(self, action, arguments):
        if action == "channels":
            args = arguments["values"]
            if len(args) != 8 or any(type(v) is not int or not 0 <= v <= 100 for v in args):
                raise Refused("Channels must be eight integers in 0..100")
        elif action == "cct":
            args = [arguments["cct"], arguments["intensity"]]
            if any(type(v) is not int for v in args) or not (1600 <= args[0] <= 10000 and 0 <= args[1] <= 1900):
                raise Refused("CCT 1600..10000 K and intensity 0..1900 required")
        else:
            raise Refused("Unknown lighting action")
        self.prepare_manual()
        reply = self.call({"channels": "sources_all", "cct": "cct_all"}[action], *args)
        calculated = ast.literal_eval(reply.cmdstr)
        if len(calculated) != 8 or any(not 0 <= v <= 1 for v in calculated):
            raise ValueError("Malformed service response")
        return self.confirm(dict.fromkeys(COORDINATES, tuple(int(float(v) * 65535) for v in calculated)))

    def move_blinds(self, name):
        steps = {"lift": [("lift_all", 100)], "open": [("tilt_all", 50)],
                 "close": [("tilt_all", 100), ("lift_all", 0)]}.get(name)
        if not steps or not self.blinds_connected or self.blinds_failed:
            raise Refused("Blind controller is unavailable")
        self.blinds_failed = True  # until the blind service answered everything
        for index, (service, value) in enumerate(steps):
            if index:
                self.sleep(2)
            self.can_write()
            if getattr(self.call(service, value), service.split("_")[0], None) != value:
                raise ValueError("Blind service acknowledgement did not match")
        self.blinds_failed = False
        return {"state": "completed", "blind": name,
                "detail": "Blind command accepted; physical position is not measured."}

    def do(self, action, arguments):
        """One request from the panel, and its reply."""
        if action in ("acquire", "return_legacy", "check", "release"):
            return getattr(self, action)()
        if action == "gradient":
            return self.apply_gradient()
        if action == "programme":
            return self.run_programme(arguments.get("name"))
        if action == "blind":
            return self.move_blinds(arguments.get("name"))
        return self.apply(action, arguments)

    def release(self):
        if self.failed:
            raise ValueError("Outcome unknown; no automatic restore or retry. Inspect the retained receipt")
        self.baseline = self.current = None
        return {"state": "released", "preserved": True,
                "detail": "Lighting ownership released; current settings unchanged"}


FAKE_MASTER = "http://fake-room:11311"


def fake_room(master):
    """app/fake_room.py sets both: a pretend room for development, never the real one."""
    return os.environ.get("SCR_FAKE_ROOM") == "1" and master == FAKE_MASTER


def service_names(master, caller):
    """The light, blind and sensor services the room advertises."""
    if fake_room(master):
        from fake_room import FakeRoom
        return FakeRoom.SERVICES
    result = ServerProxy(master).getSystemState(caller)
    if result[0] != 1:
        raise ValueError("Room master did not return its service graph")
    return {name for name, nodes in result[2][2]}


def ros_call(deadline):
    """Call one room light service, within the operation's deadline."""
    import rospy
    from scr_control import srv

    rospy.init_node("scr_panel_lights", anonymous=True, disable_signals=True)
    types = dict(get_lights=srv.GetLights, get_sources=srv.GetSources, sources_all=srv.OctaLight_sourcesAll,
                 cct_all=srv.OctaLight_CCTAll, sources=srv.OctaLight_sources,
                 lift_all=srv.BlindLiftAll, tilt_all=srv.BlindTiltAll)

    def call(name, *values):
        remaining = deadline[0] - clock()
        if remaining <= 0:
            raise RuntimeError("Whole lighting operation exceeded 30 seconds")
        signal.alarm(min(12, max(1, int(math.ceil(remaining)))))
        try:
            return rospy.ServiceProxy(name, types[name])(*values)
        finally:
            signal.alarm(0)
    return call


def main():
    import fcntl

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--receipt", required=True, help="New private JSONL recovery journal")
    parser.add_argument("--expected-master", required=True, help="Approved deployment ROS_MASTER_URI")
    parser.add_argument("--status-url", default=os.environ.get("SCR_STATUS_URL"),
                        help="Approved existing Status HTTP service for Sun/Circ")
    args = parser.parse_args()
    if os.environ.get("ROS_MASTER_URI") != args.expected_master:
        parser.error("ROS_MASTER_URI does not match the approved master")
    master = urlparse(args.expected_master)
    if master.scheme != "http" or master.hostname in (None, "localhost", "127.0.0.1", "::1"):
        parser.error("A configured remote room master is required")
    fake = fake_room(args.expected_master)
    # Read-only is enough to hold it, and still works when a failing card no longer accepts writing.
    lock = os.open("/tmp/scr-panel-light-owner%s.lock" % ("-fake" if fake else ""), os.O_RDONLY | os.O_CREAT, 0o600)
    fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    journal = ReceiptJournal(args.receipt)
    socket.setdefaulttimeout(10)

    def expired(signum, frame):
        raise RuntimeError("Lighting service deadline expired; outcome may be unknown")

    signal.signal(signal.SIGALRM, expired)
    deadline = [clock() + 30]
    if fake:
        from fake_room import FakeRoom
        call = FakeRoom(int(os.environ.get("SCR_FAKE_SILENT", "0"))).call
    else:
        call = ros_call(deadline)

    # The panel's end of stdin closes when the panel ends, however it ends: then nothing more is sent.
    requests, gone = queue.SimpleQueue(), threading.Event()

    def leave(*unused):
        gone.set()
        requests.put(None)

    def listen():
        try:
            for line in sys.stdin.buffer.raw:  # unbuffered: a thread that waits here must not hold up the exit
                requests.put(json.loads(line))
        finally:
            leave()

    def can_write():
        if gone.is_set():
            raise ValueError("The panel is gone; no command sent")

    programmes = (StatusProgrammes(args.status_url, can_write, lambda: deadline[0])
                  if args.status_url and not fake else None)
    lights = Lights(call, can_write, programmes=programmes, gradient_connected=False)

    def find_services():
        """Which optional services the room offers now; asked on every check, so a late one appears."""
        try:
            socket.setdefaulttimeout(3)
            services = service_names(args.expected_master, "scr_panel_capabilities")
            lights.blinds_connected = {"/lift_all", "/tilt_all"} <= services
            lights.gradient_connected = "/sources" in services
        except Exception:
            pass  # keep what the last answer said
        finally:
            socket.setdefaulttimeout(10)

    def record(event, **values):
        values.update(event=event, epoch_s=time.time(), pid=os.getpid())
        if lights.baseline is not None:
            values["baseline"] = fixture_words(lights.baseline)
        journal.append(values)

    def respond(request_id, result):
        result = dict(result, **lights.capabilities())
        record("result", request_id=request_id, result=result)
        print(json.dumps(dict(result, request_id=request_id)), flush=True)

    signal.signal(signal.SIGTERM, leave)
    signal.signal(signal.SIGINT, leave)
    threading.Thread(target=listen, daemon=True).start()
    print(json.dumps(dict(lights.capabilities(), state="initialized")), flush=True)
    try:
        for item in iter(requests.get, None):
            if gone.is_set():
                break
            deadline[0] = clock() + 30
            action, request_id = item["action"], item.get("request_id")
            record("request", request=item)
            try:
                if action in ("acquire", "return_legacy", "check"):
                    find_services()
                result = lights.do(action, item.get("arguments", {}))
                respond(request_id, result)
                if action == "release" or result["state"] == "failed":
                    break
            except Exception as error:
                respond(request_id, {
                    "state": "failed", "detail": str(error), "stable": False,
                    "outcome_unknown": lights.failed or lights.blinds_failed,
                    "status_offline": isinstance(error, StatusOffline),
                    # The light being read when it hung or answered badly.
                    "fixture": list(lights.reading) if lights.reading else None,
                })
                lights.reading = None
                if action != "programme" or lights.failed:  # a refused Sun/Circ request leaves on/off usable
                    break
    finally:
        deadline[0] = clock() + 30
        try:
            result = lights.release()
            record("closed", result=result)
        except Exception as error:
            record("restore_failed", detail=str(error))
        journal.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
