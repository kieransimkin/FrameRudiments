"""Typed parameter adapters around the existing causal native motion sampler."""
from copy import deepcopy
from math import isfinite

from .modulation import _Modulator, _combine

MAX_PARAMETERS = 32
MAX_RANGE = 2**32


def driver_interval(interval, *, limit=MAX_RANGE):
    if (not isinstance(interval, (tuple, list)) or len(interval) != 2
            or any(type(v) not in (int, float) or not isfinite(v) or abs(v) > limit
                   for v in interval) or interval[0] >= interval[1]):
        raise ValueError('parameter control range must be increasing, finite and bounded')
    return tuple(interval) if interval[0] < -10000 or interval[1] > 10000 else None


def remap_driver(value, interval):
    return value if interval is None else interval[0] + value * (interval[1] - interval[0])


class ParameterModulations:
    """Flat, renderer-owned descriptors; no new clock, DSP or frame state.

    Admission of every target/choice precedes recording I/O. Integer controls
    round once, after combination. Numeric ranges are checked by the consumer's
    final joint validator; the optional clamp preserves legacy strength rules.
    """
    def __init__(self, project, rows, context_at, descriptors, *, label, limit=MAX_PARAMETERS,
                 sample_allowed=None, match_sequence=False):
        if not isinstance(rows, list) or len(rows) > limit:
            raise ValueError(f'{label} modulations must contain at most {limit} bindings')
        self.descriptors = deepcopy(descriptors)
        self.sample_allowed = sample_allowed
        prepared, seen = [], set()
        for row in rows:
            target = row.get('target') if isinstance(row, dict) else None
            if not isinstance(target, str) or target not in descriptors:
                raise ValueError(f'{label} modulation target must name a configured parameter')
            if not match_sequence and target in seen and row.get('combine', 'set') == 'set':
                raise ValueError(f'{label} duplicate replacement parameter target')
            seen.add(target)
            desc = descriptors[target]
            choices = row.get('choices')
            categorical = desc['type'] in {'enum', 'boolean'}
            if choices is not None:
                if (not isinstance(choices, list) or not 2 <= len(choices) <= 32
                        or len({(type(v), str(v)) for v in choices}) != len(choices)
                        or row.get('combine', 'set') != 'set' or row.get('weight', 1) != 1
                        or 'range' in row):
                    raise ValueError(f'{label} choices require distinct values, set and weight 1')
                if categorical:
                    if any(type(v) is not type(desc['choices'][0]) or v not in desc['choices']
                           for v in choices):
                        raise ValueError(f'{label} invalid categorical choices')
                elif any(type(v) not in (int, float) or not isfinite(v)
                         or not desc['range'][0] <= v <= desc['range'][1]
                         or desc['type'] == 'integer' and not float(v).is_integer()
                         for v in choices):
                    raise ValueError(f'{label} choices outside parameter bounds')
            elif categorical:
                raise ValueError(f'{label} categorical parameter requires choices')
            proxy = {k: v for k, v in row.items() if k != 'choices'}
            proxy['target'] = 'style.value'
            proxy.setdefault('range', desc.get('range', [0, 1]))
            interval = driver_interval(proxy['range']) if choices is None else None
            if interval is not None:
                proxy['range'] = [0, 1]
            if choices is not None:
                proxy['range'] = [0, len(choices) - 1]
            prepared.append((target, proxy, choices, interval, row))
        self.bindings, self.files, self.evidence = [], [], []
        for target, proxy, choices, interval, row in prepared:
            driver = _Modulator(proxy, project, context_at)
            self.bindings.append((target, driver, choices, interval))
            self.files.extend(driver.motion.files)
            self.evidence.append({**driver.evidence, 'target': target, 'config': deepcopy(row),
                                  'parameter': deepcopy(descriptors[target])})
        if match_sequence:
            seen = set()
            for target, driver, _, _ in self.bindings:
                if target in seen and driver.combine == "set":
                    replacements = [d.motion for k, d, _, _ in self.bindings
                                    if k == target and d.combine == "set"]
                    if (len(replacements) < 2 or any(m.kind != "match" or
                            m.config.get("allow_outside_match", False) for m in replacements)):
                        raise ValueError(f'{label} duplicate replacements require windowed saved matches')
                    windows = sorted(m.window for m in replacements)
                    if any(a[1] > b[0] for a, b in zip(windows, windows[1:])):
                        raise ValueError(f'{label} replacement match windows overlap for {target}')
                seen.add(target)


    def apply(self, context, base):
        values, report = dict(base), {}
        for target, driver, choices, interval in self.bindings:
            if self.sample_allowed is None:
                sampled = driver.output(context)
            else:
                if not self.sample_allowed(driver.motion, context, context):
                    continue
                sampled = driver.output(context, sample_allowed=lambda motion, sample:
                                        self.sample_allowed(motion, sample, context))
            if sampled is None:
                continue
            value, native = sampled
            desc = self.descriptors[target]
            if choices is not None:
                value = choices[max(0, min(len(choices) - 1, round(value)))]
                if desc['type'] == 'integer':
                    value = int(value)
            else:
                value = _combine(values[target], remap_driver(value, interval),
                                 driver.combine, driver.weight)
                if desc['type'] == 'integer':
                    value = round(value)
                if desc.get('clamp'):
                    value = max(desc['range'][0], min(desc['range'][1], value))
                if not isfinite(value) or not desc['range'][0] <= value <= desc['range'][1]:
                    raise ValueError(f'{target} resolved parameter outside range')
            values[target] = value
            report[target] = {'value': value, 'native_value': native}
        return values, report
