"""Shared exact local plugin descriptor fingerprint and control inspection."""
from hashlib import sha256
from pathlib import Path
from ..io import number, parse_json
from .filmora_catalog_assets import MAX_DESCRIPTOR, _relative_file, _within

def inspect_pinned_component(folder, rel, registry, name, native):
    try:
        guid, expected_hash = registry[rel]
        path = Path(rel)
        f = _relative_file(_within(folder, path.parent.as_posix()), path.name, {".conf"})
        if not 0 < f.stat().st_size <= MAX_DESCRIPTOR:
            return None
        raw = f.read_bytes()
        digest = sha256(raw).hexdigest()
        if digest != expected_hash:
            return None
        doc = parse_json(raw.decode("utf-8-sig"))
        if doc["GUID"] != guid:
            return None
        controls = {}
        for p in doc.get("PARAMS", []):
            k = p["NAME"]
            if k in controls:
                return None
            if p["TYPE"] == "string":
                controls[k] = {"type": "opaque-string"}
            else:
                number(p["DEFAULT"], k, minimum=p["MIN"], maximum=p["MAX"])
                controls[k] = {"type": p["TYPE"], "default": p["DEFAULT"], "min": p["MIN"], "max": p["MAX"]}
        return {"component": name, "descriptor": rel, "guid": guid, "descriptor_sha256": digest,
                "controls": controls, "reference_required": name not in native}
    except (KeyError, TypeError, ValueError, OSError, AttributeError):
        return None

