"""Connection checks observe the room without claiming or restoring control."""

import builtins
import json
import os
import sys
from types import SimpleNamespace

import pytest

from test_scr_touch_panel import Room, adapter


class Programmes:
    def stop(self):
        pytest.fail("A connection check must not stop a programme")

    def start(self, name):
        pytest.fail("A connection check must not start a programme")


class LegacyProgrammes:
    def __init__(self, stop=None):
        self.requests, self.on_stop = [], stop

    def stop(self):
        self.requests.append("stop")
        if self.on_stop:
            self.on_stop()

    def start(self, name):
        pytest.fail("Returning from Legacy must not start a programme")


def observer(room, **kwargs):
    return adapter.Lights(room.call, observe_only=True, programmes=Programmes(),
                          sleep=lambda seconds: None, **kwargs)


@pytest.mark.parametrize("preset", ["Off", "Fid", "Sat", "Dul", None])
def test_check_reads_each_fixture_twice_and_preserves_any_scene(preset):
    room = Room()
    room.state = (dict.fromkeys(room.state, adapter.setter_words(adapter.PRESETS[preset]))
                  if preset else
                  {xy: tuple(index * 1000 + channel for channel in range(8))
                   for index, xy in enumerate(sorted(room.state))})
    original, reads = dict(room.state), []
    original_call = room.call

    def call(name, *args):
        reads.append((name, args))
        return original_call(name, *args)

    room.call = call
    lights = observer(room)
    result = lights.check()
    assert result["state"] == "checked" and result["stable"]
    assert result["fixtures"] == 10 and result["baseline"] == preset
    assert result["fixture_words"] == [[list(xy), list(values)]
                                        for xy, values in sorted(original.items())]
    assert result["power"] == ("off" if preset == "Off" else "on")
    assert result["manual_blocked"] and result["observation_only"]
    assert result["ownership_verified"] is False
    assert not result["capabilities"]["programmes"]
    assert reads.count(("get_lights", ())) == 2
    assert all(reads.count(("get_sources", xy)) == 2 for xy in adapter.COORDINATES)
    assert len(reads) == 22
    assert lights.baseline is lights.current is None
    assert lights.release()["preserved"]
    assert room.state == original and not room.writes


@pytest.mark.parametrize("persistent", [False, True])
def test_observer_rejects_all_actuators_and_acquisition_even_with_keep_settings(persistent):
    room = Room()
    lights = observer(room, keep_settings=persistent, blinds_connected=True)
    actions = [lights.acquire, lights.apply_gradient, lights.prepare_manual,
               lights.stop_programmes, lambda: lights.run_programme("Sun"),
               lambda: lights.run_programme("Stop"), lambda: lights.move_blinds("close"),
               lambda: lights.apply("channels", {"values": [0] * 8}),
               lambda: lights.apply("cct", {"cct": 3500, "intensity": 200})]
    for action in actions:
        with pytest.raises(ValueError):
            action()
    assert not room.writes
    assert lights.release()["preserved"]


def test_unstable_check_is_unconfirmed_and_never_stops_programmes_or_restores():
    room, scans = Room(), []
    original_call = room.call

    def call(name, *args):
        if name == "get_lights":
            scans.append(True)
            if len(scans) == 2:
                room.state[min(room.state)] = (1,) * 8
        return original_call(name, *args)

    room.call = call
    lights = observer(room)
    result = lights.check()
    assert result["state"] == "failed" and result["stable"] is False
    assert result["manual_blocked"] and result["ownership_verified"] is False
    assert lights.release()["preserved"] and not room.writes


