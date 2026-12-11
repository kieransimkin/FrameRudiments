"""Section-level calibrated Fourier profiles on the source clock."""

from bisect import bisect_right
import math

from PIL import Image, ImageDraw

from .io import fields, number
from .motion import Motion
from .note_view_support import font, text
from .sonic_energy_map import MAX_BUCKETS, section_boundaries
from .spectrum import spectrum_bands


def section_db_profiles(rows, boundaries, stop):
    """Integrate mean-square band amplitude, not arithmetic means of dB."""
    result = []
    stops = [t for t, _ in boundaries[1:]] + [stop]
    cursor = 0
    for (first, name), end in zip(boundaries, stops):
        power = [0.0] * len(rows[0][2])
        duration = end - first
        while cursor < len(rows) and rows[cursor][1] <= first:
            cursor += 1
        i = cursor
        while i < len(rows) and rows[i][0] < end:
            a, b, amplitudes = rows[i]
            weight = (min(end, b) - max(first, a)) / duration
            if weight > 0:
                for k, amplitude in enumerate(amplitudes):
                    power[k] += amplitude * amplitude * weight
            i += 1
        result.append(
            dict(
                name=name,
                start_seconds=first,
                end_seconds=end,
                bands_dbfs=tuple(10 * math.log10(v) if v > 0 else None for v in power),
            )
        )
    return tuple(result)


def compare_profiles(current, reference, floor):
    return tuple(
        new - old if new is not None and old is not None and min(new, old) >= floor else None
        for new, old in zip(current, reference)
    )


