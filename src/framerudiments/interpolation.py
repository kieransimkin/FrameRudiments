"""Shape-preserving cubic interpolation for ordered scalar tracks."""

from bisect import bisect_right


def limited_slope(before, after, before_width=1., after_width=1.):
    """Weighted harmonic slope, zero at a hold or direction change."""
    if before == 0 or after == 0 or (before < 0) != (after < 0):
        return 0.
    left = 2 * after_width + before_width
    right = after_width + 2 * before_width
    return (left + right) / (left / before + right / after)


def monotone_slopes(times, values):
    widths = tuple(b - a for a, b in zip(times, times[1:]))
    secants = tuple((b - a) / h for a, b, h in zip(values, values[1:], widths))
    inside = tuple(limited_slope(a, b, h0, h1)
                   for a, b, h0, h1 in zip(secants, secants[1:], widths, widths[1:]))
    return (secants[0], *inside, secants[-1])


def hermite(a, b, da, db, t):
    """Interpolate one interval. da and db are slopes in interval units."""
    delta = b - a
    return a + t * (da + t * ((3 * delta - 2 * da - db) + t * (da + db - 2 * delta)))


class SmoothBeatPhase:
    """Continuous beat velocity through authoritative anchors and extrapolation."""

    def __init__(self, times, beats):
        self.times = tuple(times)
        self.beats = tuple(beats)
        self.slopes = monotone_slopes(self.times, self.beats)

    def at(self, seconds):
        index = bisect_right(self.times, seconds) - 1
        if index < 0:
            return self.beats[0] + (seconds - self.times[0]) * self.slopes[0]
        if index == len(self.times) - 1:
            return self.beats[-1] + (seconds - self.times[-1]) * self.slopes[-1]
        width = self.times[index + 1] - self.times[index]
        return hermite(self.beats[index], self.beats[index + 1],
                       width * self.slopes[index], width * self.slopes[index + 1],
                       (seconds - self.times[index]) / width)
