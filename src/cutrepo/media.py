"""Read-only local footage. All positions are measured on the project frame clock."""
from contextlib import AbstractContextManager
from dataclasses import dataclass
from functools import cached_property
import math
from pathlib import Path
import subprocess

from . import documents


def with_handles(first, stop, frames, fps, handles):
    """Bound optional preview handles by the available source, not the cut."""
    if (not isinstance(handles, (tuple, list)) or len(handles) != 2 or
            any(type(v) not in (int, float) or not math.isfinite(v) or v < 0 for v in handles)):
        raise ValueError('handles 应为前后预留的非负秒数')
    before, after = (round(t*fps) for t in handles)
    return dict(first=max(0, first-before), stop=min(frames, stop+after))


def _pixels(values, count):
    if (not isinstance(values, (tuple, list)) or len(values) != count or
            any(type(n) is not int or n < 0 for n in values) or min(values[-2:]) == 0):
        raise ValueError('裁切和尺寸请使用整数像素，宽高必须为正')
    return tuple(values)


@dataclass(frozen=True)
class MediaSource:
    """A file reference declared by trusted Python. Each view has its own cursor."""
    path: Path

    def __init__(self, path):
        object.__setattr__(self, 'path', Path(path).expanduser().absolute())

    def __fspath__(self):
        return str(self.path)

    @cached_property
    def info(self):
        from moviepy.video.io.ffmpeg_reader import ffmpeg_parse_infos
        documents.track_file(self.path)
        if not self.path.is_file():
            raise FileNotFoundError(self.path)
        return ffmpeg_parse_infos(str(self.path))

    def reader(self, fps, *, crop=None, size=None):
        """Crop (left, top, width, height) in source pixels, then resize."""
        return _Reader(self, fps, crop, size)

    def clip(self, start=0, end=None, *, fps, crop=None, size=None, audio=True):
        """A lazy MoviePy clip. start/end are seconds, rounded to project frames."""
        from moviepy import VideoClip
        reader = self.reader(fps, crop=crop, size=size)
        for value in (start, end) if end is not None else (start,):
            if type(value) not in (int, float) or not math.isfinite(value) or value < 0:
                raise ValueError('素材区间请使用非负秒数')
        first = round(start * fps)
        stop = reader.frames if end is None else round(end * fps)
        reader.validate(first, stop)
        duration = (stop-first) / fps
        if duration * fps < stop-first:
            duration = math.nextafter(duration, math.inf)
        # Defer even the first decode until a frame is actually requested.
        clip = VideoClip(duration=duration)
        clip.size, clip.fps = reader.size, fps
        clip.frame_function = lambda t: reader.frame(first + math.floor(t*fps + 1e-7))
        clip.close = reader.close
        if audio and self.info.get('audio_found'):
            clip.audio = _soundtrack(self.path, first / fps, duration)
        clip._cutrepo_media = (clip.frame_function, getattr(clip.audio, 'frame_function', None),
                               self.path, (first, stop, fps, crop, size, audio))
        clip._cutrepo_frames = reader.frames
        clip._cutrepo_h264 = (self.path.suffix.lower() == '.mp4'
                               and self.info.get('video_codec_name') == 'h264')
        clip._cutrepo_views = {'clip_0': (clip.frame_function, clip.audio)}
        return clip


def _soundtrack(path, start, duration):
    import numpy as np
    from moviepy import AudioClip
    from . import audio
    read = audio.decoder()

    def samples(t):
        # A half-sample tie must round the same way after a copy or a seek.
        pos = np.floor((np.atleast_1d(t) + start) * audio.RATE + .5 + 1e-7).astype(np.int64)
        pcm = audio.read_samples(read, path, pos)
        return pcm[0] if np.ndim(t) == 0 else pcm

    track = AudioClip(duration=duration, fps=audio.RATE)
    track.nchannels = 2
    track.frame_function = samples
    return track


class _Reader(AbstractContextManager):
    """Stream contiguous frames from FFmpeg, reopening on cuts and backwards seeks."""
    def __init__(self, source, fps, crop, size):
        if type(fps) not in (float, int) or not math.isfinite(fps) or fps <= 0:
            raise ValueError('素材帧率必须为正')
        self.path, self.fps = source.path, fps
        info = source.info
        if not info.get('video_found') or not info.get('video_duration'):
            raise ValueError(f'{self.path} 没有可用画面')
        self.frames = round(info['video_duration'] * fps)
        width, height = info['video_size']
        filters = []
        if crop is not None:
            x, y, w, h = _pixels(crop, 4)
            if x + w > width or y + h > height:
                raise ValueError(f'裁切超出原画 {width}×{height}')
            filters.append(f'crop={w}:{h}:{x}:{y}:exact=1')
            width, height = w, h
        if size is not None:
            width, height = _pixels(size, 2)
        # Some live recordings change dimensions mid-stream. Keep raw frame strides fixed.
        filters.append(f'scale={width}:{height}:flags=lanczos')
        self.size = width, height
        self.filters = ','.join(filters)
        self.pipe = self.index = self.image = None

    def validate(self, first, stop):
        if not 0 <= first < stop <= self.frames:
            raise ValueError(f'{self.path} 素材可用帧 [0, {self.frames})，请求 [{first}, {stop})')

    def close(self):
        if self.pipe is not None:
            self.pipe.kill()
            self.pipe.stdout.close()
            self.pipe.wait()
            self.pipe = self.index = self.image = None

    def __exit__(self, *exc):
        self.close()

    def frame(self, index):
        import numpy as np
        from moviepy.config import FFMPEG_BINARY
        if type(index) is not int:
            raise ValueError('素材帧号必须为整数')
        self.validate(index, index+1)
        if self.pipe is None or not 0 <= index-self.index <= 4:
            self.close()
            # Decode a little before a cut so upsampling can reuse the previous
            # frame instead of showing the next frame early on a random seek.
            seek = max(0, index - math.ceil(self.fps / 2))
            # Drop the pre-roll timestamps too. Otherwise the rawvideo muxer
            # can pad the gap by repeating the first image after every cut.
            vf = (f'fps={self.fps}:start_time=0,trim=start_frame={index-seek},'
                  f'setpts=PTS-STARTPTS,{self.filters}')
            cmd = [FFMPEG_BINARY, '-nostdin', '-v', 'error', '-threads', '3',
                   '-filter_threads', '2', '-ss', f'{seek/self.fps:.9f}', '-i', str(self.path),
                   '-an', '-vf', vf, '-pix_fmt', 'rgb24', '-threads', '1',
                   '-f', 'rawvideo', 'pipe:1']
            self.pipe = subprocess.Popen(cmd, stdout=subprocess.PIPE)
            self.index = index-1
        w, h = self.size
        while self.index < index:
            buf = self.pipe.stdout.read(w*h*3)
            if len(buf) != w*h*3:
                self.close()
                raise EOFError(f'{self.path} 无法解码第 {index} 帧')
            self.image = np.frombuffer(buf, dtype=np.uint8).reshape(h, w, 3)
            self.index += 1
        return self.image
