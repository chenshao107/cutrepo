"""Read the FFmpeg loudnorm input measurements. Never apply gain or export video."""
import json
import math
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryFile

from .delivery import write_mix


def measure(*, clip=None, file=None):
    from moviepy.config import FFMPEG_BINARY
    if file is not None:
        source = ['-i', str(Path(file).resolve(strict=True))]
    elif clip.audio is None:
        return dict(audio=False)
    else:
        sound = clip.audio
        source = ['-f', 'f32le', '-ar', str(int(getattr(sound, 'fps', None) or 48000)),
                  '-ac', str(sound.nchannels), '-i', 'pipe:0']
    command = [FFMPEG_BINARY, '-hide_banner', '-nostats', '-nostdin', *source, '-map', '0:a:0',
               '-af', 'loudnorm=print_format=json', '-f', 'null', '-']
    with TemporaryFile() as log:
        with subprocess.Popen(command, stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=log) as proc:
            try:
                if clip is not None:
                    write_mix(clip, proc.stdin)
            except BrokenPipeError:
                pass
            finally:
                proc.stdin.close()
        log.seek(0)
        text = log.read().decode(errors='replace')
    if proc.returncode:
        if 'matches no streams' in text:
            return dict(audio=False)
        raise ValueError('FFmpeg 响度分析失败 · ' + text[-400:])
    stats = json.loads(text[text.rindex('{'):text.rindex('}')+1])

    def number(name):
        value = float(stats['input_' + name])
        return value if math.isfinite(value) else None

    peak = number('tp')
    return dict(audio=True, lufs=number('i'), truePeak=peak, lra=number('lra'),
                overload=peak is not None and peak >= 0)


def inspect(root, revision=None):
    result = subprocess.run([sys.executable, '-B', '-m', 'cutrepo.loudness', revision or ''],
                            cwd=root, capture_output=True, text=True)
    if result.returncode:
        raise ValueError(result.stderr[-500:] or '响度检查失败')
    return json.loads(result.stdout.splitlines()[-1])


if __name__ == '__main__':
    from . import audio
    from .runtime import build
    project, source, stack = build()
    try:
        if sys.argv[1] and project.revision != sys.argv[1]:
            raise ValueError('工程已改变')
        clip = audio.Mixer(project, audio.decoder()).apply(project.timeline.apply(source))
        print(json.dumps(measure(clip=clip)))
    finally:
        stack.close()
        source.close()
