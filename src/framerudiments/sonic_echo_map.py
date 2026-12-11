"""Draw source-timed harmony/rhythm similarity arcs from a pinned analysis."""

from bisect import bisect_right
import math

from PIL import Image, ImageDraw, ImageFont

from .io import fields, integer, number, read_json

SCHEMA = "framerudiments.song-echo.v1"
LANES = ("harmony", "rhythm")
MAX_WINDOWS = 640
MAX_LINKS = 1600


class SongEchoMap:
    def __init__(self, project, cfg):
        fields(cfg, {"file", "lanes", "minimum_score", "maximum_links"}, "Song Echo Map")
        if "file" not in cfg:
            raise ValueError("Song Echo Map needs a pinned analysis file")
        ref = project.ref(cfg["file"])
        if ref["bytes"] > 1024 * 1024:
            raise ValueError("Song Echo Map analysis exceeds 1 MiB")
        data = read_json(ref["path"])
        fields(
            data,
            {"schema", "source_sha256", "sample_rate", "bounds_samples", "lanes", "method"},
            "Song Echo analysis",
        )
        if (
            data.get("schema") != SCHEMA
            or data.get("source_sha256") != project.audio_ref["sha256"]
            or type(data.get("sample_rate")) is not int
            or data["sample_rate"] != project.sample_rate
        ):
            raise ValueError("Song Echo Map needs the same pinned master identity and sample rate")
        self.rate = data["sample_rate"]
        bounds = data.get("bounds_samples")
        if not isinstance(bounds, list) or not 3 <= len(bounds) <= MAX_WINDOWS + 1:
            raise ValueError("Song Echo Map needs 2..640 bounded consecutive windows")
        self.samples = tuple(integer(v, "Echo sample boundary", maximum=2**53 - 1) for v in bounds)
        if (
            any(a >= b for a, b in zip(self.samples, self.samples[1:]))
            or self.samples[0] > project.start_sample
            or self.samples[-1] < project.end_sample
        ):
            raise ValueError("Song Echo boundaries must increase and cover the source audio excerpt")
        method = data.get("method")
        fields(
            method,
            {"producer", "window_policy", "harmony", "rhythm", "minimum_gap_windows", "score_floor"},
            "Echo method",
        )
        gap = integer(method.get("minimum_gap_windows"), "Echo minimum gap", minimum=2, maximum=16)
        for k in ("producer", "window_policy", *LANES):
            if not isinstance(method.get(k), str) or not 1 <= len(method[k]) <= 500:
                raise ValueError("Song Echo Map requires bounded analysis provenance")
        if "score_floor" in method:
            fields(method["score_floor"], set(LANES), "Echo score floor")
            for lane in LANES:
                number(method["score_floor"].get(lane), "Echo score floor", minimum=0, maximum=1)
        self.lanes = cfg.get("lanes", list(LANES))
        if (
            not isinstance(self.lanes, list)
            or not self.lanes
            or any(k not in LANES for k in self.lanes)
            or len(set(self.lanes)) != len(self.lanes)
        ):
            raise ValueError("Song Echo lanes may select harmony, rhythm or both without repeats")
        limit = integer(cfg.get("maximum_links", 120), "Echo maximum links", minimum=1, maximum=300)
        minimum = cfg.get("minimum_score", {})
        fields(minimum, set(LANES), "Echo minimum score")
        thresholds = {
            k: number(minimum.get(k, 0), f"Echo {k} threshold", minimum=0, maximum=1) for k in LANES
        }
        recorded = data.get("lanes")
        fields(recorded, set(LANES), "Echo analysis lanes")
        self.links = {}
        for lane in LANES:
            rows = recorded.get(lane)
            if not isinstance(rows, list) or len(rows) > MAX_LINKS:
                raise ValueError("Song Echo matches exceed the lane budget")
            used, parsed = set(), []
            for row in rows:
                fields(row, {"a", "b", "score"}, "Echo match")
                a, b = (integer(row.get(k), f"Echo {k}", maximum=len(self.samples) - 2) for k in ("a", "b"))
                score = number(row.get("score"), "Echo similarity", minimum=0, maximum=1)
                if b - a < gap or (a, b) in used:
                    raise ValueError("Song Echo matches must be unique and outside the local window gap")
                used.add((a, b))
                if score >= thresholds[lane]:
                    parsed.append((a, b, score))
            self.links[lane] = tuple(sorted(parsed, key=lambda v: (-v[2], v[0], v[1]))[:limit])
        self.static = None
        self.label_font = ImageFont.load_default(size=13)
        self.evidence = dict(
            file=ref,
            source_sha256=data["source_sha256"],
            sample_rate=self.rate,
            bounds_samples=[self.samples[0], self.samples[-1]],
            windows=len(bounds) - 1,
            method=method,
            display={k: len(self.links[k]) for k in self.lanes},
            score_thresholds=thresholds,
        )

    def _arc(self, a, b, w, baseline, room):
        left, right = [self._x((self.samples[i] + self.samples[i + 1]) / 2, w) for i in (a, b)]
        height = max(3, room * 0.90 * (1 - math.exp(-(right - left) / max(1, 0.30 * w))))
        return [
            (left + (right - left) * i / 28, baseline - height * math.sin(math.pi * i / 28))
            for i in range(29)
        ]

    def _x(self, sample, width):
        margin = max(2, min(38, width // 15))
        return margin + (width - 2 * margin) * (sample - self.samples[0]) / (
            self.samples[-1] - self.samples[0]
        )

    def _static(self, size, palette):
        w, h = size
        panel = Image.new("RGBA", size)
        draw = ImageDraw.Draw(panel)
        colour = dict(zip(LANES, palette[:2], strict=True))
        slot = h / len(self.lanes)
        font = ImageFont.load_default(size=max(8, min(20, round(h * 0.046))))
        labels = {}
        for n, lane in enumerate(self.lanes):
            baseline = (n + 1) * slot - 28
            if baseline <= n * slot:
                baseline = (n + 0.85) * slot
            room = slot * 0.74
            labels[lane] = baseline, room
            tint = colour[lane]
            if w > 75 and h > 80:
                draw.text((self._x(self.samples[0], w), n * slot + 6), lane.upper(), font=font, fill=tint)
            for a, b, score in reversed(self.links[lane]):
                draw.line(
                    self._arc(a, b, w, baseline, room),
                    fill=(*tint[:3], round((36 + 100 * score) * tint[3] / 255)),
                    width=1,
                )
            draw.line(
                (self._x(self.samples[0], w), baseline, self._x(self.samples[-1], w), baseline),
                fill=(*tint[:3], tint[3] // 2),
                width=1,
            )
            if w > 120 and h > 80:
                for i in range(5):
                    sample = self.samples[0] + i * (self.samples[-1] - self.samples[0]) / 4
                    x = self._x(sample, w)
                    seconds = round(sample / self.rate)
                    stamp = f"{seconds // 60}:{seconds % 60:02}"
                    draw.line((x, baseline, x, baseline + 4), fill=(*tint[:3], tint[3] // 2), width=1)
                    draw.text((x, baseline + 5), stamp, font=font, anchor="mt", fill="#979fb5")
        return panel, labels

    def draw(self, canvas, now, palette):
        if self.static is None:
            self.static = self._static(canvas.size, palette)
        backdrop, labels = self.static
        canvas.alpha_composite(backdrop)
        draw = ImageDraw.Draw(canvas)
        width, _ = canvas.size
        sample = now * self.rate
        index = max(0, min(len(self.samples) - 2, bisect_right(self.samples, sample + 1e-7) - 1))
        cursor = self._x(sample, width)
        visible = {}
        for lane in self.lanes:
            baseline, room = labels[lane]
            tint = palette[LANES.index(lane)]
            rows = []
            for a, b, score in self.links[lane]:
                if index not in (a, b):
                    continue
                draw.line(self._arc(a, b, width, baseline, room), fill=tint, width=3)
                other = a if index == b else b
                x = self._x((self.samples[other] + self.samples[other + 1]) / 2, width)
                draw.ellipse((x - 3, baseline - 3, x + 3, baseline + 3), fill=tint)
                rows.append(
                    dict(other_window=other, source_seconds=self.samples[other] / self.rate, score=score)
                )
            draw.line((cursor, max(0, baseline - 0.9 * room), cursor, baseline + 4), fill="#e7f3ff", width=1)
            draw.ellipse((cursor - 3, baseline - 3, cursor + 3, baseline + 3), fill="#e7f3ff")
            if width >= 400:

                def stamp(seconds):
                    minutes = int(seconds) // 60
                    return f"{minutes}:{int(seconds) % 60:02}"

                minute, tenth = divmod(round(10 * sample / self.rate), 600)
                current = f"{minute}:{tenth / 10:04.1f}"
                matches = ", ".join(stamp(row["source_seconds"]) for row in rows[:3]) or "none in view"
                y = self.lanes.index(lane) * canvas.height / len(self.lanes) + 8
                draw.text(
                    (self._x(self.samples[-1], width), y),
                    f"NOW {current}  /  MATCHES {matches}",
                    font=self.label_font,
                    fill="#b9cbe0",
                    anchor="ra",
                )
            visible[lane] = rows
        return dict(window=index, source_sample=math.floor(sample + 1e-7), active_links=visible)
