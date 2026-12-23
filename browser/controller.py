"""Trusted-network gateway to the panel's private socket, never a second driver."""

import json
import socket


class Controller:
    def __init__(self, path):
        self.path = path

    def exchange(self, value):
        """One question or command and the panel's answer. An error after connecting leaves a command's result unknown."""
        raw = json.dumps(value, allow_nan=False).encode() + b"\n"
        with socket.socket(socket.AF_UNIX) as client:
            client.settimeout(2.8)
            try:
                client.connect(self.path)
            except OSError:
                return {"available": False, "ok": False, "code": 409,
                        "detail": "Panel connection unavailable. Command not sent."}
            client.sendall(raw)
            with client.makefile("rb") as answer:
                reply = json.loads(answer.readline(65537))
        if not isinstance(reply, dict):
            raise ValueError("Invalid panel reply")
        return reply

    def read(self, page="home"):
        try:
            return self.exchange({"op": "read", "page": page})
        except (OSError, ValueError):
            return {"available": False, "detail": "Panel controller unavailable. Controls are disabled."}
