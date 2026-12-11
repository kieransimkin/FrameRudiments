"""Source-derived discovery of the registered renderers' own style validators.

No renderer, GPU, recording or asset is loaded. These descriptors describe
constructor fields, including shared helper/MRO fields; a variant may not use
every admitted field. The native constructor remains the joint validator.
"""
import ast
from functools import lru_cache
import inspect
import math
import operator
import textwrap

from .renderer_modulation import STATIC_STYLE_FIELDS


def _literal(node, namespace):
    try:
        return ast.literal_eval(node)
    except (ValueError, TypeError):
        if isinstance(node, ast.Name):
            return namespace.get(node.id)
        if (isinstance(node, ast.Attribute) and isinstance(node.value, ast.Name)
                and node.value.id == 'math' and node.attr in {'pi', 'tau', 'e'}):
            return getattr(math, node.attr)
        operators = {ast.Add: operator.add, ast.Sub: operator.sub, ast.Mult: operator.mul,
                     ast.Div: operator.truediv, ast.Pow: operator.pow}
        if isinstance(node, ast.BinOp) and type(node.op) in operators:
            left, right = _literal(node.left, namespace), _literal(node.right, namespace)
            if (type(left) in (int, float) and type(right) in (int, float)
                    and (not isinstance(node.op, ast.Pow) or abs(right) <= 64)):
                try:
                    value = operators[type(node.op)](left, right)
                    return value if type(value) in (int, float) and math.isfinite(value) else None
                except ArithmeticError:
                    pass
        return None


def _factory_class(factory):
    if inspect.isclass(factory):
        return factory
    classes = [factory.__globals__[key] for key in factory.__code__.co_names
               if key in factory.__globals__ and inspect.isclass(factory.__globals__[key])]
    if len(classes) != 1:
        raise ValueError('Renderer factory needs explicit style discovery metadata')
    return classes[0]


@lru_cache(maxsize=32)
def _constructor_fields(cls):
    rows, visited = {}, set()

    def visit(function):
        if function in visited:
            return
        visited.add(function)
        namespace = getattr(function, '__globals__', {})
        tree = ast.parse(textwrap.dedent(inspect.getsource(function)))
        parents = {child: parent for parent in ast.walk(tree) for child in ast.iter_child_nodes(parent)}
        # Dynamic style.get(key, default) loops with registered scalar ranges.
        for call in ast.walk(tree):
            if (isinstance(call, ast.Call) and isinstance(call.func, ast.Name)
                    and any(isinstance(part, ast.Name) and part.id == 'style'
                            for arg in call.args for part in ast.walk(arg))):
                helper = namespace.get(call.func.id)
                if inspect.isfunction(helper) and helper.__module__.startswith('framerudiments.'):
                    visit(helper)
                elif inspect.isclass(helper) and helper.__module__.startswith('framerudiments.'):
                    visit(helper.__init__)
            if (isinstance(call, ast.Call) and isinstance(call.func, ast.Attribute)
                    and call.func.attr == 'items' and isinstance(call.func.value, ast.Name)):
                mapping = namespace.get(call.func.value.id)
                if isinstance(mapping, dict):
                    for key, value in mapping.items():
                        if (isinstance(key, str) and isinstance(value, tuple) and len(value) == 3
                                and all(type(v) in (float, int) for v in value)):
                            rows[key] = {'type': 'number', 'default': value[2],
                                         'bounds': list(value[:2])}
            if not (isinstance(call, ast.Call) and isinstance(call.func, ast.Attribute)
                    and isinstance(call.func.value, ast.Name) and call.func.value.id == 'style'
                    and call.func.attr == 'get' and call.args):
                continue
            keys = [_literal(call.args[0], namespace)]
            if not isinstance(keys[0], str) and isinstance(call.args[0], ast.Name):
                # E.g. rangoli's three native axis selectors in a comprehension.
                for loop in ast.walk(tree):
                    if (isinstance(loop, (ast.For, ast.comprehension))
                            and isinstance(loop.target, ast.Name)
                            and loop.target.id == call.args[0].id):
                        value = _literal(loop.iter, namespace)
                        if isinstance(value, (list, tuple)) and all(isinstance(v, str) for v in value):
                            keys = list(value)
            parent = parents.get(call)
            validator = parent.func.id if isinstance(parent, ast.Call) and isinstance(parent.func, ast.Name) else None
            default = _literal(call.args[1], namespace) if len(call.args) > 1 else None
            kind = ('integer' if validator == 'integer' else 'number' if validator == 'number'
                    else 'boolean' if type(default) is bool else 'choice')
            bounds = {kw.arg: _literal(kw.value, namespace) for kw in parent.keywords} if (
                isinstance(parent, ast.Call) and validator in {'integer', 'number'}) else {}
            for key in keys:
                if not isinstance(key, str):
                    continue
                rows[key] = {'type': kind, 'default': default}
                if kind in {'number', 'integer'}:
                    rows[key]['bounds'] = [bounds.get('minimum', 0 if kind == 'integer' else None),
                                           bounds.get('maximum')]
        for subscript in ast.walk(tree):
            if (isinstance(subscript, ast.Subscript) and isinstance(subscript.value, ast.Name)
                    and subscript.value.id == 'style' and isinstance(subscript.slice, ast.Constant)
                    and isinstance(subscript.slice.value, str)):
                rows.setdefault(subscript.slice.value, {'type': 'choice', 'default': None})

    for base in reversed(cls.__mro__):
        method = base.__dict__.get('__init__')
        if inspect.isfunction(method):
            visit(method)
    return rows


def renderer_parameter_descriptors(factory):
    from copy import deepcopy
    if not getattr(factory, '__module__', '').startswith('framerudiments.'):
        return {}  # Custom registries retain their own admission contract.
    rows = deepcopy(_constructor_fields(_factory_class(factory)))
    for key, row in rows.items():
        row.update(target='style.' + key, classification=(
            'static_identity' if key in STATIC_STYLE_FIELDS else
            'numeric_and_choices' if row['type'] in {'number', 'integer'} else 'choices'),
            validation='native_renderer_constructor', active='variant_dependent')
    return rows
