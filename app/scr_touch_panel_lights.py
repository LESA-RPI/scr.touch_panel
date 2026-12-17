#!/usr/bin/env python
"""Optional SCR light adapter. Author: Diyanko Bhowmik, with Codex assistance.

Uses the existing ROS owner. Persistent room control keeps settings on release;
bounded trials restore only exactly reproducible, uniform starting presets.
"""

from __future__ import print_function
import argparse
import ast
import errno
import json
import math
import os
import select
import signal
import socket
import sys
import time

PRESETS = {
    "Fid": (39, 6, 25, 56, 57, 100, 3, 6),
    "Sat": (21, 14, 4, 73, 22, 100, 22, 4),
    "Dul": (41, 2, 25, 53, 38, 100, 2, 0),
    "Off": (0,) * 8,
}
COORDINATES = {
    (0, 0),
    (0, 2),
    (1, 1),
    (2, 0),
    (2, 2),
    (3, 0),
    (3, 2),
    (4, 1),
    (5, 0),
    (5, 2),
}
# A fixture that answers with an empty reading is off the network: the room
# keeps working on the rest, but never on fewer than eight confirmed lights.
MAX_SILENT = 2
GRADIENT = dict(
    (xy, tuple(100 if channel == colour else 0 for channel in range(8)))
    for xy, colour in zip(sorted(COORDINATES), (0, 0, 1, 2, 3, 4, 5, 6, 7, 7))
)


class StatusOffline(ValueError):
    """Status refused the connection, so no programme request was delivered."""


STATUS_OFFLINE = "The room service for Sun and Circ is offline."
FLAPPING = "A light answered one read and not the next; check its power and network cable."


class StatusProgrammes(object):
    """Use the existing Status owner; an HTTP acknowledgement is only acceptance."""

    def __init__(self, base_url, can_write=lambda: None, deadline=None):
        try:
            from urlparse import urlparse
        except ImportError:
            from urllib.parse import urlparse
        url = urlparse(base_url)
        if (url.scheme not in ("http", "https") or not url.hostname
                or url.username or url.password or url.query or url.fragment):
            raise ValueError("A configured Status HTTP address without credentials is required")
        self.base_url = base_url.rstrip("/")
        self.can_write, self.deadline = can_write, deadline

    def request(self, operation, name):
        if operation not in ("Run", "Kill") or name not in ("sun", "circ"):
            raise ValueError("Only original Sun/Circ programme requests are permitted")
        try:
            from urllib2 import Request, urlopen
        except ImportError:
            from urllib.request import Request, urlopen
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


def clock():
    if hasattr(time, "monotonic"):
        return time.monotonic()
    with open("/proc/uptime") as stream:
        return float(stream.read().split()[0])


def sync_directory(path):
    descriptor = os.open(path, os.O_RDONLY | os.O_DIRECTORY)
    try:
        os.fsync(descriptor)
    finally:
        os.close(descriptor)


