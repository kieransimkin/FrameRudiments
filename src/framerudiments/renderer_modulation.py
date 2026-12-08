"""Native numeric and prevalidated appearance choices for rudiment renderers."""
from copy import deepcopy

from .io import fields
from .modulation import MAX_MODULATORS, RudimentModulations, _Modulator
from .scoped_effects import CHOICE_DRIVER_FIELDS, CHOICE_TARGETS, ChoiceDriver, _set_choice
from .visual_style import VisualStyle

# Identity, calibrated source interpretation and backend/asset allocation stay
# fixed. Appearance choices are checked by the actual renderer constructor.
STATIC_STYLE_FIELDS = frozenset({
    'backend', 'geometry', 'terrain_source', 'spectral_deform',
    'sprite_asset', 'sprite_columns', 'sprite_rows', 'sprite_animation',
})


class RendererModulations:
    def __init__(self, project, rows, context_at, *, registry, name, size, base_style, base_visual):
        if (not isinstance(rows, list) or len(rows) > MAX_MODULATORS
                or any(not isinstance(row, dict) for row in rows)):
            raise ValueError('Renderer modulations require at most 32 objects')
        descriptors = registry.parameter_descriptors(name)
        self.integer_fields = {key for key, row in descriptors.items() if row['type'] == 'integer'}
        ids = [row['id'] for row in rows if isinstance(row.get('id'), str) and row['id']]
        if len(ids) != len(set(ids)):
            raise ValueError('Named renderer modulator ids must be unique')
        numeric_targets = [row.get('target') for row in rows if 'choices' not in row]
        choices, numeric, seen = [], [], set()
        # Validate all static alternatives before constructing native motions.
        for row in rows:
            if 'choices' not in row:
                numeric.append(row)
                continue
            fields(row, CHOICE_DRIVER_FIELDS, 'renderer choice modulator')
            target, options = row.get('target'), row['choices']
            if not isinstance(target, str) or target in seen:
                raise ValueError('Renderer choice targets must be unique')
            if target in numeric_targets:
                raise ValueError('Renderer choices and numeric drivers require distinct targets')
            seen.add(target)
            if not isinstance(options, list) or not 2 <= len(options) <= 32:
                raise ValueError('Renderer choice modulation needs 2..32 alternatives')
            if target.startswith('style.'):
                prop = target.removeprefix('style.')
                if not prop.isidentifier() or prop.startswith('_') or prop in STATIC_STYLE_FIELDS:
                    raise ValueError('Renderer resource/source identity is not a choice control')
                for option in options:
                    registry.create(name, size, {**base_style, prop: deepcopy(option)})
            elif target in CHOICE_TARGETS and target.startswith('visual.'):
                for option in options:
                    VisualStyle(_set_choice(base_visual, target, option))
            else:
                raise ValueError('Renderer choice target must be style.* or visual.*')
            choices.append(row)
        self.numeric = RudimentModulations(project, numeric, context_at)
        self.categorical = []
        self.files, self.evidence = list(self.numeric.files), list(self.numeric.evidence)
        for row in choices:
            target = row['target']
            if target.startswith('visual.'):
                driver = ChoiceDriver(project, row, context_at, base_visual)
                self.files.extend(driver.files)
            else:
                proxy = {key: value for key, value in row.items() if key != 'choices'}
                proxy.update(target='style.value', range=[0, len(row['choices']) - 1])
                driver = _Modulator(proxy, project, context_at)
                self.files.extend(driver.motion.files)
            self.categorical.append((row, driver))
            self.evidence.append({**driver.evidence, 'target': target, 'config': deepcopy(row)})

    def apply(self, context, base_style, base_visual):
        style, visual, report = self.numeric.apply(context, base_style, base_visual)
        for key in self.integer_fields:
            if key in style and type(style[key]) in (int, float):
                style[key] = round(style[key])
                for item in report.values():
                    if item['target'] == 'style.' + key:
                        item['consumed_value'] = style[key]
        for row, driver in self.categorical:
            target = row['target']
            sampled = driver.choose(context) if target.startswith('visual.') else driver.output(context)
            if sampled is None:
                continue
            # ChoiceDriver already returns the selected value; style choices
            # use its same native numeric-index contract directly.
            if target.startswith('visual.'):
                value, native = sampled
                visual = _set_choice(visual, target, value)
            else:
                index, native = sampled
                value = deepcopy(row['choices'][max(0, min(len(row['choices']) - 1, round(index)))])
                style[target[6:]] = value
            report[row.get('id') or target] = {'target': target, 'value': value, 'source_value': native}
        return style, visual, report
