"""Two independent hits on the same source. A flash marks each original onset."""
from pathlib import Path
from PIL import Image, ImageDraw, ImageFont
from moviepy import VideoClip
import numpy as np
from cutrepo import preview_cache, ui

TITLE = '落点练习 · 独立音效'
IMPACT = Path('assets/impact.wav')
ui.audio('hit', '落地声', IMPACT, start=1, volume=.85, fade_out=.18)
ui.audio('echo', '回声', IMPACT, start=3, volume=.35, fade_out=.5, anchor='source')


@preview_cache()
def build():
    font = ImageFont.truetype('DejaVuSans-Bold.ttf', 66)
    mono = ImageFont.truetype('DejaVuSansMono.ttf', 21)

    def frame(t):
        phase = min(abs(t - 1), abs(t - 3))
        pulse = max(0, 1 - phase * 5)
        image = Image.new('RGB', (960, 540), '#151f2c')
        pen = ImageDraw.Draw(image)
        pen.text((60, 46), 'SYNC CHECK    /    01 + 03', '#9de6d2', mono)
        pen.text((60, 102), 'Impact study', '#f8f4e9', font)
        for i in range(6):
            x = 60 + i * 168
            ink = '#ffad78' if i in (1, 3) else '#637087'
            pen.line((x, 360, x, 416), ink, 3)
            pen.text((x, 452), f'{i}s', ink, mono, anchor='mm')
        pen.line((60, 388, 900, 388), '#9de6d2', 2)
        cx = 60 + t * 168
        r = 15 + 27 * pulse
        pen.ellipse((cx-r, 388-r, cx+r, 388+r), fill='#ffad78' if pulse else '#9de6d2')
        return np.asarray(image)

    return VideoClip(frame, duration=5).with_fps(30)
