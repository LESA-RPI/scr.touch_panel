"""Exercise visitor recovery and trusted handoff without processes or hardware."""

import select
import subprocess
from io import BytesIO
import json
import os
import signal
from pathlib import Path
from types import SimpleNamespace

import pytest

import panel_recovery
from lighting_recovery import LightingRecovery
import panel_remote
from helpers import REAL_POLL_WORKER, RoomComputer, RoomLights, bare_panel, on_card, panel, saved_at_once, set_clock




@pytest.fixture
def recoverable(tmp_path, monkeypatch):
    """Real owner logic with a fake event loop; no Tk/native windows or processes."""
    view = bare_panel()
    view.args.live_lights, view.run_id, view.theme = True, "test-owner", "light"
    view.recovery = saved_at_once(LightingRecovery(tmp_path / "lighting.json"))
    view.light_message = "Lighting unavailable"
    view.events, view.messages, view.scheduled = [], [], []
    view.root = SimpleNamespace(tk=SimpleNamespace(call=lambda *args: ""), after=lambda *args: view.scheduled.append(args))
    view.status_text = SimpleNamespace(set=view.messages.append)
    view.lighting_feedback = view.messages.append
    view.emit = lambda event, **values: view.events.append((event, values))
    view.cancel_intent = lambda: setattr(view, "queued_intent", None)
    view.refresh_page = view.activity = lambda *unused: None
    view.poll_power = view.poll_weather = lambda: None
    view.power_busy = lambda: False
    monkeypatch.setattr(subprocess, "Popen", lambda *args, **kwargs: pytest.fail("No external process is allowed"))
    view.args.classic_dir = str(tmp_path)
    view.args.classic_python = "classic-python"
    view.legacy_paths = lambda: (tmp_path / "original.pid", tmp_path / "original.log")
    view.start_legacy = lambda: True
    view.render = view.cancel_hold = view.update_navigation_buttons = lambda: None
    return view


def live_helper(view):
    view.worker_ready = True
    view.light_state = "ready"
    view.worker = SimpleNamespace(stdin=BytesIO(), stdout=SimpleNamespace(fileno=lambda: 99),
                                  poll=lambda: None, returncode=None)
    view.last_heartbeat = panel.monotonic()
    return view.worker


def test_public_connection_check_starts_read_only_acquire_with_no_setter(recoverable, monkeypatch):
    starts = []
    monkeypatch.setattr(recoverable, "start_worker", lambda **kwargs: starts.append(kwargs))
    recoverable.check_connection()
    assert starts == [{}]
    assert recoverable.pending is None
    assert recoverable.recovery.state["status"] == "normal"


@pytest.mark.parametrize("outcome", ["failed", "exit", "timeout", "completed"])
def test_blind_interlock_survives_lighting_read_and_helper_replacement(recoverable, monkeypatch, outcome):
    view = recoverable
    worker = live_helper(view)
    view.settings["blinds_enabled"] = view.blinds_connected = True
    monkeypatch.setattr(select, "select", lambda *unused: ([], [], []))

    def reply(state, **fields):
        view.worker_buffer = json.dumps(dict(fields, version=1, state=state,
                                            request_id=view.pending["request_id"])) + "\n"
        REAL_POLL_WORKER(view)

    assert view.blind_command("close")
    assert on_card(view.recovery).state["blinds_blocked"]
    if outcome == "completed":
        reply("completed")
        assert view.blind_state()["available"]
        assert not on_card(view.recovery).state["blinds_blocked"]
        return

    def replacement():
        live_helper(view)
        assert view.request("acquire")

    monkeypatch.setattr(view, "start_worker", replacement)
    if outcome == "failed":
        reply("failed", outcome_unknown=True)
    if outcome == "timeout":
        view.pending["sent_monotonic_s"] -= 36
        REAL_POLL_WORKER(view)
    worker.poll = lambda: 1
    REAL_POLL_WORKER(view)
    view.recovery = saved_at_once(on_card(view.recovery))
    reply("ready", fixtures=10, blinds_connected=True)
    state = panel_remote.snapshot(view)
    assert not state["can"]["on"] and view.blind_state()["blocked"]
    assert view.blind_state()["reason"] == panel_recovery.BLINDS_UNCONFIRMED
    assert not view.blind_command("open")

    view.check_connection(acknowledge_blinds=False)
    reply("checked", stable=True, fixtures=10)
    assert view.blind_state()["blocked"]
    view.check_connection()
    reply("checked", stable=True, fixtures=10)
    assert view.blind_state()["available"]
    assert not on_card(view.recovery).state["blinds_blocked"]


@pytest.mark.parametrize("broken", ["", "No space left on device"])
def test_the_blinds_move_only_once_the_card_has_the_note(recoverable, monkeypatch, card, broken):
    view = recoverable
    view.recovery = guard = LightingRecovery(view.recovery.path)
    worker = live_helper(view)
    view.settings["blinds_enabled"] = view.blinds_connected = True
    monkeypatch.setattr(select, "select", lambda *unused: ([], [], []))
    card.free.clear()
    assert view.blind_command("close")
    REAL_POLL_WORKER(view)
    assert worker.stdin.getvalue() == b""
    card.broken = broken
    card.free.set()
    assert guard.saver.settled.wait(5)
    REAL_POLL_WORKER(view)
    if broken:  # nothing moved, so nothing needs to be looked at; the lights come back by themselves
        assert b"blind" not in worker.stdin.getvalue() if not worker.stdin.closed else True
        assert not view.recovery.state["blinds_blocked"] and view.reconnect_after_exit
        assert "were not moved" in " ".join(view.messages)
    else:
        assert on_card(guard).state["blinds_blocked"]
        assert json.loads(worker.stdin.getvalue().splitlines()[-1])["action"] == "blind"


