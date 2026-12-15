"""Prevent reintroduction of EGL/GLX context mixing in GPU acceptance.

OpenGL mesh tests use a standalone ModernGL context; projectM uses GLFW/GLX.
Both suites still run on the real GPU CI runner and must not be skipped.
"""

from pathlib import Path
import re
from shlex import split as shell_split

import pytest


CI = Path(__file__).resolve().parents[1] / ".github/workflows/ci.yml"


def _xvfb_commands(section):
    return [
        shell_split(line.strip().removesuffix("\\").rstrip())
        for line in section.splitlines()
        if line.strip().startswith("xvfb-run ")
    ]


def test_gpu_mesh_and_projectm_run_in_separate_xvfb_processes():
    workflow = CI.read_text(encoding="utf-8")
    gpu_job = workflow.split("  visualiser-acceptance:\n", 1)[1]
    mesh = gpu_job.split("      - name: Native OpenGL mesh, shadow and volume acceptance", 1)[1]
    mesh, legacy = mesh.split(
        "      - name: Butterchurn, projectM, profiling and encoded QA", 1
    )
    legacy, verification = legacy.split(
        "      - name: Verify both GPU suites ran without skipped tests", 1
    )

    # Each suite owns a fresh display and Python process, while the required
    # wrapper owns its temporary-directory probe and unconditional cleanup.
    # Faulthandler is inherited through the job environment rather than -X.
    assert len(_xvfb_commands(gpu_job)) == 2
    assert "PYTHONFAULTHANDLER: '1'" in gpu_job
    for section in (mesh, legacy):
        commands = _xvfb_commands(section)
        assert len(commands) == 1
        command = commands[0]
        assert command[:3] == ["xvfb-run", "-a", "pwsh"]
        assert "-NoLogo" in command and "-NoProfile" in command
        assert command[command.index("-File") + 1] == "scripts/Invoke-Tests.ps1"
        assert command[command.index("-Python") + 1] == "python"
        assert "-vv" in command and "-s" in command
        assert "set -euo pipefail" in section
        assert "-m pytest" not in section
    assert "integration/test_music_spatial_gpu.py" in mesh
    assert "integration/test_fire_volume_gpu.py" in mesh
    mesh_inputs = set(re.findall(r"integration/test_\w+\.py", mesh))
    legacy_inputs = set(re.findall(r"integration/test_\w+\.py", legacy))
    assert mesh_inputs.isdisjoint(legacy_inputs)
    assert {"integration/test_visualisers_gpu.py", "integration/test_preview_stateful_gpu.py",
            "integration/test_preset_analysis.py", "integration/test_released_preset_analysis.py"} <= legacy_inputs
    assert "--junitxml=gpu-mesh-results.xml" in mesh
    assert "--junitxml=gpu-results.xml" in legacy
    assert "gpu-mesh-results.xml" in verification
    assert "gpu-results.xml" in verification
    assert "root.findall('.//skipped')" in verification


def test_gpu_acceptance_artifact_keeps_both_logs():
    workflow = CI.read_text(encoding="utf-8")
    gpu_job = workflow.split("  visualiser-acceptance:\n", 1)[1]
    artifact = gpu_job.split("      - uses: actions/upload-artifact@v6", 1)[1]
    for path in (
        "gpu-mesh-results.xml",
        "gpu-mesh-console.log",
        "gpu-results.xml",
        "gpu-console.log",
    ):
        assert path in artifact


def _cpu_extras(text):
    installs = re.findall(r"""python -m pip install -e ['"]\.\[([^\]]+)\]['"]""", text)
    assert len(installs) == 1, "Expected one editable CPU test install"
    return {re.sub(r"[-_.]+", "_", extra.strip().lower()) for extra in installs[0].split(",")}


