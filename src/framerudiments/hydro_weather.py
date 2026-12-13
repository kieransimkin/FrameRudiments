"""Native-resolution OpenGL water and rain, sharing ordinary material layers."""
import math
from pathlib import Path

from PIL import Image, ImageColor

from .io import fields, file_ref, integer, number, sha256
from .water_surface import WaterSurface
from . import water_weather_shaders as shaders

MAX_HYDRO_PIXELS = 16_777_216
WATER_FIELDS = {"grid", "patch_size", "amplitude", "wind_speed", "wind_direction", "choppiness",
                "camera_height", "horizon", "roughness", "fog_density", "water_colour",
                "sky_colour", "sun_colour", "sun_direction", "transmission", "reference_detail", "refraction"}
RAIN_FIELDS = {"density", "shutter_seconds", "fall_speed", "wind", "light_position", "count"}
WATER_CONTROL_RANGES = {
    "amplitude": (0, 4), "wind_speed": (.1, 60), "wind_direction": (-360, 360),
    "choppiness": (0, .95), "camera_height": (.5, 30), "horizon": (.1, .8),
    "roughness": (.04, 1), "fog_density": (0, .1), "transmission": (0, 1),
    "reference_detail": (0, 1), "refraction": (0, .05),
}
WATER_SURFACE_CONTROLS = ("amplitude", "wind_speed", "wind_direction", "choppiness")


def validate_water_controls(controls):
    """Validate continuous artistic controls without allocating a GPU resource."""
    fields(controls, set(WATER_CONTROL_RANGES), "water controls")
    return {key: number(value, "water control " + key, minimum=WATER_CONTROL_RANGES[key][0],
                        maximum=WATER_CONTROL_RANGES[key][1]) for key, value in controls.items()}


def _vector(value, name, length, minimum, maximum):
    if not isinstance(value, (tuple, list)) or len(value) != length:
        raise ValueError(f"{name} requires {length} coordinates")
    return tuple(number(v, name, minimum=minimum, maximum=maximum) for v in value)


def _colour(value, name):
    if isinstance(value, str):
        value = tuple((v / 255)**2.2 for v in ImageColor.getrgb(value))
    return _vector(value, name, 3, 0, 1)