def test_uncertain_connection_check_returns_control_on_stable_success(recoverable, monkeypatch):
    view = recoverable
    view.recovery.mark_uncertain("An earlier command was not confirmed.")
    starts = []
    monkeypatch.setattr(view, "start_worker", lambda **kw: starts.append(kw))
    view.check_connection()
    assert starts == [{"legacy_return": True}]
    live_helper(view)  # Fake the fresh helper's initialization.
    assert view.request("return_legacy")
    assert view.ownership_blocked()
    view.recovery_result(view.pending, {"state": "ready", "fixtures": 10})
    assert view.recovery.state["status"] == "normal"
    assert not view.ownership_blocked()


def test_uncertain_check_retires_acquired_helper_before_fresh_return(recoverable, monkeypatch):
    view = recoverable
    view.recovery.mark_uncertain("An earlier command was not confirmed.")
    worker = live_helper(view)
    starts = []
    monkeypatch.setattr(view, "start_worker", lambda **kw: starts.append(kw))
    monkeypatch.setattr(select, "select", lambda *unused: ([], [], []))
    view.check_connection()
    assert view.pending["action"] == "release" and not starts
    view.worker_buffer = json.dumps({"version": 1, "request_id": view.pending["request_id"],
                                    "state": "released", "preserved": True}) + "\n"
    REAL_POLL_WORKER(view)
    assert not starts and view.worker is worker
    worker.poll = lambda: 0
    worker.returncode = 0
    REAL_POLL_WORKER(view)
    assert view.worker is None and starts == [{"legacy_return": True}]


def test_existing_helper_check_sends_only_read_request(recoverable):
    worker = live_helper(recoverable)
    recoverable.check_connection()
    requests = [json.loads(line) for line in worker.stdin.getvalue().splitlines()]
    assert [item["action"] for item in requests] == ["check"]
    assert recoverable.recovery.state["status"] == "normal"
    assert not recoverable.light_changes_requested


def test_failed_return_keeps_check_available_and_can_retry(recoverable, monkeypatch):
    recoverable.recovery.enter_legacy()
    monkeypatch.setattr(recoverable, "start_worker", lambda **kw: None)
    recoverable.check_connection()
    live_helper(recoverable)
    assert recoverable.request("return_legacy")
    request = recoverable.pending
    recoverable.pending = None
    recoverable.recovery_result(request, {"state": "failed"})
    recoverable.worker = None  # The failed helper has exited.
    state = recoverable.recovery_snapshot()
    assert state["status"] == "uncertain" and state["can_check"]
    assert recoverable.ownership_blocked() and not recoverable.recovery.error
    assert on_card(recoverable.recovery).public()["can_check"]
    recoverable.check_connection()
    live_helper(recoverable)
    assert recoverable.request("return_legacy")
    recoverable.recovery_result(recoverable.pending, {"state": "ready", "fixtures": 10})
    assert not recoverable.ownership_blocked()


def test_read_only_initial_acquire_failure_keeps_original_fallback_available(recoverable, monkeypatch):
    recoverable.recovery_result({"action": "acquire"}, {"state": "failed", "outcome_unknown": False})
    assert recoverable.recovery.state["status"] == "normal"
    recoverable.light_state = "failed"
    destinations = []
    monkeypatch.setattr(recoverable, "render", lambda: destinations.append(recoverable.page))
    monkeypatch.setattr(recoverable, "cancel_hold", lambda: None)
    monkeypatch.setattr(recoverable, "update_navigation_buttons", lambda: None)
    recoverable.show("legacy")
    assert destinations == ["legacy"]
    assert recoverable.recovery.state["status"] == "legacy"


def test_legacy_can_reopen_after_failed_return(recoverable):
    recoverable.recovery.mark_uncertain("Previous lighting ownership is unresolved.")
    recoverable.show("legacy")
    assert recoverable.page == "legacy"
    assert recoverable.ownership_blocked()


@pytest.mark.parametrize("programme", ["Sun", "Circ"])
def test_programme_check_keeps_its_explanation_and_ownership(recoverable, monkeypatch, programme):
    messages = []
    monkeypatch.setattr(recoverable, "lighting_feedback", messages.append)
    before = dict(recoverable.recovery.state)
    detail = "Programme requested; readings may change. Stop for a stable check. Running status is unverified."
    recoverable.recovery_result(
        {"action": "check"},
        {"state": "checked", "programme": programme, "detail": detail},
    )
    assert messages[0].startswith(detail)
    assert recoverable.recovery.state == before


def test_the_lights_keep_working_when_the_card_cannot_save(recoverable, monkeypatch, card):
    view, worker = recoverable, live_helper(recoverable)
    monkeypatch.setattr(select, "select", lambda *unused: ([], [], []))
    card.broken = "Read-only file system"
    view.recovery.retry()
    assert view.recovery.error and not view.ownership_blocked() and not view.lights_blocker()
    assert "memory card" in view.room_status()["detail"] and view.room_status()["label"] == "Check needed"
    assert view.request("channels", {"values": [0] * 8})
    assert [json.loads(line)["action"] for line in worker.stdin.getvalue().splitlines()] == ["channels"]
    view.worker_buffer = json.dumps({"version": 1, "request_id": view.pending["request_id"],
        "state": "completed", "fixtures": 10, "words": [0] * 8}) + "\n"
    REAL_POLL_WORKER(view)
    assert view.light_state == "ready"
    # What needs the note does not start, and says why.
    view.blinds_connected = True
    assert not view.blind_state()["available"]
    assert "memory card" in view.legacy_entry_blocker()
    view.room_actions = SimpleNamespace(configured=True, running=None)
    assert "memory card" in view.restart_lights_blocker()
    card.broken = ""
    view.check_connection()  # tries the card again
    assert not view.recovery.error and not view.legacy_entry_blocker()