@pytest.mark.parametrize("programme", ["Sun", "Circ"])
def test_check_of_requested_programme_reads_only_identities_and_keeps_stop_usable(programme):
    room, programmes = Room(), LegacyProgrammes()
    programmes.start = programmes.requests.append
    lights = adapter.Lights(room.call, keep_settings=True, programmes=programmes,
                            sleep=lambda seconds: None)
    lights.acquire()
    lights.run_programme(programme)
    before_check = list(programmes.requests)
    calls = []

    def identity_only(name, *args):
        calls.append(name)
        assert name == "get_lights", "Changing programme drives must not be read"
        return room.call(name, *args)

    lights.call = identity_only
    result = lights.check()
    assert result["state"] == "checked" and result["stable"] is False
    assert result["programme"] == programme and result["programme_confirmed"] is False
    assert result["manual_blocked"] and result["ownership_verified"] is False
    assert result["outcome_unknown"] is False and not lights.failed
    assert "Stop for a stable drive check" in result["detail"] and "unverified" in result["detail"]
    assert not {"power", "baseline", "fixture_words"} & result.keys()
    assert lights.current is None and calls == ["get_lights"]
    assert programmes.requests == before_check and not room.writes
    calls.clear()

    def stable_read(name, *args):
        calls.append(name)
        return room.call(name, *args)

    lights.call = stable_read
    stopped = lights.run_programme("Stop")
    assert stopped["state"] == "completed" and stopped["programme"] is None
    assert not stopped["manual_blocked"] and programmes.requests == before_check + ["stop"]
    assert calls.count("get_lights") == 2 and calls.count("get_sources") == 20
    assert not room.writes


@pytest.mark.parametrize("identities", [list(adapter.COORDINATES)[:-1],
                                       [(0, 0)] * 10,
                                       list(adapter.COORDINATES)[:-1] + [(9, 9)]])
def test_requested_programme_identity_check_rejects_missing_duplicate_or_foreign_fixtures(identities):
    calls = []

    def call(name, *args):
        calls.append(name)
        assert name == "get_lights"
        return SimpleNamespace(lights=[v for xy in identities for v in xy])

    lights = adapter.Lights(call, keep_settings=True)
    lights.programme = "Circ"
    with pytest.raises(ValueError, match="identities"):
        lights.check()
    assert lights.failed and calls == ["get_lights"]


@pytest.mark.parametrize("previous_failure", ["failed", "blinds_failed"])
def test_programme_check_never_clears_a_previous_uncertain_result(previous_failure):
    room = Room()
    lights = adapter.Lights(room.call, keep_settings=True, sleep=lambda seconds: None)
    lights.acquire()
    lights.programme, lights.current = "Sun", None
    setattr(lights, previous_failure, True)
    scans = []

    def changing(name, *args):
        if name == "get_lights":
            scans.append(True)
            room.state[min(room.state)] = (len(scans) * 1000,) * 8
        return room.call(name, *args)

    lights.call = changing
    result = lights.check()
    assert result["state"] == "failed" and result["outcome_unknown"]
    assert result["manual_blocked"] and getattr(lights, previous_failure)
    with pytest.raises(ValueError, match="unknown"):
        lights.release()
    assert not room.writes


def test_requested_programme_read_error_still_latches_failure_without_stopping_or_retrying():
    room, programmes = Room(), LegacyProgrammes()
    lights = adapter.Lights(room.call, keep_settings=True, programmes=programmes)
    lights.acquire()
    lights.programme, lights.current = "Circ", None

    def timeout(name, *args):
        raise TimeoutError("Fixture readback expired")

    lights.call = timeout
    with pytest.raises(TimeoutError, match="expired"):
        lights.check()
    assert lights.failed and lights.programme == "Circ"
    with pytest.raises(ValueError, match="unavailable"):
        lights.run_programme("Stop")
    assert not programmes.requests and not room.writes


@pytest.mark.parametrize("programme", [None, "Sun"])
def test_unstable_static_owner_check_still_latches_failure(programme):
    room = Room()
    lights = adapter.Lights(room.call, keep_settings=True, sleep=lambda seconds: None)
    lights.acquire()
    lights.programme = programme  # A retained current drive is still a static ownership claim.
    scans = []

    def changing(name, *args):
        if name == "get_lights":
            scans.append(True)
            room.state[min(room.state)] = (len(scans) * 1000,) * 8
        return room.call(name, *args)

    lights.call = changing
    result = lights.check()
    assert result["state"] == "failed" and result["stable"] is False
    assert result["outcome_unknown"] and lights.failed and not room.writes


