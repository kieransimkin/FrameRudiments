"""Source-clocked temporal regions for the native observed-frame scheduler."""

from bisect import bisect_right
from collections import defaultdict
from fractions import Fraction
from math import ceil, floor

from PIL import Image

from .beat_timeline import snap_beat
from .depth_echo import depth_band, depth_config, depth_mask, validate_depth_source
from .io import fields, number, rectangle

_EPS = 1e-9
_BEAT_FIELDS = {"delay_beats", "snap_beats", "hold_cue"}


def _label(value, description):
    if not isinstance(value, str) or not value or value.strip() != value:
        raise ValueError(f"{description} needs a nonempty label without outer whitespace")
    return value


def settings(config):
    fields(config, {"regions", "rejoin_cues", "rejoin_grid_beats", "rejoin_phase_beats",
                    "rejoin_hold_beats", "depth_source"}, "beat_prism")
    rows = config.get("regions")
    if not isinstance(rows, (list, tuple)) or not rows:
        raise ValueError("beat_prism.regions needs at least one authored region")
    seen = set()
    regions = []
    for row in rows:
        fields(row, {"id", "rect", "mask", "depth", "background", "opacity", "phase_beats"} | _BEAT_FIELDS,
               "beat_prism region")
        key = _label(row.get("id"), "Beat Prism region id")
        if key in seen:
            raise ValueError("Beat Prism region ids must be unique")
        seen.add(key)
        if len({"rect", "mask", "depth", "background"} & row.keys()) != 1 or len(_BEAT_FIELDS & row.keys()) != 1:
            raise ValueError("Beat Prism region needs one shape and one time selection rule")
        if "phase_beats" in row and "snap_beats" not in row:
            raise ValueError("Beat Prism phase_beats requires snap_beats")
        parsed = {"id": key, "opacity": number(row.get("opacity", 1), "Beat Prism opacity",
                                               minimum=0, maximum=1)}
        if "rect" in row:
            parsed["rect"] = rectangle(row["rect"], "Beat Prism normalized rectangle", 1, 1)
        elif "depth" in row:
            parsed["depth"] = depth_band(row["depth"])
        elif "background" in row:
            if row["background"] is not True:
                raise ValueError("Depth Echo background selection must be true")
            parsed["background"] = True
        else:
            fields(row["mask"], {"path", "sha256"}, "Beat Prism mask reference")
            if not all(isinstance(row["mask"].get(k), str) and row["mask"][k]
                       for k in ("path", "sha256")):
                raise ValueError("Beat Prism mask needs a path and SHA-256")
            parsed["mask"] = dict(row["mask"])
        if "hold_cue" in row:
            parsed["hold_cue"] = _label(row["hold_cue"], "Beat Prism hold cue")
        if "delay_beats" in row:
            parsed["delay_beats"] = number(row["delay_beats"], "Beat Prism delay", minimum=0)
        if "snap_beats" in row:
            grid = number(row["snap_beats"], "Beat Prism snap grid", minimum=0)
            if grid <= 0:
                raise ValueError("Beat Prism snap grid must be positive")
            parsed["snap_beats"] = grid
            phase = number(row.get("phase_beats", 0), "Beat Prism snap phase", minimum=0)
            if phase >= grid:
                raise ValueError("Beat Prism snap phase must be smaller than the snap grid")
            parsed["phase_beats"] = phase
        regions.append(parsed)
    cues = config.get("rejoin_cues", ())
    if not isinstance(cues, (list, tuple)):
        raise ValueError("Beat Prism rejoin_cues needs a list")
    cues = tuple(_label(cue, "Beat Prism rejoin cue") for cue in cues)
    if len(set(cues)) != len(cues):
        raise ValueError("Beat Prism rejoin cues must be unique")
    grid = number(config.get("rejoin_grid_beats", 1), "Beat Prism rejoin grid", minimum=0)
    if grid <= 0:
        raise ValueError("Beat Prism rejoin grid must be positive")
    phase = number(config.get("rejoin_phase_beats", 0), "Beat Prism rejoin phase", minimum=0)
    if phase >= grid:
        raise ValueError("Beat Prism rejoin phase must be smaller than the rejoin grid")
    dynamic = any("depth" in row or "background" in row for row in regions)
    if dynamic != ("depth_source" in config):
        raise ValueError("Depth Echo needs both a depth_source and camera-depth regions")
    sources = {"depth_source": depth_config(config["depth_source"])} if dynamic else {}
    return {**sources, "regions": tuple(regions), "rejoin_cues": cues, "rejoin_grid_beats": grid,
            "rejoin_phase_beats": phase, "rejoin_hold_beats": number(
                config.get("rejoin_hold_beats", 1), "Beat Prism hold", minimum=0)}