@pytest.mark.parametrize("failure_at", ("write", "flush"))
def test_lost_helper_pipe_reconnects_without_staff(recoverable, failure_at):
    worker = live_helper(recoverable)

    class LostPipe(BytesIO):
        def write(self, data):
            if failure_at == "write":
                raise BrokenPipeError("helper disconnected")
            return super().write(data)

        def flush(self):
            if failure_at == "flush":
                raise BrokenPipeError("helper disconnected")
            return super().flush()

    worker.stdin = LostPipe()
    assert not recoverable.request("channels", {"values": [0] * 8})
    assert recoverable.recovery.state["status"] == "normal"
    assert recoverable.reconnect_after_exit
    assert recoverable.worker is worker  # Do not launch a replacement while it might still run.


@pytest.mark.parametrize("state", ("helper_died", "failed_result"))
def test_unconfirmed_command_restarts_helper_for_a_fresh_read(recoverable, monkeypatch, state):
    worker = live_helper(recoverable)
    starts = []
    monkeypatch.setattr(recoverable, "start_worker", lambda **kwargs: starts.append(kwargs))
    assert recoverable.request("channels", {"values": [0] * 8})
    monkeypatch.setattr(select, "select", lambda *unused: ([], [], []))
    if state == "failed_result":
        recoverable.worker_buffer = json.dumps({"version": 1, "request_id": recoverable.pending["request_id"],
            "state": "failed", "detail": "Lighting service deadline expired; outcome may be unknown",
            "outcome_unknown": True, "stable": False}) + "\n"
        REAL_POLL_WORKER(recoverable)
        assert starts == [] and recoverable.reconnect_after_exit
    worker.returncode = 1
    worker.poll = lambda: 1
    REAL_POLL_WORKER(recoverable)
    assert recoverable.worker is None and recoverable.pending is None
    assert recoverable.recovery.state["status"] == "normal"
    assert starts == [{}] and not recoverable.reconnect_after_exit
    assert [json.loads(line)["action"] for line in worker.stdin.getvalue().splitlines()] == ["channels"]
    assert any(args[0] == 100 for args in recoverable.scheduled)


def test_helper_exit_without_a_lost_command_does_not_restart_in_a_loop(recoverable, monkeypatch):
    worker = live_helper(recoverable)
    starts = []
    monkeypatch.setattr(recoverable, "start_worker", lambda **kwargs: starts.append(kwargs))
    monkeypatch.setattr(select, "select", lambda *unused: ([], [], []))
    worker.returncode = 1
    worker.poll = lambda: 1
    REAL_POLL_WORKER(recoverable)
    assert starts == [] and recoverable.worker is None
    # It reads the lights again by itself, a minute later and then less often.
    now = panel.monotonic()
    for minutes, count in ((0.5, 0), (1.1, 1), (1.2, 1), (2.2, 1), (3.5, 2)):
        monkeypatch.setattr(panel_recovery, "monotonic", lambda: now + 60 * minutes)
        recoverable.reconnect_when_due()
        assert len(starts) == count, minutes


class LegacyChild:
    pid = 43210

    def __init__(self):
        self.returncode = None
        self.reaped = False

    def poll(self):
        return self.returncode

    def wait(self):
        assert self.returncode is not None
        self.reaped = True
        return self.returncode


@pytest.mark.parametrize("preserved,exit_code", [(True, 0), (False, 0), (True, 1)])
def test_legacy_waits_for_preserving_release_and_successful_helper_exit(recoverable, monkeypatch, preserved, exit_code):
    view = recoverable
    worker, starts = live_helper(view), []
    monkeypatch.setattr(select, "select", lambda *unused: ([], [], []))
    monkeypatch.setattr(view, "start_legacy", lambda: starts.append("child") or True)
    view.show("legacy")
    assert view.pending["action"] == "release" and not starts
    view.worker_buffer = json.dumps({"version": 1, "request_id": view.pending["request_id"],
                                    "state": "released", "preserved": preserved}) + "\n"
    REAL_POLL_WORKER(view)
    assert not starts and view.worker is worker
    worker.poll = lambda: exit_code
    worker.returncode = exit_code
    REAL_POLL_WORKER(view)
    assert starts == (["child"] if preserved and exit_code == 0 else [])


def test_open_starts_exactly_one_child_after_checkpoint(recoverable, monkeypatch):
    view = recoverable
    child, calls = LegacyChild(), []
    view.start_legacy = panel.Panel.start_legacy.__get__(view)

    def popen(argv, **kwargs):
        assert json.loads(Path(view.recovery.path).read_text())["status"] == "legacy"
        assert view.worker is None
        calls.append((argv, kwargs))
        kwargs["stdout"].write(b"new log output\n")
        return child

    monkeypatch.setattr(subprocess, "Popen", popen)
    view.legacy_paths()[1].write_bytes(b"old log\n")
    view.show("legacy")
    view.show("legacy")
    assert view.page == "legacy" and len(calls) == 1
    argv, options = calls[0]
    assert argv == ["classic-python", "-u", "-B", str(Path(panel.__file__).with_name("run_original.py")),
                    "--classic-dir", view.args.classic_dir]
    assert options["cwd"] == view.args.classic_dir
    assert options["start_new_session"] and options["stderr"] == subprocess.STDOUT
    assert view.legacy_paths()[1].read_bytes() == b"old log\nnew log output\n"
    assert view.legacy_paths()[0].read_text().strip() == str(child.pid)


