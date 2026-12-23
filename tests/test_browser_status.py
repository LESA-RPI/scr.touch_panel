"""Read-only boundary and freshness checks; no room hardware is used."""

import gzip
import http.client
import importlib.util
import json
import re
from pathlib import Path
import socket
import threading
import time

import pytest

spec = importlib.util.spec_from_file_location(
    "room_status", Path(__file__).parents[1] / "browser/serve.py"
)
status = importlib.util.module_from_spec(spec)
spec.loader.exec_module(status)


@pytest.fixture
def server():
    instance = status.RoomServer(("127.0.0.1", 0), status.Handler)
    instance.allowed_clients = status.client_network("127.0.0.0/8")
    instance.expected_host = "%s:%d" % instance.server_address
    thread = threading.Thread(target=instance.serve_forever, daemon=True)
    thread.start()
    yield instance
    instance.shutdown()
    instance.server_close()
    thread.join(timeout=2)


def request(server, method, path, headers=None, body=None):
    connection = http.client.HTTPConnection(*server.server_address, timeout=7)
    try:
        connection.request(method, path, body=body, headers=headers or {})
        response = connection.getresponse()
        return response.status, response.read(), dict(response.headers)
    finally:
        connection.close()


def test_http_boundary_and_cache(server):
    code, body, headers = request(server, "GET", "/api/controller")
    assert code == 200 and json.loads(body)["available"] is False
    assert headers["Cache-Control"] == "no-store"
    assert "Access-Control-Allow-Origin" not in headers
    assert "frame-ancestors 'none'" in headers["Content-Security-Policy"]
    code, image, headers = request(server, "GET", "/logo.jpg")
    assert code == 200 and image.startswith(b"\xff\xd8")
    assert headers["Content-Type"] == "image/jpeg"
    _, plain, headers = request(server, "GET", "/app.css")
    assert request(server, "GET", "/app.css", {"If-None-Match": headers["ETag"]})[:2] == (304, b"")  # unchanged: no download
    _, packed, headers = request(server, "GET", "/app.css", {"Accept-Encoding": "gzip"})
    assert headers["Content-Encoding"] == "gzip" and gzip.decompress(packed) == plain and len(packed) < len(plain) / 2
    for script in re.findall(r"from '\./(\w+\.js)'", request(server, "GET", "/js/main.js")[1].decode()):
        assert request(server, "GET", "/js/" + script)[0] == 200, script
    assert request(server, "GET", "/?theme=dark")[0] == 200
    for method in ("POST", "PUT", "PATCH", "DELETE", "OPTIONS"):
        assert request(server, method, "/api/controller")[0] == 405
    for path in (
        "/../README.md",
        "/api/status",
        "/deployment.env",
        "/js/../serve.py",
        "/js/not-listed.js",
        "/serve.py",
    ):
        assert request(server, "GET", path)[0] == 404
    assert request(server, "GET", "/api/controller", {"Host": "foreign.test"})[0] == 403
    assert (
        request(server, "GET", "/api/controller", {"Origin": "http://foreign.test"})[0]
        == 403
    )


def test_trickled_request_has_absolute_deadline(server):
    connection = socket.create_connection(server.server_address)
    stopped = threading.Event()

    def trickle():
        while not stopped.wait(0.25):
            try:
                connection.sendall(b"x")
            except OSError:
                return

    started = time.monotonic()
    connection.sendall(b"GET / HTTP/1.1\r\nX-Test: ")
    worker = threading.Thread(target=trickle, daemon=True)
    worker.start()
    try:
        # The healthy request must finish while the slow socket remains open.
        healthy = http.client.HTTPConnection(*server.server_address, timeout=1)
        try:
            healthy.request("GET", "/api/controller")
            assert healthy.getresponse().status == 200
        finally:
            healthy.close()
        connection.settimeout(6)
        assert connection.recv(1) == b""
        assert time.monotonic() - started < 6
    finally:
        stopped.set()
        connection.close()
        worker.join(timeout=1)


def test_explicit_network_configuration():
    assert status.private_address("192.168.1.5") == "192.168.1.5"
    for value in ("0.0.0.0", "8.8.8.8", "224.0.0.1"):
        with pytest.raises(ValueError):
            status.private_address(value)


def test_client_subnet_rejects_other_peers_and_forwarded_headers(server):
    assert request(server, "GET", "/api/controller")[0] == 200
    server.allowed_clients = status.client_network("192.168.0.0/24")
    with pytest.raises(
        (http.client.RemoteDisconnected, ConnectionResetError, ConnectionAbortedError)
    ):
        request(server, "GET", "/api/controller", {"X-Forwarded-For": "192.168.0.20"})
    assert not server.verify_request(None, ("192.168.1.20", 1234))
    assert server.verify_request(None, ("192.168.0.20", 1234))
    for value in ("0.0.0.0/0", "8.8.8.0/24", "192.168.0.28/24"):
        with pytest.raises(ValueError):
            status.client_network(value)




