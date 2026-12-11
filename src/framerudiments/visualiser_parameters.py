"""Frame-owned visualiser parameters; preset code and feedback clocks stay pinned."""
from copy import deepcopy

from PIL import ImageColor

from .parameter_modulation import ParameterModulations


def visualiser_parameter_descriptors(spec):
    rows = {'effect.input_mix': {'type': 'number', 'range': [.001, 1]}}
    grade = spec.get('output_palette_grade')
    if grade is not None:
        rows['effect.output_palette_grade.amount'] = {'type': 'number', 'range': [0, 1]}
        for index in range(len(grade['stops'])):
            for channel in 'rgb':
                rows[f'effect.output_palette_grade.stops.{index}.{channel}'] = {
                    'type': 'integer', 'range': [0, 255]}
    return rows


class VisualiserModulations:
    def __init__(self, project, spec, context_at):
        rows = spec.get('modulations', [])
        if rows and context_at is None:
            raise ValueError('Visualiser parameter modulation needs the project frame context')
        self.native = ParameterModulations(project, rows, context_at,
            visualiser_parameter_descriptors(spec), label='visualiser')
        self.files, self.evidence = self.native.files, self.native.evidence
        self.controls_input = any(row.get('target') == 'effect.input_mix' for row in rows)

    def apply(self, context, spec):
        base = {'effect.input_mix': spec['input_mix']}
        grade = deepcopy(spec.get('output_palette_grade'))
        if grade is not None:
            base['effect.output_palette_grade.amount'] = grade['amount']
            for index, colour in enumerate(grade['stops']):
                for channel, value in zip('rgb', ImageColor.getrgb(colour)):
                    base[f'effect.output_palette_grade.stops.{index}.{channel}'] = value
        values, report = self.native.apply(context, base)
        if grade is not None:
            grade['amount'] = values['effect.output_palette_grade.amount']
            grade['stops'] = ['#%02x%02x%02x' % tuple(
                values[f'effect.output_palette_grade.stops.{index}.{channel}'] for channel in 'rgb')
                for index in range(len(grade['stops']))]
        return values['effect.input_mix'], grade, report
