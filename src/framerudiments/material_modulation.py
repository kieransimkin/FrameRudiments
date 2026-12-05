"""Material bindings for the existing source-clocked native motion sampler."""
from pathlib import Path

from .io import fields, sha256
from .material_controls import (
    LAYER_CONTROL_RANGES, material_control_ranges, validate_material_controls,
)
from .modulation import MAX_MODULATORS, RudimentModulations


class MaterialModulations:
    def __init__(self, project, configs, context_at, *, kind, method=None, palette=False):
        self.kind = kind
        self.ranges = {**material_control_ranges(kind, method, palette=palette), **LAYER_CONTROL_RANGES}
        if not isinstance(configs, list) or len(configs) > MAX_MODULATORS:
            raise ValueError(f"{kind.capitalize()} modulations must be a list with <=32 entries")
        allowed = {"style." + key for key in self.ranges}
        # Admission precedes recording I/O and GPU construction. A successful
        # binding must affect this actual renderer/method, never a silent no-op.
        for row in configs:
            target = row.get("target") if isinstance(row, dict) else None
            if not isinstance(target, str) or target not in allowed:
                raise ValueError(f"Unknown or non-continuous {kind} modulation target: {target}")
        self.native = RudimentModulations(project, configs, context_at)
        self.files, self.evidence = self.native.files, self.native.evidence
        from . import material_controls
        for path in (__file__, material_controls.__file__):
            project.ref({"path": str(Path(path).resolve()), "sha256": sha256(path)})

    def apply(self, context, base):
        fields(base, set(self.ranges), self.kind + " modulation base")
        values, _, report = self.native.apply(context, base, {})
        return validate_material_controls(values, self.ranges, self.kind), report
