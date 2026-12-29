"""Editable still and video layers. Python owns defaults, the editor stores sparse overrides."""
from bisect import bisect_right
from contextlib import ExitStack, nullcontext
from copy import copy, deepcopy
import json
import math
import uuid
from io import BytesIO

from PIL import Image

from . import locations, ui
from .timeline import anchor_data
from .video import Video, VideoSource, write_sheets
from .documents import SourceCue, SourceSequence, track_file

# Coordinates are in full resolution pixels. Time is in native anchor frames.
FIELDS = {"x", "y", "scale", "rotation", "opacity", "visible", "locked", "z", "start", "end"}
OFFSETS = {"x", "y", "rotation"}


def validate(values):
    if not isinstance(values, dict) or values.keys() - {"params", "in_point", "sources"} != FIELDS:
        raise ValueError("图层属性不完整")
    for key, value in values.items():
        if key in ("params", "sources"):
            ok = isinstance(value, dict)
        elif key in ("visible", "locked"):
            ok = type(value) is bool
        elif key in ("start", "end", "z", "in_point"):
            ok = type(value) is int and abs(value) < 2**40
        else:
            ok = type(value) in (int, float) and abs(value) <= 1e8
        if not ok:
            raise ValueError(f"图层属性 {key} 无效")
    if not (0 <= values["start"] < values["end"] and 0 < values["scale"] <= 100
            and 0 <= values["opacity"] <= 1):
        raise ValueError("请检查图层起止帧、缩放和透明度")
    return values


def overrides(defaults, values):
    validate(values)
    result = {}
    for key, value in values.items():
        base = defaults[key]
        if key in ("params", "sources"):
            value = {k: v for k, v in value.items() if v != base[k]}
            if value:
                result[key] = value
        elif value != base:
            if key in OFFSETS:
                value -= base
            elif key == "scale":
                value /= base
            result[key] = value
    return result


def resolve(defaults, patch):
    if not isinstance(patch, dict) or not patch.keys() <= defaults.keys():
        raise ValueError("不支持的图层调整")
    result = defaults.copy()
    for key, value in patch.items():
        if key in ("params", "sources"):
            if not isinstance(value, dict):
                raise ValueError("图层组件属性无效")
            value = {**defaults[key], **value}
        elif key in OFFSETS or key == "scale":
            if type(value) not in (int, float):
                raise ValueError(f"图层变化量 {key} 无效")
            value = defaults[key] * value if key == "scale" else defaults[key] + value
        result[key] = value
    return validate(result)


def motion_sample(motion, t):
    """Motion offsets are additive, with multiplicative scale and opacity."""
    fields = dict(dx=0, dy=0, scale=1, rotation=0, opacity=1)
    result = motion(t)
    if not isinstance(result, dict) or not result.keys() <= fields.keys():
        raise ValueError("motion(t) 应返回 dx、dy、scale、rotation、opacity 的子集")
    fields.update(result)
    if (not all(isinstance(x, (float, int)) and math.isfinite(x) for x in fields.values())
            or not 0 < fields["scale"] <= 100 or not 0 <= fields["opacity"] <= 1):
        raise ValueError("图层动画参数无效")
    return [float(x) for x in fields.values()]


def pose(values, sample):
    dx, dy, scale, rotation, opacity = sample
    return dict(values, x=values["x"]+dx, y=values["y"]+dy,
                scale=values["scale"]*scale, rotation=values["rotation"]+rotation,
                opacity=values["opacity"]*opacity)


