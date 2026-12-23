"""A full or failing card costs records, never the lights."""

import event_journal


def test_helper_receipts_keep_only_current_and_previous_complete_records(tmp_path, monkeypatch):
    import json
    import os
    import scr_touch_panel_lights as lights

    synced = []
    monkeypatch.setattr(lights, "sync_directory", synced.append)
    monkeypatch.setattr(lights.os, "rename", os.replace)  # Linux rename replacement semantics
    path = tmp_path / "helper.jsonl"
    journal = lights.ReceiptJournal(str(path))
    try:
        for number in range(4):
            journal.append({"number": number, "baseline": [0] * 8, "detail": "x" * (3 * 1024 * 1024)})
    finally:
        journal.close()
    assert {p.name for p in tmp_path.iterdir()} == {"helper.jsonl", "helper.jsonl.1"}
    for name, number in (("helper.jsonl", 3), ("helper.jsonl.1", 2)):
        saved = json.loads((tmp_path / name).read_text())
        assert saved["number"] == number and saved["baseline"] == [0] * 8
        assert (tmp_path / name).stat().st_size < 5 * 1024 * 1024
    assert synced == [str(tmp_path), str(tmp_path.parent)] + [str(tmp_path)] * 3


def test_a_full_card_never_stops_the_light_helper(tmp_path, capsys):
    import scr_touch_panel_lights as lights

    journal = lights.ReceiptJournal(str(tmp_path / "missing" / "helper.jsonl"))
    journal.append({"event": "request"})
    journal.close()
    assert "Light receipt unavailable" in capsys.readouterr().err


def test_the_log_is_complete_and_private_and_never_holds_up_the_panel(tmp_path, capsys):
    path = tmp_path / "events.jsonl"
    journal = event_journal.EventJournal(str(path))
    for number in range(500):
        journal.append("%d\n" % number)
    journal.close()
    assert journal.done.wait(3) and not journal.error
    assert path.read_text().split() == [str(number) for number in range(500)]
    journal = event_journal.EventJournal(None)  # without a file it goes to the terminal
    journal.append("shown\n")
    journal.close()
    assert journal.done.wait(3) and capsys.readouterr().out == "shown\n"


def test_a_log_that_cannot_be_written_only_says_so(tmp_path, remote_owner):
    remote_owner.journal = journal = event_journal.EventJournal(str(tmp_path / "missing" / "events.jsonl"))
    assert journal.done.wait(3) and journal.error
    journal.append("later\n")
    assert journal.lines.empty()
    assert "memory card" in remote_owner.room_status()["detail"] and not remote_owner.lights_blocker()
