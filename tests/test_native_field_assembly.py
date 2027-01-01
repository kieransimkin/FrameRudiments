import json
import sys
import types
import pytest

from framerudiments.native_field_assembly import ASSEMBLY_PROFILE, assemble_native_zoom_stage


def _provider(monkeypatch, tmp_path, profile=ASSEMBLY_PROFILE):
    pkg = types.ModuleType("rastermoves")
    pkg.__path__ = []
    ref = types.ModuleType("rastermoves.refinement")
    ref.__path__ = []
    field = types.ModuleType("rastermoves.refinement.disk_backed_field")
    field.ASSEMBLY_PROFILE = profile
    recipe = types.ModuleType("rastermoves.refinement.fast_native_recipe")
    calls = []

    def assemble(plan, stage, workspace, progress, output, *, guard):
        calls.append(stage)
        guard(0, 2)
        output.mkdir()
        (output / "field.rgb8").write_bytes(bytes(12))
        result = dict(
            schema="rastermoves.native-field-assembly/1",
            assembly_profile=profile,
            stage=stage,
            accepted=False,
            plan_sha256=progress["plan_sha256"],
            ordered_native_receipts=progress["receipt_sha256"],
            size=[2, 2],
            stripe_rows=2,
        )
        (output / "assembly.json").write_text(json.dumps(result), encoding="utf-8")
        return result

    recipe.assemble_native_stage = assemble
    for name, module in (
        ("rastermoves", pkg),
        ("rastermoves.refinement", ref),
        ("rastermoves.refinement.disk_backed_field", field),
        ("rastermoves.refinement.fast_native_recipe", recipe),
    ):
        monkeypatch.setitem(sys.modules, name, module)
    return calls


def test_default_assembly_uses_owning_provider_guard_and_durable_candidate(monkeypatch, tmp_path):
    calls = _provider(monkeypatch, tmp_path)
    seen = []
    plan = {"geometry": {"output_size": [2, 2]}}
    progress = {"plan_sha256": "a" * 64, "receipt_sha256": ["b" * 64]}
    receipt = assemble_native_zoom_stage(
        plan, "structure", tmp_path, progress, tmp_path / "out", guard=lambda lo, hi: seen.append((lo, hi))
    )
    assert calls == ["structure"] and seen == [(0, 2)]
    assert receipt["accepted"] is False and receipt["assembly_profile"] == ASSEMBLY_PROFILE


def test_incompatible_provider_never_falls_back(monkeypatch, tmp_path):
    calls = _provider(monkeypatch, tmp_path, "legacy")
    with pytest.raises(RuntimeError, match="no fallback"):
        assemble_native_zoom_stage({}, "detail", tmp_path, {}, tmp_path / "out", guard=lambda *_: None)
    assert not calls


def test_guard_hold_no_accepted_output(monkeypatch, tmp_path):
    _provider(monkeypatch, tmp_path)

    def hold(*_):
        raise RuntimeError("physical hold")

    with pytest.raises(RuntimeError, match="physical hold"):
        assemble_native_zoom_stage({}, "detail", tmp_path, {}, tmp_path / "out", guard=hold)
    assert not (tmp_path / "out").exists()