class HydroWeatherRenderer:
    """Deep-water geometry or three optical rain strata; no hidden fallback.

    Both routes sample original source time directly, including fractional
    shutter samples and backward seeks. Output pixels are always native-size.
    """

    def __init__(self, size, kind="water", *, method=None, environment=None, **settings):
        if kind not in {"water", "rain"}:
            raise ValueError("Hydro weather kind must be water or rain")
        fields(settings, {"seed"} | (WATER_FIELDS if kind == "water" else RAIN_FIELDS), "hydro style")
        if not isinstance(size, (tuple, list)) or len(size) != 2:
            raise ValueError("Hydro size requires width and height")
        self.size = tuple(integer(v, "hydro dimension", minimum=2, maximum=7680) for v in size)
        if math.prod(self.size) > MAX_HYDRO_PIXELS:
            raise ValueError("Hydro output exceeds sixteen megapixels")
        self.seed = integer(settings.get("seed", 7), "hydro seed", maximum=2**32 - 1)
        self.kind = kind
        self.method = method or ("fft" if kind == "water" else "streaks")
        self.closed, self.resources, self.inputs, self.frame_report = False, [], [], None
        self.surface = None
        self._controlled_surface = self._controlled_surface_key = None
        if kind == "water":
            self.surface = WaterSurface(self.method, seed=self.seed,
                                        **{k: v for k, v in settings.items() if k in {
                                            "grid", "patch_size", "amplitude", "wind_speed",
                                            "wind_direction", "choppiness"}})
            sun_direction = _vector(settings.get("sun_direction", [-.5, .2, 1]), "sun direction", 3, -1, 1)
            if sum(v*v for v in sun_direction) < 1e-6:
                raise ValueError("Sun direction cannot be zero")
            self.uniforms = dict(
                camera_height=number(settings.get("camera_height", 3), "camera metres", minimum=.5, maximum=30),
                horizon=number(settings.get("horizon", .42), "water horizon", minimum=.1, maximum=.8),
                roughness=number(settings.get("roughness", .24), "water roughness", minimum=.04, maximum=1),
                fog_density=number(settings.get("fog_density", .006), "water haze", minimum=0, maximum=.1),
                transmission=number(settings.get("transmission", .55), "water transmission", minimum=0, maximum=1),
                reference_detail=number(settings.get("reference_detail", .85), "water reference detail", minimum=0, maximum=1),
                refraction=number(settings.get("refraction", .006), "water refraction UV", minimum=0, maximum=.05),
                water_colour=_colour(settings.get("water_colour", "#07518c"), "water colour"),
                sky_colour=_colour(settings.get("sky_colour", "#123452"), "sky colour"),
                sun_colour=_colour(settings.get("sun_colour", [1, .58, .2]), "sun colour"),
                sun_direction=sun_direction,
            )
            self.control_defaults = {
                "amplitude": self.surface.amplitude, "wind_speed": self.surface.wind_speed,
                "wind_direction": self.surface.direction, "choppiness": self.surface.choppiness,
                **{key: self.uniforms[key] for key in WATER_CONTROL_RANGES if key in self.uniforms},
            }
        else:
            if self.method not in ("streaks", "droplets") or environment is not None:
                raise ValueError("Rain accepts streaks or droplets and no environment asset")
            self.rain_count = integer(settings.get("count",3072),"rain particle count",minimum=1,maximum=8192)
            self.uniforms = dict(
                density=number(settings.get("density", .55), "rain density", minimum=0, maximum=1),
                shutter_seconds=number(settings.get("shutter_seconds", 1/120), "rain shutter", minimum=.001, maximum=1/30),
                fall_speed=number(settings.get("fall_speed", 18), "rain fall speed", minimum=1, maximum=60),
                wind=number(settings.get("wind", 2), "rain wind", minimum=-20, maximum=20),
                light_position=_vector(settings.get("light_position", [.3, .75]), "rain light", 2, 0, 1),
            )
            from .material_controls import RAIN_CONTROL_RANGES
            self.control_defaults = {key: self.uniforms[key] for key in RAIN_CONTROL_RANGES}
        env_image = None
        if environment is not None:
            ref = file_ref(environment, Path.cwd())
            self.inputs.append(ref)
            with Image.open(ref["path"]) as image:
                if max(image.size) > 7680 or math.prod(image.size) > MAX_HYDRO_PIXELS:
                    raise ValueError("Water reflection backplate exceeds allocation limits")
                env_image = image.convert("RGB").transpose(Image.Transpose.FLIP_TOP_BOTTOM)
        for module in (__file__, Path(__file__).with_name("material_controls.py"), shaders.__file__,
                       __import__(WaterSurface.__module__, fromlist=["x"]).__file__):
            self.inputs.append(dict(path=str(Path(module).resolve()), sha256=sha256(module)))
        try:
            import moderngl
            import numpy as np
        except ImportError as exc:
            raise RuntimeError("Water/rain require framerudiments[gpu] and actual OpenGL 3.3") from exc
        self.gl, self.np = moderngl, np
        try:
            try:
                self.ctx = moderngl.create_standalone_context(require=330, backend="egl")
            except Exception:
                self.ctx = moderngl.create_standalone_context(require=330)
            self.resources.append(self.ctx)
            limit = int(self.ctx.info.get("GL_MAX_TEXTURE_SIZE", 0))
            if max(self.size) > limit or (env_image is not None and max(env_image.size) > limit):
                raise ValueError("Hydro output/backplate exceeds GPU texture limit")
            vertex, fragment = ((shaders.WATER_VERTEX, shaders.WATER_FRAGMENT) if kind == "water"
                                else (shaders.RAIN_VERTEX, shaders.RAIN_FRAGMENT))
            if kind == "rain" and self.method == "droplets":
                vertex, fragment = shaders.DROPLET_VERTEX, shaders.DROPLET_FRAGMENT
            self.program = self.ctx.program(vertex_shader=vertex, fragment_shader=fragment)
            self.resources.append(self.program)
            self.texture = self.ctx.texture(self.size, 4)
            self.resources.append(self.texture)
            self.depth = self.ctx.depth_renderbuffer(self.size)
            self.resources.append(self.depth)
            self.target = self.ctx.framebuffer([self.texture], self.depth)
            self.resources.append(self.target)
            if kind == "water":
                self._water_geometry(env_image)
            else:
                self.vao = self.ctx.vertex_array(self.program, [])
            self.resources.append(self.vao)
            self.evidence = dict(
                kind=kind, method=self.method, backend="native OpenGL 3.3", size=self.size,
                native_canvas=self.size, maximum_canvas_pixels=MAX_HYDRO_PIXELS,
                maximum_texture_dimension=limit, renderer=self.ctx.info.get("GL_RENDERER"),
                version=self.ctx.info.get("GL_VERSION"), seed=self.seed, settings=settings,
                surface=self.surface.evidence if self.surface else None,
                reflection="pinned LDR screen-backplate reflection and refracted surface detail" if env_image else "authored sky and sun",
                transmission=self.uniforms.get("transmission"),
                alpha="straight RGBA; alpha-over; no silent screen blend",
                limits="Analytic/deep-water appearance, not a breaking-wave or weather simulation. Rain is an exposure-aware three-depth approximation, not Garg/Nayar's measured drop database. No scene occlusion without authored mattes; driver pixels may vary.",
            )
        except BaseException:
            self.close()
            raise

    def _water_geometry(self, environment):
        np, gl = self.np, self.gl
        x, y = np.meshgrid(np.linspace(-1.25,1.25,257), np.linspace(0,1,193))
        vertices = np.column_stack((x.ravel(), y.ravel())).astype("f4")
        row, col = np.meshgrid(np.arange(192), np.arange(256), indexing="ij")
        a = (row*257+col).ravel()
        indices = np.column_stack((a,a+257,a+1, a+1,a+257,a+258)).astype("i4")
        self.vbo = self.ctx.buffer(vertices.tobytes())
        ibo = self.ctx.buffer(indices.tobytes())
        self.resources.extend([self.vbo, ibo])
        self.vao = self.ctx.vertex_array(self.program, [(self.vbo,"2f","in_grid")], ibo)
        self.displacement = self.ctx.texture((self.surface.grid,)*2, 4, dtype="f4")
        self.normals = self.ctx.texture((self.surface.grid,)*2, 4, dtype="f4")
        self.resources.extend([self.displacement,self.normals])
        for texture, name, location in ((self.displacement,"displacement",0),(self.normals,"normals",1)):
            texture.filter = (gl.LINEAR,gl.LINEAR)
            texture.repeat_x = texture.repeat_y = True
            self.program[name].value = location
        self.environment = self.ctx.texture(environment.size if environment else (1,1), 3,
                                             environment.tobytes() if environment else bytes([0,0,0]))
        self.resources.append(self.environment)
        self.environment.filter = (gl.LINEAR,gl.LINEAR)
        self.environment.repeat_x = self.environment.repeat_y = False
        self.program["environment"].value = 2
        self.program["has_environment"].value = int(environment is not None)

    def render(self, seconds, *, amount=1, drive=1, controls=None):
        if self.closed:
            raise RuntimeError("Hydro renderer is closed")
        seconds = number(seconds, "hydro source seconds", minimum=0, maximum=86400)
        amount = number(amount, "hydro amount", minimum=0, maximum=1)
        drive = number(drive, "hydro drive", minimum=0, maximum=1)
        from .material_controls import material_control_ranges, validate_material_controls
        controls = validate_material_controls({} if controls is None else controls,
                                              material_control_ranges(self.kind), self.kind)
        surface, uniforms = self.surface, self.uniforms
        effective = {}
        if self.surface:
            effective = {**self.control_defaults, **controls}
            key = tuple(effective[name] for name in WATER_SURFACE_CONTROLS)
            baseline = tuple(self.control_defaults[name] for name in WATER_SURFACE_CONTROLS)
            if key != baseline:
                if key != self._controlled_surface_key:
                    # Keep only the base and one controlled field. Rebuilding uses the
                    # same seed and absolute source time, never accumulated frame state.
                    self._controlled_surface = WaterSurface(
                        self.method, seed=self.seed, grid=self.surface.grid,
                        patch_size=self.surface.patch_size,
                        **{name: effective[name] for name in WATER_SURFACE_CONTROLS})
                    self._controlled_surface_key = key
                surface = self._controlled_surface
            uniforms = {**self.uniforms, **{name: effective[name] for name in effective if name in self.uniforms}}
        elif controls:
            effective = {**self.control_defaults, **controls}
            uniforms = {**self.uniforms, **effective}
        with self.ctx:
            self.target.use()
            self.ctx.viewport = (0,0,*self.size)
            self.target.clear(0,0,0,0,depth=1)
            self.ctx.disable(self.gl.BLEND)
            self.ctx.enable(self.gl.DEPTH_TEST)
            self.program["aspect"].value = self.size[0]/self.size[1]
            for key, value in uniforms.items():
                self.program[key].value = value
            if self.surface:
                self.program["resolution"].value = self.size
                displacement, normals = surface.sample(seconds,drive=drive)
                self.displacement.write(displacement.tobytes())
                self.normals.write(normals.tobytes())
                self.displacement.use(0)
                self.normals.use(1)
                self.environment.use(2)
                self.program["patch_size"].value = self.surface.patch_size
                self.vao.render(mode=self.gl.TRIANGLES)
            else:
                self.ctx.disable(self.gl.DEPTH_TEST)
                self.ctx.enable(self.gl.BLEND)
                self.ctx.blend_func = (self.gl.SRC_ALPHA,self.gl.ONE_MINUS_SRC_ALPHA,
                                       self.gl.ONE,self.gl.ONE_MINUS_SRC_ALPHA)
                self.program["seconds"].value = seconds
                self.program["seed"].value = (float(self.seed % 65536),float(self.seed // 65536))
                self.program["resolution"].value = self.size
                self.program["drive"].value = drive
                self.vao.render(mode=self.gl.TRIANGLES,vertices=6,instances=self.rain_count)
            raw = self.target.read(components=4,alignment=1)
        image = Image.frombytes("RGBA",self.size,raw).transpose(Image.Transpose.FLIP_TOP_BOTTOM)
        if self.kind == "rain":
            # Streak accumulation stores premultiplied RGB; expose straight RGBA.
            np = self.np
            rgba = np.asarray(image).copy()
            alpha = rgba[...,3:4].astype("f4")
            rgb = np.divide(rgba[...,:3].astype("f4")*255,alpha,
                            out=np.zeros_like(rgba[...,:3],dtype="f4"),where=alpha>0)
            rgba[...,:3] = np.rint(np.clip(rgb,0,255)).astype("u1")
            image = Image.fromarray(rgba)
        if amount != 1:
            image.putalpha(image.getchannel("A").point(lambda v:round(v*amount)))
        self.frame_report = dict(hydro_source_seconds=seconds,drive=drive,method=self.method,
                                 native_canvas=self.size,field_grid=self.surface.grid if self.surface else None)
        if controls:
            self.frame_report[self.kind + "_controls"] = effective
        return image

    def close(self):
        if self.closed:
            return
        self.closed = True
        context = getattr(self,"ctx",None)
        if context is not None:
            try:
                with context:
                    for resource in reversed(self.resources):
                        if resource is not context:
                            resource.release()
            finally:
                context.release()
        self.resources = []
        if hasattr(self,"evidence"):
            self.evidence["cleanup_verified"] = True
