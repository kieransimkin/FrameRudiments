"""Generate both Christmas Tat Snails depth branches from source cover pixels."""

import argparse
from contextlib import ExitStack
from dataclasses import dataclass
from hashlib import file_digest, sha256
from importlib.metadata import version
import json
from pathlib import Path
from tempfile import NamedTemporaryFile, TemporaryDirectory

import numpy as np
from PIL import Image
from framerudiments.raster_moves_monitor import anchor_node, child_node, emit, emit_output, monitored_zoom
from framerudiments.asset_ipc import asset_file

SPAN_SHA256 = "7478c40953a5902efd785ef1fe8e07a8bb7e7ee9b1977273550813ceefae6348"
SD_REVISION = "b261bac6fd2cf515557d5d0707481eafa0485ec2"
ALGORITHM = "christmas-tat-snails-v1"
SIDE, PARENT = 1536, 768
STRUCTURE = (0.05, 0.175, 0.30, 0.425, 0.55, 0.60)
LOCATIONS = ("left", "right")
L = np.array([0.2126, 0.7152, 0.0722], np.float32)


def digest(path):
    with path.open("rb") as f:
        return file_digest(f, "sha256").hexdigest()


def pixels(image):
    return sha256(image.tobytes()).hexdigest()


def load_rgb(path):
    with Image.open(path) as im:
        return im.convert("RGB")


@dataclass(frozen=True)
class Depth:
    branch: str
    level: int
    anchor: tuple
    structure_strength: float
    detail_strength: float
    seed: int

    @property
    def zoom(self):
        return 2 ** (self.level - 1)

    @property
    def file(self):
        return f"Christmas-Tat-Snails-snails60-{self.level:02d}-{self.zoom}x.png"

    def world_bounds(self):
        width = 1 / self.zoom
        return [*(v * (1 - width) for v in self.anchor), width, width]


def depth_plan(project, through=6):
    if not 1 <= through <= 6:
        raise ValueError("through must be from 1 (whole cover) through 6 (32×)")
    anchors = {name: tuple(float(v) for v in project[f"{name}_anchor"]) for name in LOCATIONS}
    if any(len(point) != 2 or not all(0 <= v <= 1 for v in point) for point in anchors.values()):
        raise ValueError("Each branch anchor needs two source fractions in 0–1.")
    return [
        Depth(
            branch,
            level,
            anchors[branch],
            STRUCTURE[level - 1],
            0.50 if branch == "left" or level == 6 else 0.0,
            2027 + level,
        )
        for level in range(1, through + 1)
        for branch in LOCATIONS
        if level > 1 or branch == "left"
    ]


def crop_parent(image, anchor):
    """Half-width, half-height crop in the same world-space registration at each depth."""
    x, y = ((image.width - PARENT) * v for v in anchor)
    return image.transform(
        (PARENT, PARENT), Image.Transform.AFFINE, (1, 0, x, 0, 1, y), Image.Resampling.BICUBIC
    )


def atomic_write(path, write):
    path.parent.mkdir(parents=True, exist_ok=True)
    with NamedTemporaryFile(prefix=f".{path.stem}-", suffix=path.suffix, dir=path.parent, delete=False) as f:
        temp = Path(f.name)
    try:
        write(temp)
        temp.replace(path)
    finally:
        temp.unlink(missing_ok=True)
    asset_file(path)


def save_json(path, value):
    atomic_write(path, lambda p: p.write_text(json.dumps(value, indent=2) + "\n", encoding="utf-8"))


def writable_probe(out):
    out.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(prefix=".depth-probe-", dir=out) as folder:
        probe = Path(folder) / "write"
        probe.write_text("ready", encoding="utf-8")
        if probe.read_text(encoding="utf-8") != "ready":
            raise OSError("Depth output directory failed its write/read check.")
        probe.replace(probe.with_name("renamed"))
        probe.with_name("renamed").unlink()


