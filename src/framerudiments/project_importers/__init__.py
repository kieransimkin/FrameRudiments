"""Read-only third-party project adapters and native project conversion."""
from copy import deepcopy
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol
import hashlib
import json
import shutil


@dataclass(frozen=True)
class ImportPlan:
    editor: str
    source_sha256: str
    inventory: dict
    project: dict | None
    blockers: tuple[str, ...]
    audio_mix: dict | None = None


class Importer(Protocol):
    name: str
    extensions: tuple[str, ...]

    def inspect(self, source: Path) -> ImportPlan: ...
    def compile(self, source: Path, media: dict[str, Path]) -> ImportPlan: ...


def digest(path):
    with Path(path).open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def pin(path):
    path = Path(path).resolve(strict=True)
    if not path.is_file():
        raise ValueError("Media must be a regular local file")
    return {"path": str(path), "sha256": digest(path)}


def registry():
    from .filmora import FilmoraImporter
    return {FilmoraImporter.name: FilmoraImporter()}


def importer_for(source, editor=None, *, adapters=None):
    adapters = registry() if adapters is None else adapters
    suffix = Path(source).suffix.lower()
    if editor is not None:
        if editor not in adapters or suffix not in adapters[editor].extensions:
            raise ValueError("Unsupported editor or project extension")
        return adapters[editor]
    matches = [adapter for adapter in adapters.values() if suffix in adapter.extensions]
    if len(matches) != 1:
        raise ValueError("No unambiguous importer for this project")
    return matches[0]


def report(plan):
    return {"schema": "framerudiments.project-import.v1", "editor": plan.editor,
            "source_sha256": plan.source_sha256, "inventory": plan.inventory,
            "blockers": list(plan.blockers), "native_candidate": plan.project is not None,
            "audio_mix_preparation": plan.audio_mix is not None, "output_parity": "unverified"}


def publish(plan, output):
    """Publish only validated native candidates into a new owned directory."""
    if plan.project is None or plan.blockers:
        raise ValueError("Import blocked; inspect the conversion report")
    from ..project import Project
    from ..compositor import Compositor
    output = Path(output).resolve()
    output.mkdir()
    try:
        project_path = output / "project.json"
        document = deepcopy(plan.project)
        if plan.audio_mix is not None:
            from ..audio_mix import render_mix
            _, mix_receipt = render_mix(plan.audio_mix, output / "audio-mix.wav", base=output)
            document["audio"]["source"] = pin(output / "audio-mix.wav")
            document["audio"]["mix_manifest"] = pin(mix_receipt)
        project_path.write_text(json.dumps(document, indent=2, allow_nan=False) + "\n", encoding="utf-8")
        project = Project.load(project_path)
        compositor = Compositor(project)
        try:
            project.verify_inputs()
        finally:
            compositor.close()
        receipt = report(plan)
        receipt["project_sha256"] = digest(project_path)
        (output / "import-receipt.json").write_text(json.dumps(receipt, indent=2) + "\n", encoding="utf-8")
    except BaseException:
        shutil.rmtree(output)
        raise
    return receipt
