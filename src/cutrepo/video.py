"""Silent, frame-addressable overlay video. Sample the same RGBA frames for both outputs."""
from dataclasses import dataclass
from itertools import islice
from pathlib import Path
from typing import Callable

from PIL import Image

from .media import MediaSource, with_handles


def write_sheets(dest, index, grid, frames):
    """Group consecutive preview tiles without retaining the whole animation."""
    tiles = iter(frames)
    for number, first in enumerate(tiles):
        sheet = first
        if grid > 1:
            w, h = first.size
            # Hover previews infer tile size from the grid, even on the last page.
            sheet = Image.new('RGBA', (w*grid, h*grid))
            sheet.paste(first, (0, 0))
            for offset, tile in enumerate(islice(tiles, grid**2-1), 1):
                sheet.paste(tile, (offset % grid * w, offset // grid * h))
        sheet.save(dest.with_suffix(f'.{index}.{number}.webp'), lossless=True, method=1)


@dataclass(frozen=True)
class Video:
    path: str | Path | MediaSource
    in_point: float
    process: Callable | None
    crop: tuple | None = None
    size: tuple | None = None
    handles: tuple = (0, 0)


def green_screen(frame, *, threshold=22, softness=100, spill=1.0):
    """Key green-dominant pixels of an RGB frame. Adjustments use 8-bit channel units."""
    import numpy as np
    if not (0 <= threshold < 255 and 0 < softness <= 255 and 0 <= spill <= 1):
        raise ValueError('请检查绿幕阈值、软边和去溢色强度')
    rgb = np.asarray(frame, dtype=np.float32)
    limit = np.maximum(rgb[:, :, 0], rgb[:, :, 2])
    excess = rgb[:, :, 1] - limit
    alpha = np.clip((threshold + softness - excess) / softness, 0, 1)
    alpha = alpha * alpha * (3 - 2 * alpha)
    rgba = np.empty((*frame.shape[:2], 4), dtype=np.uint8)
    rgba[:, :, :3] = rgb
    rgba[:, :, 1] = rgb[:, :, 1] - spill * np.maximum(excess, 0)
    rgba[:, :, 3] = np.rint(alpha * 255)
    return rgba


class VideoSource:
    def __init__(self, spec, root, fps, duration):
        self.source = spec.path if isinstance(spec.path, MediaSource) else MediaSource(root / spec.path)
        self.spec, self.fps = spec, fps
        with self.open() as reader:
            self.size = reader.size
            first = round(spec.in_point * fps)
            stop = reader.frames if duration is None else first + duration
            reader.validate(first, stop)
            self.first, self.stop = first, stop
            window = with_handles(first, stop, reader.frames, fps, spec.handles)
        ratio = min(1, 512 / max(self.size))
        w, h = (max(1, round(side*ratio)) for side in self.size)
        self.meta = dict(**window, width=w, height=h, grid=4)

    def open(self):
        return self.source.reader(self.fps, crop=self.spec.crop, size=self.spec.size)

    def frame(self, reader, index):
        import numpy as np
        rgb = reader.frame(index)
        pixels = self.spec.process(rgb.copy()) if self.spec.process is not None else rgb
        if isinstance(pixels, np.ndarray) and pixels.dtype == np.uint8:
            pixels = Image.fromarray(pixels)
        if not isinstance(pixels, Image.Image) or pixels.size != self.size:
            raise ValueError('视频处理函数应返回同尺寸的 RGB 或 RGBA 图像')
        return pixels.convert('RGBA')

    def assets(self, dest, index, cache=None):
        if cache is None:
            return self._encode(dest, index)
        from .incremental import fingerprint, signature
        process = self.spec.process
        if process is None:
            effect = 'rgb'
        elif process is green_screen:
            effect = 'green_screen'
        else:
            effect = signature(process)
            if effect is not None:
                effect = (effect, cache.controls)
        key = None if effect is None else (fingerprint(self.source.path), self.fps,
                                           self.spec.crop, self.size, self.meta, effect)
        count = self.meta['stop'] - self.meta['first']
        stride = self.meta['grid'] ** 2
        paths = [dest.with_suffix(f'.{index}.png')]
        paths.extend(dest.with_suffix(f'.{index}.{n}.webp') for n in range((count+stride-1)//stride))
        cache.files('video', key, paths, lambda: self._encode(dest, index))

    def _encode(self, dest, index):
        # Small lossless sheets allow deterministic seeks and avoid a second playback clock.
        meta = self.meta
        w, h, grid = meta['width'], meta['height'], meta['grid']
        count = meta['stop'] - meta['first']
        def tiles(reader):
            for i in range(count):
                frame = self.frame(reader, meta['first']+i)
                tile = frame.resize((w,h), Image.Resampling.LANCZOS)
                if i == count//2:
                    tile.save(dest.with_suffix(f'.{index}.png'))
                yield tile

        with self.open() as reader:
            write_sheets(dest, index, grid, tiles(reader))
