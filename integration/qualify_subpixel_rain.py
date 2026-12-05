"""Require real GPU rain motion and continuous coverage on thin streaks."""
from __future__ import annotations

import argparse
import json
from pathlib import Path

import numpy as np

from framerudiments import HydroWeatherRenderer, __version__


def measure(size):
    renderer = HydroWeatherRenderer(size, 'rain', seed=17, count=1, density=1,
        fall_speed=4.5, wind=.1, shutter_seconds=1/60, light_position=[.5, .5])
    def sample(seconds):
        image = renderer.render(seconds)
        alpha = np.asarray(image)[..., 3].astype(float)
        mass = alpha.sum()
        if mass == 0:
            return image, None, mass
        y, x = np.indices(alpha.shape)
        return image, np.array([(alpha*x).sum(), (alpha*y).sum()])/mass, mass
    try:
        for start in np.arange(0, 4, .125):
            _, position, _ = sample(float(start))
            if position is not None and size[1]*.2 < position[1] < size[1]*.55:
                break
        else:
            raise AssertionError('No interior single-drop observation')
        frames, positions, masses = [], [], []
        for index in range(20):
            image, position, mass = sample(float(start)+index/60)
            assert position is not None, 'A thin drop disappeared between source samples'
            frames.append(image.tobytes())
            positions.append(position.tolist())
            masses.append(mass)
        expected = np.array([.1*.025*size[0]/60, 4.5/18*size[1]/60])
        steps = np.diff(positions, axis=0)
        assert len(set(frames)) == 20
        assert np.max(np.abs(steps-expected)) < .35, (size, steps.tolist(), expected.tolist())
        assert max(masses)/min(masses) < 1.5, (size, masses)
        assert sample(float(start))[0].tobytes() == frames[0], 'Backward seek changed the field'
        return dict(size=size, source_start=float(start), frames=20, fps=60,
                    expected_step=expected.tolist(), measured_steps=steps.tolist(),
                    alpha_mass=masses, maximum_mass_ratio=max(masses)/min(masses),
                    distinct_frames=20, seek_identical=True, gpu=renderer.evidence['renderer'])
    finally:
        renderer.close()


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    result = dict(schema='framerudiments.subpixel-rain-qualification.v1', version=__version__,
                  cases=[measure((480, 270)), measure((960, 540)), measure((3840, 2160))],
                  limits='Analytic optical streaks; technical source-time/coverage evidence, not measured rain physics.')
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(result, indent=2)+'\n', encoding='utf-8')
    print(json.dumps({key: result[key] for key in ('schema', 'version')}))
    print('Real GPU: continuous single-drop motion, thin-pixel coverage, 4K and seek checks passed')


if __name__ == '__main__':
    main()