@pytest.mark.parametrize("self_exit,force", [(False, False), (False, True), (True, False)])
def test_home_and_self_exit_stop_group_and_reap_before_helper(recoverable, monkeypatch, self_exit, force):
    view = recoverable
    child, events = LegacyChild(), []
    view.legacy_process = child
    view.page = "legacy"
    view.recovery.enter_legacy()
    # Windows also exercises the POSIX contract using fakes.
    monkeypatch.setattr(panel_recovery.os, "killpg", lambda pid, sig: events.append((pid, sig)), raising=False)
    monkeypatch.setattr(signal, "SIGKILL", 9, raising=False)
    monkeypatch.setattr(view, "start_worker", lambda **kw: events.append(("helper", child.reaped, kw)))
    if self_exit:
        child.returncode = 1
    else:
        view.show("home")
    view.poll_legacy()
    assert events[0] == (child.pid, signal.SIGTERM)
    if not self_exit:
        assert not any(event[0] == "helper" for event in events)
        if force:
            view.legacy_stopping_at -= 4
            view.poll_legacy()
            assert events[-1] == (child.pid, signal.SIGKILL)
            assert not child.reaped
        child.returncode = -9 if force else 0
        view.poll_legacy()
    assert events[-1] == ("helper", True, {"legacy_return": True})
    assert view.page == "home" and view.legacy_process is None
    assert not view.legacy_paths()[0].exists()


@pytest.mark.parametrize("alive,status", [(True, "legacy"), (False, "legacy"),
                                         (True, "uncertain"), (True, "normal")])
def test_startup_stops_previous_process_before_return(recoverable, monkeypatch, alive, status):
    view = recoverable
    view.recovery.enter_legacy()
    view.recovery.state["status"] = status
    events = []
    pid = 43210 if alive else None
    monkeypatch.setattr(view, "previous_legacy_pid", lambda: pid)
    monkeypatch.setattr(panel_recovery.os, "killpg", lambda pid, sig: events.append((pid, sig)), raising=False)
    monkeypatch.setattr(signal, "SIGKILL", 9, raising=False)
    monkeypatch.setattr(view, "start_worker", lambda **kw: events.append(("helper", kw)))
    view.startup_lighting()
    view.poll_legacy()
    if alive:
        assert events == [(43210, signal.SIGTERM)]
        pid = None
        view.poll_legacy()
    assert events[-1] == ("helper", {"legacy_return": True})
    assert view.page == "home"


def test_upgrade_can_stop_validated_old_boot_process_without_own_group(recoverable, monkeypatch):
    view = recoverable
    view.legacy_previous_pid = 43210
    events = []
    monkeypatch.setattr(view, "previous_legacy_pid", lambda: 43210)

    def no_group(*args):
        raise ProcessLookupError()

    monkeypatch.setattr(panel_recovery.os, "killpg", no_group, raising=False)
    monkeypatch.setattr(panel_recovery.os, "kill", lambda pid, sig: events.append((pid, sig)))
    view.stop_legacy()
    assert events == [(43210, signal.SIGTERM)]


def test_previous_pid_requires_wrapper_and_exact_classic_directory(recoverable, monkeypatch):
    view = recoverable
    view.legacy_paths()[0].write_text("43210")
    original = Path.read_bytes
    args = ["python2.7", "/panel/app/run_original.py", "--classic-dir", view.args.classic_dir]
    monkeypatch.setattr(Path, "read_bytes", lambda path: b"\0".join(os.fsencode(arg) for arg in args)
                        if str(path).replace("\\", "/") == "/proc/43210/cmdline" else original(path))
    assert view.previous_legacy_pid() == 43210
    args[-1] += "-other"
    assert view.previous_legacy_pid() is None
    args[-1] = view.args.classic_dir
    args[1] = "/other/main.py"
    assert view.previous_legacy_pid() is None


def test_helper_never_acquires_while_legacy_alive(recoverable):
    recoverable.legacy_process = LegacyChild()
    recoverable.start_worker()
    recoverable.start_worker(legacy_return=True)
    assert recoverable.worker is None


def test_return_mode_survives_actual_helper_initialization_until_matching_response(recoverable, monkeypatch, tmp_path):
    recoverable.recovery.enter_legacy()
    recoverable.args.journal = str(tmp_path / "events.jsonl")
    recoverable.args.expected_master = "http://example.invalid:11311"
    worker = SimpleNamespace(stdin=BytesIO(), stdout=SimpleNamespace(fileno=lambda: 99),
                             poll=lambda: None, returncode=None)
    monkeypatch.setattr(subprocess, "Popen", lambda *args, **kwargs: worker)
    monkeypatch.setattr(select, "select", lambda *unused: ([], [], []))
    recoverable.last_heartbeat = panel.monotonic()
    recoverable.start_worker(legacy_return=True)
    assert recoverable.legacy_returning
    recoverable.worker_buffer = '{"version":1,"state":"initialized"}\n'
    REAL_POLL_WORKER(recoverable)
    assert recoverable.legacy_returning
    assert recoverable.pending["action"] == "return_legacy"
    assert recoverable.recovery.state["status"] == "uncertain"
    recoverable.worker_buffer = json.dumps({"version": 1, "request_id": recoverable.pending["request_id"],
        "state": "ready", "fixtures": 10, "manual_blocked": False}) + "\n"
    REAL_POLL_WORKER(recoverable)
    assert not recoverable.legacy_returning
    assert recoverable.pending is None
    assert recoverable.recovery.state["status"] == "normal"
    assert [json.loads(line)["action"] for line in worker.stdin.getvalue().splitlines()] == ["return_legacy"]


