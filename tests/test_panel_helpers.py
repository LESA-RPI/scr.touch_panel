"""Optional status failures must not interrupt the shared UI polling loop."""

from io import StringIO
import sys
from types import SimpleNamespace

import pytest

from test_scr_touch_panel import journal_panel
from helpers import bare_panel
from panel_common import Job


def test_resource_failure_removes_current_power_claim_until_a_new_reading():
    state = bare_panel()
    state.mode, state.theme, state.health_rendered, state.muted = "health", "light", None, "muted"
    state.refresh_resources = lambda: None
    state.health_details = SimpleNamespace(config=lambda **value: None)
    power = {}
    state.power_label = SimpleNamespace(config=lambda **value: power.update(value))
    healthy = {"ram_available": 100, "ram_total": 1000, "disk_available": 2,
               "temperature": 45, "power": "Under-voltage now.", "power_warning": True}
    state.health_cache = healthy
    state.update_health()
    assert power["text"] == "Low power supply"
    state.health_cache = {"error": "Reading failed"}
    state.update_health()
    assert power == {"text": "", "fg": "muted"}
    state.health_cache = dict(healthy, power="OK", power_warning=False)
    state.update_health()
    assert power["text"] == ""


@pytest.mark.parametrize("field", ["release_target", "closing", "legacy_stopping_at", "power_busy"])
def test_contextual_lighting_help_preserves_busy_navigation_guards(field):
    state = bare_panel()
    state.power_busy = lambda: False
    state.support_page, state.support_step = 3, 2
    state.support_commands_visible = True
    setattr(state, field, (lambda: True) if field == "power_busy" else True)
    state.open_lighting_help()
    assert (state.support_page, state.support_step) == (3, 2)
    assert state.support_commands_visible


def test_power_checkpoint_cannot_claim_acceptance_after_journal_failure():
    def failed(*args, **kwargs):
        raise OSError("Journal is unavailable")

    state = journal_panel(SimpleNamespace(append=failed), "unused")
    with pytest.raises(OSError, match="unavailable"):
        state.emit("power_requested", operation="reboot")
    # Ordinary UI events can report the fault without crashing navigation.
    state.emit("mode_changed", target="room")
    assert "unavailable" in state.status_text.value


@pytest.mark.parametrize("diagnostic", ["closed", "missing", "failed"])
def test_broken_diagnostics_cannot_interrupt_completed_shutdown(monkeypatch, diagnostic):
    class FailedOutput:
        def write(self, text):
            raise OSError("Diagnostic output failed")

    output = StringIO()
    output.close()
    monkeypatch.setattr(sys, "stderr", {
        "closed": output, "missing": None, "failed": FailedOutput(),
    }[diagnostic])
    state = bare_panel()
    state.closed, state.worker = False, None
    state.preferences = SimpleNamespace(
        close=lambda: None, done=SimpleNamespace(is_set=lambda: True),
        error="Settings write failed",
    )
    state.journal = SimpleNamespace(
        closing=True, done=SimpleNamespace(is_set=lambda: True),
        error="Journal write failed",
    )
    destroyed = []
    state.root = SimpleNamespace(
        destroy=lambda: destroyed.append(True), tk=SimpleNamespace(call=lambda *args: ()))
    state.poll_journal = lambda: None
    state.finish_close()
    assert state.closed and destroyed == [True]


@pytest.mark.parametrize("reason", ["escape", "window_close"])
def test_persistent_close_shortcuts_use_the_guarded_original_legacy_path(reason):
    view = bare_panel()
    calls = []
    view.show = calls.append
    view.close(reason)
    assert calls == ["original"] and view.closing is None


def test_a_background_job_reports_its_result_or_its_problem_once():
    def slow(value):
        if value is None:
            raise TimeoutError("no network")
        return value

    job = Job(slow)
    for argument, answer in ((3, (3, None)), (None, (None, "no network"))):
        job.start(argument)
        job.thread.join(2)
        assert job.take() == answer and job.take() is None
