#!/usr/bin/env python3
"""SCR browser interface: static pages and an optional gateway to the panel owner.

Python 3.11+, no installed dependencies.

Author: Diyanko Bhowmik, with Codex assistance. No control adapter is imported.
"""

import argparse
import datetime as dt
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import ipaddress
import json
import secrets
import hmac
from pathlib import Path
import socket
import sys
import threading

ROOT = Path(__file__).resolve().parent
ASSETS = {
    "/": ("index.html", "text/html"),
    "/tokens.css": ("tokens.css", "text/css"),
    "/app.css": ("app.css", "text/css"),
    "/js/api.js": ("js/api.js", "text/javascript"),
    "/js/ui.js": ("js/ui.js", "text/javascript"),
    "/js/pages.js": ("js/pages.js", "text/javascript"),
    "/js/main.js": ("js/main.js", "text/javascript"),
    "/room-content.json": ("room-content.json", "application/json"),
    "/logo.jpg": ("lesa-logo.jpeg", "image/jpeg"),
}

# Explicit static artwork allowlist; never resolve request paths from the filesystem.
ASSETS.update(
    {
        "/fonts.css": ("fonts.css", "text/css"),
        "/fonts/Cantarell-Regular.otf": ("fonts/Cantarell-Regular.otf", "font/otf"),
        "/fonts/Cantarell-Bold.otf": ("fonts/Cantarell-Bold.otf", "font/otf"),
        "/icons/book-open.svg": ("icons/book-open.svg", "image/svg+xml"),
        "/icons/circle-question-mark-light.png": (
            "icons/circle-question-mark-light.png",
            "image/png",
        ),
        "/icons/cloud-fog-light.png": ("icons/cloud-fog-light.png", "image/png"),
        "/icons/cloud-light.png": ("icons/cloud-light.png", "image/png"),
        "/icons/cloud-lightning-light.png": (
            "icons/cloud-lightning-light.png",
            "image/png",
        ),
        "/icons/cloud-moon-light.png": ("icons/cloud-moon-light.png", "image/png"),
        "/icons/cloud-rain-light.png": ("icons/cloud-rain-light.png", "image/png"),
        "/icons/cloud-snow-light.png": ("icons/cloud-snow-light.png", "image/png"),
        "/icons/cloud-sun-light.png": ("icons/cloud-sun-light.png", "image/png"),
        "/icons/lightbulb-off.svg": ("icons/lightbulb-off.svg", "image/svg+xml"),
        "/icons/lightbulb.svg": ("icons/lightbulb.svg", "image/svg+xml"),
        "/icons/moon-light.png": ("icons/moon-light.png", "image/png"),
        "/icons/sliders-horizontal.svg": (
            "icons/sliders-horizontal.svg",
            "image/svg+xml",
        ),
        "/icons/sun-light.png": ("icons/sun-light.png", "image/png"),
    }
)


def utc():
    return dt.datetime.now(dt.timezone.utc).isoformat()


def private_address(value):
    address = ipaddress.IPv4Address(value)
    if (
        address.is_unspecified
        or address.is_multicast
        or not (address.is_private or address.is_loopback)
    ):
        raise ValueError("Use one explicit private or loopback IPv4 address")
    return str(address)


def client_network(value):
    network = ipaddress.IPv4Network(value, strict=True)
    private_address(str(network.network_address))
    private_address(str(network.broadcast_address))
    return network


class RoomServer(ThreadingHTTPServer):
    daemon_threads = True

    def __init__(self, *args, **kwargs):
        self.slots = threading.BoundedSemaphore(8)
        super().__init__(*args, **kwargs)
        self.controller = None
        self.control_nonce = secrets.token_urlsafe(32)

    def process_request(self, request, client_address):
        if not self.slots.acquire(blocking=False):
            self.shutdown_request(request)
            return
        try:
            super().process_request(request, client_address)
        except Exception:
            self.slots.release()
            raise

    def process_request_thread(self, request, client_address):
        try:
            super().process_request_thread(request, client_address)
        finally:
            self.slots.release()

    def verify_request(self, request, client_address):
        # Use the socket peer, never a caller-supplied forwarding header.
        return ipaddress.IPv4Address(client_address[0]) in self.allowed_clients