@pytest.mark.parametrize("identities", [list(adapter.COORDINATES)[:-1],
                                       [(0, 0)] * 10,
                                       list(adapter.COORDINATES)[:-1] + [(9, 9)]])
def test_check_rejects_missing_duplicate_or_foreign_fixture_identities(identities):
    calls = []

    def call(name, *args):
        calls.append(name)
        return SimpleNamespace(lights=[v for xy in identities for v in xy])

    lights = adapter.Lights(call, observe_only=True)
    with pytest.raises(ValueError, match="identities"):
        lights.check()
    assert calls == ["get_lights"]
    assert lights.release()["preserved"]


@pytest.mark.parametrize("persistent", [False, True])
def test_failed_read_does_not_restore_or_grant_control(persistent):
    room = Room()
    lights = observer(room, keep_settings=persistent)

    def timeout(name, *args):
        raise RuntimeError("Whole lighting operation exceeded 30 seconds")

    lights.call = timeout
    with pytest.raises(RuntimeError, match="30 seconds"):
        lights.check()
    assert lights.release()["preserved"] and not room.writes
    assert lights.capabilities()["manual_blocked"]


def test_later_matching_check_cannot_clear_an_uncertain_write():
    room = Room()
    lights = adapter.Lights(room.call, keep_settings=True, sleep=lambda seconds: None)
    lights.acquire()
    room.lose_response = True
    with pytest.raises(TimeoutError):
        lights.apply("channels", {"values": list(adapter.PRESETS["Sat"])})
    result = lights.check()
    assert result["stable"] and result["state"] == "failed"
    assert result["baseline"] == "Sat" and result["outcome_unknown"]
    assert lights.failed and result["manual_blocked"]
    with pytest.raises(ValueError, match="unknown"):
        lights.release()
    assert len(room.writes) == 1


def test_room_check_adopts_a_stable_external_change():
    room = Room()
    lights = adapter.Lights(room.call, keep_settings=True, sleep=lambda seconds: None)
    lights.acquire()
    room.state = dict.fromkeys(room.state, adapter.setter_words(adapter.PRESETS["Dul"]))
    result = lights.check()
    assert result["stable"] and result["state"] == "checked"
    assert result["baseline"] == "Dul" and not result["manual_blocked"]
    assert lights.current == room.state and not lights.failed
    assert lights.apply("channels", {"values": [0] * 8})["state"] == "completed"


def test_bounded_trial_check_still_blocks_after_external_change():
    room = Room()
    lights = adapter.Lights(room.call, sleep=lambda seconds: None)
    lights.acquire()
    expected = dict(lights.current)
    room.state = dict.fromkeys(room.state, adapter.setter_words(adapter.PRESETS["Dul"]))
    result = lights.check()
    assert result["stable"] and result["state"] == "failed"
    assert lights.current == lights.baseline == expected and lights.failed
    assert not room.writes


def test_check_timeout_blocks_bounded_trial_from_automatic_restore():
    room = Room()
    lights = adapter.Lights(room.call, sleep=lambda seconds: None)
    lights.acquire()
    lights.apply("channels", {"values": list(adapter.PRESETS["Sat"])})

    def timeout():
        raise TimeoutError("No fixture response")

    lights.read = timeout
    with pytest.raises(TimeoutError):
        lights.check()
    with pytest.raises(ValueError, match="unknown"):
        lights.release()
    assert len(room.writes) == 1