def cutoff_detail(parent, base, candidate):
    x = np.asarray(base, dtype=np.float32)
    n = 64
    # Map the parent's own sampling limit into the output pixel grid.
    cutoff = parent.width / (2 * x.shape[1])
    delta = np.pad(candidate - x, ((n, n), (n, n), (0, 0)), mode="reflect")

    def f(h, w):
        return np.maximum(np.abs(np.fft.fftfreq(h))[:, None], np.fft.rfftfreq(w)[None, :])

    q = f(*delta.shape[:2])

    def ramp(t):
        t = np.clip(t, 0, 1)
        return t * t * (3 - 2 * t)

    band = ramp((q - cutoff) / (0.1 * cutoff)) * ramp((1.6 * cutoff - q) / (0.22 * cutoff))
    spectrum = np.fft.rfft2(delta, axes=(0, 1)) * band[..., None]
    fine = np.fft.irfft2(spectrum, s=delta.shape[:2], axes=(0, 1))[n:-n, n:-n].astype(np.float32)
    pre = x + 1.35 * fine
    output = np.rint(np.clip(pre, 0, 255)).astype(np.uint8)
    luminance = np.array([0.2126, 0.7152, 0.0722], np.float32)
    added = (output.astype(np.float32) - x) @ luminance
    window = np.hanning(x.shape[0]).astype(np.float32)
    e = np.abs(np.fft.rfft2(added * window[:, None] * window[None, :])) ** 2
    q = f(*added.shape)
    energy = float(e.sum())
    metrics = dict(
        parent_native_width=parent.width,
        cutoff_cycles_per_output_pixel=cutoff,
        band_end_cycles_per_output_pixel=1.6 * cutoff,
        detail_band_energy_fraction=float(e[(q >= cutoff) & (q <= 1.6 * cutoff)].sum() / energy),
        below_cutoff_energy_fraction=float(e[q < cutoff].sum() / energy),
        added_luminance_rms=float(np.sqrt(np.mean(added**2))),
        clipped_channel_fraction=float(np.count_nonzero((pre < 0) | (pre > 255)) / pre.size),
    )
    assert energy > 0 and metrics["detail_band_energy_fraction"] >= 0.90
    return Image.fromarray(output), metrics


def local(t):
    from scipy.ndimage import gaussian_filter

    t = gaussian_filter(t, 1)
    dev = t - gaussian_filter(t, 11)
    return np.clip(0.5 + dev / (20 + 4 * gaussian_filter(abs(dev), 7)), 0, 1).astype(np.float32)


def transport(source, target):
    from scipy.ndimage import gaussian_filter, map_coordinates, zoom
    from skimage.registration import optical_flow_tvl1

    s = np.asarray(source, np.float32)
    t = np.asarray(target, np.float32)
    g1 = local(s.reshape(384, 4, 384, 4, 3).mean((1, 3)) @ L)
    g2 = local(t.reshape(384, 4, 384, 4, 3).mean((1, 3)) @ L)
    v, u = optical_flow_tvl1(g2, g1, attachment=14, tightness=0.3, num_warp=6, num_iter=12, prefilter=True)
    iv, iu = optical_flow_tvl1(g1, g2, attachment=14, tightness=0.3, num_warp=6, num_iter=12, prefilter=True)
    gy, gx = np.mgrid[:384, :384].astype(np.float32)
    yy = gy + v
    xx = gx + u
    iy = map_coordinates(iv, [yy, xx], order=1, mode="nearest")
    ix = map_coordinates(iu, [yy, xx], order=1, mode="nearest")
    error = ((v + iy) ** 2 + (u + ix) ** 2) ** 0.5
    fy, fx = np.mgrid[:1536, :1536].astype(np.float32)
    fy = (fy + 4 * zoom(v, 4, order=1)).clip(0, 1535)
    fx = (fx + 4 * zoom(u, 4, order=1)).clip(0, 1535)

    def warp(img):
        return np.stack(
            [map_coordinates(img[:, :, i], [fy, fx], order=1, mode="nearest") for i in range(3)], -1
        )

    old = warp(s)
    band = warp(s - gaussian_filter(s, (10, 10, 0)))
    band -= gaussian_filter(band, (12, 12, 0))
    ol = gaussian_filter(old @ L, 7)
    tl = gaussian_filter(t @ L, 7)
    a, b = np.gradient(ol)
    c, d = np.gradient(tl)
    ea = gaussian_filter(a * a + b * b, 7)
    eb = gaussian_filter(c * c + d * d, 7)
    corr = (gaussian_filter(a * c + b * d, 7) + 0.18) / (np.sqrt(ea * eb) + 0.18)
    gate = np.clip((corr + 0.15) / 1.05, 0, 1) * np.exp(-((zoom(error, 4, order=1) / 2) ** 2))
    gate = gaussian_filter(gate, 3)
    extra = 1.05 * gate[..., None] * band
    extra -= gaussian_filter(extra, (14, 14, 0))
    return (
        Image.fromarray(np.uint8(np.rint(np.clip(t + extra, 0, 255)))),
        float(np.sqrt(np.mean(extra**2))),
        float(gate.mean()),
    )


