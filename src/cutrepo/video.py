"""Silent, frame-addressable overlay video. Sample the same RGBA frames for both outputs."""
from dataclasses import dataclass
from itertools import islice
from pathlib import Path
from typing import Callable

from PIL import Image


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
    path: str | Path
    in_point: float
    process: Callable | None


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
        from moviepy.video.io.ffmpeg_reader import ffmpeg_parse_infos
        self.path = root / spec.path
        self.process = spec.process
        self.fps = fps
        data = ffmpeg_parse_infos(str(self.path))
        self.size = tuple(data['video_size'])
        frames = round(data['video_duration'] * fps)
        first = round(spec.in_point * fps)
        stop = frames if duration is None else first + duration
        if not 0 <= first < stop <= frames:
            raise ValueError(f'{spec.path} 素材可用帧 [0, {frames})，请求 [{first}, {stop})')
        ratio = min(1, 512 / max(self.size))
        w, h = (max(1, round(side*ratio)) for side in self.size)
        self.meta = dict(first=first, stop=stop, width=w, height=h, grid=4)

    def open(self):
        from moviepy import VideoFileClip
        return VideoFileClip(str(self.path), audio=False)

    def frame(self, reader, index):
        import numpy as np
        rgb = reader.get_frame(index / self.fps)
        pixels = self.process(rgb) if self.process is not None else rgb
        if isinstance(pixels, np.ndarray) and pixels.dtype == np.uint8:
            pixels = Image.fromarray(pixels)
        if not isinstance(pixels, Image.Image) or pixels.size != self.size:
            raise ValueError('视频处理函数应返回同尺寸的 RGB 或 RGBA 图像')
        return pixels.convert('RGBA')

    def assets(self, dest, index):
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
