"""Project coordinates, disposable preview and delivery are independent policies."""
from dataclasses import asdict, dataclass
import json
import os
from pathlib import Path
import re
from tempfile import NamedTemporaryFile


@dataclass(frozen=True)
class Canvas:
    width: int = 1920
    height: int = 1080
    fps: float = 30
    background: str = '#000000'

    def __post_init__(self):
        if any(type(n) is not int or not 1 <= n <= 16384 for n in self.size):
            raise ValueError('画布宽高须为 1 到 16384 的整数')
        if type(self.fps) not in (int, float) or not 0 < self.fps <= 240:
            raise ValueError('帧率须大于 0 且不超过 240')
        if not isinstance(self.background, str) or not re.fullmatch('#[a-fA-F0-9]{6}', self.background):
            raise ValueError('背景颜色须为 #RRGGBB')

    @classmethod
    def landscape(cls, **options):
        return cls(**options)

    @classmethod
    def portrait(cls, **options):
        return cls(1080, 1920, **options)

    @classmethod
    def square(cls, **options):
        return cls(1080, 1080, **options)

    @property
    def size(self):
        return self.width, self.height

    def point(self, x, y):
        return round(x*self.width), round(y*self.height)

    @property
    def center(self):
        return self.point(.5, .5)

    def fit(self, source):
        """Fit the full base frame before compositing project-coordinate layers."""
        if getattr(source, 'fps', None) != self.fps:
            source = source.with_fps(self.fps)
        if tuple(source.size) == self.size and source.mask is None:
            return source
        from moviepy import CompositeVideoClip
        from PIL.ImageColor import getrgb
        scale = min(self.width/source.w, self.height/source.h)
        fitted = source.without_audio().resized(tuple(max(1, round(n*scale)) for n in source.size))
        clip = CompositeVideoClip([fitted.with_position('center')], size=self.size,
                                  bg_color=getrgb(self.background))
        # Canvas fitting is visual only. Keep the original sample clock and
        # channel shape (MoviePy composition can broadcast mono to N x N).
        clip.audio = source.audio

        def close():
            clip.audio = None
            CompositeVideoClip.close(clip)
            source.close()
        clip.close = close
        return clip


@dataclass(frozen=True)
class Settings:
    canvas: Canvas = Canvas()
    preview_height: int = 540
    preset: str = 'delivery'
    crf: int = 18

    def __post_init__(self):
        if type(self.preview_height) is not int or self.preview_height not in (360, 540, 720, 1080):
            raise ValueError('预览高度须为 360、540、720 或 1080')
        if self.preset not in ('delivery', 'review', 'lossless'):
            raise ValueError('未知导出预设')
        if type(self.crf) is not int or not 0 <= self.crf <= 51:
            raise ValueError('CRF 须为 0 到 51 的整数')

    def values(self):
        return dict(**asdict(self.canvas), preview_height=self.preview_height,
                    preset=self.preset, crf=self.crf)

    def updated(self, changes):
        if not isinstance(changes, dict) or changes.keys() - self.values().keys():
            raise ValueError('未知工程设置')
        values = self.values() | changes
        canvas = Canvas(**{k: values.pop(k) for k in asdict(self.canvas)})
        return Settings(canvas, **values)


def preference_path():
    return Path(os.environ.get('XDG_CONFIG_HOME') or Path.home()/'.config')/'cutrepo'/'defaults.json'


def new_settings():
    path = preference_path()
    return Settings().updated(json.loads(path.read_text())) if path.exists() else Settings()


def save_defaults(settings):
    path = preference_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    with NamedTemporaryFile(mode='w', dir=path.parent, delete=False) as tmp:
        json.dump(settings.values(), tmp, indent=2)
    os.replace(tmp.name, path)
