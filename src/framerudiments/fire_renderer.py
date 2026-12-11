"""Selectable fire methods behind one RGBA/burn contract; no silent fallback."""

from pathlib import Path
from copy import copy
import math
from types import SimpleNamespace

from PIL import Image, ImageColor, ImageFilter

from .natural_materials import NaturalMaterial
from .io import file_ref, number, sha256
from .fire_assets import FireAtlas
from .sprite_animation import BeatSpriteLoop
from .material_controls import material_control_ranges, validate_material_controls
from .transforms import affine_rgba, place_rgba

METHODS = ("footage", "sprites", "fluid_2d", "volume", "mantaflow", "stylized", "alcohol")


def builtin_asset(name="marburg"):
    if name not in {"marburg", "mantaflow"}:
        raise ValueError("Unknown bundled flame asset")
    path = Path(__file__).with_name("fire_assets") / name / "atlas.json"
    if not path.is_file():
        raise RuntimeError(f"Bundled {name} atlas unavailable; supply a verified baked asset")
    return {"path": str(path), "sha256": sha256(path)}


class FireRenderer(NaturalMaterial):
    def __init__(
        self,
        size,
        method="footage",
        *,
        asset=None,
        repeat=True,
        warmth=0,
        palette=None,
        palette_vertical=0,
        surface_curve=None,
        backend_settings=None,
        sprite_animation=None,
        **settings,
    ):
        if method not in METHODS:
            raise ValueError(f"Unknown fire method; choose {METHODS}")
        if method == "alcohol":
            from .alcohol_fire import surface_curve as validate_surface_curve

            self.surface_curve = validate_surface_curve(surface_curve)
            settings.setdefault("glow", 0)
        elif surface_curve is not None:
            raise ValueError("Fire surface_curve requires method alcohol")
        super().__init__(size, "fire", **settings)
        if type(repeat) is not bool:
            raise ValueError("Fire repeat must be a boolean")
        self.method = method
        self.closed = False
        self.warmth = number(warmth, "fire warmth grade", minimum=0, maximum=1)
        if palette is not None:
            if not isinstance(palette, (list, tuple)) or len(palette) != 3:
                raise ValueError("Fire palette must contain exactly three CSS colours")
            try:
                self.palette = tuple(ImageColor.getcolor(value, "RGB") for value in palette)
            except (TypeError, ValueError) as exc:
                raise ValueError("Fire palette must contain exactly three CSS colours") from exc
            self.palette_source = list(palette)
        else:
            self.palette = None
            self.palette_source = None
        self.palette_vertical = number(
            palette_vertical, "fire vertical palette bias", minimum=0, maximum=1
        )
        if method == "alcohol" and self.palette_vertical:
            raise ValueError("Alcohol fire uses the authored surface and does not accept palette_vertical")
        self.control_ranges = material_control_ranges("fire", method, palette=self.palette is not None)
        self.control_defaults = {key: getattr(self, key) for key in self.control_ranges}
        self.frame_report = None
        self.repeat = repeat
        self.atlas = None
        self.backend = None
        self.sprite_loop = None
        self.inputs = []
        options = {} if backend_settings is None else backend_settings
        if not isinstance(options, dict):
            raise ValueError("Fire backend_settings must be an object")
        if method in {"footage", "sprites", "mantaflow"}:
            if options:
                raise ValueError("Atlas fire does not accept simulation settings")
            self.atlas = FireAtlas(
                asset or builtin_asset("mantaflow" if method == "mantaflow" else "marburg")
            )
            self.inputs = [self.atlas.reference, self.atlas.image_ref]
            if (
                method == "mantaflow"
                and self.atlas.evidence["provenance"].get("method") != "blender-mantaflow"
            ):
                self.atlas.close()
                raise ValueError("Mantaflow method requires its actual bake provenance")
        elif asset is not None:
            raise ValueError("Only footage, sprites and mantaflow accept an atlas")
        if sprite_animation is not None:
            if self.atlas is None or not repeat:
                raise ValueError("Fire sprite_animation requires a looping atlas-backed method")
            self.sprite_loop = BeatSpriteLoop(sprite_animation, self.atlas.frames)
        if method == "fluid_2d":
            from .fire_fluid import FluidFire

            self.backend = FluidFire(self.internal, seed=self.seed, **options)
        elif method == "volume":
            from .fire_volume import VolumeFire

            self.backend = VolumeFire(self.internal, seed=self.seed, **options)
        elif method in {"stylized", "alcohol"} and options:
            raise ValueError("Procedural fire uses ordinary material settings")
        if method == "sprites":
            self._make_emitter(sprite_animation)
        self.evidence.update(
            method=method,
            warmth_grade=self.warmth,
            palette=self.palette_source,
            palette_vertical=self.palette_vertical,
            repeat=repeat,
            sprite_animation=sprite_animation,
            asset=self.atlas.evidence if self.atlas else None,
            backend="opengl"
            if method == "volume"
            else "numpy"
            if method in {"fluid_2d", "stylized", "alcohol"}
            else "pinned-atlas",
            backend_details=self.backend.evidence if self.backend else None,
            limits="Method-specific visual renderer; a successful render is not perceptual approval, measured combustion or rights validation",
        )
        modules = ["natural_materials.py", "fire_renderer.py", "fire_assets.py", "material_controls.py"]
        if method == "alcohol":
            self.evidence["surface_curve"] = [list(point) for point in self.surface_curve]
            modules.append("alcohol_fire.py")
        if method in {"fluid_2d", "volume"}:
            modules.append("fire_fluid.py" if method == "fluid_2d" else "fire_volume.py")
        if self.sprite_loop:
            modules.append("sprite_animation.py")
        if method == "sprites":
            modules.append("particle_engine.py")
        sources = [
            dict(path=str(Path(__file__).with_name(name)), sha256=sha256(Path(__file__).with_name(name)))
            for name in modules
        ]
        self.inputs.extend(sources)
        self.evidence["implementation"] = sources

    def _make_emitter(self, sprite_animation):
        from .particle_engine import ParticleEmitter
        from .compositor import FrameContext
        from fractions import Fraction

        fps = 60
        horizon = 86400 * 8 + 2

        def context(n):
            return FrameContext(n, n / fps, n / fps, 0, None, None)

        refs = []
        p = SimpleNamespace(
            width=self.internal[0],
            height=self.internal[1],
            fps=fps,
            base=Path("."),
            inputs=refs,
            start_sample=0,
            end_sample=48000 * horizon,
            sample_rate=48000,
            repeats=1,
            frame_count=fps * horizon,
            slice_duration=Fraction(horizon),
            clock=None,
        )

        def ref(value):
            result = file_ref(value, p.base)
            refs.append(result)
            return result

        p.ref = ref
        config = {
            "id": "fire-sprites",
            "type": "emitter",
            "kind": "particles",
            "bounds": [0, 0, *self.internal],
            "particle_atlas": {k: self.atlas.reference[k] for k in ("path", "sha256")},
            "emission": {"mode": "continuous"},
            "end_seconds": horizon,
            "style": {
                "seed": self.seed,
                "rate": 55,
                "lifetime": 1.1,
                "size": max(8, min(70, self.internal[1] * 0.16)),
                "stretch": 2,
                "shape": "soft",
                "softness": 0.1,
                "size_growth": 0.15,
                "speed": 0.24,
                "direction": -90,
                "spread": 18,
                "wind": 0.025,
                "turbulence": 0.04,
                "emitter_x": 0.5,
                "emitter_y": 0.9,
                "emitter_width": 1,
                "emitter_height": 0.02,
                "rotation": -6,
                "rotation_randomness": 12,
                "spin": 0,
                "fade_in": 0.08,
                "fade_out": 0.6,
                "opacity": 0.8,
                "trail": 0,
                "colour": "#FFFFFF",
                "secondary_colour": "#FFFFFF",
            },
        }
        if sprite_animation is not None:
            config["sprite_animation"] = sprite_animation
        self.emitter = ParticleEmitter(p, config, context)
        self.emitter_context = context

    def _footage(self, seconds, beat):
        image = Image.new("RGBA", self.size)
        base_h = max(8, self.size[1] * self.flame_height)
        cw, ch = self.atlas.cell_size
        base_w = max(4, base_h * cw / ch)
        step = max(2, base_w * 0.42)
        count = math.ceil(self.size[0] / step) + 3
        for i in range(count):
            # Vary every jet deterministically so a real source does not become
            # an artificial picket-fence pattern when it spans a wide surface.
            code = (i * 1103515245 + self.seed * 12345) & 0x7FFFFFFF
            scale = 0.72 + ((code >> 4) % 67) / 100
            speed = 0.82 + ((code >> 11) % 39) / 100
            h = max(8, base_h * scale)
            w = max(4, h * cw / ch)
            t = seconds * speed + ((code >> 17) % 997) / 137
            tile = (self.atlas.cell(self.sprite_loop.index(beat, slot=i, seed=self.seed))
                    if self.sprite_loop else self.atlas.frame_at(t, repeat=self.repeat))
            if code & 1:
                tile = tile.transpose(Image.Transpose.FLIP_LEFT_RIGHT)
            angle = ((code >> 23) % 7) - 3
            jitter_x = ((code >> 7) % max(2, step)) - step / 2
            x = (i - 1) * step + jitter_x
            y = self.size[1] + (((code >> 14) % 13) - 6) * base_h / 100
            place_rgba(image, tile, (x, y), scale=(w/cw, h/ch), rotation=angle,
                       anchor=(cw*.18, ch))
        return image

    def render(self, seconds, *, front=0.96, amount=1, controls=None, beat=None):
        values = {**self.control_defaults, **validate_material_controls(
            {} if controls is None else controls, self.control_ranges, "fire")}
        # A detached parameter view shares owned resources but never changes
        # the base renderer, baked source or existing simulation history.
        view = copy(self)
        for key, value in values.items():
            setattr(view, key, value)
        if self.sprite_loop:
            beat = number(beat, "fire sprite animation beat")
        tile = view._render(seconds, front=front, amount=amount, beat=beat)
        if self.method in {"sprites", "fluid_2d", "volume"}:
            ratio = values["flame_height"] / self.flame_height
            if ratio != 1:
                anchor = front * self.size[1]
                tile = affine_rgba(tile, self.size,
                                   (1, 0, 0, 0, 1 / ratio, anchor * (1 - 1 / ratio)))
        self.frame_report = dict(fire_source_seconds=seconds, method=self.method,
                                 fire_controls=values)
        return tile

    def _render(self, seconds, *, front=0.96, amount=1, beat=None):
        if self.closed:
            raise RuntimeError("Fire renderer is closed")
        seconds = number(seconds, "fire source seconds", minimum=0, maximum=86400)
        front = number(front, "fire front", minimum=-0.5, maximum=1.5)
        amount = number(amount, "fire amount", minimum=0, maximum=1)
        if self.method == "stylized":
            tile = super().render(seconds, front=front, amount=amount)
            # Keep the compatibility/default path byte-for-byte unchanged.
            # Explicit palettes used to be accepted but ignored here.
            return self._palette_grade(tile, front) if self.palette else tile
        if self.method == "alcohol":
            from .alcohol_fire import render_alcohol

            return render_alcohol(self, seconds, front=front, amount=amount)
        seconds *= self.speed
        if not amount:
            return Image.new("RGBA", self.size)
        if self.method in {"footage", "mantaflow"}:
            tile = self._footage(seconds, beat)
        elif self.method == "sprites":
            t = seconds + 1.2
            canvas = Image.new("RGBA", self.internal)
            n = round(t * 60)
            self.emitter.draw(canvas, self.emitter_context(n), animation_beat=beat)
            tile = canvas
        else:
            tile = self.backend.frame(seconds)
        if tile.size != self.size:
            tile = tile.convert("RGBa").resize(self.size, Image.Resampling.LANCZOS).convert("RGBA")
        if self.palette and self.method in {"fluid_2d", "volume"}:
            tile = self._palette_grade(tile, None)
        if self.warmth and self.method in {"footage", "sprites", "mantaflow"}:
            np = self.np
            a = np.asarray(tile, dtype=np.float32) / 255
            # Grade straight RGB from the source emission. Alpha remains the
            # photographed/simulated silhouette so blue-screen fringes cannot
            # leak into a warm fire treatment.
            energy = np.max(a[:, :, :3], axis=2)
            if self.palette:
                low, middle, high = (np.asarray(colour, dtype=np.float32) / 255 for colour in self.palette)
                split = 0.58
                lower_t = np.clip(energy / split, 0, 1)[:, :, None]
                upper_t = np.clip((energy - split) / (1 - split), 0, 1)[:, :, None]
                lower = low + (middle - low) * lower_t
                upper = middle + (high - middle) * upper_t
                warm = np.where((energy < split)[:, :, None], lower, upper)
                # Keep low-energy tongues dark while allowing the hot core to
                # reach the selected highlight. Alpha continues to own shape.
                warm *= (0.28 + 0.72 * energy)[:, :, None]
            else:
                warm = np.dstack(
                    (
                        np.ones_like(energy),
                        np.clip(0.12 + energy * 0.82, 0, 1),
                        np.clip((energy - 0.93) * 8, 0, 1),
                    )
                )
            a[:, :, :3] = a[:, :, :3] * (1 - self.warmth) + warm * self.warmth
            tile = Image.fromarray(np.rint(a * 255).astype(np.uint8))
        if front != 1:
            shifted = Image.new("RGBA", self.size)
            shifted.alpha_composite(tile, (0, round((front - 1) * self.size[1])))
            tile = shifted
        if self.palette and self.palette_vertical:
            # Apply the tip bias after front placement. Otherwise a moving burn
            # front can translate all cooler graded pixels off-canvas and leave
            # only the body/core colours visible at the consumption edge.
            np = self.np
            a = np.asarray(tile, dtype=np.float32) / 255
            energy = np.max(a[:, :, :3], axis=2)
            low = np.asarray(self.palette[0], dtype=np.float32) / 255
            y = np.linspace(0, 1, a.shape[0], dtype=np.float32)[:, None]
            tip = np.clip((front - y) / max(0.05, self.flame_height), 0, 1)
            tip *= self.palette_vertical
            cool = low[None, None, :] * (0.38 + 0.62 * energy)[:, :, None]
            a[:, :, :3] = a[:, :, :3] * (1 - tip[:, :, None]) + cool * tip[:, :, None]
            tile = Image.fromarray(np.rint(a * 255).astype(np.uint8))
        factor = amount * self.opacity
        tile.putalpha(tile.getchannel("A").point(lambda a: round(a * factor)))
        if self.glow:
            glow = tile.filter(ImageFilter.GaussianBlur(max(0.5, self.size[1] * 0.012)))
            glow.putalpha(glow.getchannel("A").point(lambda a: round(a * min(0.3, self.glow * 0.15))))
            glow.alpha_composite(tile)
            tile = glow
        return tile

    def _palette_grade(self, tile, front):
        """Apply an explicit three-stop palette without changing the silhouette."""
        np = self.np
        a = np.asarray(tile, dtype=np.float32) / 255
        energy = np.max(a[:, :, :3], axis=2)
        low, middle, high = (np.asarray(colour, dtype=np.float32) / 255 for colour in self.palette)
        lower = low + (middle - low) * np.clip(energy / .58, 0, 1)[:, :, None]
        upper = middle + (high - middle) * np.clip((energy - .58) / .42, 0, 1)[:, :, None]
        rgb = np.where((energy < .58)[:, :, None], lower, upper)
        rgb *= (.28 + .72 * energy)[:, :, None]
        if self.palette_vertical and front is not None:
            y = np.linspace(0, 1, a.shape[0], dtype=np.float32)[:, None]
            tip = np.clip((front - y) / max(.05, self.flame_height), 0, 1) * self.palette_vertical
            cool = low[None, None, :] * (.38 + .62 * energy)[:, :, None]
            rgb = rgb * (1 - tip[:, :, None]) + cool * tip[:, :, None]
        a[:, :, :3] = rgb
        return Image.fromarray(np.rint(a * 255).astype(np.uint8))

    def close(self):
        if self.closed:
            return
        if self.backend:
            self.backend.close()
        if self.atlas:
            self.atlas.close()
        if hasattr(self, "emitter"):
            self.emitter.close()
        self.evidence["cleanup_verified"] = True
        self.closed = True
