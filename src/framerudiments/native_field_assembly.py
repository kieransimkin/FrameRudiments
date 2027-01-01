"""FrameRudiments-owned admission for bounded native field assembly."""

from pathlib import Path
import json

ASSEMBLY_PROFILE = "global-order-float32-quantized-stripes-v1"


def assemble_native_zoom_stage(plan, stage, workspace, progress, output_directory, *, guard):
    """Default actual large-field stage assembly; RasterMoves owns pixel maths.

    The caller must own the actual media lane. Its live physical guard runs for
    each stripe; a hold never falls back to the old monolithic accumulator.
    The returned receipt is an assembled candidate, never a visual acceptance.
    """
    if stage not in ("structure", "detail") or not callable(guard):
        raise ValueError("Actual native stage and live assembly guard required")
    try:
        from rastermoves.refinement.disk_backed_field import ASSEMBLY_PROFILE as actual_profile
        from rastermoves.refinement.fast_native_recipe import assemble_native_stage
    except ImportError as exc:
        raise RuntimeError("Compatible RasterMoves bounded native assembly required; no fallback") from exc
    if actual_profile != ASSEMBLY_PROFILE:
        raise RuntimeError("Unexpected native assembly profile; no fallback")
    receipt = assemble_native_stage(plan, stage, workspace, progress, output_directory, guard=guard)
    path = Path(output_directory)
    durable = json.loads((path / "assembly.json").read_text(encoding="utf-8"))
    if (
        receipt != durable
        or receipt.get("schema") != "rastermoves.native-field-assembly/1"
        or receipt.get("assembly_profile") != ASSEMBLY_PROFILE
        or receipt.get("stage") != stage
        or receipt.get("accepted") is not False
        or receipt.get("plan_sha256") != progress.get("plan_sha256")
        or receipt.get("ordered_native_receipts") != progress.get("receipt_sha256")
        or receipt.get("size") != plan["geometry"]["output_size"]
        or not 0 < receipt.get("stripe_rows", 0) <= 512
        or (path / "field.rgb8").stat().st_size != receipt["size"][0] * receipt["size"][1] * 3
    ):
        raise RuntimeError("Actual bounded field receipt disagrees with the source plan")
    return receipt
