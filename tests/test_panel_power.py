"""Exercise power commands with injected runners only; never contact the OS."""

from types import SimpleNamespace
import subprocess
import threading

import pytest

from panel_power import PowerActions, BUSCTL
from panel_control import command
from helpers import bare_panel


def result(code=0, text=""):
    return SimpleNamespace(returncode=code, stdout=text)


INTROSPECTION = ".RebootWithFlags method t - -\n.PowerOffWithFlags method t - -\n"


def login1_command(method):
    return [
        BUSCTL, "--system", "--allow-interactive-authorization=no", "call",
        "org.freedesktop.login1", "/org/freedesktop/login1",
        "org.freedesktop.login1.Manager", method, "t", "1",
    ]


def test_capability_probe_never_runs_power_or_prompts_and_keeps_fixed_argv():
    calls = []

    def runner(argv):
        calls.append(argv)
        if argv[0].endswith("busctl"):
            assert argv == [BUSCTL, "--system", "--no-pager",
                "--allow-interactive-authorization=no", "introspect",
                "org.freedesktop.login1", "/org/freedesktop/login1",
                "org.freedesktop.login1.Manager"]
            return result(text=INTROSPECTION)
        assert argv[:4] == ["/usr/bin/sudo", "-n", "-l", "--"]
        assert argv[4:] in (
            login1_command("RebootWithFlags"), login1_command("PowerOffWithFlags"),
        )
        return result()

    power = PowerActions(True, runner)
    power.worker.join(2)
    assert power.phase == "ready" and set(power.commands) == {"reboot", "shutdown"}
    assert len(calls) == 3  # Introspection and two permission listings, no power calls.
    with pytest.raises(RuntimeError):
        power.prepare("arbitrary-command")
    power.prepare("reboot")
    with pytest.raises(RuntimeError):
        power.execute()
    power.phase = "saving"
    # Swap only the runner after the read-only probe to record the single OS call.
    actual = []
    power.runner = lambda argv: (actual.append(argv) or result())
    power.execute()
    power.worker.join(2)
    with pytest.raises(RuntimeError):
        power.execute()
    assert actual == [["/usr/bin/sudo", "-n", "--"] + login1_command("RebootWithFlags")]


@pytest.mark.parametrize("mode", ["unsupported", "wrong-signature", "denied", "timeout"])
def test_unavailable_permissions_never_offer_an_execution_path(mode):
    def runner(argv):
        if mode == "timeout":
            raise subprocess.TimeoutExpired(argv, 8)
        if argv[0] == BUSCTL:
            text = "" if mode == "unsupported" else INTROSPECTION
            if mode == "wrong-signature":text = text.replace("method t", "method b")
            return result(text=text)
        return result(1)

    power = PowerActions(True, runner)
    power.worker.join(2)
    assert power.phase == "unavailable" and not power.commands
    with pytest.raises(RuntimeError):
        power.prepare("shutdown")


@pytest.mark.parametrize("operation,method", [
    ("reboot", "RebootWithFlags"), ("shutdown", "PowerOffWithFlags"),
])
def test_inhibitor_refusal_is_not_retried_or_replaced_with_weaker_power_call(operation, method):
    calls = []
    def refused(argv):
        calls.append(argv)
        # Flag1 asks login1 to reject an active block inhibitor even for root.
        assert argv == ["/usr/bin/sudo", "-n", "--"] + login1_command(method)
        return result(1, "Access denied to root due to active block inhibitor")
    power = PowerActions(runner=refused)
    power.commands = {operation: ["/usr/bin/sudo", "-n", "--"] + login1_command(method)}
    power.phase = "ready";power.prepare(operation);power.phase = "saving"
    power.execute();power.worker.join(2)
    assert power.phase == "failed" and len(calls) == 1
    with pytest.raises(RuntimeError):power.execute()  # only a new press starts it again


def test_probe_requires_existing_permission_for_each_fixed_root_call():
    def runner(argv):
        if argv[0] == BUSCTL:return result(text=INTROSPECTION)
        assert argv[:4] == ["/usr/bin/sudo", "-n", "-l", "--"]
        return result(0 if argv[-3] == "RebootWithFlags" else 1)
    power = PowerActions(True, runner);power.worker.join(2)
    assert power.phase == "ready" and set(power.commands) == {"reboot"}
    with pytest.raises(RuntimeError):power.prepare("shutdown")


def test_uncertain_os_response_is_not_retried():
    calls = []

    def timeout(argv):
        calls.append(argv)
        raise subprocess.TimeoutExpired(argv, 8)

    power = PowerActions(runner=timeout)
    power.commands = {"shutdown": ["fake-poweroff"]}
    power.phase = "ready"
    power.prepare("shutdown")
    power.phase = "saving"
    power.execute()
    power.worker.join(2)
    assert power.phase == "failed" and len(calls) == 1
    with pytest.raises(RuntimeError):
        power.execute()  # only a new press starts it again


class Value:
    def __init__(self):
        self.value = ""

    def get(self):
        return self.value

    def set(self, value):
        self.value = value


