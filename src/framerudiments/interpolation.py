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


def smootherstep(t):
    """Quintic time ease, with zero velocity and acceleration at both ends."""
    t = min(1.0, max(0.0, t))
    return t*t*t*(10+t*(-15+6*t))


def c2_monotone_slopes(times, values, active):
    """Limit a monotone spline's key velocities for quintic Bezier hulls.

    Zero acceleration at each key, zero velocity at endpoints/explicit joins.
    Each active velocity is at most 1.25 of each adjacent secant, making all
    six control values ordered and preventing interpolation overshoot.
    """
    slopes = monotone_slopes(times, values)
    out = []
    for i, (slope, keep) in enumerate(zip(slopes, active)):
        if not keep or i == 0 or i == len(times)-1:
            out.append(0.)
            continue
        a = (values[i]-values[i-1])/(times[i]-times[i-1])
        b = (values[i+1]-values[i])/(times[i+1]-times[i])
        cap = 1.25*min(abs(a), abs(b))
        out.append(max(-cap, min(cap, slope)))
    return tuple(out)


def quintic_hermite(a, b, da, db, t):
    """C2 quintic with given endpoint slopes and zero endpoint acceleration."""
    if t <= 0:
        return a
    if t >= 1:
        return b
    # de Casteljau evaluates the bounded Bezier hull without extrapolating.
    # The first/last two control differences are equal (zero acceleration).
    controls = [a, a+da/5, a+2*da/5, b-2*db/5, b-db/5, b]
    while len(controls) > 1:
        controls = [(1-t)*x+t*y for x,y in zip(controls,controls[1:])]
    return controls[0]