def test_gateway_requires_exact_origin_nonce_and_bounded_json_without_polling_devices(
    server,
):
    class Gateway:
        def __init__(self):
            self.calls = []

        def read(self, page):
            return {"available": True, "session": "one"}

        def exchange(self, value):
            self.calls.append(value)
            return {"ok": True, "code": 202, "id": value["id"]}

    gateway = Gateway()
    server.controller = gateway
    server.control_nonce = "test-nonce"
    code, body, _ = request(server, "GET", "/api/controller")
    assert (
        code == 200 and json.loads(body)["csrf"] == "test-nonce" and not gateway.calls
    )
    payload = json.dumps(
        {
            "id": "known-command-0001",
            "session": "one",
            "action": "off",
            "arguments": {},
        }
    )
    headers = {
        "Origin": "http://" + server.expected_host,
        "X-SCR-Token": "test-nonce",
        "Content-Type": "application/json",
    }
    for override in (
        {"Origin": "http://foreign.test"},
        {"X-SCR-Token": "wrong"},
        {"Host": "foreign.test"},
    ):
        assert (
            request(server, "POST", "/api/command", dict(headers, **override), payload)[
                0
            ]
            == 403
        )
    assert not gateway.calls
    assert (
        request(
            server,
            "POST",
            "/api/command",
            dict(headers, **{"Content-Type": "text/plain"}),
            payload,
        )[0]
        == 400
    )
    assert not gateway.calls
    assert request(server, "POST", "/api/command", headers, payload)[0] == 202
    assert len(gateway.calls) == 1 and gateway.calls[0]["action"] == "off"
    for method in ("PUT", "DELETE", "PATCH", "OPTIONS"):
        assert request(server, method, "/api/command", headers, payload)[0] == 405
    assert len(gateway.calls) == 1


def test_gateway_is_disabled_by_default_and_tokens_are_per_server(server):
    assert server.controller is None
    assert request(server, "POST", "/api/command", body="{}")[0] == 405
    other = status.RoomServer(("127.0.0.1", 0), status.Handler)
    try:
        assert server.control_nonce and server.control_nonce != other.control_nonce
    finally:
        other.server_close()


@pytest.mark.parametrize(
    "body,override,expected",
    [
        ("{}", {"Origin": ""}, 403),
        ("{}", {"X-SCR-Token": "é"}, 403),
        ("{}", {"Transfer-Encoding": "chunked"}, 400),
        ("{}", {"Content-Length": "-1"}, 400),
        ("x" * 32769, {}, 400),
        ("{", {}, 400),
        ("[]", {}, 400),
    ],
)
def test_gateway_rejects_invalid_authentication_and_bodies(
    server, body, override, expected
):
    calls = []

    class Gateway:
        def exchange(self, value):
            calls.append(value)
            raise AssertionError("Rejected command reached the owner")

    server.controller = Gateway()
    headers = {
        "Origin": "http://" + server.expected_host,
        "X-SCR-Token": server.control_nonce,
        "Content-Type": "application/json",
    }
    assert (
        request(server, "POST", "/api/command", dict(headers, **override), body)[0]
        == expected
    )
    assert not calls


@pytest.mark.parametrize("header", ["Host", "Origin", "X-SCR-Token", "Content-Length"])
def test_gateway_rejects_ambiguous_duplicate_headers(server, header):
    server.controller = object()
    headers = {
        "Host": server.expected_host,
        "Origin": "http://" + server.expected_host,
        "X-SCR-Token": server.control_nonce,
        "Content-Length": "2",
        "Content-Type": "application/json",
    }
    lines = [f"{key}: {value}" for key, value in headers.items()]
    lines.append(f"{header}: {headers[header]}")
    raw = (
        "POST /api/command HTTP/1.0\r\n" + "\r\n".join(lines) + "\r\n\r\n{}"
    ).encode()
    with socket.create_connection(server.server_address, timeout=6) as client:
        client.sendall(raw)
        reply = client.recv(4096)
    assert b" 400 " in reply or b" 403 " in reply


@pytest.mark.parametrize("operation", ["reboot", "shutdown"])
def test_gateway_relays_confirmed_panel_power_to_its_existing_owner(server, operation):
    class Owner:
        def __init__(self):
            self.calls = []

        def exchange(self, value):
            self.calls.append(value)
            return {"ok": True, "code": 202, "id": value["id"]}

    owner = Owner()
    server.controller = owner
    server.control_nonce = "power-test-nonce"
    value = {
        "id": "confirmed-panel-power-0001",
        "session": "current-owner-revision",
        "action": "power",
        "arguments": {"operation": operation, "confirmed": True, "acknowledged": True},
    }
    headers = {
        "Origin": "http://" + server.expected_host,
        "X-SCR-Token": "power-test-nonce",
        "Content-Type": "application/json",
    }
    code, body, _ = request(server, "POST", "/api/command", headers, json.dumps(value))
    assert code == 202 and json.loads(body)["id"] == value["id"]
    assert owner.calls == [value]


def test_unreadable_panel_reply_is_reported_as_unknown_not_rejected(server):
    class Owner:
        def exchange(self, value):
            raise ValueError('Invalid panel reply')  # the command may already be applied
    server.controller=Owner();server.control_nonce='reply-test-nonce'
    headers={'Origin':'http://'+server.expected_host,'X-SCR-Token':'reply-test-nonce',
             'Content-Type':'application/json'}
    value={'id':'unreadable-reply-0001','session':'one','action':'off','arguments':{}}
    code,body,_=request(server,'POST','/api/command',headers,json.dumps(value))
    assert code==503 and b'receipt unknown' in body


def test_static_artwork_is_cached_but_live_pages_are_not(server):
    assert request(server,'GET','/fonts/Cantarell-Regular.otf')[2]['Cache-Control']=='max-age=86400'
    assert request(server,'GET','/js/api.js')[2]['Cache-Control']=='no-cache'  # asks each time
    for path in ('/tools','/guide','/diagnostics','/room.js'):
        code,body,_=request(server,'GET',path)
        assert code==404