def test_cpu_extras_parser_ignores_order_and_normalizes_names():
    one = """python -m pip install -e '.[dev, Echo-Analysis, motion_flow]'"""
    two = """python -m pip install -e ".[motion-flow,echo_analysis,dev]" """
    assert _cpu_extras(one) == _cpu_extras(two) == {"dev", "echo_analysis", "motion_flow"}


def test_release_cpu_gate_matches_the_validated_native_dependency_boundary():
    workflow = CI.read_text(encoding="utf-8")
    release = CI.with_name("release.yml").read_text(encoding="utf-8")
    cpu = workflow.split("  render-tests:\n", 1)[1].split("  effect-graph-parity:\n", 1)[0]
    excluded = set(re.findall(r"--ignore=(tests/test_[\w]+\.py)", cpu))
    assert not re.findall(r"--ignore=(tests/test_[\w]+\.py)", release), "Do not duplicate the CPU suite at packaging"
    assert "tests/test_gpu_spatial_aov_m12.py" in excluded
    native = CI.with_name("colour-aov-m12.yml").read_text(encoding="utf-8")
    assert "tests/test_gpu_spatial_aov_m12.py" in native
    assert 'FRAMERUDIMENTS_REQUIRE_GPU_AOV' in native
    required = {"dev", "colour_aov", "timeline_otio", "vision", "scope", "echo_analysis", "motion_flow"}
    assert required <= _cpu_extras(cpu)
    assert "'onnx>=1.17,<2'" in cpu
    assert "'rastermoves==0.6.0'" in cpu
    assert "import cv2, librosa, soundfile" in cpu
    assert "-m 'not isf_gl and not live_raster_weights' -rs" in cpu
    assert "scripts/Invoke-Tests.ps1 -Python python -q" in cpu
    assert "assert not r.findall('.//skipped')" in cpu
    assert "uses: ./.github/workflows/ci.yml\n    with:\n      full: true" in release
    assert "uses: ./.github/workflows/colour-aov-m12.yml" in release


@pytest.mark.parametrize(("workflow_name", "job", "step"), [
    ("ci.yml", "visualiser-acceptance", "Native and headless rendering dependencies"),
    ("preview-stream-qualification.yml", "native-gpu", "Native GPU dependencies"),
    ("midi-controls-qualification.yml", "midi-loopback", "Install bounded native render and JACK dummy dependencies"),
])
def test_visualiser_setup_ceiling_covers_bounded_installer(workflow_name, job, step):
    """Archive retries must not consume the GPU qualification job's test budget."""
    installer = (CI.parents[2] / "scripts/install_ci_render_dependencies.sh").read_text(encoding="utf-8")
    caps = re.findall(r"timeout --signal=TERM --kill-after=(\d+)s (\d+)s", installer)
    assert len(caps) == installer.count("sudo timeout") == 4, "Review every native setup command bound"
    repo, update, download, install = [(int(cap) + int(grace)) for grace, cap in caps]
    loop = re.search(r"for attempt in ([\d ]+); do", installer)
    attempts = [int(value) for value in loop.group(1).split()]
    assert attempts == list(range(1, len(attempts) + 1))
    backoff = int(re.search(r"sleep \$\(\(attempt \* (\d+)\)\)", installer).group(1))
    setup_max_seconds = repo + len(attempts) * (update + download) + install + sum(attempts[:-1]) * backoff
    gpu_job = CI.with_name(workflow_name).read_text(encoding="utf-8").split(f"  {job}:\n", 1)[1]
    job_minutes = int(re.search(r"^    timeout-minutes: (\d+)$", gpu_job, re.MULTILINE).group(1))
    setup_step = gpu_job.split(f"      - name: {step}\n", 1)[1]
    setup_minutes = int(re.search(r"^        timeout-minutes: (\d+)$", setup_step, re.MULTILINE).group(1))
    assert setup_minutes * 60 >= setup_max_seconds
    assert job_minutes >= setup_minutes + 25, "Keep native builds and both no-skip GPU suites inside the job budget"
