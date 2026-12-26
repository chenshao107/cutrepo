"""Project-declared controls. Read control.value at frame time for live updates."""
from contextlib import contextmanager
import json
import math
from pathlib import Path
import re

PARAMS = Path(__file__).with_name('parameters.json')
_controls = {}
_group = ('参数', None)


def read():
    values = json.loads(PARAMS.read_text(encoding='utf8')) if PARAMS.exists() else {}
    if type(values) is not dict:
        raise ValueError('parameters.json 应为对象')
    return values


_values = None


def validate(spec, value):
    kind = spec['kind']
    if kind in ('slider', 'number'):
        valid = (type(value) in (int, float) and math.isfinite(value)
                 and spec['min'] <= value <= spec['max'])
    elif kind == 'toggle':
        valid = type(value) is bool
    elif kind == 'color':
        valid = isinstance(value, str) and re.fullmatch('#[0-9a-fA-F]{6}', value)
    else:
        valid = value in spec['options']
    if not valid:
        raise ValueError(f"{spec['id']} 的值无效: {value!r}")
    return value


def validate_all(specs, values):
    if type(values) is not dict or set(values) != {s['id'] for s in specs}:
        raise ValueError('参数与当前工程不匹配，请刷新')
    return {s['id']: validate(s, values[s['id']]) for s in specs}


class Control:
    def __init__(self, kind, key, label, default, **kwargs):
        global _values
        if not isinstance(key, str) or not key or key in _controls:
            raise ValueError(f'无效或重复控件 ID: {key}')
        if _values is None:
            _values = read()
        self.spec = dict(kind=kind, id=key, label=label, default=default,
                         group=_group[0], at=_group[1], **kwargs)
        validate(self.spec, default)
        self.value = validate(self.spec, _values.get(key, default))
        _controls[key] = self


def describe():
    return [dict(c.spec, value=c.value) for c in _controls.values()]


def update(values):
    for key, value in validate_all(describe(), values).items():
        _controls[key].value = value


@contextmanager
def group(label, *, at=None):
    """Optional seek target in output seconds."""
    global _group
    previous = _group
    _group = label, at
    try:
        yield
    finally:
        _group = previous


def slider(key, label, *, default, min, max, step=1):
    return Control('slider', key, label, default, min=min, max=max, step=step)


def number(key, label, *, default, min, max, step=1):
    return Control('number', key, label, default, min=min, max=max, step=step)


def color(key, label, default):
    return Control('color', key, label, default)


def toggle(key, label, default=True):
    return Control('toggle', key, label, default)


def select(key, label, options, default):
    if not options or not all(isinstance(s, str) for s in options):
        raise ValueError('选项必须是非空字符串列表')
    return Control('select', key, label, default, options=list(options))
