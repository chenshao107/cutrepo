"""Encode the final composite. Preview files never enter this path."""
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory


def encode(clip, dest, settings):
    import numpy as np
    from moviepy.config import FFMPEG_BINARY
    lossless = settings.preset == 'lossless'
    ext = '.mkv' if lossless else '.mp4'
    if dest.suffix.lower() != ext:
        raise ValueError(f'{settings.preset} 预设需要 {ext} 扩展名')
    review = settings.preset == 'review'
    if review and clip.h > 540:
        clip = clip.resized(height=540)
    frames = int(clip.duration * clip.fps + 1e-7)
    if not frames:
        raise ValueError('导出区间不足一帧')
    cmd = [FFMPEG_BINARY, '-nostdin', '-loglevel', 'error', '-y',
           '-f', 'rawvideo', '-pix_fmt', 'rgb24', '-s', f'{clip.w}x{clip.h}',
           '-framerate', str(clip.fps), '-i', 'pipe:0']
    with TemporaryDirectory(dir=dest.parent) as tmp:
        # Stream one block at a time, preserving the mix rate and float samples
        # until the encoder. Keep temporary audio private to this invocation.
        if clip.audio is not None:
            sound = clip.audio
            rate = int(getattr(sound, 'fps', None) or 48000)
            channels = sound.nchannels
            pcm = Path(tmp)/'audio.raw'
            with pcm.open('wb') as stream:
                write_mix(clip, stream)
            cmd += ['-f', 'f32le', '-ar', str(rate), '-ac', str(channels), '-i', str(pcm)]
        if lossless:
            cmd += ['-c:v', 'ffv1', '-level', '3', '-slicecrc', '1', '-pix_fmt', 'bgr0',
                    '-c:a', 'pcm_f32le']
        else:
            cmd += ['-c:v', 'libx264', '-crf', str(23 if review else settings.crf),
                    '-preset', 'veryfast' if review else 'medium',
                    '-vf', 'pad=ceil(iw/2)*2:ceil(ih/2)*2,scale=out_color_matrix=bt709',
                    '-pix_fmt', 'yuv420p', '-colorspace', 'bt709', '-color_primaries', 'bt709',
                    '-color_trc', 'bt709', '-movflags', '+faststart', '-c:a', 'aac',
                    '-ar', '48000', '-b:a', '128k' if review else '256k']
        with subprocess.Popen([*cmd, str(dest)], stdin=subprocess.PIPE) as proc:
            for i in range(frames):
                rgb = np.asarray(clip.get_frame(i/clip.fps), dtype=np.uint8)
                if rgb.shape != (clip.h, clip.w, 3):
                    raise ValueError('输出帧的尺寸或通道与画布不符')
                proc.stdin.write(rgb.tobytes())
            proc.stdin.close()
            if proc.wait():
                raise ValueError('FFmpeg 编码失败')


def write_mix(clip, stream):
    """Give encoding and metering exactly the same floating point PCM."""
    import numpy as np
    sound = clip.audio
    rate = int(getattr(sound, 'fps', None) or 48000)
    length = round(int(clip.duration * clip.fps + 1e-7) * rate / clip.fps)
    # Match MoviePy's preview chunk size. A full second can overflow the
    # reader's half-buffer on short effects and trigger invalid recursive reads.
    chunk = 2000
    for start in range(0, length, chunk):
        times = np.arange(start, min(length, start + chunk)) / rate
        block = np.asarray(sound.get_frame(times), dtype='<f4')
        if block.size != len(times)*sound.nchannels or not np.isfinite(block).all():
            raise ValueError('混音采样数或声道数有误')
        stream.write(block.tobytes())
