"""Optional one-to-one source mapping. Never infer time from opaque Python effects."""
from bisect import bisect_right
from dataclasses import dataclass
import math
import os

from .media import MediaSource


@dataclass(frozen=True)
class Shot:
    id: str
    source: MediaSource
    start: float
    end: float | None
    crop: tuple | None
    audio: bool


def shot(id, source, start=0, end=None, *, crop=None, audio=True):
    if not isinstance(id, str) or not id.strip():
        raise ValueError('请指定镜头 ID')
    media = source if isinstance(source, MediaSource) else MediaSource(source)
    return Shot(id, media, start, end, crop, audio)


def _entry(key, clip, offset):
    _, sound, path, (first, stop, _, crop, *_) = clip._cutrepo_media
    return dict(id=key, path=os.path.relpath(path), first=first, offset=offset,
                end=offset + stop - first, available=clip._cutrepo_frames,
                direct=clip._cutrepo_h264, sound=sound is not None, crop=crop, size=list(clip.size))


def provenance(clip):
    info = getattr(clip, '_cutrepo_sequence', None)
    if info:
        frame, fps, shots = info
    elif hasattr(clip, '_cutrepo_media'):
        frame, _, _, (_, _, fps, *_) = clip._cutrepo_media
        shots = [_entry('clip_0', clip, 0)]
    else:
        return []
    # MoviePy shallow copies can carry stale attributes through time_transform.
    if (clip.frame_function is not frame or fps != clip.fps or
            abs(clip.duration * fps - shots[-1]['end']) > 1e-6):
        return []
    if (clip.mask is not None or getattr(clip.audio, 'frame_function', None) is not
            (clip._cutrepo_sound if info else clip._cutrepo_media[1])):
        # Keep visual provenance, but never replace custom sound or masks.
        return [{k: v for k, v in s.items() if k != 'available'} for s in shots]
    return shots


class Sequence:
    def __init__(self, shots):
        self.shots = tuple(shots)
        if not self.shots or len({s.id for s in self.shots}) != len(self.shots):
            raise ValueError('请指定一组 ID 唯一的镜头')

    def compose(self, *, fps, size=None):
        import numpy as np
        from moviepy import VideoClip, AudioClip
        from .audio import RATE

        clips, entries = [], []
        length = 0
        for s in self.shots:
            part = s.source.clip(s.start, s.end, fps=fps, size=size, crop=s.crop, audio=s.audio)
            if clips and clips[0].size != part.size:
                raise ValueError('不同尺寸的镜头需要指定统一的 size')
            clips.append(part)
            entries.append(_entry(s.id, part, length))
            length = entries[-1]['end']

        offsets = [s['offset'] for s in entries]
        active = None

        def close():
            nonlocal active
            if active is not None:
                clips[active].close()
                active = None

        def view(i, t):
            nonlocal active
            if active != i:
                close()
                active = i
            return clips[i].get_frame(t)

        def picture(t):
            f = min(length-1, max(0, math.floor(t*fps + 1e-7)))
            i = bisect_right(offsets, f) - 1
            return view(i, (f-offsets[i])/fps)

        def samples(t):
            tt = np.atleast_1d(t)
            indexes = np.searchsorted(offsets, tt*fps + 1e-7, side='right') - 1
            out = np.zeros((len(tt), 2))
            for i in np.unique(indexes):
                if i >= 0 and clips[i].audio is not None:
                    valid = (indexes == i) & (tt < length/fps)
                    if valid.any():
                        out[valid] = clips[i].audio.get_frame(tt[valid] - offsets[i]/fps)
            return out[0] if np.ndim(t) == 0 else out

        duration = length / fps
        if duration*fps < length:
            duration = math.nextafter(duration, math.inf)
        result = VideoClip(duration=duration)
        result.fps, result.size = fps, clips[0].size
        result.frame_function, result.close = picture, close
        result._cutrepo_sequence = (picture, fps, entries)
        if any(c.audio is not None for c in clips):
            result.audio = AudioClip(duration=duration, fps=RATE)
            result.audio.nchannels, result.audio.frame_function = 2, samples
        result._cutrepo_sound = getattr(result.audio, 'frame_function', None)
        result._cutrepo_views = {s.id: (lambda t, i=i: view(i, t), clips[i].audio)
                                 for i, s in enumerate(self.shots)}
        return result
