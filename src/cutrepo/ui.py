"""Project-declared controls. Read control.value at frame time for live updates."""
from contextlib import contextmanager
import math
import re

from . import locations, scene
from .documents import Document, SourceCue, SourceSequence, validate_source


# Active only in the isolated interpreter for a named delivery.
edition: str | None = None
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
_control_revision = 0


_settings_patch = {}
_canvas_default = None


def canvas(default):
    """Resolve project overrides before module-level layer declarations."""
    global _canvas_default
    from .settings import Canvas, Settings
    if _canvas_default is not None or not isinstance(default, Canvas):
        raise ValueError('工程只能声明一个 Canvas')
    _canvas_default = default
    return Settings(default).updated(_settings_patch).canvas


def bind(parameters, settings=None):
    """Bind declarations and already loaded controls to one scene snapshot."""
    global _values, _settings_patch, _canvas_default
    _settings_patch, _canvas_default = settings or {}, None
    _values = parameters.copy()
    update({s['id']: parameters.get(s['id'], s['default']) for s in describe()})


def validate(spec, value):
    kind = spec['kind']
    if kind == 'source':
        return validate_source(value, spec['language'])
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
    global _control_revision
    for key, value in validate_all(describe(), values).items():
        if _controls[key].value != value:
            _control_revision += 1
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
sounds = []
object_groups = {}
_active_group = None


@contextmanager
def group_object(id, name, *, volume=1, muted=False):
    """Group editable tracks without changing their rendering order or clocks."""
    global _active_group
    _check_track(id, name)
    if _active_group is not None:
        raise ValueError('暂不支持嵌套编组')
    _object_ids.add(id)
    _active_group = id
    start, sound = len(layers), len(sounds)
    try:
        yield
        members = [item.id for item in layers[start:] + sounds[sound:]]
        if not members:
            raise ValueError('空编组')
        object_groups[id] = dict(name=name, members=members, volume=volume, muted=muted)
    finally:
        _active_group = None


def source(key, label, default, *, language='text'):
    """Expose editable source data. Project code interprets the value at render time."""
    return Control('source', key, label, default, language=language)


# Compatibility for projects with mixed images and editable single-line subtitles.
Text = SourceCue


def validate_text(value, language=None):
    return validate_source(value, language)


def _check_track(id, name):
    if not isinstance(id, str) or not id.strip() or id in _object_ids:
        raise ValueError(f"轨道 ID 为空或重复: {id}")
    if not isinstance(name, str) or not name.strip():
        raise ValueError("轨道名不能为空")


def audio(id, name, source, *, start=0, end=None, in_point=0, handles=(0, 0), anchor='output',
          volume=1, muted=False, fade_in=0, fade_out=0, locked=False):
    """Declare a sound from a local media file. Times in seconds, gain is linear."""
    from pathlib import Path
    from .audio import Sound
    from .media import MediaSource
    _check_track(id, name)
    settings = dict(volume=volume, muted=muted, fade_in=fade_in, fade_out=fade_out, locked=locked)
    path = source if isinstance(source, MediaSource) else Path(source)
    item = Sound(id, name, path, anchor, start, end, in_point, settings, locations.caller(), handles)
    _object_ids.add(id)
    sounds.append(item)
    return item


def layer(id, name, source, **properties):
    """Declare a still or a mapping of local seconds to same-size PIL images or factories."""
    from .layers import Layer
    _check_track(id, name)
    item = Layer(id, name, source, **properties)
    _object_ids.add(id)
    layers.append(item)
    return item


def video(id, name, source, *, in_point=0, crop=None, size=None, handles=(0, 0),
          process=None, **properties):
    """Declare a silent overlay. Time arguments are seconds. process(RGB) may return RGBA."""
    from .video import Video
    return layer(id, name, Video(source, in_point, process, crop, size, handles), **properties)


def source_layer(id, name, source, *, render, size, language='text', key='main',
                 hint='', depends_on=(), cache=True, **properties):
    """Declare a static or timed source layer. render(Document) returns a Pillow image."""
    sequence = SourceSequence(source, render=render, size=size, language=language, key=key,
                              hint=hint, depends_on=depends_on, cache=cache,
                              controls=lambda: _control_revision)
    return layer(id, name, sequence, **properties)


def html(id, name, source, *, size, padding=0, layout=None, **properties):
    """HTML caption or fixed canvas. Path sources default to full document layout."""
    from . import markup, richtext
    from .incremental import preview_cache
    # Bind at declaration time, just like custom renderers.
    caption = richtext.html_text

    @preview_cache(params=(padding, layout))
    def render(doc):
        if layout or (layout is None and doc.path):
            return markup.draw(doc.text, size=doc.size, kind='html', source_path=doc.path, padding=padding)
        return caption(doc.text, size=doc.size, padding=padding)

    return source_layer(id, name, source, render=render, size=size, language='html',
                        key='html', **properties)


def svg(id, name, source, *, size, padding=0, **properties):
    """One static SVG document or a sequence of (key, SVG) cues."""
    from . import markup
    from .incremental import preview_cache

    @preview_cache(params=padding)
    def render(doc):
        return markup.draw(doc.text, size=doc.size, kind='svg', source_path=doc.path, padding=padding)

    return source_layer(id, name, source, render=render, size=size, language='svg',
                        key='svg', **properties)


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
