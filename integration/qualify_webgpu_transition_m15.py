"""Qualify the offline WebGPU adapter on generated, SHA-pinned PNGs."""
import argparse
import json
from pathlib import Path
from tempfile import TemporaryDirectory

from PIL import Image

from framerudiments.effect_graph_transitions import render_transition
from framerudiments.gpu_dissolve_fixture import configs, max_difference, sources
from framerudiments.gstreamer_ingest_m15 import _probe_capture_parent, _publish_directory, _target_directory
from framerudiments.io import sha256, write_json
from framerudiments.rgba_transition_m15 import SCHEMA
from framerudiments.webgpu_transition_m15 import render_transition_batch


def qualify_batch(output, render, *, matte=False, chroma=False):
    if matte and chroma:
        raise ValueError('Choose either the alpha/luminance or chroma qualification batch')
    target = _target_directory(output)
    _probe_capture_parent(target.parent)
    # Odd, non-square and wider than one workgroup. The two sources include
    # asymmetrical alpha and nonzero RGB under fully transparent pixels.
    pair = [image.resize((129, 73), Image.Resampling.NEAREST) for image in sources()]
    cases = [configs('dissolve')[0], configs('dissolve')[2], configs('wipe')[7], configs('radial')[4],
             configs('radial')[-1], *configs('zoom')]
    mask = None
    if matte:
        mask = Image.new('RGBA', pair[0].size)
        mask.putdata([((x * 11) % 256, (y * 19) % 256, (x + 3 * y) % 256, (x * 7 + y * 23) % 256)
                      for y in range(mask.height) for x in range(mask.width)])
        gamma_base = dict(transition_style='matte', progress=.46, matte_channel='luminance', invert=True,
                          feather=.22, threshold=.5)
        cases = [cases[2], cases[-3], *(
            dict(transition_style='matte', progress=p, matte_channel=channel, invert=invert,
                 feather=feather, threshold=threshold)
            for p, channel, invert, feather, threshold in (
                (0, 'alpha', False, 0, 0), (.5, 'alpha', False, 0, 128 / 255),
                (.71, 'alpha', True, .23, .29), (.46, 'luminance', False, .2, .31),
                (.62, 'luminance', True, 0, .42), (.18, 'luminance', False, .13, .98),
                (1, 'luminance', True, 0, 1),
            )
        ), gamma_base, {**gamma_base, 'mask_gamma': 1}, {**gamma_base, 'mask_gamma': .1},
            {**gamma_base, 'mask_gamma': 8},
            dict(transition_style='matte', progress=.5, matte_channel='alpha', threshold=.25, mask_gamma=2)]
    if chroma:
        mask = Image.new('RGBA', pair[0].size)
        palette = [(0, 255, 0), (14, 233, 4), (79, 176, 79), (181, 69, 180), (255, 0, 255), (243, 34, 220)]
        alphas = (0, 1, 63, 127, 239, 255)
        mask.putdata([(*palette[(x + 3 * y) % len(palette)], alphas[(x // 6 + y) % len(alphas)])
                      for y in range(mask.height) for x in range(mask.width)])
        green = dict(transition_style='matte', matte_channel='chroma', progress=.52, tolerance=.06, softness=0)
        cases = [cases[2], {**green, 'progress': 0}, green,
                 {**green, 'key_color': '#ff00ff'},
                 {**green, 'softness': .30, 'feather': .35, 'threshold': .24},
                 {**green, 'key_color': '#ff00ff', 'softness': .27, 'feather': .23, 'invert': True, 'mask_gamma': 2},
                 {**green, 'progress': 1}]
    with TemporaryDirectory(prefix='.wq-', dir=target.parent) as name:
        staging = Path(name)
        manifest = staging / 'input.json'
        request = {'schema': SCHEMA, 'frames': cases}
        inputs = {'from': pair[0], 'to': pair[1]}
        if mask is not None:
            inputs['matte'] = mask
        for side, image in inputs.items():
            path = staging / f'{side}.png'
            image.save(path)
            request[side] = {'path': path.name, 'sha256': sha256(path)}
        write_json(manifest, request)
        rendered = staging / 'render'
        report = render(manifest, rendered)
        if report['source_sha256'] != {side: request[side]['sha256'] for side in inputs}:
            raise RuntimeError('Transition receipt does not pin all requested inputs')
        errors = []
        for row, case in zip(report['frames'], cases, strict=True):
            path = rendered / row['path']
            if sha256(path) != row['sha256']:
                raise RuntimeError('Transition PNG changed')
            with Image.open(path) as got:
                reference = render_transition(*pair, case, matte_image=mask if case['transition_style'] == 'matte' else None)
                error = max_difference(got.tobytes(), reference.tobytes())
            if error > (0 if case['progress'] in (0, 1) else 1):
                raise RuntimeError(f'Transition image parity failed: {case}, maximum {error}')
            errors.append(error)
        if matte:
            baseline, explicit, low, high, _ = (row['sha256'] for row in report['frames'][-5:])
            if baseline != explicit or len({baseline, low, high}) != 3:
                raise RuntimeError('Matte gamma must preserve the default and distinguish nonidentity curves')
        if chroma:
            hashes = [row['sha256'] for row in report['frames'][2:6]]
            if len(set(hashes)) != len(hashes):
                raise RuntimeError('Chroma keys, softness and inversion must yield distinguishable pictures')
        write_json(rendered / 'qualification.json', {'scope': 'synthetic pinned input, CPU comparison',
                                                     'dimensions': report['dimensions'], 'errors': errors})
        # Publish only the already verified PNGs and reports, not compiler/browser scratch.
        _publish_directory(target, rendered)
    return {'cases': len(errors), 'errors': errors}, report


def qualify(output, *, browser, runtime, mode, matte=False, chroma=False):
    comparison, report = qualify_batch(
        output, lambda manifest, directory: render_transition_batch(
            manifest, directory, browser=browser, runtime=runtime, mode=mode), matte=matte, chroma=chroma)
    return {**comparison, 'adapter': report['adapter'], 'browser': report['browser']}


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', required=True)
    parser.add_argument('--browser', required=True)
    parser.add_argument('--runtime', required=True)
    parser.add_argument('--mode', choices=('default', 'swiftshader'), required=True)
    profile = parser.add_mutually_exclusive_group()
    profile.add_argument('--matte', action='store_true', help='Qualify alpha and luminance matte reveals')
    profile.add_argument('--chroma', action='store_true', help='Qualify RGB chroma matte reveals')
    print(json.dumps(qualify(**vars(parser.parse_args())), indent=2))