"""Room actions run fixed verbs on the room computer and never block the panel."""

import json
import subprocess
import sys
import time
from types import SimpleNamespace

import pytest

from room_actions import RoomActions

STATUS = {"result": "status", "lights_answering": 9, "light_service": True,
          "status_service": False, "memory": {"available_mb": 900, "swap_used_mb": 10},
          "power": {"watts": 500, "outlets": {"Lights": True, "TOF sensors": False, "HVAC": True}}}


def scripted(lines, delay=0.0, exit_code=0):
    """A popen that ignores the ssh command and prints the given lines instead."""
    calls = []
    body = "import sys,time\n" + "".join(
        "print(%r, flush=True); time.sleep(%r)\n" % (line, delay) for line in lines
    ) + "sys.exit(%d)\n" % exit_code

    def popen(command, **kwargs):
        calls.append(command)
        return subprocess.Popen([sys.executable, "-c", body], **kwargs)

    return popen, calls


def finish(actions, seconds=10):
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        result = actions.poll()
        if result is not None:
            return result
        time.sleep(0.05)
    pytest.fail("Room action did not finish")


@pytest.fixture
def key(tmp_path):
    path = tmp_path / "scr_room_action"
    path.write_text("test key")
    return str(path)


def test_unconfigured_panel_never_starts_an_action(tmp_path):
    popen, calls = scripted([])
    assert not RoomActions(None, str(tmp_path / "missing"), popen=popen).start("status")
    assert not RoomActions("room@host", str(tmp_path / "missing"), popen=popen).start("status")
    assert calls == []


def test_only_fixed_verbs_are_sent_with_a_pinned_host_key(key):
    popen, calls = scripted([json.dumps(STATUS)])
    actions = RoomActions("room@host", key, popen=popen)
    assert not actions.start("rm -rf /")
    assert actions.start("status")
    finish(actions)
    command = calls[0]
    assert command[-2:] == ["room@host", "status"]
    assert "StrictHostKeyChecking=yes" in command and "BatchMode=yes" in command


def test_status_becomes_plain_language_rows(key):
    popen, calls = scripted(["not json", json.dumps(STATUS)])
    actions = RoomActions("room@host", key, popen=popen)
    actions.start("status")
    assert finish(actions)["result"] == "status"
    rows = {row["name"]: row for row in actions.rows()}
    assert rows["Ceiling lights"]["text"] == "9 of 10 answering" and rows["Ceiling lights"]["state"] == "missing"
    assert rows["Room software"] == {"name": "Room software", "state": "missing",
                                     "text": "Sun/Circ and TV display stopped"}
    assert "press Restart room software" in rows["Room computer memory"]["text"]
    assert rows["Power strip"]["text"] == "Off: TOF sensors"
    assert actions.status_seen == actions.status_at
    assert not actions.due()


def test_restart_reports_steps_then_its_result(key):
    lines = [json.dumps({"step": "stopping", "detail": "Stopping the light service."}),
             json.dumps({"result": "done", "detail": "Lights restarted; all 10 answer."})]
    popen, calls = scripted(lines, delay=0.3)
    actions = RoomActions("room@host", key, popen=popen)
    assert actions.start("restart-lights") and actions.running == "restart-lights"
    assert not actions.start("status"), "one room action at a time"
    seen = set()
    deadline = time.monotonic() + 10
    result = None
    while result is None and time.monotonic() < deadline:
        result = actions.poll()
        seen.add(actions.progress)
        time.sleep(0.05)
    assert "Stopping the light service." in seen
    assert result["result"] == "done" and result["verb"] == "restart-lights"
    assert actions.running is None and actions.result is result


def test_a_silent_exit_is_reported_as_failed(key):
    popen, calls = scripted([], exit_code=255)
    actions = RoomActions("room@host", key, popen=popen)
    actions.start("restart-lights")
    result = finish(actions)
    assert result["result"] == "failed" and "did not answer" in result["detail"]
    # Contact was lost, not the action: the room may still be restarting, so nothing new may start.
    assert actions.running == "restart-lights" and not actions.start("restart-lights")
    actions.lost = ("restart-lights", 0.0)
    assert actions.running is None


def test_a_hung_action_is_stopped_at_its_deadline(key, monkeypatch):
    import room_actions
    monkeypatch.setitem(room_actions.VERBS, "status", 0.5)
    popen, calls = scripted([json.dumps({"step": "x", "detail": "waiting"})], delay=30)
    actions = RoomActions("room@host", key, popen=popen)
    actions.start("status")
    result = finish(actions, seconds=5)
    assert result["result"] == "failed" and "too long" in result["detail"]
    assert actions.status is None