def test_a_record_that_cannot_be_read_needs_one_check_first(recoverable, card):
    """Legacy may have had the lights. After the check they work, even if the card stays broken."""
    view = recoverable
    Path(view.recovery.path).write_text("{")
    card.broken = "Input/output error"
    view.recovery = saved_at_once(LightingRecovery(view.recovery.path))
    view.start_worker = lambda **how: None
    assert view.recovery.error and view.ownership_blocked()
    view.check_connection()
    live_helper(view)
    assert view.request("return_legacy")
    request, view.pending = view.pending, None
    view.recovery_result(request, {"state": "ready", "fixtures": 10})
    assert view.recovery.error and not view.ownership_blocked()


@pytest.mark.parametrize("broken", ["", "No space left on device"])
def test_legacy_opens_only_once_the_card_has_the_note(recoverable, card, broken):
    view = recoverable
    guard = view.recovery = LightingRecovery(view.recovery.path)
    card.free.clear()
    view.show("legacy")
    REAL_POLL_WORKER(view)
    assert view.page == "home" and view.release_target == "legacy_save"
    card.broken = broken
    card.free.set()
    assert guard.saver.settled.wait(5)
    REAL_POLL_WORKER(view)
    assert view.page == ("home" if broken else "legacy") and view.release_target is None
    if broken:
        assert "Legacy did not open" in " ".join(view.messages)
        assert guard.state["status"] == "uncertain" and view.recovery_snapshot()["can_check"]


@pytest.mark.skipif(os.name != "posix", reason="Linux helper pipe")
def test_full_helper_pipe_fails_closed_without_blocking(recoverable):
    read_fd, write_fd = os.pipe()
    os.set_blocking(write_fd, False)
    with os.fdopen(write_fd, "wb", buffering=0) as pipe:
        try:
            while True:
                os.write(write_fd, b"x" * 4096)
        except BlockingIOError:
            pass
        try:
            worker = live_helper(recoverable)
            worker.stdin = pipe
            assert not recoverable.request("channels", {"values": [0] * 8})
            assert recoverable.pending is None
            assert recoverable.light_state == "failed"
            # Same lost-write policy as a broken pipe: no staff call, a fresh read first.
            assert recoverable.recovery.state["status"] == "normal"
            assert recoverable.reconnect_after_exit
            assert recoverable.worker is worker
        finally:
            os.close(read_fd)


def test_offline_status_keeps_the_helper_and_explains_sun_and_circ(recoverable, monkeypatch):
    worker = live_helper(recoverable)
    starts = []
    monkeypatch.setattr(recoverable, "start_worker", lambda **kwargs: starts.append(kwargs))
    assert recoverable.request("programme", {"name": "Sun"})
    monkeypatch.setattr(select, "select", lambda *unused: ([], [], []))
    recoverable.worker_buffer = json.dumps({"version": 1, "request_id": recoverable.pending["request_id"],
        "state": "failed", "detail": "The room service for Sun and Circ is offline. Lights unchanged.",
        "outcome_unknown": False, "stable": False, "status_offline": True}) + "\n"
    REAL_POLL_WORKER(recoverable)
    assert recoverable.light_state == "ready" and not getattr(recoverable, "reconnect_after_exit", False)
    assert recoverable.worker is worker and starts == []
    assert recoverable.recovery.state["status"] == "normal"


def room_computer(tmp_path, restart_reply):
    """Real RoomActions whose ssh prints scripted replies, chosen by verb."""
    from room_actions import RoomActions
    key = tmp_path / "scr_room_action"
    key.write_text("test key")
    replies = {"status": {"result": "status", "lights_answering": 10, "light_service": True},
               "restart-lights": restart_reply}
    sent = []

    def popen(command, **kwargs):
        sent.append(command[-1])
        read, write = os.pipe()
        reply = replies[command[-1]]
        if isinstance(reply, dict):
            os.write(write, (json.dumps(reply) + "\n").encode())
        os.close(write)
        return SimpleNamespace(stdout=os.fdopen(read, "rb"), poll=lambda: None if reply == "timeout" else 0, wait=lambda: 0,
                               kill=lambda: None)
    return RoomActions("room@host", str(key), popen=popen), sent


def finish_room_action(view):
    import time
    for unused in range(200):
        if view.room_actions.process is None:
            return
        view.poll_room_actions()
        time.sleep(0.02)
    pytest.fail("Room action did not finish")


def finish_restart_check(view, **reply):
    pending, view.pending = view.pending, None
    view.recovery_result(pending, {"state": "checked", "stable": True, "fixtures": 10, **reply})


