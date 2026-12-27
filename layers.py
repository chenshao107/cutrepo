"""Editable image layers. Python owns defaults, the editor stores sparse overrides."""
import hashlib
import json
import math
import re
import uuid
from io import BytesIO
from pathlib import Path

from PIL import Image

FILE = Path(__file__).with_name("layers.json")
STICKERS = FILE.with_name("stickers")
CATALOG = STICKERS / "index.json"
# Coordinates are in full resolution pixels. Time is in native anchor frames.
FIELDS = {"x", "y", "scale", "rotation", "opacity", "visible", "locked", "z", "start", "end"}
OFFSETS = {"x", "y", "rotation"}


def read(path=FILE):
    raw = path.read_bytes() if path.exists() else b'{}'
    changes = json.loads(raw)
    if not isinstance(changes, dict):
        raise ValueError("layers.json 必须是按图层 ID 索引的对象")
    catalog = CATALOG.read_bytes() if CATALOG.exists() else b'[]'
    return changes, hashlib.sha256(raw + b'\0' + catalog).hexdigest()


def validate(values):
    if not isinstance(values, dict) or values.keys() != FIELDS:
        raise ValueError("图层属性不完整")
    for key, value in values.items():
        if key in ("visible", "locked"):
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
        if value != base:
            if key in OFFSETS:
                value -= base
            elif key == "scale":
                value /= base
            result[key] = value
    return result


def resolve(defaults, patch):
    if not isinstance(patch, dict) or not patch.keys() <= FIELDS:
        raise ValueError("不支持的图层调整")
    result = defaults.copy()
    for key, value in patch.items():
        if key in OFFSETS or key == "scale":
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
            with Image.open(FILE.parent / self.source) as image:
                self.image = image.convert("RGBA")
        x, y = self.position if self.position is not None else (size[0]/2, size[1]/2)
        limit = edit.frames if self.anchor == "source" else edit.length
        start = round(self.start * edit.fps)
        end = round(self.end * edit.fps) if self.end is not None else max(start+1, limit)
        defaults = validate(dict(self.style, x=x, y=y, start=start, end=end))
        # Both compositors use identical samples. Stretching the end holds the last pose.
        self.samples = ([motion_sample(self.motion, i/edit.fps) for i in range(end-start)]
                        if self.motion is not None else [])
        return dict(id=self.id, name=self.name, anchor=self.anchor, defaults=defaults,
                    animated=bool(self.samples),
                    index=index, width=self.image.width, height=self.image.height)


def imported():
    if not CATALOG.exists():
        return []
    entries = json.loads(CATALOG.read_text())
    if not isinstance(entries, list):
        raise ValueError("图层清单需要列表")
    for item in entries:
        if not re.fullmatch(r"png_[0-9a-f]{32}", item["id"]):
            raise ValueError("导入图层 ID 无效")
        if not (STICKERS / (item["id"] + ".png")).is_file():
            raise ValueError("缺少图层图片 " + item["id"])
        validate(item["defaults"])
    return entries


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
    z = max((item["defaults"]["z"] for item in meta["layers"]), default=0) + 1
    defaults = validate(dict(x=w/2, y=h/2, rotation=0, scale=scale, z=z,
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

    def include_imports(self):
        for item in imported():
            layer = Layer(item["id"], item["name"], STICKERS / (item["id"] + ".png"),
                          anchor=item["anchor"])
            with Image.open(layer.source) as image:
                layer.image = image.convert("RGBA")
            self.items.append(layer)
            self.meta.append(item)

    def assets(self, dest):
        samples = {layer.id: layer.samples for layer in self.items if layer.motion}
        if samples:
            dest.with_suffix(".motion.json").write_text(json.dumps(samples, separators=(",", ":")))
        for i, layer in enumerate(self.items):
            layer.image.save(dest.with_suffix(f".{i}.png"))

    def apply(self, clip, changes):
        if not self.items:
            return clip
        ordered = [(layer, resolve(info["defaults"], changes.get(layer.id, {})))
                   for layer, info in zip(self.items, self.meta)]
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
