"""Actual GPU fog and snow over the source-bound, seek-safe weather simulation."""

import math
from pathlib import Path

from PIL import Image, ImageFilter

from .io import fields, integer, number, sha256
from .weather_simulation import WeatherSimulation
from .material_controls import material_control_ranges, validate_material_controls
from . import weather_shaders as shaders

MAX_WEATHER_PIXELS = 16_777_216


class WeatherRenderer:
    """The original FBM fog, three crystal masks and depth/inertia equations.

    WebGL's premultiplied drawing-buffer interpretation is preserved before
    ordinary straight-alpha compositing. Shader precision remains driver-bound.
    """

    def __init__(self, size, kind, **settings):
        if kind not in ("fog", "snow"):
            raise ValueError("Weather kind must be fog or snow")
        fields(
            settings,
            {
                "seed",
                "viewport",
                "dpr",
                "count",
                "time_offset_seconds",
                "drive_windows",
                "inputs",
                "blur",
                "contrast",
                "density",
                "particle_size",
            },
            "weather style",
        )
        if not isinstance(size, (tuple, list)) or len(size) != 2:
            raise ValueError("Weather size needs width and height")
        self.size = tuple(integer(x, "weather output dimension", minimum=2, maximum=7680) for x in size)
        if math.prod(self.size) > MAX_WEATHER_PIXELS:
            raise ValueError("Weather output exceeds sixteen megapixels")
        self.kind = kind
        self.dpr = number(settings.get("dpr", 1), "weather DPR", minimum=0.5, maximum=2)
        self.offset = number(
            settings.get("time_offset_seconds", 0), "weather time offset", minimum=0, maximum=600
        )
        self.blur = number(
            settings.get("blur", 1.1 if kind == "fog" else 0), "weather blur", minimum=0, maximum=20
        )
        self.contrast = number(
            settings.get("contrast", 1.06 if kind == "fog" else 1), "weather contrast", minimum=0, maximum=4
        )
        if kind == "fog" and "particle_size" in settings:
            raise ValueError("Weather particle_size requires kind snow")
        self.control_ranges = material_control_ranges(kind)
        self.control_defaults = validate_material_controls({
            "blur": self.blur, "contrast": self.contrast, "density": settings.get("density", 1),
            **({"particle_size": settings.get("particle_size", 1)} if kind == "snow" else {}),
        }, self.control_ranges, kind)
        self.simulation = WeatherSimulation(
            settings.get("viewport", size),
            seed=settings.get("seed", 7),
            count=settings.get("count"),
            drive_windows=settings.get("drive_windows", ()),
            inputs=settings.get("inputs", ()),
        )
        self.internal = tuple(math.floor(v * self.dpr + 0.5) for v in self.simulation.viewport)
        if math.prod(self.internal) > MAX_WEATHER_PIXELS:
            raise ValueError(
                "Weather native canvas exceeds sixteen megapixels; reduce reference viewport or DPR"
            )
        self.closed = False
        self.resources = []
        self.frame_report = None
        self.inputs = [
            {"path": str(Path(path).resolve()), "sha256": sha256(path)}
            for path in (
                __file__,
                Path(__file__).with_name("material_controls.py"),
                shaders.__file__,
                __import__(WeatherSimulation.__module__, fromlist=["x"]).__file__,
            )
        ]
        try:
            import moderngl
            import numpy as np
        except ImportError as exc:
            raise RuntimeError(
                "Weather requires framerudiments[gpu] and a native OpenGL 3.3 context"
            ) from exc
        self.gl, self.np = moderngl, np
        try:
            try:
                self.ctx = moderngl.create_standalone_context(require=330, backend="egl")
            except Exception:
                self.ctx = moderngl.create_standalone_context(require=330)
            self.resources.append(self.ctx)
            texture_limit = int(self.ctx.info.get("GL_MAX_TEXTURE_SIZE", 0))
            if texture_limit < max(self.internal):
                raise ValueError(
                    f"Weather native canvas {self.internal} exceeds GPU texture limit {texture_limit}"
                )
            vertex = shaders.FOG_VERTEX_WEBGL if kind == "fog" else shaders.SNOW_VERTEX_WEBGL
            fragment = shaders.FOG_FRAGMENT_WEBGL if kind == "fog" else shaders.SNOW_FRAGMENT_WEBGL
            self.program = self.ctx.program(
                vertex_shader=shaders.desktop(vertex, vertex=True), fragment_shader=shaders.desktop(fragment)
            )
            self.resources.append(self.program)
            self.texture = self.ctx.texture(self.internal, 4, dtype="f1")
            self.resources.append(self.texture)
            self.target = self.ctx.framebuffer(color_attachments=[self.texture])
            self.resources.append(self.target)
            if kind == "fog":
                data = np.array([-1, -1, 3, -1, -1, 3], dtype="f4")
                self.vbo = self.ctx.buffer(data.tobytes())
                self.resources.append(self.vbo)
                self.vao = self.ctx.simple_vertex_array(self.program, self.vbo, "aPosition")
            else:
                self.vbo = self.ctx.buffer(reserve=self.simulation.count * 8 * 4)
                self.resources.append(self.vbo)
                self.vao = self.ctx.vertex_array(
                    self.program,
                    [
                        (
                            self.vbo,
                            "3f 1f 1f 1f 1f 1f",
                            "aPosition",
                            "aSize",
                            "aAlpha",
                            "aSeed",
                            "aShape",
                            "aWarmth",
                        )
                    ],
                )
                projection = np.zeros(16, dtype="f4")
                f, near, far = 1 / math.tan(50 * math.pi / 360), 0.1, 100
                projection[0] = f * self.simulation.viewport[1] / self.simulation.viewport[0]
                projection[5] = f
                projection[10] = (far + near) / (near - far)
                projection[11] = -1
                projection[14] = 2 * far * near / (near - far)
                self.program["uProjection"].write(projection.tobytes())
                self.program["uDpr"].value = self.dpr
            self.resources.append(self.vao)
            self.evidence = dict(
                kind=kind,
                backend="native OpenGL 3.3",
                renderer=self.ctx.info.get("GL_RENDERER"),
                version=self.ctx.info.get("GL_VERSION"),
                source_shader_sha256=shaders.SOURCE_SHA256,
                seed=self.simulation.seed,
                simulation_hz=60,
                viewport=self.simulation.viewport,
                dpr=self.dpr,
                native_canvas=self.internal,
                maximum_canvas_pixels=MAX_WEATHER_PIXELS,
                maximum_texture_dimension=texture_limit,
                count=self.simulation.count,
                settings=settings,
                static_attributes="Retain the published resize-time size/alpha/seed/shape/warmth buffers",
                alpha="WebGL premultiplied drawing-buffer interpretation, then straight RGBA",
                limits="Seeded replay is reproducible on one runtime. Original unseeded live sessions differ; GPU precision and Gaussian rasterisation can vary by driver.",
            )
        except BaseException:
            self.close()
            raise

    def render(self, seconds, *, amount=1, controls=None):
        if self.closed:
            raise RuntimeError("Weather renderer is closed")
        t = number(seconds, "weather source time", minimum=0, maximum=600) + self.offset
        amount = number(amount, "weather amount", minimum=0, maximum=1)
        values = {**self.control_defaults, **validate_material_controls(
            {} if controls is None else controls, self.control_ranges, self.kind)}
        positions, attributes, wind, drive = self.simulation.sample(t)
        # ModernGL's context manager restores the actual native context. Several
        # material/graph GPU layers can therefore coexist in one compositor.
        with self.ctx:
            self.target.use()
            self.ctx.viewport = (0, 0, *self.internal)
            self.target.clear(0, 0, 0, 0)
            self.program["uTime"].value = t
            if self.kind == "fog":
                self.ctx.disable(self.gl.BLEND)
                self.program["uResolution"].value = self.internal
                self.program["uWind"].value = wind["speed"]
                self.program["uWindVector"].value = (wind["x"], wind["y"])
                self.program["uWindOffset"].value = (wind["offsetX"], wind["offsetY"])
                self.vao.render(mode=self.gl.TRIANGLES, vertices=3)
            else:
                self.ctx.enable(self.gl.BLEND | self.gl.PROGRAM_POINT_SIZE)
                self.ctx.blend_func = self.gl.SRC_ALPHA, self.gl.ONE_MINUS_SRC_ALPHA
                attributes[:, 0] *= values["particle_size"]
                self.vbo.write(self.np.column_stack((positions, attributes)).astype("f4").tobytes())
                visible = math.floor(self.simulation.count * values["density"])
                if visible:
                    self.vao.render(mode=self.gl.POINTS, vertices=visible)
            raw = self.target.read(components=4, alignment=1)
        np = self.np
        rgba = np.frombuffer(raw, dtype=np.uint8).reshape(self.internal[1], self.internal[0], 4)[::-1].copy()
        alpha = rgba[..., 3:4].astype("f4")
        straight = np.divide(
            rgba[..., :3].astype("f4") * 255,
            alpha,
            out=np.zeros_like(rgba[..., :3], dtype="f4"),
            where=alpha > 0,
        )
        rgba[..., :3] = np.rint(np.clip(straight, 0, 255)).astype("u1")
        image = Image.fromarray(rgba)
        if values["blur"]:
            image = (
                image.convert("RGBa").filter(ImageFilter.GaussianBlur(values["blur"] * self.dpr)).convert("RGBA")
            )
        if values["contrast"] != 1:
            rgba = np.asarray(image).copy()
            rgba[..., :3] = np.rint(
                np.clip((rgba[..., :3] / 255 - 0.5) * values["contrast"] + 0.5, 0, 1) * 255
            ).astype("u1")
            image = Image.fromarray(rgba)
        if image.size != self.size:
            image = image.convert("RGBa").resize(self.size, Image.Resampling.LANCZOS).convert("RGBA")
        factor = amount * (values["density"] if self.kind == "fog" else 1)
        if factor != 1:
            image.putalpha(image.getchannel("A").point(lambda value: round(value * factor)))
        self.frame_report = dict(
            weather_time_seconds=t,
            simulation_tick=self.simulation.tick,
            wind=wind,
            drive=drive,
            particles=self.simulation.count,
            shader_time=t,
            source_time_offset=self.offset,
            weather_controls=values,
            visible_particles=visible if self.kind == "snow" else None,
        )
        return image

    def close(self):
        if getattr(self, "closed", False):
            return
        self.closed = True
        context = getattr(self, "ctx", None)
        if context is not None:
            try:
                with context:
                    for resource in reversed(getattr(self, "resources", ())):
                        if resource is not context:
                            resource.release()
            finally:
                context.release()
        self.resources = []
        if hasattr(self, "evidence"):
            self.evidence["cleanup_verified"] = True
