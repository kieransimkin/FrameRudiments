"""Explicitly trusted, pinned, single-pass ISF stereo audio generators."""

from hashlib import sha256
import math
from pathlib import Path
import re

import numpy as np
from PIL import Image

from .gl_shader_guard import PURE_CALLS, _Checker, _strip_comments, _tokens
from .io import fields
from .isf_metadata import AUDIO_TYPES, _check_bounds, _metadata, _typed_value
from .sonic_scope import source_pcm

GLSL_TYPES = {
    "float": "float",
    "bool": "bool",
    "long": "int",
    "point2D": "vec2",
    "color": "vec4",
    "audio": "sampler2D",
    "audioFFT": "sampler2D",
}
HOST = {"TIME": "float", "RENDERSIZE": "vec2", "FRAMEINDEX": "int", "isf_FragNormCoord": "vec2"}
HELPERS = {"IMG_NORM_PIXEL", "IMG_PIXEL", "IMG_THIS_PIXEL", "IMG_THIS_NORM_PIXEL", "IMG_SIZE"}
MAX_BYTES = 64 * 1024
FFT_SIZE = 2048
VERTEX = """#version 330
out vec2 isf_FragNormCoord;
void main() {
    vec2 p = vec2(gl_VertexID == 1 ? 3.0 : -1.0, gl_VertexID == 2 ? 3.0 : -1.0);
    isf_FragNormCoord = p * 0.5 + 0.5;
    gl_Position = vec4(p, 0.0, 1.0);
}
"""
LIBRARY = """
vec4 IMG_NORM_PIXEL(sampler2D tex, vec2 uv) { float v = texture(tex, uv).r; return vec4(v, v, v, 1); }
vec2 IMG_SIZE(sampler2D tex) { return vec2(textureSize(tex, 0)); }
vec4 IMG_PIXEL(sampler2D tex, vec2 pixel) { return IMG_NORM_PIXEL(tex, pixel / IMG_SIZE(tex)); }
vec4 IMG_THIS_PIXEL(sampler2D tex) { return IMG_PIXEL(tex, gl_FragCoord.xy); }
vec4 IMG_THIS_NORM_PIXEL(sampler2D tex) { return IMG_NORM_PIXEL(tex, isf_FragNormCoord); }
"""


def compile_fragment(raw, controls):
    """Translate the one ISF output assignment into the existing guarded grammar."""
    text = raw.decode("utf-8-sig").lstrip()
    clean = _strip_comments(text[text.index("*/") + 2 :])
    entry = re.fullmatch(r"\s*void\s+main\s*\(\s*\)\s*\{(.*)\}\s*", clean, re.DOTALL)
    if entry is None:
        raise ValueError("ISF audio accepts exactly one void main() entry point")
    body = entry[1]
    if len(re.findall(r"\bgl_FragColor\b", body)) != 1 or re.search(r"\breturn\b", body):
        raise ValueError("ISF audio requires one final gl_FragColor assignment")
    translated = re.sub(r"\bgl_FragColor\s*=(?!=)", "return ", body)
    scopes = dict(HOST, **{c["name"]: GLSL_TYPES[c["type"]] for c in controls})
    if any(c["name"] in PURE_CALLS or c["name"] in {"transition", "isf_arg"} for c in controls):
        raise ValueError("ISF audio input shadows a host function or reserved name")
    source = f"vec4 transition(vec2 isf_arg) {{{translated}}}"
    checker = _Checker(
        _tokens(source),
        host_uniforms=scopes,
        pure_calls=(PURE_CALLS - {"getFromColor", "getToColor"}) | HELPERS,
    )
    checker.parse()
    uniforms = "\n".join(f"uniform {ty} {key};" for key, ty in scopes.items() if key != "isf_FragNormCoord")
    fragment = (
        "#version 330\nin vec2 isf_FragNormCoord;\nout vec4 out_color;\n"
        + uniforms
        + "\n"
        + LIBRARY
        + source
        + "\nvoid main() { out_color = transition(isf_FragNormCoord); }"
    )
    return fragment, dict(
        tokens=len(checker.tokens), uniforms=sorted(scopes), policy="trusted-isf-straight-line-v1"
    )


def window(pcm, end, count):
    end = min(len(pcm), max(0, end))
    first = max(0, end - count)
    a = np.zeros((count, 2), dtype=np.float32)
    if end > first:
        a[-(end - first) :] = pcm[first:end]
    return a