@pytest.mark.parametrize("preset", ["Off", "Fid", None])
def test_legacy_return_stops_programmes_and_reads_exactly_twice_without_changing_scene(preset):
    room = Room()
    room.state = (dict.fromkeys(room.state, adapter.setter_words(adapter.PRESETS[preset]))
                  if preset else
                  {xy: tuple(index * 1000 + channel for channel in range(8))
                   for index, xy in enumerate(sorted(room.state))})
    original, calls = dict(room.state), []
    programmes = LegacyProgrammes()

    def call(name, *args):
        calls.append((name, args))
        assert programmes.requests == ["stop"]
        return room.call(name, *args)

    lights = adapter.Lights(call, keep_settings=True, programmes=programmes,
                            sleep=lambda seconds: None)
    result = lights.return_legacy()
    assert result["state"] == "ready" and result["manual_blocked"] is False
    assert result["baseline"] == preset and result["fixtures"] == 10
    assert result["power"] == ("off" if preset == "Off" else "on")
    assert result["fixture_words"] == [[list(xy), list(values)]
                                        for xy, values in sorted(original.items())]
    assert calls.count(("get_lights", ())) == 2
    assert all(calls.count(("get_sources", xy)) == 2 for xy in adapter.COORDINATES)
    assert len(calls) == 22 and not room.writes
    assert lights.release()["preserved"] and room.state == original


def test_manual_write_stops_a_requested_programme_first():
    room = Room()

    def stop():
        room.state = dict.fromkeys(room.state, adapter.setter_words(adapter.PRESETS["Sat"]))

    programmes = LegacyProgrammes(stop)
    programmes.start = lambda name: None
    lights = adapter.Lights(room.call, keep_settings=True, programmes=programmes,
                            sleep=lambda seconds: None)
    lights.acquire()
    lights.run_programme("Sun")
    programmes.requests.clear()
    result = lights.apply("channels", {"values": list(adapter.PRESETS["Off"])})
    assert result["state"] == "completed" and result["words"] == [0] * 8
    assert programmes.requests == ["stop"] and room.writes == [adapter.PRESETS["Off"]]
    assert not lights.failed and lights.release()["preserved"]


def test_room_change_stops_programmes_before_overriding_an_external_change():
    """Lights changed overnight or at the wall; the user's choice still applies."""
    room, programmes = Room(), LegacyProgrammes()
    lights = adapter.Lights(room.call, keep_settings=True, programmes=programmes,
                            sleep=lambda seconds: None)
    lights.acquire()
    room.state = dict.fromkeys(room.state, adapter.setter_words(adapter.PRESETS["Fid"]))
    result = lights.apply("channels", {"values": list(adapter.PRESETS["Off"])})
    assert result["state"] == "completed" and not lights.failed
    assert programmes.requests == ["stop"] and room.writes == [adapter.PRESETS["Off"]]


def test_bounded_trial_external_change_blocks_before_setter():
    room = Room()
    lights = adapter.Lights(room.call, sleep=lambda seconds: None)
    lights.acquire()
    room.state = dict.fromkeys(room.state, adapter.setter_words(adapter.PRESETS["Sat"]))
    with pytest.raises(ValueError, match="ownership lost"):
        lights.apply("channels", {"values": list(adapter.PRESETS["Off"])})
    assert lights.failed and not room.writes
    with pytest.raises(ValueError, match="unknown"):
        lights.release()


@pytest.mark.parametrize("failure", ["stop", "after_stop_read", "unstable"])
def test_programme_cleanup_failure_latches_without_setter_restore_or_replay(failure):
    room, reads = Room(), []

    def stop():
        if failure == "stop":
            raise TimeoutError("Programme stop response lost")

    programmes = LegacyProgrammes(stop)
    programmes.start = lambda name: None

    def call(name, *args):
        if name == "get_lights":
            reads.append(True)
            if failure == "after_stop_read" and programmes.requests:
                raise TimeoutError("Fixture readback expired")
            if failure == "unstable" and programmes.requests and len(reads) == 2:
                room.state[min(room.state)] = (1,) * 8
        return room.call(name, *args)

    lights = adapter.Lights(room.call, keep_settings=True, programmes=programmes,
                            sleep=lambda seconds: None)
    lights.acquire()
    lights.programme, lights.current = "Sun", None  # A requested programme may be running.
    lights.call = call
    error = ValueError if failure == "unstable" else TimeoutError
    detail = "still changing" if failure == "unstable" else "expired|response lost"
    with pytest.raises(error, match=detail):
        lights.apply("channels", {"values": list(adapter.PRESETS["Off"])})
    assert lights.failed and not room.writes and programmes.requests == ["stop"]
    previous_reads = list(reads)
    with pytest.raises(ValueError, match="unavailable"):
        lights.apply("channels", {"values": list(adapter.PRESETS["Off"])})
    with pytest.raises(ValueError, match="unknown"):
        lights.release()
    assert programmes.requests == ["stop"] and reads == previous_reads and not room.writes


