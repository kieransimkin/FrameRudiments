from pathlib import Path
from types import SimpleNamespace
import ast
import pytest

# Read the policy in isolation, so the regression tests need no model weights
# (or an import of the example's non-packaged sibling scripts).
source = Path(__file__).resolve().parents[1] / "examples/christmas-tat-continuous-pan/generate_depths.py"
tree = ast.parse(source.read_text(encoding="utf-8"))
fn = next(node for node in tree.body if isinstance(node, ast.FunctionDef) and node.name == "select_diffusion_device")
namespace = {}
exec(compile(ast.Module(body=[fn], type_ignores=[]), str(source), "exec"), namespace)
select = namespace["select_diffusion_device"]


def fake(available=True, free=5300):
    return SimpleNamespace(cuda=SimpleNamespace(
        is_available=lambda: available,
        mem_get_info=lambda device: (free * 2**20, 8188 * 2**20),
    ))


def test_auto_prefers_cuda_full_then_offload():
    mode, budget = select(fake(), "auto")
    assert mode == "cuda-fp16-full-resident" and 0 < budget < 1
    assert select(fake(free=4852), "auto") == ("cuda-fp16-model-offload", None)


def test_cpu_override_and_auto_without_usable_cuda():
    assert select(SimpleNamespace(), "cpu") == ("cpu-bfloat16", None)
    assert select(fake(False), "auto") == ("cpu-bfloat16", None)
    assert select(fake(free=2000), "auto") == ("cpu-bfloat16", None)


@pytest.mark.parametrize("runtime", [fake(False), fake(free=2000)])
def test_required_cuda_never_silently_falls_back(runtime):
    with pytest.raises(RuntimeError, match="CUDA"):
        select(runtime, "cuda")