class ReceiptJournal(object):
    """Bound each helper's recovery history to two private files."""

    def __init__(self, path):
        self.path = path
        self.stream = self.open()

    def open(self):
        return os.fdopen(os.open(self.path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "w")

    def append(self, value):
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
        self.stream.flush()
        os.fsync(self.stream.fileno())
        self.stream.close()


def restore_preset(snapshot):
    for name, values in PRESETS.items():
        if all(state == setter_words(values) for state in snapshot.values()):
            return name
    raise ValueError(
        "Baseline is not an exactly restorable preset; live controls stay off"
    )


class Lights(object):
    def __init__(self, call, can_write=lambda: None, keep_settings=False,
                 programmes=None, sleep=time.sleep, blinds_connected=False,
                 gradient_connected=True, observe_only=False):
        self.call, self.can_write = call, can_write
        self.keep_settings = keep_settings
        self.observe_only = observe_only
        self.baseline = self.current = None
        self.baseline_name = None
        self.changed = self.failed = self.status_offline = False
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
        return {
            "capabilities": {"gradient": self.gradient_connected and not self.observe_only,
                             "programmes": bool(self.programmes and self.keep_settings
                                                and not self.observe_only)},
            "programme": self.programme,
            "programme_confirmed": False,
            "blinds_connected": (self.keep_settings and self.blinds_connected
                                 and not self.blinds_failed and not self.observe_only),
            "manual_blocked": (self.observe_only or self.failed
                               or self.programme is not None or self.baseline is None),
            "observation_only": self.observe_only,
            "silent": [list(xy) for xy in self.silent],
        }

    def coordinates(self):
        flat = list(self.call("get_lights").lights)
        coords = [tuple(flat[i : i + 2]) for i in range(0, len(flat), 2)]
        if len(flat) != 20 or len(set(coords)) != 10 or set(coords) != COORDINATES:
            raise ValueError(
                "Installed fixture identities differ from the qualified ten"
            )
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
        if self.observe_only:
            raise ValueError("Read-only connection checks cannot acquire lighting control")
        if self.baseline is not None:
            raise ValueError("Lighting trial already acquired")
        state = self.read()
        try:
            name = restore_preset(state)
        except ValueError:
            if not self.keep_settings:
                raise
            name = None
        again = self.read()
        if again != state:
            if self.keep_settings:
                result = {"state": "ready", "baseline": None, "fixtures": 10,
                          "detail": (FLAPPING if set(again) != set(state) else
                                     "Lights are changing. Stop the programme before manual control.")}
                result.update(self.capabilities())
                return result
            raise ValueError("Light settings are changing; live controls stay off")
        self.baseline, self.current, self.baseline_name = state, state, name
        result = {
            "state": "ready",
            "baseline": name,
            "power": "on" if any(any(values) for values in state.values()) else "off",
            "fixtures": 10,
        }
        result.update(self.capabilities())
        return result

    def check(self):
        """Check identities during requested programmes; otherwise read drives twice."""
        if (not self.observe_only and self.programme in ("Sun", "Circ")
                and self.current is None):
            try:
                coords = self.coordinates()
            except Exception:
                self.failed = True
                raise
            blocked = self.failed
            result = {
                "state": "failed" if blocked else "checked",
                "stable": False,
                "fixtures": len(coords),
                "ownership_verified": False,
                "outcome_unknown": blocked,
                "detail": ("Earlier result remains unconfirmed; controls stay blocked."
                           if blocked else
                           "Ten fixtures listed; programme requested. Stop for a stable drive check. Running status is unverified."),
            }
            result.update(self.capabilities())
            return result
        try:
            first = self.read()
            self.sleep(0.25)
            state = self.read()
        except Exception:
            if not self.observe_only:
                self.failed = True
            raise
        stable = first == state
        flapping = set(first) != set(state)
        # Bounded trials must keep their own state so they can restore it.
        # Room control simply adopts what the lights show now.
        external_change = (not self.observe_only and not self.keep_settings
                           and self.current is not None and state != self.current)
        if not self.observe_only and (not stable or external_change):
            self.failed = True
        if self.keep_settings and stable and not self.failed and self.programme is None:
            self.current = state
            if self.baseline is None:
                self.baseline = state
        try:
            name = restore_preset(state)
        except ValueError:
            name = None
        blocked = not stable or self.failed
        result = {
            "state": "failed" if blocked else "checked",
            "stable": stable,
            "fixtures": 10,
            "fixture_words": [[list(xy), list(values)] for xy, values in sorted(state.items())],
            "baseline": name,
            "power": "on" if any(any(values) for values in state.values()) else "off",
            "ownership_verified": False,
            "outcome_unknown": self.failed,
            "detail": (FLAPPING if flapping else
                       "Light settings are changing; connection is not confirmed."
                       if not stable else
                       "Another controller changed the lights; control remains blocked."
                       if external_change else
                       "Current settings read; the earlier uncertain result remains blocked."
                       if blocked else
                       "Current settings read twice on 10 lights."),
        }
        uniform = list(state.values())[0]  # read() guarantees at least eight lights
        if all(values == uniform for values in state.values()):
            result["words"] = list(uniform)
        if state == dict((xy, setter_words(GRADIENT[xy])) for xy in state):
            result["scene"] = "Gradient"
        result.update(self.capabilities())
        return result

    def return_legacy(self):
        """Stop original programmes, then acquire the current scene without a setter.

        The parent establishes that the original process has exited.
        A failed return ends this helper; retry requires a fresh helper.
        """
        try:
            if (self.observe_only or not self.keep_settings or not self.programmes
                    or self.failed or self.baseline is not None):
                raise ValueError("Legacy return requires a fresh persistent controller and Status programmes")
            self.can_write()
            self.request_stop()
            self.sleep(0.25)
            result = self.acquire()
            if result.get("manual_blocked") is not False:
                raise ValueError("Legacy programmes stopped but light settings are still changing")
            result["detail"] = "Legacy programmes stopped; current settings confirmed on 10 lights"
            result["fixture_words"] = [[list(xy), list(values)]
                                       for xy, values in sorted(self.current.items())]
            return result
        except Exception:
            self.failed = True
            raise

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
        if self.observe_only:
            raise ValueError("Connection checks are read-only")
        self.can_write()
        self.status_offline = not self.request_stop()
        self.sleep(0.25)
        state = self.read()
        self.sleep(0.25)
        if self.read() != state:
            raise ValueError(STATUS_OFFLINE + " Lights are changing, so they were left alone."
                             if self.status_offline else
                             "Programme stop accepted but lights are still changing")
        self.programme = None
        self.programmes_quiet = True
        if self.baseline is None:
            self.baseline = state
            self.baseline_name = None
        self.current = state

    def run_programme(self, name):
        if name not in ("Sun", "Circ", "Stop"):
            raise ValueError("Unknown original programme")
        if self.observe_only or not self.keep_settings or not self.programmes or self.failed:
            raise ValueError("Original programmes are unavailable")
        try:
            self.stop_programmes()
            if name != "Stop":
                if self.status_offline:
                    raise StatusOffline(STATUS_OFFLINE + " Lights unchanged.")
                self.can_write()
                self.changed = True
                self.current = None
                self.programmes_quiet = False
                self.programmes.start(name)
                self.programme = name
            result = {
                "state": "completed",
                "detail": (STATUS_OFFLINE + " Lights are steady, so no programme is running."
                           if self.status_offline else
                           "Programme stop accepted; drive settings stable."
                           if name == "Stop" else name + " start request accepted; running status unavailable."),
                "manual_blocked": name != "Stop",
            }
            result.update(self.capabilities())
            return result
        except StatusOffline:
            # Nothing was delivered and the lights were read steady: nothing is uncertain.
            raise
        except Exception:
            self.failed = True
            raise

    def apply_gradient(self):
        if self.observe_only:
            raise ValueError("Connection checks are read-only")
        if not self.gradient_connected:
            raise ValueError("Gradient service is unavailable")
        if self.failed or (self.baseline is None and not (self.programmes and self.keep_settings)):
            raise ValueError("Lighting trial is unavailable")
        try:
            self.prepare_manual()
            self.can_write()
            self.changed = True
            self.current = None
            # A silent light can block a per-light write, so leave it out.
            targets = dict((xy, values) for xy, values in GRADIENT.items()
                           if xy not in self.silent)
            for xy, values in sorted(targets.items()):
                self.can_write()
                self.call("sources", *(list(values) + list(xy)))
            expected = dict((xy, setter_words(values)) for xy, values in targets.items())
            actual = self.read()
            if actual != expected:
                raise ValueError("Gradient fixture drive readback differs from the command")
            self.current = actual
            result = {
                "state": "completed", "scene": "Gradient", "power": "on", "fixtures": 10,
                "detail": "Gradient drive settings confirmed on 10 lights",
                "fixture_words": [[list(xy), list(values)] for xy, values in sorted(actual.items())],
            }
            result.update(self.capabilities())
            return result
        except Exception:
            self.failed = True
            raise

    def prepare_manual(self):
        if self.observe_only:
            raise ValueError("Connection checks are read-only")
        # A helper restart cannot know whether Sun/Circ is still running.
        if self.programmes and not self.programmes_quiet:
            self.stop_programmes()
        elif not self.keep_settings and self.read() != self.current:
            raise ValueError("Another controller changed the lights; trial ownership lost")

    def move_blinds(self, name):
        if name not in ("lift", "open", "close"):
            raise ValueError("Unknown blind action")
        if (self.observe_only or not self.keep_settings or not self.blinds_connected
                or self.blinds_failed):
            raise ValueError("Blind controller is unavailable")
        try:
            actions = {"lift": [("lift_all", 100)], "open": [("tilt_all", 50)],
                       "close": [("tilt_all", 100), ("lift_all", 0)]}[name]
            for index, (action, value) in enumerate(actions):
                if index:
                    self.sleep(2)
                self.can_write()
                response = self.call(action, value)
                if getattr(response, "lift" if action == "lift_all" else "tilt", None) != value:
                    raise ValueError("Blind service acknowledgement did not match")
            result = {"state": "completed", "blind": name,
                      "detail": "Blind command accepted; physical position is not measured."}
            result.update(self.capabilities())
            return result
        except Exception:
            self.blinds_failed = True
            raise

    def apply(self, action, arguments):
        if self.observe_only:
            raise ValueError("Connection checks are read-only")
        if self.failed or (self.baseline is None and not (self.programmes and self.keep_settings)):
            raise ValueError("Lighting trial is unavailable")
        if action == "channels":
            values = arguments["values"]
            if len(values) != 8 or any(
                isinstance(v, bool) or not isinstance(v, int) or not 0 <= v <= 100
                for v in values
            ):
                raise ValueError("Channels must be eight integers in 0..100")
            name, args = "sources_all", values
        elif action == "cct":
            cct, intensity = arguments["cct"], arguments["intensity"]
            if (
                any(
                    isinstance(v, bool) or not isinstance(v, int)
                    for v in (cct, intensity)
                )
                or not 1600 <= cct <= 10000
                or not 0 <= intensity <= 1900
            ):
                raise ValueError("CCT 1600..10000 K and intensity 0..1900 required")
            name, args = "cct_all", [cct, intensity]
        else:
            raise ValueError("Unknown lighting action")
        try:
            self.prepare_manual()
            self.can_write()
            self.changed = True
            # Until a matching readback arrives, the result is uncertain.
            self.current = None
            reply = self.call(name, *args)
            calculated = ast.literal_eval(reply.cmdstr)
            if len(calculated) != 8 or any(not 0 <= v <= 1 for v in calculated):
                raise ValueError("Malformed service response")
            expected = tuple(int(float(v) * 65535) for v in calculated)
            actual = self.read()
            if any(value != expected for value in actual.values()):
                raise ValueError("Fixture drive readback differs from the command")
            self.current = actual
            result = {
                "state": "completed",
                "fixtures": 10,
                "detail": "Drive settings confirmed on 10 lights",
                "words": list(expected),
            }
            result.update(self.capabilities())
            return result
        except Exception:
            self.failed = True
            raise

    def release(self):
        if self.observe_only:
            return {
                "state": "released", "restored": False, "preserved": True,
                "detail": "Read-only connection check closed; current settings unchanged",
            }
        if self.failed:
            raise ValueError(
                "Outcome unknown; no automatic restore or retry. Inspect the retained receipt"
            )
        if self.keep_settings:
            self.baseline = self.current = None
            self.changed = False
            return {
                "state": "released",
                "restored": False,
                "preserved": True,
                "detail": "Lighting ownership released; current settings unchanged",
            }
        if self.baseline is None or not self.changed:
            self.baseline = self.current = None
            return {
                "state": "released",
                "restored": True,
                "detail": "No light settings changed",
            }
        if self.failed or self.current is None:
            raise ValueError(
                "Outcome unknown; no automatic restore or retry. Inspect the retained receipt"
            )
        try:
            if self.read() != self.current:
                raise ValueError(
                    "External light change detected; refuse to overwrite it"
                )
            self.current = None
            self.call("sources_all", *PRESETS[self.baseline_name])
            if self.read() != self.baseline:
                raise ValueError("Starting drive settings were not restored exactly")
            self.baseline = self.current = None
            self.changed = False
            return {
                "state": "released",
                "restored": True,
                "detail": "Starting light settings restored",
            }
        except Exception:
            self.failed = True
            raise


def main():
    import fcntl

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--receipt", help="New private JSONL recovery journal")
    parser.add_argument(
        "--parent-pid", type=int, help="Direct panel parent; no foreign process control"
    )
    parser.add_argument(
        "--expected-master", required=True, help="Approved deployment ROS_MASTER_URI"
    )
    parser.add_argument(
        "--status-only",
        action="store_true",
        help="Read advertised services only; no ROS node or fixture queries",
    )
    parser.add_argument(
        "--keep-settings",
        action="store_true",
        help="Release ownership without restoring lights (persistent room control)",
    )
    parser.add_argument(
        "--observe-only", action="store_true",
        help="Read current fixtures only; never acquire control, stop programmes or restore",
    )
    parser.add_argument("--status-url", default=os.environ.get("SCR_STATUS_URL"),
                        help="Approved existing Status HTTP service for Sun/Circ")
    args = parser.parse_args()
    if (
        not args.status_only
        and os.environ.get("ROS_MASTER_URI") != args.expected_master
    ):
        parser.error("ROS_MASTER_URI does not match the approved master")
    try:
        from urlparse import urlparse
    except ImportError:
        from urllib.parse import urlparse
    master = urlparse(args.expected_master)
    if (
        master.scheme != "http"
        or not master.hostname
        or master.hostname in ("localhost", "127.0.0.1", "::1")
    ):
        parser.error("A configured remote room master is required")
    if args.status_only:
        socket.setdefaulttimeout(3)
        try:
            from xmlrpclib import ServerProxy
        except ImportError:
            from xmlrpc.client import ServerProxy
        result = ServerProxy(args.expected_master).getSystemState("scr_panel_status")
        if result[0] != 1:
            raise ValueError("Room master did not return its service graph")
        names = {name for name, nodes in result[2][2]}
        required = [
            ("Lighting", {"/get_lights", "/get_sources", "/cct_all"}),
            ("Blinds", {"/get_blinds", "/lift_all", "/tilt_all"}),
            ("Environment", {"/get_temp", "/get_rh"}),
            ("TOF", {"/get_distances", "/get_distances_all"}),
        ]
        print(
            json.dumps(
                {
                    "version": 1,
                    "services": [
                        (name, services <= names) for name, services in required
                    ],
                }
            )
        )
        return 0
    if not args.receipt or not args.parent_pid:
        parser.error("Connected control requires --receipt and --parent-pid")
    lock = open("/tmp/scr-panel-light-owner.lock", "a")
    fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    journal = ReceiptJournal(args.receipt)
    # Persist both the receipt name and its newly created run directory before
    # any hardware command can be accepted. File fsync alone misses these entries.
    receipt_dir = os.path.dirname(os.path.abspath(args.receipt))
    for directory in (receipt_dir, os.path.dirname(receipt_dir)):
        sync_directory(directory)
    socket.setdefaulttimeout(10)
    import rospy
    from scr_control.srv import (
        GetLights,
        GetSources,
        OctaLight_sourcesAll,
        OctaLight_CCTAll,
        OctaLight_sources,
        BlindLiftAll,
        BlindTiltAll,
    )

    rospy.init_node("scr_panel_lights", anonymous=True, disable_signals=True)
    types = dict(
        get_lights=GetLights,
        get_sources=GetSources,
        sources_all=OctaLight_sourcesAll,
        cct_all=OctaLight_CCTAll,
        sources=OctaLight_sources,
        lift_all=BlindLiftAll,
        tilt_all=BlindTiltAll,
    )

    def expired(signum, frame):
        raise RuntimeError("Lighting service deadline expired; outcome may be unknown")

    signal.signal(signal.SIGALRM, expired)
    deadline = [clock() + 30]

    def call(name, *values):
        if args.observe_only and name not in ("get_lights", "get_sources"):
            raise ValueError("Connection checks are read-only")
        remaining = deadline[0] - clock()
        if remaining <= 0:
            raise RuntimeError("Whole lighting operation exceeded 30 seconds")
        signal.alarm(min(12, max(1, int(math.ceil(remaining)))))
        try:
            return rospy.ServiceProxy(name, types[name])(*values)
        finally:
            signal.alarm(0)

    inbox = {"buffer": "", "last_seen": clock(), "eof": False, "requests": []}

    def consume():
        while select.select([sys.stdin], [], [], 0)[0] and not inbox["eof"]:
            chunk = os.read(sys.stdin.fileno(), 4096).decode("utf-8")
            if not chunk:
                inbox["eof"] = True
                break
            inbox["buffer"] += chunk
            if len(inbox["buffer"]) > 8192:
                raise ValueError("Oversized adapter input")
            while "\n" in inbox["buffer"]:
                line, inbox["buffer"] = inbox["buffer"].split("\n", 1)
                if len(line) > 4096:
                    raise ValueError("Oversized adapter request")
                item = json.loads(line)
                if item.get("version") != 1:
                    raise ValueError("Unsupported adapter protocol version")
                sent = float(item["sent_monotonic_s"])
                if not 0 <= clock() - sent <= 10:
                    if item["action"] == "heartbeat":
                        continue
                    raise ValueError("Stale adapter request")
                inbox["last_seen"] = max(sent, inbox["last_seen"])
                if item["action"] != "heartbeat":
                    inbox["requests"].append(item)
                    if len(inbox["requests"]) > 1:
                        raise ValueError("Only one pending light request is permitted")

    def can_write():
        consume()
        if (
            stopping[0]
            or inbox["eof"]
            or os.getppid() != args.parent_pid
            or clock() - inbox["last_seen"] > 10
        ):
            raise ValueError("Panel lease ended before dispatch; no command sent")

    try:
        try:
            from xmlrpclib import ServerProxy
        except ImportError:
            from xmlrpc.client import ServerProxy
        socket.setdefaulttimeout(3)
        graph = ServerProxy(args.expected_master).getSystemState("scr_panel_capabilities")
        services = {name for name, nodes in graph[2][2]} if graph[0] == 1 else set()
    except Exception:
        services = set()
    finally:
        socket.setdefaulttimeout(10)
    programmes = (StatusProgrammes(args.status_url, can_write, lambda: deadline[0])
                  if args.status_url and not args.observe_only else None)
    lights = Lights(call, can_write, keep_settings=args.keep_settings,
                    programmes=programmes,
                    blinds_connected={"/lift_all", "/tilt_all"} <= services,
                    gradient_connected="/sources" in services,
                    observe_only=args.observe_only)

    def record(event, **values):
        values.update(event=event, epoch_s=time.time(), pid=os.getpid())
        if lights.baseline is not None:
            values["baseline"] = [
                [list(xy), list(state)] for xy, state in sorted(lights.baseline.items())
            ]
        journal.append(values)

    def respond(request_id, result):
        result.update(lights.capabilities())
        record("result", request_id=request_id, result=result)
        print(json.dumps(dict(result, version=1, request_id=request_id)))
        sys.stdout.flush()

    stopping = [False]
    signal.signal(signal.SIGTERM, lambda signum, frame: stopping.__setitem__(0, True))
    signal.signal(signal.SIGINT, lambda signum, frame: stopping.__setitem__(0, True))
    initialized = {"version": 1, "state": "initialized"}
    initialized.update(lights.capabilities())
    print(json.dumps(initialized))
    sys.stdout.flush()
    try:
        while not stopping[0]:
            if not inbox["requests"]:
                select.select([sys.stdin], [], [], 1)
            consume()
            if (
                inbox["eof"]
                or clock() - inbox["last_seen"] > 10
                or os.getppid() != args.parent_pid
            ):
                break
            if not inbox["requests"]:
                continue
            item = inbox["requests"].pop(0)
            deadline[0] = clock() + 30
            action, request_id = item["action"], item.get("request_id")
            if action == "heartbeat":
                continue
            record("request", request=item)
            try:
                if action == "acquire":
                    result = lights.acquire()
                elif action == "return_legacy":
                    result = lights.return_legacy()
                elif action == "check":
                    result = lights.check()
                elif action == "release":
                    result = lights.release()
                elif action == "gradient":
                    result = lights.apply_gradient()
                elif action == "programme":
                    result = lights.run_programme(item.get("arguments", {}).get("name"))
                elif action in ("blind", "blinds"):
                    result = lights.move_blinds(item.get("arguments", {}).get("name"))
                else:
                    result = lights.apply(action, item.get("arguments", {}))
                respond(request_id, result)
                if action == "release" or result.get("state") == "failed":
                    break
            except Exception as error:
                respond(
                    request_id,
                    {
                        "state": "failed",
                        "detail": str(error),
                        "outcome_unknown": lights.failed or lights.blinds_failed,
                        "stable": False,
                        "status_offline": isinstance(error, StatusOffline),
                        # The light being read when it hung or answered badly.
                        "fixture": list(lights.reading) if lights.reading else None,
                    },
                )
                lights.reading = None
                if action in ("acquire", "programme") and not lights.failed:
                    # Nothing was sent: a refused Sun/Circ request leaves on/off usable.
                    continue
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
