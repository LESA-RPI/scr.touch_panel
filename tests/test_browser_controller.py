"""The website's one question or command to the panel, without a real socket."""

from io import BytesIO

import pytest

import controller


class Panel:
    """The panel's end of the socket."""
    answer, sent, connect_error, send_error = b"", b"", None, None

    def __enter__(self):
        return self

    def __exit__(self, *unused):
        pass

    def settimeout(self, seconds):
        assert 0 < seconds < 4  # the website server ends a request after four

    def connect(self, path):
        if self.connect_error:
            raise self.connect_error

    def sendall(self, raw):
        if self.send_error:
            raise self.send_error
        self.sent += raw

    def makefile(self, mode):
        return BytesIO(self.answer)


@pytest.fixture
def panel(monkeypatch):
    end = Panel()
    monkeypatch.setattr(controller.socket, "AF_UNIX", 1, raising=False)
    monkeypatch.setattr(controller.socket, "socket", lambda *args: end)
    return end


def test_one_line_is_asked_and_one_is_read(panel):
    panel.answer = b'{"available":true}\nunused'
    assert controller.Controller("owner.sock").read("help") == {"available": True}
    assert panel.sent == b'{"op": "read", "page": "help"}\n'


@pytest.mark.parametrize("raw", [b"", b"null\n", b"[]\n", b'{"available":', b" " * 70000 + b"{}\n"])
def test_an_unusable_answer_disables_the_controls(panel, raw):
    panel.answer = raw
    value = controller.Controller("owner.sock").read()
    assert value["available"] is False and "unavailable" in value["detail"]


def test_a_command_that_never_left_is_told_apart_from_one_without_an_answer(panel):
    panel.connect_error = ConnectionRefusedError("Offline")
    value = controller.Controller("owner.sock").exchange({"action": "off"})
    assert value["code"] == 409 and "not sent" in value["detail"] and not panel.sent
    assert controller.Controller("owner.sock").read()["available"] is False
    panel.connect_error, panel.send_error = None, TimeoutError()
    with pytest.raises(OSError):
        controller.Controller("owner.sock").exchange({"action": "off"})