@pytest.mark.parametrize("snapshot", ["Fid", "Off", "custom off"])
@pytest.mark.parametrize("new_command", [False, True])
def test_restart_checks_during_touch_and_restores_only_an_unsuperseded_on_scene(
    recoverable, tmp_path, monkeypatch, snapshot, new_command
):
    view = recoverable
    view.room_actions, sent = room_computer(
        tmp_path, {"result": "done", "detail": "Lights restarted; all 10 answer.", "power_cycled": True})
    view.room_actions.status_at = panel.monotonic()  # no background status during this test
    worker = live_helper(view)
    view.confirmed_scene = snapshot if snapshot != "custom off" else None
    view.confirmed_power = "on" if snapshot == "Fid" else "off"
    view.room_intent = ("cct", {"cct": 3500, "intensity": 0})
    view.light_problem = "9 of 10 lights answer; light 2,0 is not answering."
    assert view.restart_lights_available()
    view.confirm_restart_lights()
    assert sent == ["restart-lights"]
    recovery = view.recovery_snapshot()
    assert recovery["status"] == "restarting" and view.ownership_blocked()
    view.press_active = True
    finish_room_action(view)
    assert ("room_action_result" in [event for event, unused in view.events])
    requests = [json.loads(line) for line in worker.stdin.getvalue().splitlines()]
    assert [item["action"] for item in requests] == ["check"]
    applied = []
    monkeypatch.setattr(view, "preset", applied.append)
    monkeypatch.setattr(view, "apply", lambda *args, **kwargs: pytest.fail("Do not restore an off intent"))
    finish_restart_check(view)
    if new_command:
        assert view.request("channels", {"values": [50] * 8})
        pending, view.pending = view.pending, None
        view.recovery_result(pending, {"state": "completed"})
    for scheduled in view.scheduled:
        scheduled[-1]()
    assert applied == (["Fid"] if snapshot == "Fid" and not new_command else [])
    assert view.restart is None or not view.restart.restore


@pytest.mark.parametrize("reply", [
    {"result": "done"},
    {"result": "partial"},
    {"result": "failed", "detail": "The light service did not stop. Lights unchanged."},
    "timeout",
    None,
])
def test_every_restart_exit_requires_a_successful_check(recoverable, tmp_path, reply):
    view = recoverable
    view.room_actions, sent = room_computer(tmp_path, reply)
    view.room_actions.status_at = panel.monotonic()
    worker = live_helper(view)
    view.settings["blinds_enabled"] = view.blinds_connected = True
    view.light_problem = "light 2,0 is not answering."
    view.confirm_restart_lights()
    if reply == "timeout":
        view.room_actions.started -= 331
    finish_room_action(view)
    if reply is None:  # contact lost: the room may still be working, so no check until its deadline
        assert view.room_actions.running and not view.recovery_snapshot()["can_check"]
        view.room_actions.lost = None
    assert view.light_state != "ready"
    assert panel_remote.snapshot(view)["can"]["on"]
    assert not view.blind_state()["available"]
    assert view.legacy_entry_blocker()
    assert not view.request("gradient") and not view.request("blind")
    assert on_card(view.recovery).restart_pending
    if not isinstance(reply, dict) or reply["result"] not in ("done", "partial"):
        assert not worker.stdin.getvalue(), "error exits wait for an explicit check"
        detail = view.room_actions.result["detail"]
        assert detail in view.messages[-1] and "Press Check connection" in view.messages[-1]
        view.check_connection()
    finish_restart_check(view, stable=False)
    assert view.ownership_blocked() and on_card(view.recovery).restart_pending
    assert view.legacy_entry_blocker() and not view.auto_restart_due()
    assert not view.restart_lights_blocker()  # the next, stronger restart is the way on
    assert worker.stdin.closed  # it may remember a Sun or Circ from before the restart: the next check starts fresh
    live_helper(view)
    view.check_connection()
    finish_restart_check(view)
    assert not panel_remote.snapshot(view)["can"]["on"] and view.blind_state()["available"]
    assert not view.legacy_entry_blocker() and not view.restart_lights_blocker()
    assert not on_card(view.recovery).restart_pending


@pytest.mark.parametrize("earlier_failure", [False, True])
def test_a_refused_restart_lifts_only_the_block_it_set(recoverable, tmp_path, earlier_failure):
    view = recoverable
    view.room_actions, sent = room_computer(tmp_path, {"result": "refused", "detail": "Sun or Circ is running. Press Stop first."})
    view.room_actions.status_at = panel.monotonic()
    worker = live_helper(view)
    if earlier_failure:
        view.recovery.begin_restart()
    view.confirm_restart_lights()
    finish_room_action(view)
    assert json.loads(worker.stdin.getvalue().splitlines()[-1])["action"] == "check"  # it still reads the lights
    assert view.recovery.restart_pending is earlier_failure


def test_the_room_decides_about_sun_and_circ_when_the_panel_has_no_contact(recoverable, tmp_path):
    view = recoverable
    view.room_actions, sent = room_computer(tmp_path, {"result": "done"})
    view.programme = "Sun"
    live_helper(view)
    assert "Press Stop" in view.restart_lights_blocker()
    view.worker = None
    assert not view.restart_lights_blocker()


def test_a_restart_that_left_the_lights_alone_puts_nothing_back(recoverable, tmp_path):
    view = recoverable
    view.room_actions, sent = room_computer(tmp_path, {"result": "done"})
    view.room_actions.status_at = panel.monotonic()
    live_helper(view)
    view.confirmed_power, view.confirmed_scene = "on", "Fid"
    view.confirm_restart_lights()
    finish_room_action(view)
    assert view.restart is None or not view.restart.restore


def test_a_failed_save_while_coming_back_from_legacy_leaves_check_connection_working(recoverable, card):
    view = recoverable
    view.legacy_returning, card.broken = True, "No space left on device"
    view.command_lost("The light controls stopped.")
    assert view.recovery.error and view.recovery_snapshot()["can_check"]


def test_lights_come_back_by_themselves_after_a_power_action_that_did_not_happen(recoverable, monkeypatch):
    view, checks = recoverable, []
    view.light_state = "disconnected"
    monkeypatch.setattr(view, "check_connection", lambda **unused: checks.append(1))
    now = panel.monotonic()
    view.reconnect_when_due()
    set_clock(monkeypatch, lambda: now + 61)
    view.reconnect_when_due()
    assert checks == [1]


