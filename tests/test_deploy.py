"""The deploy script reads the panel's own answers, so a renamed field shows up here, not in the room."""

import os
from types import SimpleNamespace

import pytest

import deploy
from panel_remote import snapshot


def test_the_deploy_script_understands_the_panel(remote_owner):
    state = dict(snapshot(remote_owner), available=True)
    assert deploy.ready(state) and deploy.not_now(state) == ""
    assert "build_commit" in state and "fixture_words" in state["lights"]
    remote_owner.programme = "Sun"
    assert "Sun" in deploy.not_now(dict(snapshot(remote_owner), available=True))
    remote_owner.programme, remote_owner.light_state = None, "failed"
    assert not deploy.ready(dict(snapshot(remote_owner), available=True))
    assert deploy.not_now({})  # no panel answers


@pytest.fixture
def pi(tmp_path, monkeypatch):
    """A panel computer with version 1111111 running and quiet."""
    releases = tmp_path / "scr-panel/releases"
    for name in ("release-1111111", "release-2222222"):
        (releases / name).mkdir(parents=True)
    log = tmp_path / "cache/panel-a/events.jsonl"
    log.parent.mkdir(parents=True)
    log.write_text("")
    os.utime(log, (1, 1))
    state = {"available": True, "busy": False, "lights": {"state": "ready", "fixture_words": [1]}}
    room = SimpleNamespace(state=state, log=log, switched=[], works=True, new=releases / "release-2222222")
    monkeypatch.setattr(deploy, "PANEL", tmp_path / "scr-panel")
    monkeypatch.setattr(deploy, "CACHE", tmp_path / "cache")
    monkeypatch.setattr(deploy.Path, "resolve", lambda path, strict=False: releases / "release-1111111")
    monkeypatch.setattr(deploy, "read_panel", lambda: room.state)

    def switch(release):
        room.switched.append(release.name)
        return room.works or release != room.new

    monkeypatch.setattr(deploy, "switch", switch)
    return room


def test_a_version_that_does_not_come_up_is_replaced_by_the_old_one(pi):
    pi.works = False
    with pytest.raises(SystemExit, match="Went back; the old version is ready"):
        deploy.install(pi.new, False, False)
    assert pi.switched == ["release-2222222", "release-1111111"]


def test_nothing_is_replaced_while_someone_uses_the_room(pi):
    os.utime(pi.log)
    with pytest.raises(SystemExit, match="last two minutes"):
        deploy.install(pi.new, False, False)
    pi.state = dict(pi.state, page="legacy")
    with pytest.raises(SystemExit, match="Legacy"):
        deploy.install(pi.new, True, False)
    assert not pi.switched
    deploy.install(pi.new, False, True)  # --recover does not ask a stuck panel
    assert pi.switched == ["release-2222222"]


def test_a_full_card_stops_the_install_before_the_panel_is_stopped(tmp_path, monkeypatch):
    release, asked = tmp_path / "releases/release-2222222", []
    (release / "app").mkdir(parents=True)
    (release / "app" / deploy.SERVICE).write_text("new")
    monkeypatch.setattr(deploy, "PANEL", tmp_path)
    monkeypatch.setattr(deploy, "systemctl", lambda *what: asked.append(what))
    monkeypatch.setattr(deploy.Path, "symlink_to", lambda *unused: None)

    def full(*unused):
        raise OSError("No space left on device")

    monkeypatch.setattr(deploy.shutil, "copy", full)
    with pytest.raises(OSError):
        deploy.switch(release)
    assert not asked
