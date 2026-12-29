"""Source selections are edit decisions, never inputs cut from a proxy."""
from dataclasses import dataclass
import math
import os
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory
from threading import BoundedSemaphore

from .sequence import Sequence, shot


@dataclass(frozen=True)
class Candidate:
    title: str
    shots: list
    note: str = ''


def describe(items):
    catalog = {}
    for key, idea in items.items():
        if not isinstance(key, str) or not key.strip() or not isinstance(idea, Candidate):
            raise ValueError('CANDIDATES 应为 ID 到 Candidate 的映射')
        rows = []
        for s in Sequence(idea.shots).shots:
            end = s.end if s.end is not None else s.source.info['video_duration']
            rows.append(dict(id=s.id, path=os.path.relpath(s.source.path), start=s.start,
                             end=end, crop=s.crop, audio=s.audio))
        catalog[key] = dict(title=idea.title, note=idea.note, shots=rows)
        resolve(catalog[key], {})
    return catalog


def resolve(idea, edit):
    originals = {s['id']: s for s in idea['shots']}
    rows = []
    chosen = edit.get('selected', False)
    if type(chosen) is not bool:
        raise ValueError('选题状态无效')
    for item in edit.get('shots', idea['shots']):
        source = originals.pop(item['id'], None)
        a, b = item['start'], item['end']
        if (not source or any(type(v) not in (int, float) or not math.isfinite(v) for v in (a,b))
                or not 0 <= a < b):
            raise ValueError('请核对候选镜头和原片时间')
        rows.append(dict(source, start=a, end=b))
    if not rows:
        raise ValueError('至少保留一段候选素材')
    return dict(idea, selected=chosen, shots=rows)


def sequence(root, rows):
    return Sequence([shot(s['id'], root / s['path'], s['start'], s['end'],
                          crop=s['crop'], audio=s['audio']) for s in rows])


_slots = BoundedSemaphore(2)


def preview(root, item, offset):
    """Only declared paths reach FFmpeg. Proxy bytes live for one request."""
    from moviepy.config import FFMPEG_BINARY
    if type(offset) not in (int, float) or not 0 <= offset < item['end'] - item['start']:
        raise ValueError('试听位置超出候选范围')
    if not _slots.acquire(blocking=False):
        raise ValueError('正在生成其他候选预览，请稍后重试')
    try:
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / 'source.mp4'
            filters = []
            if item['crop']:
                x, y, w, h = item['crop']
                filters.append(f'crop={w}:{h}:{x}:{y}:exact=1')
            filters += ['scale=w=min(960\\,iw):h=min(540\\,ih):force_original_aspect_ratio=decrease',
                        'pad=ceil(iw/2)*2:ceil(ih/2)*2', 'setsar=1']
            start = item['start'] + offset
            cmd = [FFMPEG_BINARY, '-nostdin', '-v', 'error', '-ss', str(start),
                   '-i', str(root / item['path']), '-t', str(min(30, item['end']-start)),
                   '-map', '0:v:0', '-vf', ','.join(filters), '-pix_fmt', 'yuv420p',
                   '-c:v', 'libx264', '-preset', 'veryfast', '-crf', '25', '-threads', '2']
            if item['audio']:
                cmd += ['-map', '0:a:0?', '-ac', '2', '-c:a', 'libmp3lame']
            job = subprocess.run([*cmd, str(path)], capture_output=True, timeout=60)
            if job.returncode or path.stat().st_size < 512:
                raise ValueError('无法预览，请核对原片、区间和裁切范围')
            return path.read_bytes()
    except subprocess.TimeoutExpired:
        raise ValueError('候选预览超时') from None
    finally:
        _slots.release()