@pytest.mark.parametrize("persistent, observing, configured", [
    (False, False, True), (True, True, True), (True, False, False),
])
def test_legacy_return_requires_persistent_writable_configured_status(
    persistent, observing, configured,
):
    room, programmes = Room(), LegacyProgrammes()
    lights = adapter.Lights(room.call, keep_settings=persistent, observe_only=observing,
                            programmes=programmes if configured else None)
    with pytest.raises(ValueError, match="requires"):
        lights.return_legacy()
    assert lights.failed and not room.writes and not programmes.requests
    if observing:
        assert lights.release()["preserved"]
    else:
        with pytest.raises(ValueError, match="unknown"):
            lights.release()


def test_legacy_return_lost_stop_response_latches_failure_without_fixture_reads_or_retry():
    room = Room()

    def timeout():
        raise TimeoutError("Status stop response lost")

    programmes = LegacyProgrammes(timeout)
    reads = []

    def call(name, *args):
        reads.append(name)
        return room.call(name, *args)

    lights = adapter.Lights(call, keep_settings=True, programmes=programmes)
    with pytest.raises(TimeoutError, match="response lost"):
        lights.return_legacy()
    with pytest.raises(ValueError, match="requires"):
        lights.return_legacy()
    with pytest.raises(ValueError, match="unknown"):
        lights.release()
    assert programmes.requests == ["stop"] and reads == [] and not room.writes


def test_legacy_return_unstable_readback_fails_without_retry_or_restore():
    room, scans = Room(), []

    def call(name, *args):
        if name == "get_lights":
            scans.append(True)
            if len(scans) == 2:
                room.state[min(room.state)] = (1,) * 8
        return room.call(name, *args)

    programmes = LegacyProgrammes()
    lights = adapter.Lights(call, keep_settings=True, programmes=programmes,
                            sleep=lambda seconds: None)
    with pytest.raises(ValueError, match="still changing"):
        lights.return_legacy()
    assert lights.failed and lights.baseline is None
    with pytest.raises(ValueError, match="unknown"):
        lights.release()
    assert programmes.requests == ["stop"] and len(scans) == 2 and not room.writes


def test_legacy_return_read_timeout_never_retries_stop_or_changes_fixtures():
    room, reads = Room(), []

    def call(name, *args):
        reads.append(name)
        raise TimeoutError("Fixture readback expired")

    programmes = LegacyProgrammes()
    lights = adapter.Lights(call, keep_settings=True, programmes=programmes,
                            sleep=lambda seconds: None)
    with pytest.raises(TimeoutError):
        lights.return_legacy()
    assert lights.failed and programmes.requests == ["stop"]
    assert reads == ["get_lights"] and not room.writes


@pytest.mark.parametrize("code, name", [(500, "sun"), (202, "other")])
def test_legacy_return_rejects_unmatched_or_failed_http_stop(monkeypatch, code, name):
    import urllib.request

    requests = []

    def open_request(request, timeout):
        requests.append(request.full_url)
        return SimpleNamespace(getcode=lambda: code,
                               read=lambda size: json.dumps({"name": name}).encode(),
                               close=lambda: None)

    monkeypatch.setattr(urllib.request, "urlopen", open_request)
    room = Room()
    programmes = adapter.StatusProgrammes("http://status.invalid")
    lights = adapter.Lights(room.call, keep_settings=True, programmes=programmes)
    with pytest.raises(ValueError, match="accept|match"):
        lights.return_legacy()
    assert lights.failed and len(requests) == 1 and not room.writes


