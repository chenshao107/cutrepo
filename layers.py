"""Editable image layers. Python owns defaults, the editor stores sparse overrides."""
from copy import copy, deepcopy
import json
import math
import uuid
from io import BytesIO

from PIL import Image

import scene
import ui

STICKERS = scene.ROOT / "stickers"
# Coordinates are in full resolution pixels. Time is in native anchor frames.
FIELDS = {"x", "y", "scale", "rotation", "opacity", "visible", "locked", "z", "start", "end"}
OFFSETS = {"x", "y", "rotation"}


def validate(values):
    if not isinstance(values, dict) or values.keys() - {"params"} != FIELDS:
        raise ValueError("图层属性不完整")
    for key, value in values.items():
        if key == "params":
            ok = isinstance(value, dict)
        elif key in ("visible", "locked"):
            ok = type(value) is bool
        elif key in ("start", "end", "z"):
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
        if key == "params":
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
        if key == "params":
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


class Layer:
    def __init__(self, id, name, source, *, start=0, end=None, anchor="source",
                 position=None, scale=1, rotation=0, opacity=1, z=0, visible=True, locked=False,
                 motion=None):
        if anchor not in ("source", "output"):
            raise ValueError("anchor 必须为 source 或 output")
        self.id, self.name, self.anchor = id, name, anchor
        self.source = source
        self.position = position
        self.motion = motion
        self.start, self.end = start, end
        self.style = dict(scale=scale, rotation=rotation, opacity=opacity, z=z,
                          visible=visible, locked=locked)

    def prepare(self, edit, size, index):
        if isinstance(self.source, Image.Image):
            self.image = self.source.convert("RGBA")
        else:
            with Image.open(scene.ROOT / self.source) as image:
                self.image = image.convert("RGBA")
        x, y = self.position if self.position is not None else (size[0]/2, size[1]/2)
        limit = edit.frames if self.anchor == "source" else edit.length
        start = round(self.start * edit.fps)
        end = round(self.end * edit.fps) if self.end is not None else max(start+1, limit)
        defaults = validate(dict(self.style, x=x, y=y, start=start, end=end))
        component = None
        if isinstance(self.motion, ui.Motion):
            fields = self.motion.fields()
            component = dict(name=type(self.motion).__name__, fields=fields)
            defaults["params"] = {s["id"]: s["default"] for s in fields}
        return dict(id=self.id, name=self.name, anchor=self.anchor, defaults=defaults,
                    animated=self.motion is not None, component=component,
                    index=index, width=self.image.width, height=self.image.height)


def sample(motion, params, count, fps):
    """Run a fresh component per instance. Shared by browser and final render."""
    if isinstance(motion, ui.Motion):
        motion = deepcopy(motion)
        for key, value in ui.validate_all(motion.fields(), params).items():
            setattr(motion, key, value)
    return [motion_sample(motion, i/fps) for i in range(count)]


def import_png(raw, name, anchor, start, meta):
    from timeline import Timeline
    edit = Timeline(**meta["timeline"])
    if anchor not in ("source", "output") or not isinstance(name, str):
        raise ValueError("无效图片属性")
    limit = edit.frames if anchor == "source" else edit.length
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
    STICKERS.mkdir(exist_ok=True)
    rgba.save(STICKERS / (key + ".png"))
    return dict(id=key, name=name.strip()[:64] or "贴图", anchor=anchor, imported=True,
                width=rgba.width, height=rgba.height, defaults=defaults)


class Stack:
    def __init__(self, layers, edit, size):
        self.edit = edit
        self.items = list(layers)
        self.meta = [layer.prepare(edit, size, i) for i, layer in enumerate(layers)]

    def assets(self, dest):
        samples = {}
        for i, (layer, info) in enumerate(zip(self.items, self.meta)):
            layer.image.save(dest.with_suffix(f".{i}.png"))
            if layer.motion is not None:
                v = info["defaults"]
                samples[layer.id] = sample(layer.motion, v.get("params"), v["end"]-v["start"], self.edit.fps)
        if samples:
            dest.with_suffix(".motion.json").write_text(json.dumps(samples, separators=(",", ":")))

    def apply(self, clip, *, project):
        ordered = []
        for info in project.layers:
            v = project.values[info["id"]]
            if info.get("imported"):
                layer = Layer(info["id"], info["name"], None, anchor=info["anchor"])
                with Image.open(STICKERS / (info["prototype"] + ".png")) as image:
                    layer.image = image.convert("RGBA")
            else:
                layer = copy(self.items[info["index"]])
            if layer.motion is not None:
                d = info["defaults"]
                layer.samples = sample(layer.motion, v.get("params"), d["end"]-d["start"], self.edit.fps)
            ordered.append((layer, v))
        if not ordered:
            return clip
        ordered.sort(key=lambda pair: pair[1]["z"])

        def compose(get_frame, t):
            import numpy as np
            frame = get_frame(t)
            result = None
            out = math.floor(t * self.edit.fps + 1e-7)
            src = math.floor(self.edit.source_time(t) * self.edit.fps + 1e-7)
            for layer, values in ordered:
                pos = src if layer.anchor == "source" else out
                if values["visible"] and values["start"] <= pos < values["end"]:
                    if result is None:
                        result = Image.fromarray(np.asarray(frame, dtype=np.uint8)).convert("RGBA")
                    style = values
                    if layer.motion is not None:
                        idx = min(pos-values["start"], len(layer.samples)-1)
                        style = pose(values, layer.samples[idx])
                    composite(result, layer.image, style)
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