class BeatPrism:
    """Resolve independent historical taps, then paste their spatial regions in order."""

    def __init__(self, project, config, *, max_mask_bytes):
        self.project = project
        self.config = config
        self.size = (project.width, project.height)
        self.span = Fraction((project.end_sample - project.start_sample) * project.fps,
                             project.sample_rate)
        self.files = []
        self.masks = {}
        self.rects = {}
        # Store masks only as 8-bit cropped coverage; advance retained preflight
        # accounting for the same allocated buffers in the native scheduler.
        self.mask_bytes = 0
        self.depth_layer = config.get("depth_source", {}).get("layer")
        if self.depth_layer:
            validate_depth_source(project, self.depth_layer)
        for row in config["regions"]:
            width, height = self.size
            if "rect" in row:
                x, y, x1, y1 = row["rect"]
                self.rects[row["id"]] = (round(x * width), round(y * height),
                                         round(x1 * width), round(y1 * height))
                continue
            if "depth" in row or "background" in row:
                self.rects[row["id"]] = (0, 0, width, height)
                continue
            ref = project.ref(row["mask"])
            self.files.append(ref)
            with Image.open(ref["path"]) as pointed:
                if pointed.format != "PNG" or pointed.mode != "L" or pointed.size != self.size:
                    raise ValueError("Beat Prism mask must be an 8-bit grayscale PNG at project dimensions")
                if row["opacity"] != 1:
                    pointed = pointed.point([round(i * row["opacity"]) for i in range(256)])
                box = pointed.getbbox()
                if box:
                    self.mask_bytes += (box[2] - box[0]) * (box[3] - box[1])
                    if self.mask_bytes > max_mask_bytes:
                        raise ValueError("Beat Prism masks exceed the native temporal FX retained RGB budget")
                self.masks[row["id"]] = (box, pointed.crop(box) if box else None)
        labels = set(config["rejoin_cues"]) | {
            row["hold_cue"] for row in config["regions"] if "hold_cue" in row
        }
        self.holds = defaultdict(list)
        self.rejoins = defaultdict(list)
        start = project.start_sample / project.sample_rate
        found = set()
        for cue in project.cues:
            name = cue["text"]
            if name not in labels or cue["carried"]:
                continue
            found.add(name)
            cycle = cue["cycle"]
            # Compute the encoded coordinate from source time and the rational
            # cycle span, not from the projected/rounded cue ledger frame.
            frame = cycle * self.span + (Fraction(str(cue["source_seconds"]))
                       - Fraction(project.start_sample, project.sample_rate)) * project.fps
            if not 0 <= frame < project.frame_count:
                continue
            self.holds[cycle, name].append(frame)
            if name in config["rejoin_cues"]:
                grid = config["rejoin_grid_beats"]
                phase = config["rejoin_phase_beats"]
                when = project.clock.beat_at(max(start, cue["source_seconds"]))
                downbeat = snap_beat(when, grid, phase, ceil)
                self.rejoins[cycle].append((downbeat, name))
        if labels - found:
            raise ValueError(f"Beat Prism did not find cue names in the selected source: {sorted(labels - found)}")
        for times in self.holds.values():
            times.sort()
        for times in self.rejoins.values():
            times.sort()

    def rejoined(self, frame, cycle):
        if cycle not in self.rejoins:
            return None
        keys = self.rejoins[cycle]
        beat = self.project.clock.beat_at(self.project.source_time(frame))
        i = bisect_right(keys, beat + _EPS, key=lambda row: row[0]) - 1
        if i < 0:
            return None
        target, cue = keys[i]
        if beat < target + self.config["rejoin_hold_beats"] - _EPS:
            return cue
        first = ceil(cycle * self.span)
        previous_time = (self.project.source_time(frame - 1) if frame > first
                         else self.project.start_sample / self.project.sample_rate)
        return cue if self.project.clock.beat_at(previous_time) < target - _EPS or frame == first else None

    def taps(self, frame, lo):
        cycle = floor(Fraction(frame) / self.span)
        rejoin = self.rejoined(frame, cycle)
        if rejoin is not None:
            return [], rejoin
        local_beat = self.project.clock.beat_at(self.project.source_time(frame))
        beat = self.project.continuous_beat(frame)
        result = []
        for row in self.config["regions"]:
            key = row["id"]
            box = self.rects.get(key) or self.masks.get(key, (None, None))[0]
            if not row["opacity"] or box is None or box[0] >= box[2] or box[1] >= box[3]:
                continue
            if "hold_cue" in row:
                times = self.holds.get((cycle, row["hold_cue"]), ())
                i = bisect_right(times, Fraction(frame)) - 1
                index = max(lo, ceil(cycle * self.span), floor(times[i])) if i >= 0 else None
                refs = () if index is None else ((index, Fraction(1)),)
            else:
                if "snap_beats" in row:
                    snapped = snap_beat(local_beat, row["snap_beats"], row["phase_beats"], floor)
                    target = beat + snapped - local_beat
                else:
                    target = beat - row["delay_beats"]
                refs = self._bracket(lo, frame, target, interpolate="delay_beats" in row)
            result.append((f"prism:{key}", refs))
        return result, None

    def _bracket(self, lo, hi, target, *, interpolate):
        clock = self.project.continuous_beat
        if target < clock(lo) - _EPS:
            return ()  # no valid history in the admitted source cycle
        if target >= clock(hi) - _EPS:
            return ((hi, Fraction(1)),)
        while hi - lo > 1:
            probe = (lo + hi) // 2
            if clock(probe) <= target + _EPS:
                lo = probe
            else:
                hi = probe
        low_beat, high_beat = clock(lo), clock(hi)
        if not interpolate or target <= low_beat + _EPS or high_beat - low_beat <= _EPS:
            return ((lo, Fraction(1)),)
        # The project exports fractional beats as float. Convert that observed
        # bracket to a stable rational; no new beat grid or analysis is inferred.
        weight = (Fraction(str(target)) - Fraction(str(low_beat))) / (
            Fraction(str(high_beat)) - Fraction(str(low_beat)))
        return ((lo, 1 - weight), (hi, weight))

    def overlay(self, output, sample, *, depth=None, frame=None, roles=None):
        drawn = []
        for row in self.config["regions"]:
            key = row["id"]
            source = sample(f"prism:{key}")
            if source is None:
                continue
            if "depth" in row or "background" in row:
                if depth is None:
                    raise ValueError("Depth Echo requires native camera-depth samples")
                matte = depth_mask(depth(frame), (depth(index) for index, _ in roles[f"prism:{key}"]), row)
                if matte is not None:
                    output.paste(source, (0, 0), matte)
                    drawn.append(key)
                continue
            if key in self.masks:
                box, matte = self.masks[key]
            else:
                box, matte = self.rects[key], None
            if not box or box[0] >= box[2] or box[1] >= box[3]:
                continue
            crop = source.crop(box)
            if matte is None and row["opacity"] != 1:
                # Spatial coverage is RGB8 alpha, separate from the native
                # linear-light temporal interpolation that produced the tap.
                matte = Image.new("L", crop.size, round(row["opacity"] * 255))
            output.paste(crop, box, matte)
            drawn.append(key)
        return drawn
