"""Explicit setup and validation for the local SAM matte models. Rendering is offline."""

import argparse
import hashlib
import os
from pathlib import Path
import tempfile

MODELS = {
    "sam2.1-hiera-tiny": {
        "source": "https://huggingface.co/facebook/sam2.1-hiera-tiny",
        "revision": "de431c4043854a71d8101e17995dfe596bf101a5",
        "license": "Apache-2.0",
        "sha256": {
            "config.json": "860aff9751b139d83a4ad7df1e5535416fded533e0ead02625edbefcb9953cce",
            "model.safetensors": "48c14467e5cf9e51870511feb72c89688e82dd74523142c0538b663e193ac2a7",
            "preprocessor_config.json": "6ebf229ee259368ce4a8d4f2fe893a72b053023710853e257253939e601f583d",
            "processor_config.json": "f8a68e865cfad115c1c2763f3d93eca7b1c622da06da2a9273eb437fb2389b6d",
            "video_preprocessor_config.json": "9fccfe5f464ec38c2f236d0e6a68e95511c80c22132fc2fa4b9f7b65f24fad95"
        }
    },
    "grounding-dino-tiny": {
        "source": "https://huggingface.co/IDEA-Research/grounding-dino-tiny",
        "revision": "a2bb814dd30d776dcf7e30523b00659f4f141c71",
        "license": "Apache-2.0",
        "sha256": {
            "added_tokens.json": "909e96cb32d92ce728a01bc99850cbba26196d74115c17ebeb019275412588f2",
            "config.json": "eec82c5ab66e16df12a9a212e68ac011779927c2536cf9078658e35d85f0c67a",
            "model.safetensors": "1a2412ef99bd74bcd3c2a246fa1e48581f8889a1300c9051974741314fc042f3",
            "preprocessor_config.json": "8454179ba95e2ad22947835aad7b45862a601fc0055ab88bf1ee70892d3aea60",
            "special_tokens_map.json": "b6d346be366a7d1d48332dbc9fdf3bf8960b5d879522b7799ddba59e76237ee3",
            "tokenizer.json": "d241a60d5e8f04cc1b2b3e9ef7a4921b27bf526d9f6050ab90f9267a1f9e5c66",
            "tokenizer_config.json": "d40ab645b68211910b9170d22433d43186a6ec8ee6fd10ba170524b25bf4fb56",
            "vocab.txt": "07eced375cec144d27c900241f3e339478dec958f92fddbc551f295c992038a3"
        }
    }
}


def model_root(base=None):
    override = os.environ.get("FRAMERUDIMENTS_MODELS")
    return Path(override).expanduser().resolve() if override else (Path(base or ".") / "models").resolve()


def _digest(path):
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def verified_model(root, name, *, download=False):
    spec = MODELS[name]
    folder = root / name
    for filename, expected in spec["sha256"].items():
        path = folder / filename
        if download and not path.exists():
            from shutil import copyfileobj
            from urllib.request import urlopen
            folder.mkdir(parents=True, exist_ok=True)
            url = f"{spec['source']}/resolve/{spec['revision']}/{filename}"
            with tempfile.NamedTemporaryFile(dir=folder, delete=False) as out:
                part = Path(out.name)
            try:
                with urlopen(url, timeout=120) as src, part.open("wb") as dst:
                    copyfileobj(src, dst, 1024 * 1024)
                if _digest(part) != expected:
                    raise ValueError(f"Checksum mismatch for {name}/{filename}")
                # Never overwrite existing weights, including a concurrent installation.
                try:
                    os.link(part, path)
                except FileExistsError:
                    pass
            finally:
                part.unlink(missing_ok=True)
        if not path.is_file():
            raise ValueError(f"Missing {name}/{filename}. Install with python -m framerudiments.tracking_models "
                             "--download in the project or set FRAMERUDIMENTS_MODELS")
        if _digest(path) != expected:
            raise ValueError(f"Checksum mismatch for {name}/{filename}")
    return folder


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--download", action="store_true", help="Fetch only absent pinned Apache-2.0 model files")
    parser.add_argument("--sam-only", action="store_true", help="Skip the named target detector for point-only use")
    args = parser.parse_args()
    for name, spec in MODELS.items():
        if args.sam_only and name != "sam2.1-hiera-tiny":
            continue
        print(name, spec["source"], spec["revision"], spec["license"], flush=True)
        print(verified_model(model_root(), name, download=args.download))


if __name__ == "__main__":
    main()