@pytest.fixture
def owner():
    panel = bare_panel()
    panel.page, panel.light_state = "system", "ready"
    panel.worker = object()
    panel.power = PowerActions()
    panel.power.commands = {"reboot": ["fake-reboot"], "shutdown": ["fake-poweroff"]}
    panel.power.phase = "ready"
    panel.status_text = Value()
    panel.power_buttons = []
    panel.requests, panel.events, panel.os_calls = [], [], []
    panel.request = lambda action: (panel.requests.append(action) or True)
    panel.emit = lambda event, **args: (
        panel.events.append((event, args)) or len(panel.events)
    )
    panel.journal = SimpleNamespace(error=None)
    settled = threading.Event()
    panel.preferences = SimpleNamespace(error=None, settled=settled)
    panel.power.runner = lambda argv: (panel.os_calls.append(argv) or result())
    return panel


@pytest.mark.parametrize(
    "field,value",
    [
        ("pending", {}),
        ("queued_intent", ("cct",)),
        ("light_state", "failed"),
        ("page", "legacy"),
        ("worker", None),
        ("closing", "signal"),
    ],
)
def test_busy_uncertain_and_legacy_states_refuse_power(owner, field, value):
    # A pending envelope is nonempty in the real controller.
    if field == "pending":
        value = {"id": "pending"}
    setattr(owner, field, value)
    with pytest.raises(RuntimeError):
        owner.request_power("reboot", confirmed=True)
    assert not owner.requests and not owner.os_calls


def test_power_waits_for_confirmed_release_helper_exit_and_durable_saves(owner):
    owner.request_power("reboot", confirmed=True)
    assert owner.requests == ["release"] and not owner.os_calls
    owner.power_cleanup_confirmed = True
    owner.worker = None
    owner.release_target = None
    owner.power_after_release(0)
    assert owner.events[-1][0] == "power_requested" and owner.power.phase == "saving"
    owner.poll_power()
    assert not owner.os_calls
    owner.power_checkpoint_saved = True
    owner.poll_power()
    assert not owner.os_calls
    owner.preferences.settled.set()
    owner.poll_power()
    owner.power.worker.join(2)
    owner.poll_power()
    assert owner.os_calls == [["fake-reboot"]] and owner.power.phase == "executing"


@pytest.mark.parametrize("storage_error", (None, "recovery disk failure"))
def test_power_waits_for_recovery_storage_and_cancels_on_its_failure(owner, storage_error):
    owner.request_power("shutdown", confirmed=True)
    owner.power_cleanup_confirmed = True
    owner.power_after_release(0)
    owner.power_checkpoint_saved = True
    owner.preferences.settled.set()
    owner.recovery = SimpleNamespace(restart_pending=False, pending=True, error=storage_error, state={"status": "normal"})
    owner.poll_power()
    assert not owner.os_calls
    if storage_error:
        assert owner.power.phase == "failed"
    else:
        assert owner.power.phase == "saving"
        owner.recovery.pending = False
        owner.poll_power()
        owner.power.worker.join(2)
        assert owner.os_calls == [["fake-poweroff"]]


@pytest.mark.parametrize("confirmed,code", [(False, 0), (True, 1)])
def test_missing_cleanup_confirmation_cancels_power(owner, confirmed, code):
    owner.request_power("shutdown", confirmed=True)
    owner.power_cleanup_confirmed = confirmed
    owner.power_after_release(code)
    assert owner.power.phase == "failed" and not owner.os_calls


@pytest.mark.parametrize("store", ["journal", "preferences"])
def test_a_full_card_does_not_stop_a_restart(owner, store):
    owner.request_power("shutdown", confirmed=True)
    owner.power_cleanup_confirmed = True
    owner.power_after_release(0)
    owner.power_checkpoint_saved = store != "journal"  # a log that cannot be written never says so
    owner.preferences.settled.set()
    getattr(owner, store).error = "disk failure"
    owner.poll_power()
    owner.power.worker.join(2)
    assert owner.os_calls == [["fake-poweroff"]]


def test_a_refused_restart_can_be_tried_again(owner):
    owner.power.fail("Power action was refused.")
    assert owner.power_snapshot()["available"]
    owner.request_power("reboot", confirmed=True)
    assert owner.power.phase == "restoring"


def test_power_wire_contract_requires_exact_confirmation_and_operation():
    envelope = {
        "id": "power-confirmation-123",
        "session": "session",
        "action": "power",
        "arguments": {"operation": "reboot", "confirmed": True, "acknowledged": True},
    }
    assert command(envelope) == envelope
    for arguments in [
        {"operation": "reboot", "confirmed": True},
        dict(envelope["arguments"], confirmed=False),
        dict(envelope["arguments"], acknowledged=False),
        dict(envelope["arguments"], acknowledged=1),
        dict(envelope["arguments"], operation="arbitrary"),
    ]:
        with pytest.raises(ValueError):
            command(dict(envelope, arguments=arguments))