class ImageSequence:
    """Hold each still until the next cue. Preview cost depends on cues, not fps."""
    def __init__(self, source, fps, duration):
        self.sequence = sequence = source if isinstance(source, SourceSequence) else None
        if sequence:
            source = sequence.cues
        if not source or any(type(t) not in (float, int) or not math.isfinite(t) or t < 0
                             for t in source):
            raise ValueError("图像序列的时间须为非负秒数")
        times = sorted(source)
        self.images = [source[t] for t in times]
        self.sources = {}
        fields = {}
        for i, line in enumerate(self.images):
            if isinstance(line, SourceCue):
                if line.key in self.sources:
                    raise ValueError(f"重复源码 ID {line.key}")
                self.sources[line.key] = line.default
                fields[str(i)] = line.describe()
        cues = [round(t * fps) for t in times]
        if cues[0] != 0 or cues[-1] >= duration or len(set(cues)) != len(cues):
            raise ValueError("图像序列须从第 0 帧开始，换图帧不能重复或超出图层")
        self.size = sequence.size if sequence else None
        if sequence:
            gaps = [i for i, value in enumerate(self.images) if value is None]
            if gaps:
                blank = Image.new('RGBA', self.size)
                for i in gaps:
                    self.images[i] = blank
        else:
            self.size = self.image(0).size
        for i, image in enumerate(self.images[1:], 1):
            if not callable(image) and not isinstance(image, SourceCue):
                self.image(i)
        # Batch fast animations, keeping editable cues independent and sheets
        # at most 2048 px on either axis. The source cue times stay unchanged.
        grid = 1
        if not sequence and not fields and len(cues) >= 8 and cues[-1] <= len(cues)*fps/6:
            grid = max(1, min(4, 2048 // max(self.size)))
        self.meta = dict(first=0, stop=duration, cues=cues, grid=grid,
                         width=self.size[0], height=self.size[1],
                         live=bool(fields) or any(callable(im) for im in self.images))
        if fields:
            self.meta["fields"] = fields
        if sequence:
            self.meta.update(language=sequence.language, gaps=gaps, still=len(cues) == 1)

    def image(self, i, sources=None):
        image = self.images[i]
        if isinstance(image, SourceCue):
            image = image.render((sources if sources is not None else self.sources)[image.key])
        elif callable(image):
            image = image()
        if not isinstance(image, Image.Image) or (self.size and image.size != self.size):
            raise ValueError("图像序列的每一项须提供相同尺寸的 Pillow 图像")
        return image

    def open(self, sources=None):
        return nullcontext(sources)

    def frame(self, reader, index):
        image = self.image(bisect_right(self.meta["cues"], index) - 1, reader)
        # The compositor only reads the source. Avoid a full canvas copy per frame.
        return image if image.mode == "RGBA" else image.convert("RGBA")

    def assets(self, dest, index, cache=None):
        from .incremental import signature
        # Batch frame factories only when every frame has declared dependencies.
        if cache and self.sequence is None and all(callable(i) for i in self.images):
            keys = [signature(i) for i in self.images]
            if all(k is not None for k in keys):
                step = self.meta['grid']**2
                paths = [dest.with_suffix(f'.{index}.png')]
                paths.extend(dest.with_suffix(f'.{index}.{i//step}.webp')
                             for i in range(0, len(keys), step))
                return cache.files('sequence', (keys, self.meta, cache.controls), paths,
                                   lambda: self._encode(dest, index, cache))
        self._encode(dest, index, cache)

    def _encode(self, dest, index, cache):
        from .incremental import fingerprint, signature
        sequence = self.sequence
        renderer = None
        if cache and sequence and sequence.renderer:
            renderer = signature(sequence.renderer)
            if renderer is not None:
                deps = [fingerprint(p) for p in sequence.dependencies]
                renderer = (renderer, sequence.size, sequence.language, deps, cache.controls)

        def tile(i):
            cue = self.images[i]
            if renderer is None or not isinstance(cue, SourceCue):
                return self.image(i).convert("RGBA")
            key = (renderer, cue.key, cue.path, cue.default)
            return cache.image(key, lambda: self.image(i).convert("RGBA"))

        def tiles():
            nonlocal thumb
            for i in range(len(self.images)):
                im = tile(i)
                if thumb is None or (not thumb.getbbox() and im.getbbox()):
                    thumb = im
                yield im

        thumb = None
        write_sheets(dest, index, self.meta['grid'], tiles())
        thumb.thumbnail((160, 160))
        thumb.save(dest.with_suffix(f".{index}.png"))


class Layer:
    def __init__(self, id, name, source, *, start=0, end=None, anchor="source",
                 position=None, scale=1, rotation=0, opacity=1, z=0, visible=True, locked=False,
                 motion=None):
        anchor_data(anchor)
        self.id, self.name, self.anchor = id, name, anchor
        self.source = source
        self.definition = locations.caller()
        self.position = position
        self.motion = motion
        self.start, self.end = start, end
        self.style = dict(scale=scale, rotation=rotation, opacity=opacity, z=z,
                          visible=visible, locked=locked)

    def prepare(self, edit, size, index, root):
        x, y = self.position if self.position is not None else (size[0]/2, size[1]/2)
        limit = edit.length if self.anchor == "output" else edit.frames
        start = round(self.start * edit.fps)
        end = round(self.end * edit.fps) if self.end is not None else None
        defaults = dict(self.style, x=x, y=y, start=start)
        self.media = None
        if isinstance(self.source, Video):
            duration = end-start if end is not None else None
            self.media = VideoSource(self.source, root, edit.fps, duration)
        elif isinstance(self.source, (dict, SourceSequence)):
            stop = limit if end is None else end
            self.media = ImageSequence(self.source, edit.fps, stop - start)
            if self.media.sources:
                defaults["sources"] = self.media.sources
        if self.media:
            media = self.media.meta
            if isinstance(self.media, VideoSource):
                # The available handles include frames beyond the initial edit.
                defaults["in_point"] = self.media.first
                end = start + self.media.stop - self.media.first
            else:
                defaults["in_point"] = media["first"]
                end = start + media["stop"] - media["first"]
            if media.get("still"):
                media["stop"] = max(limit, media["stop"])
            width, height = self.media.size
        else:
            if isinstance(self.source, Image.Image):
                self.image = self.source.convert("RGBA")
            else:
                track_file(root / self.source)
                with Image.open(root / self.source) as image:
                    self.image = image.convert("RGBA")
            width, height = self.image.size
        defaults["end"] = end if end is not None else max(start+1, limit)
        validate(defaults)
        component = None
        if isinstance(self.motion, ui.Motion):
            fields = self.motion.fields()
            component = dict(name=type(self.motion).__name__, fields=fields)
            defaults["params"] = {s["id"]: s["default"] for s in fields}
        return dict(id=self.id, name=self.name, **anchor_data(self.anchor), defaults=defaults,
                    definition=self.definition, motionSource=locations.function(self.motion),
                    animated=self.motion is not None, component=component,
                    index=index, width=width, height=height,
                    media=self.media.meta if self.media else None)


def sample(motion, params, count, fps):
    """Run a fresh component per instance. Shared by browser and final render."""
    if isinstance(motion, ui.Motion):
        motion = deepcopy(motion)
        for key, value in ui.validate_all(motion.fields(), params).items():
            setattr(motion, key, value)
    return [motion_sample(motion, i/fps) for i in range(count)]


def import_png(raw, name, anchor, start, meta, directory):
    from .timeline import Timeline
    edit = Timeline(**meta["timeline"])
    clock = anchor_data(anchor)
    if not isinstance(name, str):
        raise ValueError("无效图片属性")
    limit = edit.length if anchor == "output" else edit.frames
    if clock['anchor'] == 'clip':
        limit = max((b - row[clock['clipId']] for row, (_, b) in zip(edit.bindings, edit.segments)
                     if clock['clipId'] in row), default=0)
    if type(start) is not int or not 0 <= start < limit:
        raise ValueError("入帧超出范围")
    # Decode and re-encode; never use the supplied filename as a path.
    with Image.open(BytesIO(raw), formats=["PNG"]) as image:
        if image.width*image.height > 16000000 or image.is_animated:
            raise ValueError("请使用 1600 万像素以内的静态 PNG")
        rgba = image.convert("RGBA")
    w,h = meta["canvas"]
    scale = min(1, w*.3/rgba.width, h*.3/rgba.height)
    key = "png_" + uuid.uuid4().hex
    defaults = validate(dict(x=w/2, y=h/2, rotation=0, scale=scale, z=0,
                             visible=True, locked=False, opacity=1, start=start,
                             end=min(limit, start+max(1, round(3*edit.fps)))))
    directory.mkdir(exist_ok=True)
    rgba.save(directory / (key + ".png"))
    return dict(id=key, name=name.strip()[:64] or "贴图", **clock, imported=True,
                width=rgba.width, height=rgba.height, defaults=defaults)


class Stack:
    def __init__(self, layers, edit, size, root):
        self.readers = ExitStack()
        self.edit = edit
        self.items = list(layers)
        self.meta = [layer.prepare(edit, size, i, root) for i, layer in enumerate(layers)]

    def close(self):
        self.readers.close()

    def assets(self, dest, cache=None):
        samples = {}
        for i, (layer, info) in enumerate(zip(self.items, self.meta)):
            if layer.media:
                layer.media.assets(dest, i, cache)
            else:
                layer.image.save(dest.with_suffix(f".{i}.png"))
            if layer.motion is not None:
                v = info["defaults"]
                samples[layer.id] = sample(layer.motion, v.get("params"), v["end"]-v["start"], self.edit.fps)
        if samples:
            dest.with_suffix(".motion.json").write_text(json.dumps(samples, separators=(",", ":")))

    def apply(self, clip, *, project):
        ordered = []
        for info in project.layers:
            if info.get("groupHidden"):
                continue
            v = project.values[info["id"]]
            if info.get("imported"):
                layer = Layer(info["id"], info["name"], None)
                with Image.open(project.store.stickers / (info["prototype"] + ".png")) as image:
                    layer.image = image.convert("RGBA")
            else:
                layer = copy(self.items[info["index"]])
                if layer.media and v["visible"]:
                    reader = layer.media.open(v["sources"]) if "sources" in v else layer.media.open()
                    layer.reader = self.readers.enter_context(reader)
            if layer.motion is not None:
                d = info["defaults"]
                layer.samples = sample(layer.motion, v.get("params"), d["end"]-d["start"], self.edit.fps)
            ordered.append((layer, v, info))
        if not ordered:
            return clip
        ordered.sort(key=lambda pair: pair[1]["z"])

        def compose(get_frame, t):
            import numpy as np
            frame = get_frame(t)
            result = None
            out = math.floor(t * self.edit.fps + 1e-7)
            edit = project.timeline
            i = bisect_right(edit.offsets, out) - 1
            src = edit.segments[i][0] + out - edit.offsets[i]
            lo, hi = edit.window(i)
            for layer, values, info in ordered:
                if info['anchor'] == 'source' and not lo <= src < hi:
                    continue
                base = edit.local_zero(i, info)
                if base is None:
                    continue
                pos = out if info["anchor"] == "output" else src - base
                if values["visible"] and values["start"] <= pos < values["end"]:
                    if result is None:
                        result = Image.fromarray(np.asarray(frame, dtype=np.uint8)).convert("RGBA")
                    style = values
                    if layer.motion is not None:
                        idx = min(pos-values["start"], len(layer.samples)-1)
                        style = pose(values, layer.samples[idx])
                    if "in_point" in values:
                        index = values["in_point"] + pos - values["start"]
                        image = layer.media.frame(layer.reader, index)
                    else:
                        image = layer.image
                    composite(result, image, style)
            return frame if result is None else np.asarray(result.convert("RGB"))
        return clip.transform(compose)


def composite(canvas, image, v):
    """Inverse-map only the visible rectangle. Positive angles turn clockwise."""
    theta = math.radians(v["rotation"])
    c, s = math.cos(theta), math.sin(theta)
    w, h = image.size
    x, y, k = v["x"], v["y"], v["scale"]
    rx = (abs(c)*w + abs(s)*h)*k/2
    ry = (abs(s)*w + abs(c)*h)*k/2
    l, t = max(0, math.floor(x-rx)), max(0, math.floor(y-ry))
    r, b = min(canvas.width, math.ceil(x+rx)), min(canvas.height, math.ceil(y+ry))
    if l >= r or t >= b or not v["opacity"]:
        return
    c, s = c/k, s/k
    tile = image.transform((r-l, b-t), Image.Transform.AFFINE,
                           (c, s, w/2+c*(l-x)+s*(t-y), -s, c, h/2-s*(l-x)+c*(t-y)),
                           Image.Resampling.BICUBIC)
    if v["opacity"] != 1:
        tile.putalpha(tile.getchannel("A").point(lambda a: a*v["opacity"]))
    canvas.alpha_composite(tile, (l, t))
