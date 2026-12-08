"""Read source-timed sprite controls without replacing musical or programme clocks."""

from bisect import bisect_right
from dataclasses import dataclass
from pathlib import Path

from .io import fields, integer, number, read_json
from .sprite_group_controls import SCHEDULER, overrides
from .timeline import parse_cue, parse_lrc


@dataclass(frozen=True, slots=True)
class CueUpdate:
    label: str
    source_seconds: float
    style: dict
    predator: dict
    individuals: dict
    predator_individuals: dict
    spawn_predator: bool


class SpriteCues:
    def __init__(self, project, cfg, prey, predator):
        declared = cfg.get("cue_actions")
        ref = cfg.get("cue_file", project.data.get("cues"))
        self.ref = None
        self.events = ()
        self.times = ()
        self.uses_cadence = False
        self.uses_spawn = False
        self.switches_spawn = False
        if ref is None:
            if declared is not None:
                raise ValueError("sprite-group cue_actions need a cue_file or project cues")
            return
        if declared is None and "cue_file" not in cfg:
            return
        self.ref = project.ref(ref)
        path = Path(self.ref["path"])
        if path.stat().st_size > 4*1024*1024:
            raise ValueError("sprite-group timed cue file exceeds 4 MiB")
        declared = {} if declared is None else declared
        if (not isinstance(declared, dict) or len(declared) > 256 or any(
                not isinstance(label, str) or not label or not isinstance(row, dict)
                for label, row in declared.items())):
            raise ValueError("sprite-group cue_actions needs at most 256 named control objects")
        if path.suffix.lower() == ".json":
            document = read_json(path)
            fields(document, {"schema", "source_sha256", "events"}, "sprite timeline")
            if document.get("schema") != "framerudiments.sprite-cues.v1":
                raise ValueError("Expected framerudiments.sprite-cues.v1")
            if ("source_sha256" in document and
                    document["source_sha256"] != project.audio_ref["sha256"]):
                raise ValueError("Timed sprite cues belong to a different audio source")
            rows = document.get("events")
            if not isinstance(rows, list) or not 1 <= len(rows) <= 4096:
                raise ValueError("Timed sprite cues need 1..4096 events")
            raw = []
            for row in rows:
                fields(row, {"seconds", "label", "update"}, "timed sprite cue")
                t = number(row["seconds"], "cue source time", minimum=-3600, maximum=86400)
                label, update = row.get("label", ""), row.get("update", {})
                if not isinstance(label, str) or not isinstance(update, dict):
                    raise ValueError("Timed cue label must be text and update must be an object")
                raw.append((t, label, update))
            if any(a[0] > b[0] for a, b in zip(raw, raw[1:])):
                raise ValueError("Timed JSON sprite cues must be in source-time order")
        elif path.suffix.lower() in (".lrc", ".cue"):
            original = parse_cue(path) if path.suffix.lower() == ".cue" else parse_lrc(path, lyrics=False)
            raw = [(e.source_seconds, e.text, {}) for e in original]
        else:
            raise ValueError("Timed sprite cues require a .lrc, .cue or .json file")
        if len(raw) > 4096:
            raise ValueError("Too many timed sprite cues")
        unknown = set(declared)-{label for _, label, _ in raw}
        if unknown:
            raise ValueError(f"sprite-group cue actions not found in timed file: {sorted(unknown)}")
        for update in declared.values():
            self._validate(update, prey, predator)
        result = []
        for t, label, inline in raw:
            mapped = declared.get(label, {})
            # Merge by control group, with explicit file values taking precedence.
            combined = {**mapped, **inline}
            for group in ("style", "predator"):
                if group in mapped and group in inline:
                    combined[group] = {**mapped[group], **overrides(
                        inline[group], prey if group == "style" else predator or {}, "inline cue")}
            validated = self._validate(combined, prey, predator)
            result.append(CueUpdate(label, t, **validated))
        self.events = tuple(result)
        self.times = tuple(e.source_seconds for e in self.events)
        self.uses_cadence = any(set(e.predator) & {"every_beats", "phase_beat"} for e in self.events)
        self.uses_spawn = any(e.spawn_predator for e in self.events)
        self.switches_spawn = any(set(e.predator) & {"spawn_count", "spawn_mode"} for e in self.events)

    @staticmethod
    def _validate(update, prey, pred):
        fields(update, {"style", "predator", "individuals", "predator_individuals", "spawn_predator"},
               "sprite cue update")

        def scoped(name, descriptors, capacity):
            rows = update.get(name, [])
            if not isinstance(rows, list) or len(rows) > capacity:
                raise ValueError("Timed individual cue overrides must be a bounded list")
            seen = {}
            for row in rows:
                fields(row, {"index", "controls"}, "timed individual cue")
                i = integer(row["index"], "cue individual index", maximum=capacity-1)
                if i in seen:
                    raise ValueError("Timed individual cue indices must be unique")
                seen[i] = overrides(row.get("controls", {}), descriptors, "timed individual cue")
            return seen

        spawn = update.get("spawn_predator", False)
        if type(spawn) is not bool:
            raise ValueError("Timed spawn_predator must be boolean")
        if pred is None and (spawn or "predator" in update or "predator_individuals" in update):
            raise ValueError("A timed predator update requires a configured predator bank")
        return dict(style=overrides(update.get("style", {}), prey, "cue style"),
                    predator=overrides(update.get("predator", {}), pred or {}, "cue predator"),
                    individuals=scoped("individuals", {k: v for k,v in prey.items() if k != "count"}, 160),
                    predator_individuals=scoped("predator_individuals",
                                                 {k: v for k,v in (pred or {}).items() if k not in SCHEDULER}, 8),
                    spawn_predator=spawn)

    def index(self, seconds):
        return bisect_right(self.times, seconds+1e-9)-1

    def at(self, seconds, previous, restarted=False):
        index = self.index(seconds)
        if index < 0:
            return None, False
        event = self.events[index]
        # Before-excerpt cues set the carried scene but aren't fired again.
        entered = event.source_seconds >= previous-1e-9 if restarted else index != self.index(previous)
        return event, entered