@pytest.fixture
def room_script(monkeypatch):
    import importlib.util, os
    if sys.platform == "win32":
        monkeypatch.setitem(sys.modules, "fcntl", SimpleNamespace(
            LOCK_EX=1, LOCK_NB=2, flock=lambda *unused: None,
            F_SETFD=2, F_GETFD=1, FD_CLOEXEC=1, fcntl=lambda *unused: 0))
    path = os.path.join(os.path.dirname(__file__), "..", "room", "room_action.py")
    spec = importlib.util.spec_from_file_location("room_action", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.mark.skipif(sys.platform == "win32", reason="the room script uses SIGHUP")
@pytest.mark.parametrize("verb", ["", "bash", "status; reboot", "restart-lights --force"])
def test_room_script_refuses_anything_but_its_fixed_verbs(verb, room_script, monkeypatch, capsys):
    monkeypatch.setenv("SSH_ORIGINAL_COMMAND", verb)
    monkeypatch.setattr(sys, "argv", ["room_action.py"])
    assert room_script.main() == 2
    assert json.loads(capsys.readouterr().out)["result"] == "refused"


@pytest.fixture
def room_service(room_script, tmp_path, monkeypatch):
    script = room_script
    script.STATE = str(tmp_path)
    service = SimpleNamespace(pid=101, events=[], now=0)
    script.programme_running = lambda: False
    script.server_pid = lambda: service.pid
    script.server_pane = lambda pid: ("%2", "python" if service.pid else "bash")
    script.lights = lambda: list(range(10))
    script.answering = lambda: list(range(9))
    script.time = SimpleNamespace(time=lambda: service.now,
                                  sleep=lambda seconds: setattr(service, "now", service.now + seconds))

    def kill(pid, sig):
        service.events.append(("kill", pid, sig))
        service.pid = None

    def run(command, timeout):
        assert command.startswith("tmux send-keys -t %2 ")
        service.events.append("start")
        service.pid = 102
        return 0, ""

    monkeypatch.setattr(script.os, "kill", kill)
    script.run = run
    return service


def test_recent_restart_is_refused_before_contacting_hardware(room_script, tmp_path, capsys):
    room_script.STATE = str(tmp_path)
    (tmp_path / "restart-lights.last").touch()
    room_script.programme_running = lambda: pytest.fail("Cooldown must precede room checks")
    room_script.restart_lights()
    reply = json.loads(capsys.readouterr().out)
    assert reply["result"] == "refused" and "last 5 minutes" in reply["detail"]


@pytest.mark.parametrize("failed_at", ["client", "read"])
def test_restart_refuses_to_stop_service_without_a_pdu_read(room_script, room_service, failed_at, capsys):
    def read(outlet):
        room_service.events.append(("read", outlet))
        raise RuntimeError("sensitive community value")

    def client():
        room_service.events.append("client")
        if failed_at == "client":
            raise RuntimeError("sensitive community value")
        return SimpleNamespace(outlet_on=read)

    room_script.Pdu = client
    room_script.restart_lights()
    output = capsys.readouterr().out
    result = json.loads(output)
    assert "sensitive community value" not in output
    assert result["result"] == "failed" and result["failed_phase"] == "power preflight"
    assert result["outlet_state"] == "unknown" and "was not stopped" in result["detail"]
    assert room_service.events == (["client"] if failed_at == "client" else ["client", ("read", 2)])
    assert room_service.pid == 101


@pytest.mark.parametrize("power_verified", [True, False])
def test_restart_failure_recovers_power_before_starting_the_service(room_script, room_service, power_verified, capsys):
    script, service = room_script, room_service

    class Pdu:
        on, tried = True, False

        def outlet_on(self, outlet):
            if self.tried and not power_verified:
                raise RuntimeError("sensitive community value")
            return self.on

        def switch(self, outlet, on):
            service.events.append(("switch", outlet, on))
            self.on = on
            if on:
                self.tried = True
                raise RuntimeError("sensitive community value")  # the set reply was lost

        wait, restore = script.Pdu.wait, script.Pdu.restore

    script.Pdu, script.settled_readings = Pdu, lambda: ["same", "same"]
    script.restart_lights()
    output = capsys.readouterr().out
    result = json.loads(output.splitlines()[-1])
    assert "sensitive community value" not in output
    switched_on = service.events.count(("switch", 2, True))
    if power_verified:  # the read shows it came back, so the restart simply carries on
        assert result["result"] == "partial" and switched_on == 1 and service.events[-1] == "start"
    else:
        assert result["failed_phase"] == "switching the lights outlet back on"
        assert result["outlet_state"] == "not confirmed on" and not result["service_running"]
        assert switched_on > 5 and "start" not in service.events
        script.restart_lights()  # no cooldown while the room may be dark
        assert "last 5 minutes" not in capsys.readouterr().out


def test_unreachable_room_computer_backs_off_and_says_so(key):
    popen, calls = scripted([], exit_code=255)
    actions = RoomActions("room@host", key, popen=popen)
    actions.status = dict(STATUS)  # an older good reply must not be shown as current
    actions.start("status")
    finish(actions)
    assert not actions.due(), "no ssh retry on every tick"
    assert actions.rows() == [{"name": "Room computer", "state": "missing",
                               "text": "Not reachable · lighting may still work"}]


@pytest.mark.parametrize("sessions, nodes", [
    ("ROS 0\nStatus 0\nwork 0", "/rosout"),         # someone's own terminal session
    ("ROS 1\nStatus 0", "/rosout"),                 # someone is attached
    ("ROS 0\nStatus 0", "/rosout\n/recorder"),      # other software on ROS
])
def test_restart_services_refuses_before_stopping_anything(room_script, tmp_path, sessions, nodes, capsys):
    room_script.STATE = str(tmp_path)
    room_script.programme_running = lambda: False
    commands = []

    def run(command, timeout=20):
        commands.append(command)
        return 0, sessions if command.startswith("tmux list-sessions") else nodes

    room_script.run = run
    room_script.restart_services()
    reply = json.loads(capsys.readouterr().out)
    assert reply["result"] == "refused" and "CSCMS Suite" in reply["detail"]
    assert not any("kill-server" in c for c in commands)
    assert not (tmp_path / "restart-services.last").exists()


@pytest.mark.parametrize("slow, code", [("tmux list-sessions", 124), ("rosnode list", 124), ("rosnode list", 1)])
def test_restart_services_refuses_when_it_cannot_tell_who_is_using_the_room(room_script, tmp_path, slow, code, capsys):
    room_script.STATE = str(tmp_path)
    room_script.port_open = lambda port: True  # ROS runs
    room_script.programme_running = lambda: False
    commands = []

    def run(command, timeout=20):
        commands.append(command)
        if slow in command:
            return code, ""  # 124: timed out
        return 0, "ROS 0\nStatus 0" if command.startswith("tmux list-sessions") else "/rosout"

    room_script.run = run
    room_script.restart_services()
    reply = json.loads(capsys.readouterr().out)
    assert reply["result"] == "refused" and "Nothing was stopped" in reply["detail"]
    assert not any("kill-server" in c for c in commands)


@pytest.mark.parametrize("verb, outlet, on", [("outlet-tof-off", 3, False), ("outlet-hvac-on", 8, True)])
def test_the_room_script_switches_one_outlet_and_reads_it_back(room_script, tmp_path, monkeypatch, capsys, verb, outlet, on):
    script = room_script
    script.STATE = str(tmp_path)
    state = {3: True, 8: False}

    class Pdu:
        wait, restore = script.Pdu.wait, script.Pdu.restore

        def outlet_on(self, number):
            return state[number]

        def switch(self, number, value):
            state[number] = value
            raise RuntimeError("sensitive community value")  # the reply was lost; the reading decides

    script.Pdu = Pdu
    script.VERBS[verb]()
    output = capsys.readouterr().out
    assert json.loads(output.splitlines()[-1])["result"] == "done" and "sensitive" not in output
    assert state[outlet] is on and set(script.SWITCHED.values()) == {3, 8}  # the lights only through their restarts


def test_the_strip_refuses_every_other_outlet(room_script):
    with pytest.raises(ValueError):
        room_script.Pdu.switch(SimpleNamespace(), 5, False)


@pytest.mark.parametrize("allowed", [True, False])
def test_the_room_computer_restarts_only_when_it_can_come_back_alone(room_script, tmp_path, allowed, capsys):
    script = room_script
    script.STATE = str(tmp_path)
    script.programme_running, script.in_use = lambda: False, lambda: None
    script.run = lambda command, timeout=20: (0 if allowed or "autologin" not in command else 1, "")
    started = []
    script.subprocess = SimpleNamespace(Popen=lambda command, **kwargs: started.append(command))
    script.restart_computer()
    reply = json.loads(capsys.readouterr().out)
    assert reply["result"] == ("done" if allowed else "refused") and len(started) == allowed
    assert (tmp_path / "restart-computer.last").exists() is allowed


def test_the_panel_asks_only_for_verbs_the_room_script_has(room_script):
    from room_actions import VERBS
    assert set(VERBS) == set(room_script.VERBS)


def test_climate_comes_from_the_log_and_old_readings_do_not_count(room_script):
    line = "%d.5 INFO [SCR_HVAC_server.py:125(send_message) [topics: /rosout] HVAC message is %s"
    now = int(time.time())
    room_script.run = lambda command, timeout=20: (0, "\n\n".join([
        line % (now - 900, "rh reading is 40.0 RH"), line % (now - 70, "t1 reading is 20.0 degree C"),
        line % (now - 9, "t1 reading is 23.5 degree C"), line % (now - 5, "co2 reading is 400.0 PPM")]))
    assert room_script.climate() == {"temperatures_c": [23.5], "humidity": None, "co2_ppm": 400.0}


def test_a_light_service_that_does_not_stop_never_gets_a_second_one(room_script, tmp_path, capsys):
    script, now, commands = room_script, [0.0], []
    script.STATE = str(tmp_path)
    script.programme_running, script.in_use, script.port_open = lambda: False, lambda: None, lambda port: False
    script.server_pid = lambda: 101
    script.time = SimpleNamespace(time=lambda: now[0], sleep=lambda seconds: now.__setitem__(0, now[0] + seconds),
                                  strftime=time.strftime)
    script.run = lambda command, timeout=20: commands.append(command) or (0, "")
    script.restart_services()
    reply = json.loads(capsys.readouterr().out.splitlines()[-1])
    assert reply["result"] == "failed" and script.START_ROS not in commands
