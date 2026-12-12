"""Qualify the offline Vulkan adapter on generated, SHA-pinned PNGs."""
import argparse
from functools import partial
import json

from framerudiments.vulkan_transition_m15 import add_device_arguments, render_transition_batch
from qualify_webgpu_transition_m15 import qualify_batch


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', required=True)
    profile = parser.add_mutually_exclusive_group()
    profile.add_argument('--matte', action='store_true', help='Qualify alpha and luminance matte reveals')
    profile.add_argument('--chroma', action='store_true', help='Qualify RGB and OKLab chroma matte reveals')
    add_device_arguments(parser)
    args = vars(parser.parse_args())
    output, matte, chroma = args.pop('output'), args.pop('matte'), args.pop('chroma')
    comparison, report = qualify_batch(output, partial(render_transition_batch, **args), matte=matte, chroma=chroma)
    print(json.dumps({**comparison, 'device': report['device']}, indent=2))