"""Run an opt-in WebGPU transition parity fixture and preserve actual pixels."""
import argparse
import json

from framerudiments.gpu_dissolve_fixture import PROFILES
from framerudiments.webgpu_m15 import qualify_dissolve


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', required=True)
    parser.add_argument('--browser', required=True)
    parser.add_argument('--runtime', required=True)
    parser.add_argument('--mode', choices=('swiftshader', 'default'), required=True)
    parser.add_argument('--node')
    parser.add_argument('--gl-reference', action='store_true')
    parser.add_argument('--profile', choices=PROFILES, default='dissolve')
    args = parser.parse_args()
    print(json.dumps(qualify_dissolve(**vars(args)), indent=2, sort_keys=True))