"""Qualify the native Vulkan host on the three fixed, shared transition profiles."""
import argparse
import json
from pathlib import Path
from tempfile import TemporaryDirectory

from PIL import Image

from framerudiments.effect_graph_transitions import render_transition
from framerudiments.gpu_dissolve_fixture import PROFILES, SIZE, configs, max_difference, sources
from framerudiments.gstreamer_ingest_m15 import _publish_directory, _target_directory
from framerudiments.io import sha256, write_json
from framerudiments.vulkan_transition_m15 import add_device_arguments, native_frames


def qualify(output, *, profile='dissolve', **device):
    cases = configs(profile)
    target = _target_directory(output)
    a, b = sources()
    first, second = a.tobytes(), b.tobytes()
    pixels, evidence = native_frames(target.parent, SIZE, first, second, cases, **device)
    frame_bytes = len(first)
    with TemporaryDirectory(prefix='.vk-proof-', dir=target.parent) as work:
        staging = Path(work)
        reports = []
        for n, case in enumerate(cases):
            p = case['progress']
            actual = pixels[n * frame_bytes:(n + 1) * frame_bytes]
            expected = render_transition(a, b, case).tobytes()
            maximum = max_difference(actual, expected)
            if maximum > (0 if p in (0, 1) else 1):
                raise RuntimeError(f'Vulkan {profile} parity failed at {p}: maximum channel error {maximum}')
            path = staging / f'{profile}-{n}.png'
            Image.frombytes('RGBA', SIZE, actual).save(path)
            reports.append({**({} if profile == 'dissolve' else case), 'progress': p, 'max_cpu_error': maximum,
                            'path': path.name, 'sha256': sha256(path)})
        report = {'schema': f'framerudiments.vulkan-{profile}-qualification.v1', 'dimensions': list(SIZE),
                  'cases': reports, 'production_backend_supported': False, **evidence}
        write_json(staging / 'qualification.json', report)
        _publish_directory(target, staging)
    return report


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', required=True)
    parser.add_argument('--profile', choices=PROFILES, default='dissolve')
    add_device_arguments(parser)
    print(json.dumps(qualify(**vars(parser.parse_args())), indent=2, sort_keys=True))