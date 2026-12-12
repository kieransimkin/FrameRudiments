"""Qualify the offline Vulkan adapter on two generated, SHA-pinned PNGs."""
import argparse
from functools import partial
import json

from framerudiments.vulkan_transition_m15 import add_device_arguments, render_transition_batch
from qualify_webgpu_transition_m15 import qualify_batch


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', required=True)
    add_device_arguments(parser)
    args = vars(parser.parse_args())
    comparison, report = qualify_batch(args.pop('output'), partial(render_transition_batch, **args))
    print(json.dumps({**comparison, 'device': report['device']}, indent=2))