def test_a_blocked_automatic_start_does_not_use_up_its_turn(recoverable, tmp_path):
    view = recoverable
    view.room_actions, _ = room_computer(tmp_path, {"result": "done"})
    view.room_actions.status_at = panel.monotonic()
    view.room_actions.status, view.room_actions.reachable = {"uptime_days": 0, "ros_master": False}, True
    view.light_state, asked = "connecting", []
    view.confirm_restart_lights = asked.append
    view.poll_room_actions()
    assert not asked
    view.light_state = "failed"
    view.poll_room_actions()
    assert asked == ["restart-services"]


def test_restart_checkpoint_is_durable_before_dispatch_and_blocks_on_boot(recoverable, tmp_path, monkeypatch, card):
    view = recoverable
    view.room_actions, sent = room_computer(tmp_path, {"result": "done"})
    view.room_actions.status_at = panel.monotonic()
    view.recovery = LightingRecovery(view.recovery.path)
    card.free.clear()
    view.confirm_restart_lights()
    view.poll_room_actions()
    assert not sent and view.ownership_blocked()
    card.free.set()
    checkpoint = saved_at_once(on_card(view.recovery))
    assert checkpoint.restart_pending
    start = view.room_actions.start

    def start_after_save(verb):
        assert on_card(view.recovery).restart_pending
        return start(verb)

    monkeypatch.setattr(view.room_actions, "start", start_after_save)
    monkeypatch.setattr(view.room_actions, "poll", lambda: None)
    view.poll_room_actions()
    assert sent == ["restart-lights"]
    view.room_actions.process.stdout.close()
    view.room_actions.process = None  # simulate a fresh panel with no SSH child
    view.recovery = checkpoint
    starts = []
    view.start_worker = lambda **kwargs: starts.append(kwargs)
    view.startup_lighting()
    assert view.recovery_snapshot()["status"] == "uncertain" and not starts
    view.check_connection()
    assert starts == [{"check_restart": True}]
    live_helper(view)
    view.recovery_result({"action": "acquire"}, {"state": "ready", "fixtures": 10})
    assert view.pending["action"] == "check" and view.ownership_blocked()
    finish_restart_check(view)
    assert not view.ownership_blocked()


@pytest.mark.parametrize("phase", ["running", "needs check"])
def test_legacy_entry_path_and_remote_commands_share_restart_interlock(recoverable, tmp_path, phase):
    view = recoverable
    view.room_actions, sent = room_computer(tmp_path, {"result": "failed"})
    if phase == "running":
        live_helper(view)
        view.confirm_restart_lights()
    else:
        view.recovery.begin_restart()
    blocker = view.restart_interlock()
    view.show("legacy")
    assert view.page == "home" and view.messages[-1] == blocker
    assert view.page == "home" and view.release_target is None
    finish_room_action(view)


def test_restart_is_refused_on_the_panel_while_a_programme_runs(recoverable, tmp_path):
    view = recoverable
    view.room_actions, sent = room_computer(tmp_path, {"result": "done"})
    live_helper(view)
    view.programme = "Sun"
    view.confirm_restart_lights()
    assert sent == [] and "Press Stop on Sun/Circ first." in view.messages


@pytest.mark.parametrize("failed_poll", ["poll_power", "poll_room_actions", "poll_weather"])
def test_ancillary_poll_failure_keeps_lighting_request_and_other_polls(recoverable, monkeypatch, failed_poll):
    view = recoverable
    worker = live_helper(view)
    assert view.request("check")
    pending = view.pending
    called = []
    names = ["poll_power", "poll_room_actions", "poll_weather"]

    def poll(name):
        called.append(name)
        if name == failed_poll:
            raise RuntimeError("Ancillary poll failed")

    for name in names:
        monkeypatch.setattr(view, name, lambda name=name: poll(name))
    monkeypatch.setattr(select, "select", lambda *unused: ([], [], []))
    REAL_POLL_WORKER(view)
    assert called == names
    assert view.pending is pending and view.light_state == "ready" and not worker.stdin.closed
    assert ("ancillary_poll_error", {"poll": failed_poll, "detail": "Ancillary poll failed"}) in view.events
    assert view.scheduled[-1][0] == 100


def test_a_restart_without_its_note_does_not_start_and_leaves_nothing_blocked(recoverable, tmp_path, card):
    view = recoverable
    view.room_actions, sent = room_computer(tmp_path, {"result": "done"})
    view.room_actions.status_at = panel.monotonic()
    card.broken = "No space left on device"  # found out only now
    view.confirm_restart_lights()
    assert not sent and "Nothing was restarted" in view.messages[-1]
    assert view.restart is None and not view.ownership_blocked()
    live_helper(view)
    view.light_state = "failed"
    view.reconnect_when_due()  # the lights are read again by themselves
    assert view.pending["action"] == "check"


@pytest.mark.parametrize("software, helps_after, tried", [
    (True, 0, []), (True, 1, ["restart-lights"]), (True, 2, ["restart-lights", "restart-services"]),
    (True, 9, ["restart-lights", "restart-services"]), (False, 9, ["restart-services"])])
def test_fix_the_lights_restarts_only_while_they_do_not_answer(recoverable, monkeypatch, software, helps_after, tried):
    view, asked = recoverable, []
    view.room_actions.status = {"ros_master": software}
    monkeypatch.setattr(view, "check_connection", lambda **unused: None)
    monkeypatch.setattr(view, "restart_lights_blocker", lambda: None)
    monkeypatch.setattr(view, "confirm_restart_lights", asked.append)
    view.fix_lights()
    for unused in range(5):
        view.light_state = "ready" if len(asked) >= helps_after else "failed"
        view.step_fix()
    assert asked == tried and view.fixing is None
    assert ("All ten" in view.messages[-1]) == (helps_after < 9)