class SpectralFingerprint:
    def __init__(self, project, config):
        fields(
            config,
            {"file", "axes", "reference_section", "sample_seconds", "floor_dbfs", "delta_scale_db", "labels"},
            "spectral fingerprints",
        )
        self.project = project
        self.start = project.start_sample / project.sample_rate
        self.stop = project.end_sample / project.sample_rate
        self.floor = number(
            config.get("floor_dbfs", -72), "Fingerprint display floor", minimum=-120, maximum=-15
        )
        self.delta_scale = number(
            config.get("delta_scale_db", 12), "Fingerprint delta scale", minimum=1, maximum=60
        )
        self.labels = config.get("labels", bool(project.font_ref))
        if type(self.labels) is not bool or self.labels and not project.font_ref:
            raise ValueError("Fingerprint labels need a boolean and a pinned font")
        reference = project.ref(config["file"])
        if reference["bytes"] > 64 * 1024 * 1024:
            raise ValueError("Fingerprint recording exceeds 64 MiB")
        motion = Motion(
            dict(kind="recording", file=config["file"], interpolate=True), project.base, project.clock
        )
        axes = config.get("axes")
        if (
            not isinstance(axes, list)
            or not 3 <= len(axes) <= 64
            or any(not isinstance(axis, str) or axis not in motion.value_dimensions for axis in axes)
            or len(set(axes)) != len(axes)
        ):
            raise ValueError("Fingerprint needs 3..64 distinct calibrated Fourier band axes")
        indices = tuple(motion.value_dimensions.index(axis) for axis in axes)
        bands = spectrum_bands(motion, indices)
        if (
            bands[0].source_sha256 != project.audio_ref["sha256"]
            or bands[0].sample_rate != project.sample_rate
        ):
            raise ValueError("Fingerprint bands must belong to the pinned master and sample rate")
        native = motion.recording
        rate = native.bpm / 60 * 64
        if (
            native.beat_zero_seconds + native.start_pip / rate > self.start + 1e-9
            or native.beat_zero_seconds + (native.start_pip + native.sample_count) / rate < self.stop - 1e-9
        ):
            raise ValueError("Fingerprint recording does not cover the project excerpt")
        self.axes = tuple(dict(name=b.name, low_hz=b.low_hz, high_hz=b.high_hz) for b in bands)
        boundaries = section_boundaries(project.cues, self.start, self.stop)
        self.starts = tuple(t for t, _ in boundaries)
        requested = number(
            config.get("sample_seconds", 0.05), "Fingerprint sample spacing", minimum=0.01, maximum=2
        )
        count = min(MAX_BUCKETS, max(1, math.ceil((self.stop - self.start) / requested)))
        step = (self.stop - self.start) / count
        rows = []
        for i in range(count):
            values = motion.recording_values(self.start + (i + 0.5) * step)
            amplitudes = tuple(b.rms(values[j]) for b, j in zip(bands, indices))
            if any(v > 1e6 for v in amplitudes):
                raise ValueError("Fingerprint band calibration is outside the supported amplitude range")
            rows.append((self.start + i * step, self.start + (i + 1) * step, amplitudes))
        self.sections = section_db_profiles(rows, boundaries, self.stop)
        self.reference_index = None
        if "reference_section" in config:
            name = text(config["reference_section"], "Fingerprint reference section", 80)
            matches = [i for i, profile in enumerate(self.sections) if profile["name"] == name]
            if len(matches) != 1:
                raise ValueError("Fingerprint reference section must match a unique source cue label")
            self.reference_index = matches[0]
        self.evidence = dict(
            file=reference,
            bands=self.axes,
            sections=self.sections,
            reference_policy="named fixed cue" if self.reference_index is not None else "previous section",
            reference_section=config.get("reference_section"),
            buckets=count,
            sample_seconds=step,
            floor_dbfs=self.floor,
            units="PCM-unity per-band RMS dBFS; not LUFS or perceptual loudness",
        )
        self._plate_key = None
        self._plate = None

    def at(self, now):
        i = max(0, bisect_right(self.starts, now) - 1)
        j = self.reference_index if self.reference_index is not None else i - 1 if i > 0 else None
        current = self.sections[i]
        reference = self.sections[j] if j is not None else None
        delta = (
            compare_profiles(current["bands_dbfs"], reference["bands_dbfs"], self.floor) if reference else ()
        )
        return i, j, dict(section=current, reference=reference, differences_db=delta, bands=self.axes)

    def _label(self, painter, xy, value, size, shade, limit):
        if not self.labels:
            return
        face = font(self, size)
        while value and painter.textlength(value, font=face) > limit:
            value = value[:-1]
        if value:
            painter.text(xy, value, font=face, fill=shade)

    def _draw_profiles(self, size, report, palette):
        w, h = size
        plate = Image.new("RGBA", size)
        d = ImageDraw.Draw(plate)
        left, right = w * 0.13, w * 0.962
        top, bottom = h * 0.19, h * 0.60
        zero, depth = h * 0.77, h * 0.10
        current = report["section"]
        reference = report["reference"]
        cyan, orange = palette[:2]
        axis_name = current["name"] or "Current slice"
        against = reference["name"] or "Reference slice" if reference else "No earlier section"
        label_size = min(w * 0.028, h * 0.041)
        self._label(
            d, (left, h * 0.032), "SPECTRAL FINGERPRINTS", min(w * 0.04, h * 0.055), "#e9f6ff", right - left
        )
        self._label(d, (left, h * 0.108), axis_name, label_size, cyan, (right - left) * 0.46)
        self._label(
            d, (left + (right - left) * 0.48, h * 0.108), against, label_size, orange, (right - left) * 0.50
        )
        LOW = self.axes[0]["low_hz"] or min(1, self.axes[0]["high_hz"] / 2)
        HIGH = self.axes[-1]["high_hz"]
        width = math.log(HIGH / LOW)

        def x(hz):
            return left + (right - left) * math.log(max(LOW, hz) / LOW) / width

        def y(value):
            return bottom - (bottom - top) * (max(self.floor, min(0, value)) - self.floor) / -self.floor

        for k in range(5):
            db = self.floor * k / 4 if k else 0.0
            d.line((left, y(db), right, y(db)), fill="#314b64")
            self._label(
                d,
                (w * 0.035, y(db) - h * 0.017),
                f"{db:.0f}",
                min(w * 0.022, h * 0.032),
                "#aac4db",
                left - w * 0.04,
            )
        d.line((left, zero, right, zero), fill="#66839b")
        for i, band in enumerate(self.axes):
            a, b = x(band["low_hz"]), x(band["high_hz"])
            if b - a < 1:
                continue
            pad = min((b - a) * 0.15, 2)
            actual = current["bands_dbfs"][i]
            ref = reference["bands_dbfs"][i] if reference else None
            if actual is not None and actual >= self.floor:
                d.rectangle((a + pad, y(actual), b - pad, bottom), fill=(*cyan[:3], 150))
                d.line((a + pad, y(actual), b - pad, y(actual)), fill=cyan, width=2)
            if ref is not None and ref >= self.floor:
                yy = y(ref)
                d.line((a + pad, yy, b - pad, yy), fill=orange, width=2)
            delta = report["differences_db"][i] if reference else None
            if delta is not None:
                scale = max(-1, min(1, delta / self.delta_scale))
                height = zero - depth * scale
                d.rectangle(
                    (a + pad, min(zero, height), b - pad, max(zero, height)),
                    fill=(*((cyan if delta >= 0 else orange)[:3]), 200),
                )
            elif reference:
                d.line((a + pad, zero, b - pad, zero), fill="#738596", width=2)
        stride = 0
        for hz in (20, 50, 100, 200, 500, 1000, 2000, 5000, 10000, 20000):
            if not LOW <= hz <= HIGH:
                continue
            p = x(hz)
            if p < stride:
                continue
            stride = p + w * 0.075
            stamp = f"{hz / 1000:g}k" if hz >= 1000 else str(hz)
            self._label(
                d,
                (min(p, right - w * 0.035), h * 0.625),
                stamp,
                min(w * 0.023, h * 0.034),
                "#b4ccde",
                w * 0.066,
            )
        self._label(
            d,
            (w * 0.032, h * 0.70),
            f"+{self.delta_scale:g}",
            min(w * 0.018, h * 0.030),
            cyan,
            left - w * 0.035,
        )
        self._label(
            d,
            (w * 0.032, h * 0.826),
            f"−{self.delta_scale:g}",
            min(w * 0.018, h * 0.030),
            orange,
            left - w * 0.035,
        )
        self._label(
            d,
            (left, h * 0.91),
            "Frequency (Hz)   /   upper: dBFS   lower: difference in dB",
            min(w * 0.023, h * 0.033),
            "#a9c5da",
            right - left,
        )
        return plate

    def draw(self, canvas, now, palette):
        i, j, report = self.at(now)
        w, h = canvas.size
        if min(w, h) < 24:
            return report
        key = canvas.size, i, j
        if key != self._plate_key:
            self._plate = self._draw_profiles(canvas.size, report, palette)
            self._plate_key = key
        canvas.alpha_composite(self._plate)
        x0, x1 = w * 0.13, w * 0.962
        draw = ImageDraw.Draw(canvas)
        draw.line((x0, h * 0.973, x1, h * 0.973), fill="#375269")
        px = x0 + (x1 - x0) * (now - self.start) / (self.stop - self.start)
        draw.line((px, h * 0.960, px, h * 0.986), fill="#f4f9ff", width=max(1, round(w * 0.002)))
        return report
