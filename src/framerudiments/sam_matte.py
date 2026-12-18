"""Local, streaming named-object mattes for arbitrary RGBA graph surfaces."""

from copy import deepcopy
import hashlib

from PIL import Image, ImageChops

from .io import fields, integer, number
from .tracking_models import model_root, verified_model

FIELDS = frozenset({"sam_target", "sam_points", "sam_region", "sam_device", "sam_threshold",
                    "sam_reset_frames", "sam_missing"})


def validate(config, count):
    fields(config, FIELDS | {"id", "type", "inputs", "opacity"}, "sam_matte")
    if count != 1:
        raise ValueError("sam_matte requires exactly one image")
    text = config.get("sam_target", "")
    if not isinstance(text, str) or len(text) > 160 or ("sam_target" in config and not text.strip()):
        raise ValueError("sam_target must be a nonempty description up to 160 characters")
    points = config.get("sam_points", [])
    if not isinstance(points, list) or len(points) > 32:
        raise ValueError("sam_points must contain at most 32 normalized [x, y, label] points")
    for row in points:
        if not isinstance(row, list) or len(row) != 3:
            raise ValueError("sam_points requires [x, y, label]")
        number(row[0], "SAM x", minimum=0, maximum=1)
        number(row[1], "SAM y", minimum=0, maximum=1)
        integer(row[2], "SAM label", minimum=0, maximum=1)
    if not text.strip() and not any(row[2] for row in points):
        raise ValueError("sam_matte requires sam_target or a positive sam_points prompt")
    for name, choices in (("sam_region", ("subject", "background")), ("sam_device", ("auto", "cpu", "cuda")),
                          ("sam_missing", ("error", "empty"))):
        if config.get(name, choices[0]) not in choices:
            raise ValueError(f"{name} must be one of {choices}")
    number(config.get("sam_threshold", .30), "sam_threshold", minimum=0, maximum=1)
    resets = config.get("sam_reset_frames", [])
    if not isinstance(resets, list):
        raise ValueError("sam_reset_frames must be a list")
    for index in resets:
        integer(index, "SAM reset frame")


class LocalTracker:
    """Models load only on a reachable render. No Hub access or downloaded code."""

    def __init__(self, root, config):
        try:
            import torch
            from transformers import Sam2VideoModel, Sam2VideoProcessor
        except ImportError as exc:
            raise ValueError("Install framerudiments[tracking] for sam_matte") from exc
        device = config.get("sam_device", "auto")
        if device == "auto":
            device = "cuda" if torch.cuda.is_available() else "cpu"
        if device == "cuda" and not torch.cuda.is_available():
            raise ValueError("sam_device=cuda requires a CUDA-enabled PyTorch installation")
        self.torch, self.device = torch, device
        self.dtype = (torch.bfloat16 if device == "cuda" and torch.cuda.is_bf16_supported()
                      else torch.float16 if device == "cuda" else torch.float32)
        folder = verified_model(root, "sam2.1-hiera-tiny")
        self.processor = Sam2VideoProcessor.from_pretrained(folder, local_files_only=True)
        self.model = Sam2VideoModel.from_pretrained(
            folder, local_files_only=True, use_safetensors=True, dtype=self.dtype).to(device).eval()
        if config.get("sam_target"):
            from transformers import AutoProcessor, AutoModelForZeroShotObjectDetection
            path = verified_model(root, "grounding-dino-tiny")
            self.detector_processor = AutoProcessor.from_pretrained(
                path, local_files_only=True, trust_remote_code=False)
            # Detection runs only at acquisition. Keep GPU memory for SAM and the effects.
            self.detector = AutoModelForZeroShotObjectDetection.from_pretrained(
                path, local_files_only=True, use_safetensors=True, trust_remote_code=False).eval()
        self.session = None
        self.steps = 0

    def detect(self, image, text, threshold):
        inputs = self.detector_processor(images=image, text=[[text.strip()]], return_tensors="pt")
        with self.torch.inference_mode():
            output = self.detector(**inputs)
        results = self.detector_processor.post_process_grounded_object_detection(
            output, inputs.input_ids, threshold=threshold, target_sizes=[(image.height, image.width)])[0]
        if not len(results["scores"]):
            return None
        index = int(results["scores"].argmax())
        box = [min(float(limit), max(0., v)) for v, limit in
               zip(results["boxes"][index].tolist(), image.size * 2)]
        if box[2] <= box[0] or box[3] <= box[1]:
            return None
        return box, float(results["scores"][index])

    def _begin(self, **prompt):
        self.session = self.processor.init_video_session(
            inference_device=self.device, inference_state_device="cpu", video_storage_device="cpu",
            processing_device="cpu", dtype=self.dtype)
        self.processor.add_inputs_to_inference_session(
            inference_session=self.session, frame_idx=0, obj_ids=1, **prompt)
        self.steps = 0

    def _advance(self, image):
        pixels = self.processor(images=image, return_tensors="pt").pixel_values[0]
        result = self.model(inference_session=self.session, frame=pixels.to(self.device, dtype=self.dtype))
        self.steps += 1
        return result

    def segment(self, image, prompt, last):
        import numpy as np
        with self.torch.inference_mode():
            if prompt is not None:
                self._begin(original_size=(image.height, image.width), **prompt)
            elif self.steps >= 64:
                # The public streaming API stores old image tensors. Reseed a bounded
                # session from the last observed frame and its raw, uninverted mask.
                previous, mask = last
                self._begin(input_masks=np.array(mask, dtype=np.uint8) > 0)
                self._advance(previous)
            result = self._advance(image)
            masks = self.processor.post_process_masks(
                [result.pred_masks.float().cpu()], original_sizes=[[image.height, image.width]])[0]
            return Image.fromarray(masks.reshape(image.height, image.width).numpy().astype("uint8") * 255)

    def close(self):
        self.session = self.model = self.detector = None