def select_diffusion_device(torch, requested):
    """Prefer CUDA, keeping CPU available on machines without usable VRAM."""
    if requested not in {"auto", "cuda", "cpu"}:
        raise ValueError("Diffusion device must be auto, cuda or cpu.")
    if requested == "cpu":
        return "cpu-bfloat16", None
    if not torch.cuda.is_available():
        if requested == "cuda":
            raise RuntimeError("CUDA was requested but is unavailable.")
        return "cpu-bfloat16", None
    free, total = torch.cuda.mem_get_info(0)
    mib = 2**20
    if free >= 4864 * mib:
        return "cuda-fp16-full-resident", min(free - 512 * mib, 5500 * mib) / total
    if free >= 3072 * mib:
        return "cuda-fp16-model-offload", None
    if requested == "cuda":
        raise RuntimeError(f"CUDA needs at least 3072 MiB free; found {free // mib} MiB.")
    print(f"CUDA memory is low ({free // mib} MiB free); running SD-Turbo on CPU.", flush=True)
    return "cpu-bfloat16", None


class ModelRecipe:
    """The original SD-Turbo structure/detail passes, with tiled RasterMoves SPAN."""

    def __init__(self, stack, span_file, sd_dir, threads, *, device=None):
        import torch
        from diffusers import StableDiffusionImg2ImgPipeline
        from rastermoves.pipeline import Upscaler

        if digest(span_file) != SPAN_SHA256:
            raise ValueError("The local SPAN model does not match the pinned SHA-256.")
        weights = (
            "model_index.json",
            "scheduler/scheduler_config.json",
            "text_encoder/config.json",
            "text_encoder/model.fp16.safetensors",
            "tokenizer/merges.txt",
            "tokenizer/special_tokens_map.json",
            "tokenizer/tokenizer_config.json",
            "tokenizer/vocab.json",
            "unet/config.json",
            "unet/diffusion_pytorch_model.fp16.safetensors",
            "vae/config.json",
            "vae/diffusion_pytorch_model.fp16.safetensors",
        )
        actual = {name: digest(sd_dir / name) for name in weights}
        pinned = json.loads(Path(__file__).with_name("model-hashes.json").read_text(encoding="utf-8"))
        if actual != pinned["files"] or pinned["sd_turbo_revision"] != SD_REVISION:
            raise ValueError("The local SD-Turbo files do not match this example's pinned revision.")
        from os import environ

        requested = device if device is not None else environ.get("FRAMERUDIMENTS_DIFFUSION_DEVICE", "auto")
        mode, fraction = select_diffusion_device(torch, requested)
        self.diffusion_device = torch.device("cuda:0" if mode.startswith("cuda") else "cpu")
        self.identity = {
            "rastermoves_span_sha256": SPAN_SHA256,
            "sd_turbo_revision": SD_REVISION,
            "device": mode,
            "threads": threads,
            "versions": {
                p: version(p)
                for p in (
                    "torch",
                    "diffusers",
                    "transformers",
                    "numpy",
                    "Pillow",
                    "onnxruntime",
                    "rastermoves",
                    "scipy",
                    "scikit-image",
                )
            },
        }
        torch.set_num_threads(threads)
        torch.set_num_interop_threads(1)
        self.torch = torch
        stack.enter_context(torch.inference_mode())
        self.pipe = StableDiffusionImg2ImgPipeline.from_pretrained(
            sd_dir,
            torch_dtype=torch.bfloat16 if mode == "cpu-bfloat16" else torch.float16,
            low_cpu_mem_usage=True,
            variant="fp16",
            use_safetensors=True,
            local_files_only=True,
        )
        if mode == "cuda-fp16-full-resident":
            torch.cuda.set_per_process_memory_fraction(fraction, self.diffusion_device)
            self.pipe.to(self.diffusion_device)
        elif mode == "cuda-fp16-model-offload":
            self.pipe.enable_model_cpu_offload(device=self.diffusion_device)
        print(f"SD-Turbo: {mode}; RasterMoves SPAN: CPU", flush=True)
        self.pipe.set_progress_bar_config(disable=True)
        self.up = stack.enter_context(
            Upscaler(
                model="4x-SPANkendata",
                model_file=span_file,
                native_scale=4,
                backend="onnx",
                device="cpu",
                offline=True,
            )
        )
        self.embeddings = {}

    def embedding(self, prompt):
        if prompt not in self.embeddings:
            self.embeddings[prompt] = self.pipe.encode_prompt(
                prompt,
                device=self.diffusion_device,
                num_images_per_prompt=1,
                do_classifier_free_guidance=False,
            )[0]
        return self.embeddings[prompt]

    def edit(self, inp, seed, steps, strength, **conditioning):
        result = self.pipe(
            image=inp,
            guidance_scale=0.0,
            num_inference_steps=steps,
            strength=strength,
            generator=self.torch.Generator("cpu").manual_seed(seed),
            **conditioning,
        )
        if any(result.nsfw_content_detected or []):
            raise ValueError("The model flagged an intermediate image.")
        image = result.images[0].convert("RGB")
        emit(image, "inference", phase="sd-turbo")
        return image

    def upscale(self, inp, scale):
        image = self.up.upscale_image(
            inp,
            scale=scale,
            tile=192,
            overlap=20,
            tile_pad=16,
            force_tiling=True,
            record_report=True,
        )
        if image.size != (SIDE, SIDE):
            raise ValueError("RasterMoves did not return a 1536×1536 tile.")
        return image.convert("RGB")

    def __call__(self, parent, depth, prompt):
        base = self.upscale(parent, 2)
        strength = depth.structure_strength
        changed = self.edit(
            parent.resize((512, 512), Image.Resampling.LANCZOS),
            depth.seed,
            5,
            max(0.20, strength),
            prompt=prompt,
        )
        shaped, rms, gate = transport(base, self.upscale(changed, 3))
        if strength < 0.20:
            shaped = Image.blend(base, shaped, strength / 0.20)
        emit(shaped, "working", phase="structure")
        metrics = dict(inherited_detail_rms=rms, alignment_gate_mean=gate)
        if not depth.detail_strength:
            return shaped, {**metrics, "detail_bypassed": True}
        emb = self.embedding("").lerp(self.embedding(prompt), depth.detail_strength)
        # Four 800px diffusion views share a 64px feather; the accumulated
        # result contributes only new texture above the parent sampling limit.
        candidate = np.zeros((SIDE, SIDE, 3), np.float32)
        total = np.zeros((SIDE, SIDE), np.float32)
        edge = np.arange(64, dtype=np.float32) / 64
        edge = edge * edge * (3 - 2 * edge)
        for j, y in enumerate((0, 736)):
            for i, x in enumerate((0, 736)):
                tile = self.edit(
                    shaped.crop((x, y, x + 800, y + 800)),
                    depth.seed + 10000 * (2 * j + i),
                    2,
                    0.50,
                    prompt_embeds=emb,
                )
                with child_node("detail", f"{depth.zoom}× raw detail windows"):
                    emit(tile, "tile", role="fragment", canvas=[SIDE, SIDE],
                         rect=[x, y, 800, 800], tile_index=2*j+i+1, tile_count=4)
                wx, wy = np.ones(800, np.float32), np.ones(800, np.float32)
                if i:
                    wx[:64] = edge
                else:
                    wx[-64:] = 1 - edge
                if j:
                    wy[:64] = edge
                else:
                    wy[-64:] = 1 - edge
                w = wy[:, None] * wx[None, :]
                box = np.s_[y : y + 800, x : x + 800]
                candidate[box] += np.asarray(tile, np.float32) * w[..., None]
                total[box] += w
        if not np.allclose(total, 1, atol=1e-6):
            raise ValueError("The detail tiles do not cover the output without gaps.")
        image, retained = cutoff_detail(parent, shaped, candidate / total[..., None])
        return image, {**metrics, **retained}


