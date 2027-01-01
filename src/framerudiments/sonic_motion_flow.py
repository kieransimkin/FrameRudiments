"""Offline optical-flow preparation for Motion Paint; no model or live capture."""

import argparse
import json
from pathlib import Path

import numpy as np

from .io import file_ref, sha256
from .preview_stream_profile import temporary_preflight
from .sonic_club_footage import PreparedClubFootage
from .sonic_motion_paint import CONVENTION, FLOW_SCHEMA, MAX_COMPONENT, grid_budget


class Refs:
    """Use the compositor's prepared-frame admission without opening a project."""

    def __init__(self, base):
        self.base = base

    def ref(self, data):
        return file_ref(data, self.base)


def checked_flow(cv2, previous, current):
    """Keep valid stationary pixels distinct from rejected correspondences."""
    args = (None, 0.5, 3, 19, 4, 5, 1.2, 0)
    backward = cv2.calcOpticalFlowFarneback(current, previous, *args)
    forward = cv2.calcOpticalFlowFarneback(previous, current, *args)
    return backward, flow_consistency(cv2,backward,forward)


def flow_consistency(cv2,backward,forward):
    """Check a displacement field against the returning correspondence."""
    h,w=backward.shape[:2]
    y, x = np.indices((h, w), dtype=np.float32)
    px, py = x + backward[:, :, 0], y + backward[:, :, 1]
    returning = cv2.remap(forward, px, py, cv2.INTER_LINEAR, borderMode=cv2.BORDER_CONSTANT)
    error = np.linalg.norm(backward + returning, axis=2)
    valid = (
        (error <= 1.5 + 0.13 * np.linalg.norm(backward, axis=2))
        & (px >= 0)
        & (px <= w - 1)
        & (py >= 0)
        & (py <= h - 1)
        & np.all(np.abs(backward) <= MAX_COMPONENT, axis=2)
    )
    return valid


def estimate(cv2, previous, current):
    """Return a backward field; suppress inconsistent or occluded estimates."""
    backward, valid = checked_flow(cv2, previous, current)
    return np.where(valid[:, :, None], backward, 0).astype("<f2")


def prepare(frames_manifest, output):
    """Accept pinned numbered RGB frames and write a typed, fixed-size vector sidecar."""
    try:
        import cv2
    except ImportError as exc:
        raise ValueError("Install framerudiments[motion_flow] to estimate optical flow") from exc
    frames_manifest, output = Path(frames_manifest).resolve(), Path(output).resolve()
    temporary_preflight(output.parent)
    footage = PreparedClubFootage(
        Refs(frames_manifest.parent),
        dict(manifest=dict(path=frames_manifest.name, sha256=sha256(frames_manifest))),
    )
    width, height = footage.width, footage.height
    size = width, height
    count = len(footage.refs)
    grid_budget(width, height, count)
    output.mkdir()
    data = output / "backward.f16"
    previous = None
    threads = cv2.getNumThreads()
    try:
        cv2.setNumThreads(1)
        with data.open("xb") as stream:
            for index in range(count):
                current = np.asarray(footage._cached(index, size).convert("L"))
                flow = (
                    np.zeros((height, width, 2), dtype="<f2")
                    if previous is None
                    else estimate(cv2, previous, current)
                )
                stream.write(flow.tobytes(order="C"))
                previous = current
    finally:
        cv2.setNumThreads(threads)
    manifest = output / "flow.json"
    with manifest.open("x", encoding="utf-8") as stream:
        json.dump(
            dict(
                schema=FLOW_SCHEMA,
                footage_sha256=footage.evidence["manifest"]["sha256"],
                width=width,
                height=height,
                frames=count,
                convention=CONVENTION,
                producer=f"OpenCV {cv2.__version__} Farneback (backward with forward check)",
                vectors=dict(path=data.name, sha256=sha256(data)),
            ),
            stream,
            indent=2,
        )
        stream.write("\n")
    return manifest


def cli():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("frames_manifest", type=Path)
    parser.add_argument("output", type=Path, help="New output directory")
    args = parser.parse_args()
    print(prepare(args.frames_manifest, args.output))


if __name__ == "__main__":
    cli()
