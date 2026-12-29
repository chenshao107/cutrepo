"""Stream one local media file, reporting changes in level on the source clock."""
import math
from pathlib import Path
import shutil
import subprocess

import numpy as np


RATE = 16000
BLOCK = RATE // 4


def measure(stream, window=120, start=0):
    """Read mono 16 kHz s16le PCM. Yield start/end, p95, p95 - median, loudest block start."""
    if not math.isfinite(window) or window < .25 or window % .25 != 0:
        raise ValueError('窗口须为 0.25 秒的正整数倍')
    samples = 0
    levels = []
    left = start
    while True:
        raw = stream.read(BLOCK * 2)
        if raw:
            pcm = np.frombuffer(raw, '<i2').astype(np.float32) / 32768
            samples += len(pcm)
            levels.append(10 * math.log10(max(1e-10, float(np.mean(pcm * pcm)))))
        if levels and (not raw or len(levels) == window * 4):
            right = start + samples / RATE
            high = float(np.percentile(levels, 95))
            peak = left + int(np.argmax(levels)) * BLOCK / RATE
            yield left, right, high, high - float(np.median(levels)), peak
            left = right
            levels.clear()
        if not raw:
            return


def levels(path, *, window=120., start=0., end=None, ffmpeg=None):
    """Return a complete measurement or fail without exposing a partial result."""
    if not Path(path).is_file():
        raise ValueError(f'请指定本地媒体文件 {path}')
    if not math.isfinite(start) or start < 0 or (
            end is not None and (not math.isfinite(end) or end <= start)):
        raise ValueError('时间范围需满足 0 ≤ start < end')
    if ffmpeg is None:
        ffmpeg = shutil.which('ffmpeg')
        if not ffmpeg:
            from imageio_ffmpeg import get_ffmpeg_exe
            ffmpeg = get_ffmpeg_exe()
    command = [ffmpeg, '-protocol_whitelist', 'file,pipe', '-nostdin', '-v', 'error', '-xerror', '-ss', str(start),
               '-i', str(Path(path).resolve()), '-map', '0:a:0']
    if end is not None:
        command.extend(['-t', str(end - start)])
    command.extend(['-af', 'aresample=16000:async=1:first_pts=0',
                    '-ac', '1', '-f', 's16le', 'pipe:1'])
    with subprocess.Popen(command, stdout=subprocess.PIPE) as process:
        rows = list(measure(process.stdout, float(window), start))
    if process.returncode or not rows:
        raise ValueError('音频解码失败或该范围没有音频')
    return rows