def test_fix_the_lights_waits_for_the_check_and_stops_at_a_refusal(recoverable, monkeypatch):
    view, asked = recoverable, []
    monkeypatch.setattr(view, "check_connection", lambda **unused: None)
    monkeypatch.setattr(view, "confirm_restart_lights", asked.append)
    view.fix_lights()
    view.light_state = "connecting"
    view.step_fix()
    assert view.fixing and not asked
    view.restart = panel_recovery.Restart("restart-lights", "running", 0, None, 0, False)
    view.room_actions.result = {"verb": "restart-lights", "result": "refused", "detail": "Somebody is using the room."}
    view.restart_answered(view.room_actions.result)
    view.restart, view.light_state = None, "failed"
    view.step_fix()
    assert not asked and view.fixing is None and "Somebody is using the room." in view.messages[-1]


@pytest.fixture
def fixing(recoverable, tmp_path, monkeypatch):
    """Fix the lights with the real light logic and a room computer: run(seconds) lets the panel work,
    `during` holds what happens in the room at each request."""
    view, now = recoverable, [1000.0]
    set_clock(monkeypatch, lambda: now[0])
    key = tmp_path / "scr_room_action"
    key.write_text("test key")
    lights = RoomLights(view)
    computer = RoomComputer(view, lambda: now[0], str(key), ros_master=True, light_service=True)
    done = {"result": "done", "detail": "Room software restarted."}
    computer.replies = {"restart-lights": {"result": "partial", "detail": "9 of 10 lights answer."}, "restart-services": done}
    monkeypatch.setattr(view, "cancel_intent", lambda: setattr(view, "intent_timer", None))

    def fresh_helper(**unused):
        view.worker = None
        lights.__init__(view)

    view.start_worker, popen, during = fresh_helper, computer.popen, {}

    def ssh(command, **options):
        during.get(command[-1], lambda: None)()
        return popen(command, **options)

    view.room_actions.popen = ssh

    def run(seconds):
        for unused in range(int(seconds * 10)):
            now[0] += 0.1
            due, view.scheduled[:] = [item[-1] for item in view.scheduled], []
            for action in due:
                action()
            if view.pending:
                lights.answer()
            view.poll_room_actions()

    return SimpleNamespace(view=view, lights=lights, computer=computer, during=during, run=run)


def test_fix_the_lights_waits_for_a_slow_look_and_puts_the_light_back(fixing):
    view, room, computer = fixing.view, fixing.lights.room, fixing.computer
    room.silent = {(2, 0)}  # one light stays lost whatever is restarted
    fixing.during["restart-lights"] = lambda: setattr(room, "state", dict.fromkeys(room.state, (0,) * 8))  # power cut
    computer.replies["restart-lights"]["power_cycled"] = computer.slow = True
    view.fix_lights()
    fixing.run(5)
    assert not computer.restarts and view.fixing  # what to restart depends on that look
    computer.answer()
    fixing.run(5)
    assert computer.restarts == ["restart-lights"] and view.fixing
    computer.answer()
    fixing.run(5)
    computer.answer()
    fixing.run(5)
    assert computer.restarts == ["restart-lights", "restart-services"] and view.fixing is None
    assert "do not all answer" in view.messages[-1]
    assert view.confirmed_scene == "Fid" and any(room.state[(0, 0)])


@pytest.mark.parametrize("reply, wait", [({"result": "failed", "detail": "It did not stop."}, 5), (None, 340)])
def test_fix_the_lights_looks_again_after_a_restart_that_failed_or_lost_contact(fixing, reply, wait):
    view, room, computer = fixing.view, fixing.lights.room, fixing.computer
    room.silent, computer.replies["restart-lights"] = {(2, 0)}, reply
    fixing.during["restart-lights"] = lambda: setattr(room, "silent", set())  # it came back all the same
    view.fix_lights()
    fixing.run(1)
    if reply is None:
        assert "Lost contact" in view.recovery_snapshot()["detail"]
    fixing.run(wait)
    assert computer.restarts == ["restart-lights"] and view.fixing is None
    assert view.messages[-1] == "All ten lights answer." and not view.ownership_blocked()


def test_fix_the_lights_leaves_somebody_elses_programme_and_the_blinds_alone(fixing):
    view, room, call = fixing.view, fixing.lights.room, fixing.lights.lights.call
    view.recovery._save(blinds_blocked=True)

    def moving(name, *arguments):
        if name == "get_sources":
            room.state = {xy: tuple((value + 1) % 1000 for value in values) for xy, values in room.state.items()}
        return call(name, *arguments)

    fixing.lights.lights.call = moving
    view.fix_lights()
    fixing.run(5)
    assert not fixing.computer.restarts and view.fixing is None
    assert any("Something else is changing the lights" in message for message in view.messages)
    assert view.recovery.state["blinds_blocked"]  # nobody looked at them


def test_fix_the_lights_says_why_it_cannot_go_on(fixing):
    view = fixing.view
    fixing.lights.room.silent, fixing.computer.status = {(2, 0)}, {"result": "none"}
    view.room_actions.popen = lambda *unused, **options: (_ for _ in ()).throw(OSError())
    view.room_actions.reachable = False
    view.fix_lights()
    fixing.run(1)
    assert view.fixing is None and view.messages[-1].startswith("The room computer does not answer.")
