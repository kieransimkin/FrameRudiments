"""Align explicitly marked MIDI gestures to pinned project sections in beat space."""
from bisect import bisect_right
from collections import defaultdict
from fractions import Fraction


MARKER_PREFIX = "FR:"


class CueAlignment:
    def __init__(self, project, smf):
        if "cues" not in project.data:
            raise ValueError("MIDI cue alignment needs a pinned project cues file")
        self.cues = project.ref(project.data["cues"])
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
            when = names[label][0]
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
                dict(label=label, tick=tick, source_beat=float(beat), source_seconds=when)
                for tick, beat, label, when in self.anchors
            ],
            "alignment": "named MIDI markers matched to pinned source cues; piecewise beat interpolation",
            "smf_tempo_policy": "validated but not used for cue placement",
            "outside_marker_span": "continue at one project beat per MIDI quarter note",
        }
