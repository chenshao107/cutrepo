"""Project-declared controls. Read control.value at frame time for live updates."""
from contextlib import contextmanager
from dataclasses import dataclass
from functools import partial
import math
import re
from pathlib import Path
from typing import Callable

from . import locations, scene


_controls = {}
_group = ('参数', None)
_default_object = dict(id='__global__', name='全局参数', start=0, end=None, at=None)
_current_object = _default_object
_object_ids = {_default_object['id']}


def read():
    values = scene.Store().read()[0]["parameters"]
    if type(values) is not dict:
        raise ValueError('工程参数应为对象')
    return values


_values = None


def bind(parameters):
    """Bind declarations and already loaded controls to one scene snapshot."""
    global _values
    _values = parameters.copy()
    update({s['id']: parameters.get(s['id'], s['default']) for s in describe()})


def validate(spec, value):
    kind = spec['kind']
    if kind == 'source':
        return validate_text(value, spec['language'])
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
                         definition=locations.caller(), group=_group[0], at=_group[1], object=_current_object, **kwargs)
        validate(self.spec, default)
        self.value = validate(self.spec, _values.get(key, default))
        _controls[key] = self


def describe():
    return [dict(c.spec, value=c.value) for c in _controls.values()]


def update(values):
    for key, value in validate_all(describe(), values).items():
        _controls[key].value = value


@contextmanager
def object(id, name, *, start=0, end=None, at=None):
    """Group controls for inspection, without changing the clip or its timing."""
    global _current_object
    if _current_object is not _default_object:
        raise ValueError('对象不可嵌套，请在对象内使用 ui.group')
    if not isinstance(id, str) or not id.strip() or id in _object_ids:
        raise ValueError(f'无效或重复对象 ID: {id}')
    if not isinstance(name, str) or not name.strip():
        raise ValueError('对象名称不能为空')
    for t in (start, end, at):
        if t is not None and (type(t) not in (int, float) or not math.isfinite(t)):
            raise ValueError(f'{id} 时间必须为有限秒数')
    if start is None or start < 0 or (end is not None and end <= start):
        raise ValueError(f'{id} 对象时间范围无效')
    if at is not None and (at < start or (end is not None and at >= end)):
        raise ValueError(f'{id} 定位点必须位于对象范围内')
    _object_ids.add(id)
    _current_object = dict(id=id, name=name, start=start, end=end, at=at, definition=locations.caller())
    try:
        yield
    finally:
        _current_object = _default_object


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


layers = []


def source(key, label, default, *, language='text'):
    """Expose editable source data. Project code interprets the value at render time."""
    return Control('source', key, label, default, language=language)


def validate_text(value, language=None):
    if language is not None:
        if not isinstance(language, str) or not re.fullmatch('[a-zA-Z0-9_+.-]{1,32}', language):
            raise ValueError('请指定源码语言，如 html、css 或 json')
        if (not isinstance(value, str) or len(value) > 65536
                or re.search(r'[\x00\r\ud800-\udfff]', value)):
            raise ValueError('源码最多 65536 字，换行请用 LF')
        return value
    if (not isinstance(value, str) or len(value) > 4096
            or re.search(r'[\x00\r\n\ud800-\udfff]', value)):
        raise ValueError('文字须为 4096 字以内的单行文本')
    return value


@dataclass(frozen=True)
class Text:
    """An editable line in an image sequence. The project owns markup and drawing."""
    key: str
    default: str
    render: Callable
    hint: str = ''
    language: str | None = None
    path: str | None = None

    def __post_init__(self):
        if (not isinstance(self.key, str) or not self.key.strip()
                or not callable(self.render) or not isinstance(self.hint, str)):
            raise ValueError('请提供文字 ID 和绘制函数')
        validate_text(self.default, self.language)


def layer(id, name, source, **properties):
    """Declare a still or a mapping of local seconds to same-size PIL images or factories."""
    from .layers import Layer
    if not isinstance(id, str) or not id.strip() or id in _object_ids:
        raise ValueError(f"图层 ID 为空或重复: {id}")
    if not isinstance(name, str) or not name.strip():
        raise ValueError("图层名不能为空")
    item = Layer(id, name, source, **properties)
    _object_ids.add(id)
    layers.append(item)
    return item


def video(id, name, source, *, in_point=0, process=None, **properties):
    """Declare a silent overlay. Time arguments are seconds. process(RGB) may return RGBA."""
    from .video import Video
    return layer(id, name, Video(source, in_point, process), **properties)


def html(id, name, source, *, size, padding=0, layout=None, **properties):
    """HTML caption or fixed canvas. Path sources default to full document layout."""
    return _markup(id, name, source, 'html', size, padding, layout, properties)


def svg(id, name, source, *, size, padding=0, **properties):
    """One static SVG document or a sequence of (key, SVG) cues."""
    return _markup(id, name, source, 'svg', size, padding, True, properties)


def _markup(id, name, source, kind, size, padding, layout, properties):
    from PIL import Image
    from . import markup, richtext
    if isinstance(source, (str, Path)):
        source = {0: (kind, source)}
    if not isinstance(source, dict):
        raise ValueError('请传入源码、Path 或按秒排列的序列')
    cues = {}
    for t, entry in source.items():
        if entry is None:
            cues[t] = Image.new('RGBA', size)
            continue
        if not isinstance(entry, tuple) or len(entry) != 2:
            raise ValueError('每个时间点应提供 (ID, 源码或 Path) 或 None')
        key, raw = entry
        path = None
        if isinstance(raw, Path):
            file = raw.resolve()
            if not file.is_relative_to(Path.cwd()) or file.suffix.lower() != '.' + kind:
                raise ValueError(f'请选择工程内的 .{kind} 文件')
            path = str(file.relative_to(Path.cwd()))
            raw = file.read_text(encoding='utf-8')
        if layout or (layout is None and path):
            render = partial(markup.draw, size=size, padding=padding, kind=kind, source_path=path)
        else:
            render = partial(richtext.html_text, size=size, padding=padding)
        cues[t] = Text(key, raw, render, language=kind, path=path)
    if not any(isinstance(cue, Text) for cue in cues.values()):
        raise ValueError('图层至少需要一段源码')
    item = layer(id, name, cues, **properties)
    item.markup = kind
    return item


class Slider:
    """Numeric field of a reusable Python motion component."""
    def __init__(self, label, *, default, min, max, step=1):
        if not math.isfinite(step) or step <= 0 or min >= max:
            raise ValueError('滑块范围或步长无效')
        self.spec = dict(kind='slider', label=label, default=default, min=min, max=max, step=step)

    def __set_name__(self, owner, name):
        self.spec['id'] = name
        validate(self.spec, self.spec['default'])

    def __get__(self, instance, owner):
        if instance is None:
            return self
        return instance.__dict__.get(self.spec['id'], self.spec['default'])

    def __set__(self, instance, value):
        instance.__dict__[self.spec['id']] = validate(self.spec, value)


class Motion:
    """Override __call__(local_seconds) to compute pose offsets."""
    def __init__(self, **values):
        keys = {s['id'] for s in self.fields()}
        if not values.keys() <= keys:
            raise ValueError('未知动画属性')
        for key, value in values.items():
            setattr(self, key, value)

    def fields(self):
        return [dict(field.spec, default=getattr(self, key))
                for key in dir(type(self))
                if isinstance(field := getattr(type(self), key), Slider)]
