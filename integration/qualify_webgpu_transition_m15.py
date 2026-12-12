"""Qualify the offline WebGPU adapter on generated, SHA-pinned PNGs."""
import argparse
import json
from pathlib import Path
from tempfile import TemporaryDirectory

from PIL import Image

from framerudiments.effect_graph_mattes import chroma_key
from framerudiments.effect_graph_transitions import render_transition
from framerudiments.gpu_dissolve_fixture import configs, max_difference, sources
from framerudiments.gstreamer_ingest_m15 import _probe_capture_parent, _publish_directory, _target_directory
from framerudiments.io import sha256, write_json
from framerudiments.rgba_transition_m15 import SCHEMA
from framerudiments.webgpu_transition_m15 import render_transition_batch


def _cpu_reference(pair, case, mask):
    if case['transition_style'] != 'matte':
        return render_transition(*pair, case)
    exact_oklab = case.get('key_space') == 'oklab' and case.get('tolerance') == case.get('softness') == 0
    if exact_oklab or 'key_colors' in case:
        # Check the exact-byte contract independently. CPU OKLab can differ by
        # an ULP when its one-row key and full-image matrix products are rounded.
        if exact_oklab:
            colours = case.get('key_colors', [])
            if 'key_color' in case or not colours:
                colours = [case.get('key_color', '#00ff00'), *colours]
            keys = {tuple(bytes.fromhex(colour[1:])) for colour in colours}
            strength = [a if (r, g, b) in keys else 0 for r, g, b, a in mask.getdata()]
        else:
            # The CPU transition accepts a single key. Compose its established
            # multi-key extractor with the CPU alpha reveal instead of changing it.
            kept = chroma_key(mask, case).getchannel('A')
            strength = [max(0, a - b) for a, b in zip(mask.getchannel('A').getdata(), kept.getdata(), strict=True)]
        alpha = Image.new('L', mask.size)
        alpha.putdata(strength)
        reference = Image.new('RGBA', mask.size)
        reference.putalpha(alpha)
        return render_transition(*pair, {**case, 'matte_channel': 'alpha'}, matte_image=reference)
    return render_transition(*pair, case, matte_image=mask)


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
        palette = [(0, 255, 0), (14, 233, 4), (79, 176, 79), (181, 69, 180), (255, 0, 255), (243, 34, 220),
                   (0, 0, 0), (6, 9, 4)]
        alphas = (0, 1, 63, 127, 239, 255)
        mask.putdata([(*palette[(x + 3 * y) % len(palette)], alphas[(x // len(palette) + y) % len(alphas)])
                      for y in range(mask.height) for x in range(mask.width)])
        green = dict(transition_style='matte', matte_channel='chroma', progress=.52, tolerance=.06, softness=0)
        soft = {**green, 'softness': .30, 'feather': .35, 'threshold': .24}
        inverted = {**green, 'key_color': '#ff00ff', 'softness': .27, 'feather': .23, 'invert': True, 'mask_gamma': 2}
        full_palette = {**green, 'key_space': 'oklab', 'key_color': '#123456', 'threshold': .25,
                        'key_colors': ['#801000', '#000080', '#940b1c', '#de2e8f', '#fad000', '#060904', '#ff00ff']}
        cases = [cases[2], {**green, 'progress': 0}, green,
                 {**green, 'key_color': '#ff00ff'},
                 soft, inverted,
                 {**green, 'progress': 1}, {**green, 'key_space': 'oklab', 'progress': 0},
                 {**soft, 'key_space': 'oklab'}, {**inverted, 'key_space': 'oklab'},
                 {**green, 'key_space': 'oklab', 'key_color': '#060904', 'tolerance': 0, 'threshold': .25},
                 {**full_palette, 'tolerance': .001},
                 {**green, 'key_space': 'oklab', 'key_color': '#000000', 'tolerance': .14, 'softness': .08,
                  'feather': .2, 'threshold': .29},
                 {**green, 'key_space': 'oklab', 'progress': 1}]
        cases += [
            {**soft, 'key_colors': ['#ff00ff', '#060904']},
            {**full_palette, 'tolerance': 0},
        ]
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
                reference = _cpu_reference(pair, case, mask)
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
            for rgb, oklab in ((4, 8), (5, 9)):
                if report['frames'][rgb]['sha256'] == report['frames'][oklab]['sha256']:
                    raise RuntimeError('Chroma key spaces must yield distinguishable pictures')
            if report['frames'][15]['sha256'] != report['frames'][11]['sha256']:
                raise RuntimeError('The exact OKLab key must match the narrow positive key on this fixture')
            if any(report['frames'][index]['sha256'] == report['frames'][reference]['sha256']
                   for index, reference in ((14, 4), (15, 10))):
                raise RuntimeError('Additional chroma keys must affect the RGB and OKLab reveals')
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
    profile.add_argument('--chroma', action='store_true', help='Qualify RGB and OKLab chroma matte reveals')
    print(json.dumps(qualify(**vars(parser.parse_args())), indent=2))