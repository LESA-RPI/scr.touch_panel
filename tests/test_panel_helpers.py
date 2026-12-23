"""Optional status failures must not interrupt the shared UI polling loop."""

import pytest

from helpers import bare_panel
from panel_common import Job


def test_resource_failure_removes_current_power_claim_until_a_new_reading():
    state = bare_panel()

    def this_panel():
        rows = next(block for block in state.describe("settings/system")[1]["items"][0][0]["blocks"])["items"]
        return next((row["value"], row["tone"]) for row in rows if row["name"] == "This panel")
    healthy = {"ram_available": 100, "ram_total": 1000, "disk_available": 2,
               "temperature": 45, "power": "Under-voltage now.", "power_warning": True}
    state.health_cache = healthy
    assert this_panel()[0].startswith("Low power supply") and this_panel()[1] == "warning"
    state.health_cache = {"error": "Reading failed"}
    assert this_panel() == ("Reading unavailable", "muted")
    state.health_cache = dict(healthy, power="OK", power_warning=False)
    assert this_panel()[0].startswith("100 MB")


@pytest.mark.parametrize("field", ["release_target", "closing", "legacy_stopping_at", "power_busy"])
def test_no_page_opens_while_the_panel_is_being_handed_over(field):
    state = bare_panel(show=lambda page: pytest.fail("Opened " + page))
    state.power_busy = lambda: False
    setattr(state, field, (lambda: True) if field == "power_busy" else True)
    state.go("settings/system")
    assert state.page == "home" and state.parts == {}


@pytest.mark.parametrize("reason", ["escape", "window_close"])
def test_persistent_close_shortcuts_use_the_guarded_original_legacy_path(reason):
    view = bare_panel()
    calls = []
    view.show = calls.append
    view.close(reason)
    assert calls == ["legacy"] and view.closing is None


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