@monitored_zoom
def build_depths(cover, cover_hash, depths, prompt, output, recipe):
    """Compose, checkpoint and register the 1, 2, 4, 8, 16 and 32× source branches."""
    if cover.width != cover.height:
        raise ValueError("Supply the square cover artwork.")
    active = {}
    rows = []
    for depth in depths:
        branch = depth.branch
        if depth.level == 1:
            parent = cover.resize((PARENT, PARENT), Image.Resampling.LANCZOS)
        else:
            parent = crop_parent(active[branch], depth.anchor)
        image_path = output / branch / depth.file
        receipt_path = image_path.with_suffix(".json")
        provenance = {
            "algorithm": ALGORITHM,
            "cover_sha256": cover_hash,
            "parent_rgb_sha256": pixels(parent),
            "branch": branch,
            "zoom": depth.zoom,
            "anchor": list(depth.anchor),
            "prompt": prompt,
            "structure_strength": depth.structure_strength,
            "detail_strength": depth.detail_strength,
            "seed": depth.seed,
            "engine": recipe.identity,
        }
        if receipt_path.exists():
            if not image_path.is_file():
                raise ValueError(f"Missing image for {receipt_path}; use a new output folder.")
            cached = json.loads(receipt_path.read_text(encoding="utf-8"))
            if cached["provenance"] != provenance or cached["sha256"] != digest(image_path):
                raise ValueError(
                    f"Checkpoint no longer matches this recipe: {image_path}. Use a new output folder."
                )
            image = load_rgb(image_path)
            metrics = None
        else:
            # If interrupted after writing a PNG but before its receipt,
            # start the tile over and leave the file alone until replacing it.
            with anchor_node(depth):
                image, metrics = recipe(parent, depth, prompt)
        if image.size != (SIDE, SIDE):
            raise ValueError(f"Wrong dimensions for depth tile {image_path}")
        if metrics is not None:
            atomic_write(image_path, lambda p: image.save(p, format="PNG", compress_level=3))
            cached = dict(provenance=provenance, metrics=metrics, sha256=digest(image_path))
            save_json(receipt_path, cached)
        with anchor_node(depth):
            emit_output(image, cached=metrics is None)
        active[branch] = image
        if depth.level == 1:
            active["right"] = image
        rows.append(
            {
                "branch": branch,
                "file": depth.file,
                "zoom": depth.zoom,
                "prompt": prompt,
                "source_xywh": depth.world_bounds(),
                "sha256": cached["sha256"],
            }
        )
        print(f"{branch} {depth.zoom}× {'checked' if metrics is None else 'generated'}", flush=True)
    manifest = output / (
        "manifest.json" if depths[-1].level == 6 else f"preview-through-{depths[-1].zoom}x.json"
    )
    save_json(
        manifest,
        {"algorithm": ALGORITHM, "source_cover_sha256": cover_hash, "prompt": prompt, "layers": rows},
    )
    return manifest


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--project", type=Path, default=Path(__file__).with_name("timeline.json"))
    cli.add_argument("--source", type=Path, help="Original square album cover")
    cli.add_argument("--span-file", type=Path, help="Local pinned RasterMoves SPAN ONNX file")
    cli.add_argument("--sd-dir", type=Path, help="Local pinned SD-Turbo Diffusers snapshot")
    cli.add_argument("--output-dir", type=Path, help="Depth image and manifest folder")
    cli.add_argument(
        "--through", type=int, default=6, choices=range(1, 7), help="Checkpoint limit; 6 is the full 32× set"
    )
    cli.add_argument("--threads", type=int, default=6)
    cli.add_argument("--plan-only", action="store_true")
    args = cli.parse_args()
    plan = depth_plan(json.loads(args.project.read_text(encoding="utf-8")), args.through)
    if args.plan_only:
        print(
            json.dumps(
                [
                    dict(
                        branch=d.branch,
                        zoom=d.zoom,
                        source_xywh=d.world_bounds(),
                        structure_strength=d.structure_strength,
                        detail_strength=d.detail_strength,
                        seed=d.seed,
                        prompt="snails",
                    )
                    for d in plan
                ],
                indent=2,
            )
        )
        return
    if not all((args.source, args.span_file, args.sd_dir, args.output_dir)) or args.threads < 1:
        cli.error("generation requires --source, --span-file, --sd-dir, --output-dir and positive --threads")
    cover = load_rgb(args.source)
    if cover.width != cover.height:
        cli.error("the original cover artwork must be square")
    writable_probe(args.output_dir)
    with ExitStack() as stack:
        recipe = ModelRecipe(stack, args.span_file, args.sd_dir, args.threads)
        result = build_depths(cover, digest(args.source), plan, "snails", args.output_dir, recipe)
    print(f"Wrote {result}")


if __name__ == "__main__":
    main()