@pytest.mark.parametrize("mode", ["stable", "changing", "timeout", "budget"])
def test_observation_main_loop_never_dispatches_a_write_or_restores(
    tmp_path, monkeypatch, capsys, mode,
):
    """Exercise the actual CLI, protocol and finally path with fake ROS only."""
    import xmlrpc.client

    room, calls, reads, now = Room(), [], [], [100.0]
    original_call = room.call

    def service(name, unused_type):
        assert name in ("get_lights", "get_sources")

        def invoke(*args):
            calls.append((name, args))
            if mode == "timeout":
                raise TimeoutError("No fixture response")
            if name == "get_lights":
                reads.append(True)
                if mode == "changing" and len(reads) == 2:
                    room.state[min(room.state)] = (1,) * 8
                if mode == "budget":
                    now[0] += 31
            return original_call(name, *args)

        return invoke

    monkeypatch.setitem(sys.modules, "fcntl", SimpleNamespace(
        LOCK_EX=1, LOCK_NB=2, flock=lambda *args: None))
    monkeypatch.setitem(sys.modules, "rospy", SimpleNamespace(
        init_node=lambda *args, **kwargs: None, ServiceProxy=service))
    service_types = SimpleNamespace(**{name: object for name in (
        "GetLights", "GetSources", "OctaLight_sourcesAll", "OctaLight_CCTAll",
        "OctaLight_sources", "BlindLiftAll", "BlindTiltAll")})
    monkeypatch.setitem(sys.modules, "scr_control", SimpleNamespace(srv=service_types))
    monkeypatch.setitem(sys.modules, "scr_control.srv", service_types)
    monkeypatch.setattr(xmlrpc.client, "ServerProxy", lambda *args: SimpleNamespace(
        getSystemState=lambda *args: [1, "ok", [[], [], []]]))
    monkeypatch.setattr(adapter, "StatusProgrammes", lambda *args: pytest.fail(
        "An observation process must not connect a programme actuator"))
    monkeypatch.setattr(adapter, "clock", lambda: now[0])
    monkeypatch.setattr(adapter.signal, "SIGALRM", 14, raising=False)
    monkeypatch.setattr(adapter.signal, "alarm", lambda *args: None, raising=False)
    monkeypatch.setattr(adapter.signal, "signal", lambda *args: None)
    monkeypatch.setattr(adapter.os, "getppid", lambda: 123)
    monkeypatch.setattr(adapter.socket, "setdefaulttimeout", lambda *args: None)
    monkeypatch.setenv("ROS_MASTER_URI", "http://room.invalid:11311")
    monkeypatch.setattr(sys, "argv", ["helper", "--observe-only", "--receipt",
        str(tmp_path / "receipt.jsonl"), "--parent-pid", "123", "--expected-master",
        "http://room.invalid:11311", "--status-url", "http://status.invalid"])

    # Keep lock and directory durability operations local and portable to Windows.
    real_open, real_os_open = builtins.open, os.open
    directory_file = tmp_path / "directory"
    directory_file.write_text("")
    monkeypatch.setattr(builtins, "open", lambda path, *args, **kwargs: real_open(
        str(tmp_path / "owner.lock") if path == "/tmp/scr-panel-light-owner.lock" else path,
        *args, **kwargs))
    monkeypatch.setattr(adapter.os, "O_DIRECTORY", 0, raising=False)
    monkeypatch.setattr(adapter.os, "open", lambda path, flags, *args: real_os_open(
        str(directory_file) if os.path.isdir(path) else path, flags, *args))
    monkeypatch.setattr(adapter.os, "fsync", lambda descriptor: None)

    ready, supplied = [False], [False]
    stdin = SimpleNamespace(fileno=lambda: 99)
    monkeypatch.setattr(sys, "stdin", stdin)

    def select(streams, writes, errors, timeout):
        if timeout:
            ready[0] = True
        return ([stdin] if ready[0] else [], [], [])

    def read(descriptor, size):
        assert descriptor == 99
        ready[0] = False
        if supplied[0]:
            return b""
        supplied[0] = True
        return (json.dumps({"version": 1, "action": "check", "request_id": "check:1",
                            "sent_monotonic_s": now[0]}) + "\n").encode("utf-8")

    monkeypatch.setattr(adapter.select, "select", select)
    monkeypatch.setattr(adapter.os, "read", read)
    assert adapter.main() == 0
    output = [json.loads(line) for line in capsys.readouterr().out.splitlines()]
    assert output[0]["observation_only"] and output[0]["manual_blocked"]
    result = output[1]
    assert result["state"] == ("checked" if mode == "stable" else "failed")
    assert result["stable"] is (mode == "stable")
    assert result["manual_blocked"] and not room.writes
    journal = [json.loads(line) for line in (tmp_path / "receipt.jsonl").read_text().splitlines()]
    assert journal[-1]["event"] == "closed"
    assert journal[-1]["result"]["preserved"]
    assert journal[-1]["result"]["restored"] is False
    assert calls and all(name in ("get_lights", "get_sources") for name, args in calls)


