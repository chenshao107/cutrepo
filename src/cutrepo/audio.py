"""Independent audio objects. Both audition and export use the same sample clock."""
from dataclasses import dataclass
from functools import lru_cache
import math
from pathlib import Path
import subprocess

import numpy as np

from . import documents
from .media import MediaSource, with_handles

RATE = 44100
BLOCK = 4 * RATE
FIELDS = ('volume', 'muted', 'fade_in', 'fade_out', 'locked')


@dataclass(frozen=True)
class Sound:
    id: str
    name: str
    path: Path | MediaSource
    anchor: str
    start: float
    end: float | None
    in_point: float
    settings: dict
    definition: dict | None
    handles: tuple = (0, 0)

    def prepare(self, timeline):
        from moviepy.video.io.ffmpeg_reader import ffmpeg_parse_infos
        from .timeline import anchor_data
        if isinstance(self.path, MediaSource):
            path, info = self.path.path, self.path.info
        else:
            path = documents.project_file(self.path)
            info = ffmpeg_parse_infos(str(path.resolve()))
        if not info.get('audio_found') or not info.get('duration'):
            raise ValueError(f'{path} 没有可用的音轨')
        fps = timeline.fps

        def frame(time):
            if type(time) not in (int, float) or not math.isfinite(time) or time < 0:
                raise ValueError('音频位置必须是非负秒数')
            return round(time * fps)

        # Round the source duration to the nearest video frame. A short final
        # partial frame is zero-padded by the decoder, never looped.
        first = frame(self.in_point)
        length = max(1, frame(info['duration']))
        start = frame(self.start)
        end = frame(self.end) if self.end is not None else start + length - first
        defaults = dict(self.settings, start=start, end=end, in_point=first)
        stop = first + end - start
        if stop > length:
            raise ValueError(f'{self.id} 超出音频素材的 {length} 帧')
        item = dict(id=self.id, name=self.name, **anchor_data(self.anchor), kind='audio',
                    path=str(path), definition=self.definition, defaults=defaults,
                    media=with_handles(first, stop, length, fps, self.handles))
        validate(item, defaults)
        return item


def validate_bus(volume, muted):
    if type(volume) not in (int, float) or not 0 <= volume <= 4 or type(muted) is not bool:
        raise ValueError('组音量范围为 0 至 400%，静音须为布尔值')


def validate(item, values):
    if set(values) != {'start', 'end', 'in_point', *FIELDS}:
        raise ValueError('音频对象属性不完整')
    for key in ('start', 'end', 'in_point'):
        if type(values[key]) is not int or not 0 <= values[key] < 2**40:
            raise ValueError(f'音频 {key} 须为非负整数帧')
    duration = values['end'] - values['start']
    media = item['media']
    if duration <= 0 or not media['first'] <= values['in_point'] <= media['stop'] - duration:
        raise ValueError('音频超出可用素材范围')
    for key in ('muted', 'locked'):
        if type(values[key]) is not bool:
            raise ValueError(f'音频 {key} 须为布尔值')
    for key in ('volume', 'fade_in', 'fade_out'):
        value = values[key]
        if type(value) not in (float, int) or not math.isfinite(value) or value < 0:
            raise ValueError(f'音频 {key} 须为非负数')
    if values['volume'] > 4:
        raise ValueError('音量范围为 0 至 400%')


def _decode(path, block):
    """Read a bounded stereo PCM window, even for a multi-hour source video."""
    from moviepy.config import FFMPEG_BINARY
    command = [FFMPEG_BINARY, '-nostdin', '-v', 'error', '-ss', str(block * BLOCK / RATE),
               '-i', str(path), '-map', '0:a:0', '-t', str(BLOCK / RATE),
               '-ac', '2', '-ar', str(RATE), '-f', 'f32le', 'pipe:1']
    try:
        result = subprocess.run(command, capture_output=True, timeout=25)
    except subprocess.TimeoutExpired as error:
        raise ValueError(f'{path.name} 音频解码超时') from error
    if result.returncode:
        raise ValueError(f'{path.name} 音频解码失败 · {result.stderr.decode(errors="replace")[-400:]}')
    samples = np.frombuffer(result.stdout, dtype='<f4').reshape(-1, 2)
    if len(samples) < BLOCK:
        samples = np.pad(samples, ((0, BLOCK - len(samples)), (0, 0)))
    return samples


def decoder():
    # One cache per project version, shared by copies and repeated cuts.
    return lru_cache(maxsize=12)(_decode)


