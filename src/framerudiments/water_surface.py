"""Seeded, absolute-time ocean displacement; no stateful fluid solver or DSP.

Gerstner geometry follows Finch's GPU Gems model. The optional Phillips FFT
field follows Tessendorf's conjugate spectral evolution. Equations are
implemented here; no source code or asset from either publication is copied.
"""
import math

from .io import integer, number


class WaterSurface:
    """Periodic metre-space displacement/normal/whitecap fields, capped at 256²."""

    def __init__(self, method="gerstner", *, seed=7, grid=128, patch_size=64,
                 amplitude=0.65, wind_speed=12, wind_direction=20, choppiness=0.65):
        if method not in {"gerstner", "fft"}:
            raise ValueError("Water method must be gerstner or fft")
        self.seed = integer(seed, "water seed", maximum=2**32 - 1)
        self.grid = integer(grid, "water grid", minimum=32, maximum=256)
        if self.grid & (self.grid - 1):
            raise ValueError("Water grid must be a power of two")
        self.patch_size = number(patch_size, "water patch metres", minimum=16, maximum=1024)
        self.amplitude = number(amplitude, "water amplitude metres", minimum=0, maximum=4)
        self.wind_speed = number(wind_speed, "water wind metres per second", minimum=0.1, maximum=60)
        self.direction = number(wind_direction, "water wind degrees", minimum=-360, maximum=360)
        self.choppiness = number(choppiness, "water choppiness", minimum=0, maximum=0.95)
        try:
            import numpy as np
        except ImportError as exc:
            raise RuntimeError("Water fields require framerudiments[materials] or [gpu]") from exc
        self.np, self.method = np, method
        self.rng = np.random.default_rng(self.seed)
        coordinates = np.arange(self.grid, dtype="f8") * self.patch_size / self.grid
        self.x, self.z = np.meshgrid(coordinates, coordinates)
        angle = math.radians(self.direction)
        self.wind = np.array([math.cos(angle), math.sin(angle)])
        if method == "fft":
            self._init_fft()
        else:
            self._init_gerstner(angle)
        self.evidence = dict(method=method, seed=self.seed, grid=self.grid, patch_metres=self.patch_size,
                             amplitude_metres=self.amplitude, wind_metres_per_second=self.wind_speed,
                             wind_degrees=self.direction, choppiness=self.choppiness,
                             clock="absolute original source seconds; no integration or temporal cache",
                             limits="Periodic deep-water appearance; no breaking-wave, shoreline, collision or wake solver")

    def _init_gerstner(self, angle):
        np = self.np
        self.waves = []
        weights = np.geomspace(1, 0.045, 10)
        weights /= weights.sum()
        for i, weight in enumerate(weights):
            theta = angle + self.rng.uniform(-0.65, 0.65)
            peak_wavelength = max(.1, .6 * self.wind_speed**2 / 9.81)
            mode = min(self.grid / 5, max(1, round(self.patch_size / peak_wavelength * 1.45**i)))
            # Integer modes make the displacement and its derivatives tile.
            vector = np.rint(np.array([math.cos(theta), math.sin(theta)]) * mode)
            if not vector.any():
                vector[0] = 1
            kvec = 2 * math.pi * vector / self.patch_size
            k = float(np.linalg.norm(kvec))
            self.waves.append((kvec, k, weight * self.amplitude, self.rng.uniform(0, 2 * math.pi)))
        total = sum(k * amp for _, k, amp, _ in self.waves)
        self.q = self.choppiness / max(total, 1e-12)
        # sum(Q*k*A) <= .95 prevents overturning in the analytic parameterisation.

    def _init_fft(self):
        np = self.np
        freq = 2 * math.pi * np.fft.fftfreq(self.grid, d=self.patch_size / self.grid)
        self.kx, self.kz = np.meshgrid(freq, freq)
        k2 = self.kx**2 + self.kz**2
        self.k = np.sqrt(k2)
        safe = np.where(k2 > 0, k2, 1)
        kw = (self.kx * self.wind[0] + self.kz * self.wind[1]) / np.sqrt(safe)
        length = self.wind_speed**2 / 9.81
        spectrum = np.exp(-1 / (safe * length**2)) * kw**2 / safe**2
        spectrum *= np.exp(-safe * 0.08**2) * np.where(kw < 0, 0.12, 1)
        spectrum[0, 0] = 0
        gaussian = self.rng.normal(size=self.k.shape) + 1j * self.rng.normal(size=self.k.shape)
        self.h0 = gaussian * np.sqrt(spectrum / 2)
        # Expected RMS is amplitude, with numpy's inverse-transform normalisation.
        self.h0 *= self.amplitude * self.grid**2 / max(float(np.sqrt(2 * spectrum.sum())), 1e-12)
        indices = (-np.arange(self.grid)) % self.grid
        self.h0_negative_conjugate = np.conj(self.h0[np.ix_(indices, indices)])
        self.omega = np.sqrt(9.81 * self.k)

    def displacement(self, seconds, *, drive=1):
        t = number(seconds, "water source time", minimum=0, maximum=86400)
        drive = number(drive, "water drive", minimum=0, maximum=1)
        np = self.np
        if self.method == "fft":
            phase = np.exp(1j * self.omega * t)
            spectrum = self.h0 * phase + self.h0_negative_conjugate * np.conj(phase)
            inverse_k = np.divide(1, self.k, out=np.zeros_like(self.k), where=self.k > 0)
            h = np.fft.ifft2(spectrum).real
            dx = np.fft.ifft2(-1j * self.kx * inverse_k * spectrum).real * self.choppiness
            dz = np.fft.ifft2(-1j * self.kz * inverse_k * spectrum).real * self.choppiness
        else:
            h, dx, dz = (np.zeros_like(self.x) for _ in range(3))
            for vector, k, amp, phase in self.waves:
                theta = vector[0] * self.x + vector[1] * self.z - math.sqrt(9.81 * k) * t + phase
                h += amp * np.sin(theta)
                horizontal = self.q * amp * np.cos(theta)
                dx += vector[0] / k * horizontal
                dz += vector[1] / k * horizontal
        return np.stack((dx, h, dz), axis=-1) * drive

    def sample(self, seconds, *, drive=1):
        """Return float32 displacement+foam and upward unit-normal+height arrays."""
        np = self.np
        displacement = self.displacement(seconds, drive=drive)
        spacing = self.patch_size / self.grid
        ddx = (np.roll(displacement, -1, 1) - np.roll(displacement, 1, 1)) / (2 * spacing)
        ddz = (np.roll(displacement, -1, 0) - np.roll(displacement, 1, 0)) / (2 * spacing)
        tx, tz = ddx.copy(), ddz.copy()
        tx[..., 0] += 1
        tz[..., 2] += 1
        normals = np.cross(tz, tx)
        normals /= np.maximum(np.linalg.norm(normals, axis=-1, keepdims=True), 1e-10)
        jacobian = tx[..., 0] * tz[..., 2] - tx[..., 2] * tz[..., 0]
        foam = np.clip((0.82 - jacobian) * 2.8, 0, 1)
        return (np.dstack((displacement, foam)).astype("f4"),
                np.dstack((normals, displacement[..., 1])).astype("f4"))