class SamMatte:
    """One sequential tracker per graph node, shared by all its consumers."""

    def __init__(self, config, base):
        self.root = model_root(base)
        self.config = deepcopy(config)
        self.resets = frozenset(config.get("sam_reset_frames", ()))
        self.backend = self.previous = None
        self.detections = self.steps = 0
        self.sample = {}

    def _prompt(self, image):
        cfg = self.config
        result = {}
        if "sam_target" in cfg:
            self.detections += 1
            detection = self.backend.detect(image, cfg["sam_target"], cfg.get("sam_threshold", .30))
            if detection is None:
                return None
            box, score = detection
            self.sample.update(box=box, score=score)
            result["input_boxes"] = [[box]]
        points = cfg.get("sam_points")
        if points:
            result.update(input_points=[[[[x*(image.width-1), y*(image.height-1)] for x, y, _ in points]]],
                          input_labels=[[[label for _, _, label in points]]])
        return result

    def render(self, source, context):
        index = getattr(context, "frame", None)
        seconds = getattr(context, "source_seconds", None)
        if index is not None:
            integer(index, "SAM frame")
        if max(source.size) > 16384 or source.width * source.height > 33_177_600:
            raise ValueError("sam_matte exceeds the 8K raster budget")
        rgb = Image.new("RGB", source.size)
        rgb.paste(source, mask=source.getchannel("A"))
        checksum = hashlib.sha256(source.tobytes()).digest()
        previous, self.previous = self.previous, None
        self.sample = dict(frame=index, input_size=list(source.size), region=self.config.get("sam_region", "subject"))
        if previous:
            last_index, last_seconds, last_hash, old_rgb, raw = previous
            if (index is None or index not in (last_index, last_index + 1) or old_rgb.size != source.size
                    or index == last_index and checksum != last_hash
                    or index != last_index and index in self.resets
                    or seconds is not None and last_seconds is not None and seconds < last_seconds):
                previous = None
            elif checksum != last_hash:
                import numpy as np
                diff = ImageChops.difference(old_rgb.resize((48, 27)), rgb.resize((48, 27)))
                if np.asarray(diff).mean() > 55:
                    previous = None
        if previous and checksum == last_hash:
            mode = "held"
        elif source.getbbox() is None:
            raw = None
        else:
            if self.backend is None:
                self.backend = LocalTracker(self.root, self.config)
            if previous:
                raw = self.backend.segment(rgb, None, (old_rgb, raw))
                self.steps += 1
                mode = "tracked"
            if not previous or not raw.getbbox():
                prompt = self._prompt(rgb)
                raw = None
                if prompt is not None:
                    raw = self.backend.segment(rgb, prompt, None)
                    self.steps += 1
                    mode = "acquired"
        if raw is None or not raw.getbbox():
            self.sample.update(history="missing")
            if self.config.get("sam_missing", "error") == "error":
                raise ValueError(f"sam_matte target missing at frame {index}. Check the target or supply points.")
            return Image.new("RGBA", source.size)
        if index is not None:
            self.previous = index, seconds, checksum, rgb, raw
        alpha = ImageChops.multiply(raw, source.getchannel("A"))
        if self.sample["region"] == "background":
            alpha = ImageChops.invert(alpha)
        out = Image.new("RGBA", source.size, "white")
        out.putalpha(alpha)
        self.sample.update(history=mode, bounds=alpha.getbbox())
        return out

    def report(self):
        return deepcopy(dict(self.sample, detections=self.detections, segmentations=self.steps,
                             device=getattr(self.backend, "device", None)))

    def close(self):
        self.previous = None
        if self.backend:
            self.backend.close()
            self.backend = None
