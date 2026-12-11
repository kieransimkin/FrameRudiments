"""Align explicitly marked MIDI gestures to pinned project sections in beat space."""
from bisect import bisect_right
from collections import defaultdict
from fractions import Fraction
from math import ceil

from .sonic_stage_track import EPSILON, StageTrack


MARKER_PREFIX = "FR:"


def _score_positions(project):
    score = project.data.get("performance_score")
    if not isinstance(score, dict) or not isinstance(score.get("cues"), dict) or not score["cues"]:
        raise ValueError("Score-aligned MIDI needs named Performance Score cues")
    # A timing-only StageTrack deliberately has no graph parameters. Cue
    # parsing, quantisation, first-cycle bounds and collisions are shared
    # with the renderer rather than reproduced in the MIDI importer.
    fields = {"transition_seconds", "transition_beats", "quantize_beats", "phase_beats"}
    rules = {}
    for name, rule in score["cues"].items():
        if not isinstance(rule, dict):
            raise ValueError("Malformed Performance Score cue rule")
        rules[name] = {key: rule[key] for key in fields & rule.keys()}
    track = StageTrack(project, {"cues": rules}, {}, musical=True)
    return {
        (row["name"], row.get("authored_source_seconds", row["source_seconds"])): row["source_seconds"]
        for row in track.evidence["cues"]
    }


def validate_score_marker_timing(project, capture):
    positions = _score_positions(project)
    anchors = capture.get("cue_anchors")
    if not isinstance(anchors, list) or len(anchors) < 2:
        raise ValueError("Score-aligned MIDI take needs its resolved cue anchors")
    for row in anchors:
        if (not isinstance(row, dict) or not isinstance(row.get("label"), str)
                or type(row.get("authored_source_seconds")) not in (int, float)
                or type(row.get("source_seconds")) not in (int, float)
                or positions.get((row["label"], row["authored_source_seconds"])) != row["source_seconds"]):
            raise ValueError("Score-aligned MIDI cue start changed; re-import the MIDI take")


class CueAlignment:
    def __init__(self, project, smf, *, score=False):
        if "cues" not in project.data:
            raise ValueError("MIDI cue alignment needs a pinned project cues file")
        self.cues = project.ref(project.data["cues"])
        self.score = score
        self.score_frames = {}
        self.authored = {}
        positions = _score_positions(project) if score else {}
        start = project.start_sample / project.sample_rate
        names = defaultdict(list)
        for cue in project.cues:
            if cue["cycle"] == 0 and not cue["carried"]:
                names[cue["text"]].append(cue["source_seconds"])
        anchors, labels = [], set()
        for _elapsed, tick, _track, message in smf.events:
            if message.type != "marker" or not message.text.startswith(MARKER_PREFIX):
                continue
            label = message.text.removeprefix(MARKER_PREFIX).strip()
            if not label or label in labels:
                raise ValueError(f"Empty or repeated MIDI cue marker: {label!r}")
            if len(names[label]) != 1:
                raise ValueError(f"MIDI cue marker {label!r} needs one matching cue in the selected source excerpt")
            authored = names[label][0]
            when = authored
            if score:
                when = positions.get((label, authored))
                if when is None:
                    raise ValueError(f"MIDI cue marker {label!r} needs an active Performance Score cue in the excerpt")
                # Match StageTrack's source-second tolerance at the exact
                # marker; ordinary in-between gestures use beat interpolation.
                self.score_frames[tick] = max(0, ceil((when - start - EPSILON) * project.fps))
                self.authored[tick] = authored
            beat = Fraction(str(project.clock.beat_at(when)))
            if anchors and (tick <= anchors[-1][0] or beat <= anchors[-1][1]):
                raise ValueError("MIDI cue marker ticks and matched source cues must both increase")
            labels.add(label)
            anchors.append((tick, beat, label, when))
        if len(anchors) < 2:
            raise ValueError("MIDI cue alignment needs at least two FR: markers")
        self.anchors = tuple(anchors)
        self.ticks = tuple(row[0] for row in anchors)
        self.ppqn = smf.ppqn

    def at(self, tick):
        i = bisect_right(self.ticks, tick)
        if i == 0 or i == len(self.ticks):
            anchor_tick, beat, _, _ = self.anchors[0 if i == 0 else -1]
            return beat + Fraction(tick - anchor_tick, self.ppqn)
        first, last = self.anchors[i - 1:i + 1]
        return first[1] + Fraction(tick - first[0], last[0] - first[0]) * (last[1] - first[1])

    @property
    def evidence(self):
        return {
            "cue_sha256": self.cues["sha256"],
            "cue_anchors": [
                dict(label=label, tick=tick, source_beat=float(beat), source_seconds=when,
                     **({"authored_source_seconds": self.authored[tick], "first_frame": self.score_frames[tick]}
                        if self.score else {}))
                for tick, beat, label, when in self.anchors
            ],
            "alignment": ("named MIDI markers matched to resolved Performance Score starts; piecewise beat interpolation"
                          if self.score else "named MIDI markers matched to pinned source cues; piecewise beat interpolation"),
            "smf_tempo_policy": "validated but not used for cue placement",
            "outside_marker_span": "continue at one project beat per MIDI quarter note",
        }