class OfflineProgrammes:
    """Status refused the connection: no Kill or Run request was delivered."""

    def __init__(self):
        self.requests = []

    def stop(self):
        self.requests.append("stop")
        raise adapter.StatusOffline(adapter.STATUS_OFFLINE)

    def start(self, name):
        pytest.fail("An offline Status cannot start a programme")


def test_status_offline_still_allows_on_off_when_lights_are_steady():
    room, programmes = Room(), OfflineProgrammes()
    lights = adapter.Lights(room.call, keep_settings=True, programmes=programmes,
                            sleep=lambda seconds: None)
    lights.acquire()
    result = lights.apply("channels", {"values": list(adapter.PRESETS["Fid"])})
    assert result["state"] == "completed" and not lights.failed
    assert programmes.requests == ["stop"] and room.writes == [adapter.PRESETS["Fid"]]


def test_status_offline_leaves_changing_lights_alone():
    room, programmes = Room(), OfflineProgrammes()
    lights = adapter.Lights(room.call, keep_settings=True, programmes=programmes,
                            sleep=lambda seconds: None)
    lights.acquire()
    original_call, reads = room.call, []

    def call(name, *args):  # A Sun/Circ process still running changes every read.
        if name == "get_lights":
            reads.append(True)
            room.state[min(room.state)] = (len(reads),) * 8
        return original_call(name, *args)

    lights.call = call
    with pytest.raises(ValueError, match="offline. Lights are changing"):
        lights.apply("channels", {"values": list(adapter.PRESETS["Off"])})
    assert not room.writes


def test_status_offline_programme_request_is_reported_without_uncertainty():
    room, programmes = Room(), OfflineProgrammes()
    lights = adapter.Lights(room.call, keep_settings=True, programmes=programmes,
                            sleep=lambda seconds: None)
    lights.acquire()
    with pytest.raises(adapter.StatusOffline, match="Lights unchanged"):
        lights.run_programme("Sun")
    assert not lights.failed and not room.writes and lights.programme is None
    stopped = lights.run_programme("Stop")
    assert stopped["state"] == "completed" and "offline" in stopped["detail"]
    assert lights.apply("channels", {"values": list(adapter.PRESETS["Off"])})["state"] == "completed"


def test_legacy_return_with_status_offline_confirms_steady_lights():
    room, programmes = Room(), OfflineProgrammes()
    lights = adapter.Lights(room.call, keep_settings=True, programmes=programmes,
                            sleep=lambda seconds: None)
    result = lights.return_legacy()
    assert result["state"] == "ready" and result["manual_blocked"] is False
    assert programmes.requests == ["stop"] and not room.writes


def test_refused_status_connection_is_recognised_as_offline():
    import socket as sockets
    probe = sockets.socket()
    probe.bind(("127.0.0.1", 0))
    port = probe.getsockname()[1]
    probe.close()  # Nothing listens here, so the connection is refused.
    client = adapter.StatusProgrammes("http://127.0.0.1:%d" % port)
    with pytest.raises(adapter.StatusOffline):
        client.stop()


