"""Exercise the apt retry policy without sudo, network access, or system writes."""

import json
import os
from pathlib import Path
import subprocess
import sys

import pytest


INSTALLER = Path(__file__).resolve().parents[1] / "scripts" / "install_ci_render_dependencies.sh"


@pytest.fixture
def fake_apt(tmp_path):
    mockbin = tmp_path / "bin"
    mockbin.mkdir()
    calls = tmp_path / "calls.jsonl"
    sudo = mockbin / "sudo"
    sudo.write_text(
        f"#!{sys.executable}\n"
        """import json, os, pathlib, sys
command = sys.argv[1:]
listing = None
for arg in command:
    if arg.startswith("Dir::Etc::sourcelist="):
        listing = pathlib.Path(arg.split("=", 1)[1]).read_text()
with open(os.environ["APT_TEST_LOG"], "a", encoding="utf-8") as log:
    log.write(json.dumps({"args": command, "sources": listing}) + "\\n")
mode = os.environ["APT_TEST_MODE"]
if "--download-only" in command and mode == "slow" and listing is None:
    sys.exit(124)
if "update" in command and mode == "offline":
    sys.exit(100)
if "--no-download" in command and mode == "configure-failed":
    sys.exit(42)
""",
        encoding="utf-8",
    )
    sleep = mockbin / "sleep"
    sleep.write_text("#!/bin/sh\nexit 0\n", encoding="utf-8")
    for mock in (sudo, sleep):
        mock.chmod(0o755)

    def run(mode, *args, suite="noble"):
        calls.touch()
        result = subprocess.run(
            [
                "bash", "-c", 'source "$1"; shift; install_render_dependencies "$@"',
                "test", str(INSTALLER), "ubuntu", suite, "amd64", *args,
            ],
            env={
                **os.environ,
                "PATH": f"{mockbin}{os.pathsep}{os.environ['PATH']}",
                "RUNNER_TEMP": str(tmp_path),
                "APT_TEST_LOG": str(calls),
                "APT_TEST_MODE": mode,
            },
            capture_output=True,
            encoding="utf-8",
            timeout=20,
            check=False,
        )
        assert not list(tmp_path.glob("fr-apt.*")), result.stderr
        return result, [json.loads(line) for line in calls.read_text().splitlines()]

    return run


def test_healthy_gpu_runner_never_changes_mirror(fake_apt):
    result, calls = fake_apt("healthy", "--gpu")
    assert result.returncode == 0, result.stderr
    assert all(c["sources"] is None for c in calls)
    assert len(calls) == 4
    assert all(package in calls[-1]["args"] for package in ("ffmpeg", "fonts-dejavu-core", "xvfb", "xauth", "libgl1-mesa-dev"))
    assert "--no-download" in calls[-1]["args"]


@pytest.mark.parametrize("args", [(), ("--midi",)])
def test_timeout_switches_to_signed_archive_without_skipping_dependencies(fake_apt, args):
    result, calls = fake_apt("slow", *args)
    assert result.returncode == 0, result.stderr
    assert "runner mirror (exit 124)" in result.stderr
    assert "signed Ubuntu archive fallback" in result.stdout
    assert [c["sources"] is not None for c in calls] == [False, False, False, True, True, True]
    for call in calls[-3:]:
        assert "Dir::Etc::sourceparts=-" in call["args"]
        assert "https://archive.ubuntu.com/ubuntu/ noble-updates" in call["sources"]
        assert "https://security.ubuntu.com/ubuntu/ noble-security" in call["sources"]
        assert call["sources"].count("signed-by=/usr/share/keyrings/ubuntu-archive-keyring.gpg") == 3
        assert "--allow-unauthenticated" not in call["args"]
    for call in (calls[2], calls[-2], calls[-1]):
        assert {"ffmpeg", "fonts-dejavu-core"} <= set(call["args"])
        assert ("jackd2" in call["args"]) == ("--midi" in args)
        assert ("--no-install-recommends" in call["args"]) == ("--midi" in args)


def test_offline_failure_never_invokes_dpkg(fake_apt):
    result, calls = fake_apt("offline")
    assert result.returncode != 0
    assert len([call for call in calls if "update" in call["args"]]) == 3
    assert all("install" not in call["args"] for call in calls)


def test_dpkg_failure_is_reported_without_redownloading(fake_apt):
    result, calls = fake_apt("configure-failed")
    assert result.returncode == 42
    assert "not retrying dpkg" in result.stderr
    assert len(calls) == 4


def test_non_noble_runner_is_not_pointed_at_noble_archive(fake_apt):
    result, calls = fake_apt("offline", suite="jammy")
    assert result.returncode != 0
    assert all(c["sources"] is None for c in calls)
