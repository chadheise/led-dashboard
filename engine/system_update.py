"""Update-and-reboot, triggered from the Settings page.

Pulls the latest code, then reboots the machine. Everything else an update needs
(dependencies, UI build, restarting both servers) already happens on every boot
in system_scripts/start.sh. Pulling *before* the reboot, rather than leaving it
to start.sh, means a failed pull is reported in the UI while the display carries
on, instead of leaving the device stuck retrying at boot.
"""

from __future__ import annotations

import asyncio
import logging
import os
import pwd
import signal
import subprocess
from pathlib import Path
from typing import Any
from uuid import uuid4

logger = logging.getLogger(__name__)

REPO_DIR = Path(__file__).resolve().parent.parent

# Same source start.sh pulls from at boot. --ff-only so that local changes on the
# device fail cleanly rather than leaving a half-merged tree to boot from.
_PULL_CMD = ["git", "pull", "--ff-only", "origin", "main"]
# Absolute path: systemd units run with a minimal PATH.
_REBOOT_CMD = ["/sbin/shutdown", "-r", "now"]

_PULL_TIMEOUT = 120.0
_REBOOT_TIMEOUT = 30.0
# Lets UI clients poll the "rebooting" state before the servers go away.
_REBOOT_DELAY = 3.0


def _as_owner(repo_dir: Path, cmd: list[str]) -> list[str]:
    """Make git command `cmd` run as the checkout's owner if the engine is root.

    The engine runs as root for GPIO access, but the SSH key and known_hosts
    belong to the owner, root-owned objects in .git would break later pulls, and
    git refuses to read a repo owned by someone else.
    """
    owner_uid = repo_dir.stat().st_uid
    if os.geteuid() == 0 and owner_uid != 0:
        return ["sudo", "-n", "-u", pwd.getpwuid(owner_uid).pw_name, *cmd]
    return cmd


def _read_commit(repo_dir: Path) -> dict[str, str] | None:
    """Short hash and ISO commit time of the checkout, or None if unreadable."""
    cmd = _as_owner(repo_dir, ["git", "log", "-1", "--format=%h %cI"])
    try:
        out = subprocess.run(
            cmd, cwd=repo_dir, check=True, capture_output=True, text=True, timeout=10
        ).stdout
        commit_hash, time = out.split()
    except (OSError, subprocess.SubprocessError, ValueError) as exc:
        logger.warning("Could not read the current commit: %s", exc)
        return None
    return {"hash": commit_hash, "time": time}


async def _run(cmd: list[str], cwd: Path, timeout: float) -> None:
    """Run `cmd`, raising RuntimeError with its output if it fails or hangs."""
    proc = await asyncio.create_subprocess_exec(
        *cmd,
        cwd=cwd,
        stdin=asyncio.subprocess.DEVNULL,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.STDOUT,
        start_new_session=True,  # so a timeout can kill git's ssh child too
    )
    try:
        out, _ = await asyncio.wait_for(proc.communicate(), timeout)
    except asyncio.TimeoutError:
        try:
            os.killpg(proc.pid, signal.SIGKILL)
        except ProcessLookupError:
            pass
        await proc.wait()
        raise RuntimeError(f"timed out after {timeout:.0f}s") from None
    text = out.decode(errors="replace").strip()
    logger.info("%s: exit %s: %s", " ".join(cmd), proc.returncode, text)
    if proc.returncode != 0:
        raise RuntimeError(text or f"exit code {proc.returncode}")


class SystemUpdater:
    def __init__(self, repo_dir: Path = REPO_DIR) -> None:
        self._repo_dir = repo_dir
        # New for every engine process: the UI knows the device is back when the
        # id it sees differs from the one it triggered the update on.
        self._instance_id = uuid4().hex
        # Read once at startup: a later pull moves the checkout, not this process.
        self._commit = _read_commit(repo_dir)
        self._state = "idle"  # idle | updating | rebooting
        self._error: str | None = None
        self._task: asyncio.Task[None] | None = None

    @property
    def available(self) -> bool:
        """Only on the real device, so a dev machine can never be rebooted."""
        return os.environ.get("CANVAS", "").lower() == "hardware"

    def status(self) -> dict[str, Any]:
        return {
            "available": self.available,
            "instance_id": self._instance_id,
            "commit": self._commit,
            "state": self._state,
            "error": self._error,
        }

    def start(self) -> None:
        """Begin updating in the background; no-op if already under way."""
        if self._state != "idle":
            return
        self._state = "updating"
        self._error = None
        self._task = asyncio.create_task(self._update_and_reboot())

    async def _update_and_reboot(self) -> None:
        step = "Update"
        try:
            await _run(_as_owner(self._repo_dir, _PULL_CMD), self._repo_dir, _PULL_TIMEOUT)
            step = "Reboot"
            self._state = "rebooting"
            await asyncio.sleep(_REBOOT_DELAY)
            await _run(_REBOOT_CMD, self._repo_dir, _REBOOT_TIMEOUT)
        except Exception as exc:
            logger.exception("%s failed", step)
            self._error = f"{step} failed: {exc}"
            self._state = "idle"
