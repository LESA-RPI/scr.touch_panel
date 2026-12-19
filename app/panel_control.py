"""Local-only bridge into the existing Tk command owner. No hardware imports."""

import collections
import json
import os
from pathlib import Path
import queue
import re
import socket
import socketserver
import stat
import threading
import time
from panel_remote import COMMANDS


def command(value):
    """Strict shared command vocabulary; no paths or shell text. Owner guards readiness."""
    if not isinstance(value, dict) or set(value) != {
        "id",
        "revision",
        "action",
        "arguments",
    }:
        raise ValueError("Invalid command envelope")
    if not isinstance(value["id"], str) or not re.fullmatch(
        r"[a-zA-Z0-9-]{16,80}", value["id"]
    ):
        raise ValueError("Invalid command ID")
    if not isinstance(value["revision"], str) or not 1 <= len(value["revision"]) <= 100:
        raise ValueError("A current panel revision is required")
    action, args = value["action"], value["arguments"]
    if not isinstance(args, dict):
        raise ValueError("Invalid command arguments")
    entry = COMMANDS.get(action) if isinstance(action, str) else None
    if entry is None or set(args) != set(entry.args):
        raise ValueError("Unsupported command or arguments")
    if entry.valid is not None and not entry.valid(args):
        raise ValueError("Command values are out of range")
    return value


class Bridge:
    """Socket threads only read cached JSON or enqueue. Tk drains and owns actions."""

    def __init__(self, path):
        import fcntl

        self.path = Path(path)
        if not self.path.is_absolute():
            raise ValueError("Control socket must be absolute")
        self.path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        self.lease = open(str(self.path) + ".lock", "a")
        os.fchmod(self.lease.fileno(), 0o600)
        fcntl.flock(self.lease, fcntl.LOCK_EX | fcntl.LOCK_NB)
        if self.path.exists():
            info = self.path.lstat()
            if not stat.S_ISSOCK(info.st_mode) or info.st_uid != os.getuid():
                raise ValueError("Control socket path is not an owned socket")
            with socket.socket(socket.AF_UNIX) as probe:
                try:
                    probe.connect(str(self.path))
                except ConnectionRefusedError:
                    self.path.unlink()
                else:
                    raise ValueError("A panel controller is already serving")
        self.lock = threading.Lock()
        self.snapshot = None
        self.at = 0
        self.requests = queue.Queue(maxsize=8)
        self.receipts = collections.OrderedDict()
        self.fingerprints = {}
        bridge = self

        class Handler(socketserver.StreamRequestHandler):
            def handle(self):
                self.connection.settimeout(3)
                try:
                    raw = self.rfile.readline(32769)
                    if len(raw) > 32768 or not raw.endswith(b"\n"):
                        return
                    request = json.loads(raw)
                    if request == {"op": "read"}:
                        with bridge.lock:
                            reply = dict(bridge.snapshot or {})
                            reply["available"] = (
                                bool(reply) and time.monotonic() - bridge.at < 2
                            )
                    else:
                        item = {
                            "value": command(request),
                            "deadline": time.monotonic() + 2,
                            "done": threading.Event(),
                            "cancelled": False,
                        }
                        bridge.requests.put_nowait(item)
                        if not item["done"].wait(2):
                            item["cancelled"] = True
                            reply = {
                                "ok": False,
                                "code": 503,
                                "detail": "Command receipt unknown. Check the panel; do not retry.",
                            }
                        else:
                            reply = item["reply"]
                    self.wfile.write(
                        json.dumps(reply, allow_nan=False).encode() + b"\n"
                    )
                except (OSError, ValueError, RecursionError, queue.Full):
                    self.wfile.write(
                        b'{"ok":false,"code":400,"detail":"Invalid or busy command"}\n'
                    )

        self.server = socketserver.ThreadingUnixStreamServer(str(self.path), Handler)
        self.server.daemon_threads = True
        self.path.chmod(0o600)
        self.thread = threading.Thread(
            target=self.server.serve_forever, name="panel-control-socket", daemon=True
        )
        self.thread.start()

    def drain(self, snapshot, execute):
        for unused in range(8):
            try:
                item = self.requests.get_nowait()
            except queue.Empty:
                break
            value = item["value"]
            key = value["id"]
            fingerprint = json.dumps(value, sort_keys=True)
            if key in self.receipts:
                reply = (
                    self.receipts[key]
                    if self.fingerprints[key] == fingerprint
                    else {"ok": False, "code": 409, "detail": "Command ID already used", "id": key}
                )
            else:
                try:
                    if item["cancelled"] or time.monotonic() > item["deadline"]:
                        reply = {
                            "ok": False,
                            "code": 408,
                            "detail": "Command expired before acceptance. No action was sent.",
                        }
                    elif value["revision"] != snapshot()["revision"]:
                        reply = {
                            "ok": False,
                            "code": 409,
                            "detail": "Room state changed. Review the current settings.",
                        }
                    else:
                        reply = execute(value)
                    reply = dict(reply, id=key)
                except (ValueError, RuntimeError) as error:
                    reply = {"ok": False, "code": 409, "detail": str(error), "id": key}
                except Exception:
                    reply = {
                        "ok": False, "code": 503, "id": key,
                        "detail": "Command failed unexpectedly; outcome unknown. Check the panel; do not retry.",
                    }
                self.receipts[key] = reply
                self.fingerprints[key] = fingerprint
                while len(self.receipts) > 64:
                    old, _ = self.receipts.popitem(last=False)
                    self.fingerprints.pop(old, None)
            item["reply"] = reply
            item["done"].set()
        try:
            value = snapshot()
            value["receipts"] = list(self.receipts.values())[-16:]
        except Exception:
            return  # Keep the previous sample dated; the next Tk drain can recover.
        with self.lock:
            self.snapshot = value
            self.at = time.monotonic()

    def close(self):
        # Called before the Tk owner begins releasing hardware; no new requests.
        self.server.shutdown()
        self.server.server_close()
        self.thread.join(timeout=2)
        if self.path.exists():
            self.path.unlink()
        self.lease.close()