def audio_texture(pcm, end, kind, count):
    if kind == "audio":
        return np.ascontiguousarray((0.5 + 0.5 * np.clip(window(pcm, end, count).T, -1, 1)), dtype="<f4")
    taper = np.hanning(FFT_SIZE)
    data = window(pcm, end, FFT_SIZE) * taper[:, None]
    magnitude = np.abs(np.fft.rfft(data, axis=0))[: FFT_SIZE // 2] * (2 / taper.sum())
    magnitude[0] *= 0.5
    edges = np.linspace(0, len(magnitude), count + 1).astype(int)
    pooled = [magnitude[a:b].max(axis=0) for a, b in zip(edges, edges[1:])]
    return np.ascontiguousarray(np.clip(np.asarray(pooled).T, 0, 1), dtype="<f4")


class TrustedISFAudio:
    def __init__(self, project, config, size):
        fields(config, {"shader", "trusted_shader", "controls"}, "ISF audio")
        if config.get("trusted_shader") is not True or "shader" not in config:
            raise ValueError("ISF audio requires an exact shader pin and trusted_shader: true")
        if size[0] * size[1] > 2_097_152 or max(size) > 2048:
            raise ValueError("ISF audio target exceeds the 2048-side / 2 Mi-pixel budget")
        ref = project.ref(config["shader"])
        with Path(ref["path"]).open("rb") as stream:
            raw = stream.read(MAX_BYTES + 1)
        if len(raw) > MAX_BYTES or sha256(raw).hexdigest() != ref["sha256"]:
            raise ValueError("ISF audio shader exceeds 64 KiB or changed after pinning")
        meta = _metadata(raw)
        inputs = meta["inputs"]
        self.samplers = [c for c in inputs if c["type"] in AUDIO_TYPES]
        if meta["kind"] != "generator" or not self.samplers or len(self.samplers) > 4 or len(inputs) > 16:
            raise ValueError("ISF audio accepts a generator with 1..4 audio textures and at most 16 inputs")
        self.controls = {}
        overrides = config.get("controls", {})
        fields(overrides, {c["name"] for c in inputs if c not in self.samplers}, "ISF controls")
        for control in inputs:
            name, kind = control["name"], control["type"]
            if kind in AUDIO_TYPES:
                cap = 4096 if kind == "audio" else FFT_SIZE // 2
                control["texture_width"] = control.get("maximum_samples", min(512, cap))
                if control["texture_width"] > cap:
                    raise ValueError("ISF audioFFT texture cannot exceed 1024 bins")
                continue
            value = overrides.get(name, control.get("default"))
            if value is None:
                raise ValueError(f"ISF audio needs a DEFAULT or explicit value for {name}")
            value = _typed_value(kind, value, name)
            _check_bounds(value, control, name)
            if "choices" in control and value not in [c["value"] for c in control["choices"]]:
                raise ValueError(f"ISF audio {name} not in declared choices")
            self.controls[name] = tuple(value) if isinstance(value, list) else value
        self.source, report = compile_fragment(raw, inputs)
        self.pcm, pcm_hash = source_pcm(project)
        self.size, self.rate, self.start = size, project.sample_rate, project.start_sample
        self.fps = project.fps
        self.ctx = None
        self.resources = []
        self.evidence = dict(
            shader=ref,
            explicit_trust=True,
            guard=report,
            controls=self.controls,
            textures=self.samplers,
            source_pcm_sha256=pcm_hash,
            clock="source slice; TIME relative to slice; FRAMEINDEX at project FPS",
            fft="Hann amplitude, linear bins, DC through below Nyquist, peak pooling",
        )

    def _init_gl(self):
        try:
            import moderngl
        except ImportError as exc:
            raise ValueError("ISF audio requires framerudiments[gpu,scope]") from exc
        from .effect_graph_gpu import GLMatteBackend

        self.ctx = GLMatteBackend._make_context(moderngl, None)
        self.evidence["gl_renderer"] = self.ctx.info.get("GL_RENDERER", "unknown")
        with self.ctx:
            self.program = self._keep(self.ctx.program(vertex_shader=VERTEX, fragment_shader=self.source))
            self.vao = self._keep(self.ctx.vertex_array(self.program, []))
            self.target = self._keep(self.ctx.simple_framebuffer(self.size, components=4))
            self.textures = {}
            for item in self.samplers:
                name = item["name"]
                if name not in self.program:
                    continue
                tex = self._keep(self.ctx.texture((item["texture_width"], 2), 1, dtype="f4"))
                tex.filter = (moderngl.LINEAR, moderngl.NEAREST)
                tex.repeat_x = tex.repeat_y = False
                self.textures[name] = tex

    def _keep(self, thing):
        self.resources.append(thing)
        return thing

    def draw(self, image, ctx):
        if self.ctx is None:
            try:
                self._init_gl()
            except BaseException:
                self.close()
                raise
        elapsed = max(0, ctx.source_seconds - self.start / self.rate)
        end = min(len(self.pcm), max(0, math.floor(ctx.source_seconds * self.rate + 1e-7) - self.start))
        with self.ctx:
            self.target.use()
            self.ctx.viewport = (0, 0, *self.size)
            self.ctx.enable_only(0)
            self.target.clear(0, 0, 0, 0)
            for key, value in dict(
                self.controls,
                TIME=elapsed,
                RENDERSIZE=self.size,
                FRAMEINDEX=math.floor(elapsed * self.fps + 1e-7),
            ).items():
                if key in self.program:
                    self.program[key].value = value
            for unit, item in enumerate(self.samplers):
                key = item["name"]
                if key in self.textures:
                    tex = self.textures[key]
                    tex.write(audio_texture(self.pcm, end, item["type"], item["texture_width"]).tobytes())
                    tex.use(unit)
                    self.program[key].value = unit
            self.vao.render(vertices=3)
            raw = self.target.read(components=4, alignment=1)
        image.alpha_composite(
            Image.frombytes("RGBA", self.size, raw).transpose(Image.Transpose.FLIP_TOP_BOTTOM)
        )
        return dict(source_sample=self.start + end, consumed_samples=end, elapsed_seconds=elapsed)

    def close(self):
        if self.ctx is not None:
            with self.ctx:
                for resource in reversed(self.resources):
                    resource.release()
            self.ctx.release()
            self.resources.clear()
            self.ctx = None