def read_samples(read, path, positions):
    samples = np.empty((len(positions), 2), dtype=np.float32)
    blocks = positions // BLOCK
    for block in np.unique(blocks):
        mask = blocks == block
        samples[mask] = read(path, int(block))[positions[mask] % BLOCK]
    return samples


def waveform(root, item, fps, read):
    """Compact source peaks, in the declared media range, before fades and gain."""
    meta = item['media']
    start, stop = (round(meta[k] * RATE / fps) for k in ('first', 'stop'))
    width = max(1, math.ceil((stop - start) / 1024))
    peaks = np.zeros(math.ceil((stop - start) / width))
    for block in range(start // BLOCK, (stop - 1) // BLOCK + 1):
        origin = block * BLOCK
        a, b = max(start, origin), min(stop, origin + BLOCK)
        chunk = read(root / item['path'], block)[a-origin:b-origin]
        offset = (a-start) % width
        signal = np.max(np.abs(chunk), axis=1)
        bins = np.pad(signal, (offset, -(offset + len(signal)) % width)).reshape(-1, width)
        i = (a-start) // width
        part = peaks[i:i+len(bins)]
        np.maximum(part, bins.max(axis=1), out=part)
    return np.rint(peaks.clip(0, 1) * 255).astype('uint8').tolist()


class Mixer:
    def __init__(self, project, read):
        self.read = read
        self.spans = []
        edit = project.timeline
        fps = edit.fps
        for item in project.audio:
            style = project.values[item['id']]
            bus = project.groups[item['parent']] if item.get('parent') else {}
            if bus.get('muted') or item.get('groupHidden') or style['muted'] or not style['volume']:
                continue
            style = dict(style, volume=style['volume'] * bus.get('volume', 1))
            if not style['volume']:
                continue
            a, b = style['start'] / fps, style['end'] / fps
            ranges = edit.project(a, b, item) if item['anchor'] != 'output' else [(a, b, 0)]
            for left, right, shift in ranges:
                # The fade clock belongs to the instance, not to each output cut.
                self.spans.append((round(left * RATE), round(right * RATE),
                                   round((a + shift) * RATE), round((b + shift) * RATE),
                                   round(style['in_point'] * RATE / fps),
                                   project.store.root / item['path'], style))

    def samples(self, positions):
        result = np.zeros((len(positions), 2), dtype=np.float32)
        if not len(positions):
            return result
        lo, hi = positions.min(), positions.max()
        for start, end, origin, stop, offset, path, v in self.spans:
            if hi < start or lo >= end:
                continue
            indexes = np.flatnonzero((positions >= start) & (positions < end))
            times = positions[indexes]
            source = times - origin + offset
            gain = np.full(len(times), v['volume'], dtype=np.float32)
            if v['fade_in']:
                gain *= np.clip((times - origin) / (v['fade_in'] * RATE), 0, 1)
            if v['fade_out']:
                gain *= np.clip((stop - times) / (v['fade_out'] * RATE), 0, 1)
            result[indexes] += read_samples(self.read, path, source) * gain[:, None]
        return result

    def apply(self, clip):
        from moviepy import AudioClip
        if not self.spans:
            return clip
        base = clip.audio

        def frame(t):
            times = np.atleast_1d(t)
            mixed = self.samples(np.rint(times * RATE).astype(np.int64))
            if base is not None:
                valid = times < base.duration if base.duration is not None else np.ones(len(times), bool)
                if valid.any():
                    raw = np.asarray(base.get_frame(times[valid])).reshape(-1, base.nchannels)
                    mixed[valid] += raw[:, :2]
            return mixed[0] if np.ndim(t) == 0 else mixed

        return clip.with_audio(AudioClip(frame, duration=clip.duration, fps=RATE))


def preview(project, read, block, values):
    """Mix one unsaved block. File paths come solely from the project snapshot."""
    stop = round(project.timeline.length * RATE / project.timeline.fps)
    if type(block) is not int or not 0 <= block * BLOCK < stop:
        raise ValueError('无效音频区间')
    for key, style in values.items():
        if project.objects[key].kind != 'audio':
            raise ValueError('非音频对象')
        project.update(key, **style)
    start = block * BLOCK
    times = np.arange(start, min(start + BLOCK, stop))
    pcm = Mixer(project, read).samples(times)
    # Avoid streaming MBs of zeros between sparse sound effects.
    return pcm.astype('<f4', copy=False).tobytes() if pcm.any() else b''