class Handler(BaseHTTPRequestHandler):
    # HTTP/1.0 closes each connection. Idle request lines cannot occupy a worker.
    def setup(self):
        super().setup()
        self.connection.settimeout(2)
        self.deadline = threading.Timer(4, self.expire)
        self.deadline.daemon = True
        self.deadline.start()

    def expire(self):
        try:
            self.connection.shutdown(socket.SHUT_RDWR)
        except OSError:
            pass

    def finish(self):
        try:
            super().finish()
        finally:
            self.deadline.cancel()

    def log_message(self, *_):
        pass

    def log_problem(self, status):
        # One line per refused or failed request so the room host can see why.
        print(
            "%s %s %s %s -> %d"
            % (utc(), self.client_address[0], self.command, self.path[:200], status),
            file=sys.stderr,
            flush=True,
        )

    def respond(self, status, data=b"", content_type="text/plain"):
        # Closing with an unread body can reset the connection before the client
        # receives its rejection. Discard only a bounded, explicitly sized body.
        if self.command not in ("GET", "HEAD") and not getattr(
            self, "body_consumed", False
        ):
            self.body_consumed = True
            try:
                length = int(self.headers.get("Content-Length", "0"))
                if 0 < length <= 32768 and not self.headers.get("Transfer-Encoding"):
                    self.rfile.read(length)
            except (ValueError, OSError):
                pass
        if status >= 400:
            self.log_problem(status)
        self.send_response(status)
        self.send_header(
            "Content-Type",
            content_type
            + ("" if content_type.startswith("image/") else "; charset=utf-8"),
        )
        self.send_header("Content-Length", str(len(data)))
        # Fonts and artwork rarely change; everything else reflects the live room.
        cacheable = status == 200 and self.path.startswith(
            ("/fonts/", "/icons/", "/logo.jpg")
        )
        self.send_header("Cache-Control", "max-age=86400" if cacheable else "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header(
            "Content-Security-Policy",
            "default-src 'self'; script-src 'self'; style-src 'self'; img-src 'self'; connect-src 'self'; object-src 'none'; frame-ancestors 'none'; base-uri 'none'; form-action 'none'",
        )
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(data)

    def do_GET(self):
        # A foreign origin cannot use this as a cross-origin status API. Exact Host
        # also prevents DNS rebinding; links use the configured literal IP address.
        if self.headers.get_all("Host") != [self.server.expected_host]:
            self.respond(403)
            return
        origin = self.headers.get("Origin")
        if origin is not None and self.headers.get_all("Origin") != [
            "http://" + self.server.expected_host
        ]:
            self.respond(403)
            return
        path = self.path.partition("?")[0]
        if path == "/api/controller":
            gateway = getattr(self.server, "controller", None)
            value = (
                gateway.read()
                if gateway
                else {
                    "available": False,
                    "detail": "Browser control is not configured.",
                }
            )
            value["csrf"] = getattr(self.server, "control_nonce", "")
            self.respond(
                200, json.dumps(value, allow_nan=False).encode(), "application/json"
            )
        elif path in ASSETS:
            filename, content_type = ASSETS[path]
            try:
                data = (ROOT / filename).read_bytes()
            except OSError:
                self.respond(500, b"Website file missing. Ask the room host to reinstall it.")
                return
            self.respond(200, data, content_type)
        else:
            self.respond(404)

    do_HEAD = do_GET

    def do_POST(self):
        gateway = getattr(self.server, "controller", None)
        if self.path != "/api/command" or gateway is None:
            self.respond(405, b"Control is not configured")
            return
        if (
            self.headers.get_all("Host") != [self.server.expected_host]
            or self.headers.get_all("Origin") != ["http://" + self.server.expected_host]
            or len(self.headers.get_all("X-SCR-Token", [])) != 1
            or not hmac.compare_digest(
                self.headers.get("X-SCR-Token", "").encode("utf-8"),
                self.server.control_nonce.encode("utf-8"),
            )
        ):
            self.respond(403)
            return
        try:
            length = int(self.headers.get("Content-Length", "0"))
            if (
                not 1 <= length <= 32768
                or len(self.headers.get_all("Content-Length", [])) != 1
                or self.headers.get("Transfer-Encoding")
                or self.headers.get("Content-Type") != "application/json"
            ):
                raise ValueError("Invalid command body")
            self.body_consumed = True
            value = json.loads(self.rfile.read(length))
            if not isinstance(value, dict):
                raise ValueError("Invalid command")
            if set(value) != {"id", "revision", "action", "arguments"}:
                raise ValueError("Only browser control commands are accepted")
        except (ValueError, RecursionError):
            self.respond(400, b"Invalid command")
            return
        except OSError:
            self.respond(409, json.dumps({"ok": False, "code": 409,
                "detail": "Request body incomplete. Command not sent."}).encode(), "application/json")
            return
        # Once the command may have reached the panel, any failure leaves its result unknown.
        try:
            reply = gateway.exchange(value)
            status = int(reply.get("code", 503))
        except (OSError, ValueError, TypeError, AttributeError):
            self.respond(503, b"Command receipt unknown. Check the panel; do not retry.")
            return
        if status not in (202, 400, 408, 409, 503):
            status = 503
        self.respond(status, json.dumps(reply, allow_nan=False).encode(), "application/json")

    def unsupported(self):
        self.respond(405)

    do_PUT = do_DELETE = do_PATCH = do_OPTIONS = unsupported


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--panel-control-socket",
        help="Opt in to trusted-network controls through the existing panel owner",
    )
    parser.add_argument(
        "--bind",
        default="127.0.0.1",
        help="Explicit private IPv4 address; default is local-only",
    )
    parser.add_argument(
        "--allow-clients",
        help="Trusted IPv4 subnet in CIDR form; required for room-network hosting",
    )
    parser.add_argument("--port", type=int, default=8768)
    args = parser.parse_args()
    try:
        args.bind = private_address(args.bind)
        allowed = client_network(args.allow_clients or "127.0.0.0/8")
        if ipaddress.IPv4Address(args.bind) not in allowed:
            raise ValueError(
                "The bind address must belong to the explicit allowed client subnet"
            )
        if not 1 <= args.port <= 65535:
            raise ValueError("Use port 1..65535")
    except ValueError as error:
        parser.error(str(error))
    controller = None
    if args.panel_control_socket:
        from controller import Controller

        if not Path(args.panel_control_socket).is_absolute():
            parser.error("Panel socket path must be absolute")
        controller = Controller(args.panel_control_socket)
    server = RoomServer((args.bind, args.port), Handler)
    server.allowed_clients = allowed
    server.expected_host = "%s:%d" % server.server_address
    server.controller = controller
    print("Room interface: http://" + server.expected_host, flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