class SilentRoom(Room):
    """Light 2,0 is off the network: the room service answers `sources: []` for it."""

    def __init__(self, silent=((2, 0),)):
        super().__init__()
        self.silent = set(silent)

    def call(self, name, *args):
        if name == "get_sources" and tuple(args) in self.silent:
            return SimpleNamespace(sources=[])
        if name == "sources":
            assert tuple(args[8:]) not in self.silent, "A silent light must not be written"
            self.writes.append(tuple(args))
            self.state[tuple(args[8:])] = adapter.setter_words(args[:8])
            return SimpleNamespace(cmdstr=str(list(args[:8])))
        return super().call(name, *args)


def persistent(room, programmes=None):
    return adapter.Lights(room.call, keep_settings=True,
                          programmes=programmes or LegacyProgrammes(),
                          sleep=lambda seconds: None)


def test_one_silent_light_still_returns_from_legacy_and_names_it():
    room = SilentRoom()
    lights = persistent(room)
    result = lights.return_legacy()
    assert result["state"] == "ready" and result["manual_blocked"] is False
    assert result["fixtures"] == 10 and result["silent"] == [[2, 0]]
    assert len(result["fixture_words"]) == 9 and not room.writes


def test_one_silent_light_still_allows_on_off_confirmed_on_the_rest():
    room = SilentRoom()
    lights = persistent(room)
    lights.acquire()
    result = lights.apply("channels", {"values": list(adapter.PRESETS["Off"])})
    assert result["state"] == "completed" and result["silent"] == [[2, 0]]
    assert not lights.failed and room.writes == [adapter.PRESETS["Off"]]


def test_gradient_skips_a_silent_light():
    room = SilentRoom()
    lights = persistent(room)
    lights.gradient_connected = True
    lights.acquire()
    result = lights.apply_gradient()
    assert result["state"] == "completed" and len(room.writes) == 9
    assert all(tuple(write[8:]) != (2, 0) for write in room.writes)


def test_three_silent_lights_fail_the_read():
    room = SilentRoom(silent=((0, 0), (2, 0), (5, 2)))
    with pytest.raises(ValueError, match="3 of 10 lights are not answering"):
        persistent(room).acquire()


def test_a_light_answering_only_one_read_is_named_not_called_a_scene_change():
    room, answers = SilentRoom(silent=()), []
    original = room.call

    def call(name, *args):
        if name == "get_sources" and tuple(args) == (2, 0):
            answers.append(True)
            if len(answers) > 1:
                return SimpleNamespace(sources=[])
        return original(name, *args)

    room.call = call
    result = observer(room).check()
    assert result["state"] == "failed" and result["detail"] == adapter.FLAPPING


def test_a_hanging_light_is_named_and_still_uncertain():
    room = Room()
    original = room.call

    def call(name, *args):
        if name == "get_sources" and tuple(args) == (2, 0):
            raise RuntimeError("Lighting service deadline expired; outcome may be unknown")
        return original(name, *args)

    lights = adapter.Lights(call, keep_settings=True, programmes=LegacyProgrammes(),
                            sleep=lambda seconds: None)
    with pytest.raises(RuntimeError):
        lights.check()
    assert lights.reading == (2, 0) and lights.failed


def test_light_problem_wording():
    from panel_common import light_problem
    assert light_problem({"state": "ready", "silent": [[2, 0]]}) == (
        "9 of 10 lights answer; light 2,0 is not answering. Check its power and network cable.")
    assert light_problem({"state": "failed", "fixture": [2, 0], "silent": []}) == (
        "Light 2,0 did not answer. Check its power and network cable.")
    assert light_problem({"state": "ready", "silent": []}, "old") == ""
    assert light_problem({"state": "failed"}, "old") == "old"
    assert light_problem({"state": "ready", "silent": [["x", 0]]}) == ""
