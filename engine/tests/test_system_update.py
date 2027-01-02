"""Tests for the Settings page's update-and-reboot action."""

from __future__ import annotations

import asyncio
import subprocess
from pathlib import Path
from types import SimpleNamespace

import pytest
from fastapi import HTTPException

import system_update
from api.routes import get_system_status, start_system_update
from system_update import SystemUpdater


def _git(cwd: Path, *args: str) -> str:
    return subprocess.run(
        ["git", "-c", "user.name=t", "-c", "user.email=t@example.com",
         "-c", "commit.gpgsign=false", *args],
        cwd=cwd, check=True, capture_output=True, text=True,
    ).stdout.strip()


@pytest.fixture
def repos(tmp_path):
    """(origin, device) where the device checkout is one commit behind."""
    origin, device = tmp_path / "origin", tmp_path / "device"
    origin.mkdir()
    _git(origin, "init", "-b", "main")
    (origin / "f").write_text("old")
    _git(origin, "add", "f")
    _git(origin, "commit", "-m", "1")
    _git(tmp_path, "clone", str(origin), str(device))
    (origin / "f").write_text("new")
    _git(origin, "commit", "-am", "2")
    return origin, device


@pytest.fixture
def reboot_marker(tmp_path, monkeypatch):
    """Replace the reboot with touching a file, and pretend to be the device."""
    marker = tmp_path / "rebooted"
    monkeypatch.setattr(system_update, "_REBOOT_CMD", ["touch", str(marker)])
    monkeypatch.setattr(system_update, "_REBOOT_DELAY", 0)
    monkeypatch.setenv("CANVAS", "hardware")
    return marker


def _request(updater: SystemUpdater) -> SimpleNamespace:
    return SimpleNamespace(app=SimpleNamespace(state=SimpleNamespace(updater=updater)))


def _update(updater: SystemUpdater) -> dict:
    async def go() -> dict:
        started = await start_system_update(_request(updater))
        assert started["state"] == "updating"
        await updater._task
        return get_system_status(_request(updater))

    return asyncio.run(go())


def test_pulls_then_reboots(repos, reboot_marker) -> None:
    _, device = repos
    status = _update(SystemUpdater(device))
    assert (device / "f").read_text() == "new"
    assert reboot_marker.exists()
    assert status["state"] == "rebooting"
    assert status["error"] is None


def test_failed_pull_reports_error_and_does_not_reboot(repos, reboot_marker) -> None:
    _, device = repos
    (device / "f").write_text("local edit")
    status = _update(SystemUpdater(device))
    assert not reboot_marker.exists()
    assert (device / "f").read_text() == "local edit"
    assert status["state"] == "idle"
    assert status["error"].startswith("Update failed:")


def test_failed_reboot_reports_error(repos, reboot_marker, monkeypatch) -> None:
    monkeypatch.setattr(system_update, "_REBOOT_CMD", ["false"])
    status = _update(SystemUpdater(repos[1]))
    assert status["state"] == "idle"
    assert status["error"].startswith("Reboot failed:")


def test_hung_command_times_out(tmp_path) -> None:
    with pytest.raises(RuntimeError, match="timed out"):
        asyncio.run(system_update._run(["sleep", "30"], tmp_path, 0.1))


def test_refused_outside_hardware_mode(monkeypatch) -> None:
    monkeypatch.delenv("CANVAS", raising=False)
    updater = SystemUpdater()
    assert get_system_status(_request(updater))["available"] is False
    with pytest.raises(HTTPException) as exc:
        asyncio.run(start_system_update(_request(updater)))
    assert exc.value.status_code == 409
    assert updater.status()["state"] == "idle"


def test_root_engine_pulls_as_checkout_owner(monkeypatch) -> None:
    repo = SimpleNamespace(stat=lambda: SimpleNamespace(st_uid=1234))
    monkeypatch.setattr(system_update.os, "geteuid", lambda: 0)
    monkeypatch.setattr(
        system_update.pwd, "getpwuid", lambda uid: SimpleNamespace(pw_name=f"user{uid}")
    )
    assert system_update._as_owner(repo, ["git", "pull"]) == [
        "sudo", "-n", "-u", "user1234", "git", "pull",
    ]


def test_reports_commit_the_engine_started_on(repos, reboot_marker) -> None:
    _, device = repos
    started_on = _git(device, "log", "-1", "--format=%h %cI").split()
    status = _update(SystemUpdater(device))
    assert [status["commit"]["hash"], status["commit"]["time"]] == started_on
    assert _git(device, "log", "-1", "--format=%h") != started_on[0]


def test_commit_is_none_outside_a_git_checkout(tmp_path) -> None:
    assert SystemUpdater(tmp_path).status()["commit"] is None
