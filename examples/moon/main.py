"""A programmable impact with a shared control for light, motion and sound."""
from pathlib import Path

import numpy as np
from moviepy import (VideoFileClip, AudioFileClip, CompositeAudioClip,
                     concatenate_videoclips, ImageClip)
from PIL import ImageColor

from cutrepo import preview_cache, ui

ASSETS = Path(__file__).parent / "assets"
TITLE = "月球迫降"
CHAPTERS = [(0, "进场"), (4, "撞击"), (5.5, "放大回放"), (7, "定格")]

class Pulse(ui.Motion):
    strength = ui.Slider("跳动强度", default=12, min=0, max=60)
    speed = ui.Slider("跳动速度", default=15, min=1, max=40)

    def __call__(self, t):
        return dict(dy=-16*t, rotation=12*t, scale=1+self.strength/100*np.sin(self.speed*t))


# These remain editable independently of the Python compositing below.
ui.layer("score", "着陆得分", ASSETS / "score.png", start=4.1, end=5.48,
         position=(469, 125), z=1)
ui.layer("sparks", "奖励星光", ASSETS / "sparks.png", start=4.2, end=5.4,
         position=(580, 100), scale=.78, z=2,
         motion=Pulse())

with ui.object("hit", "撞击效果", start=4, end=5.5, at=4 + 1/24):
    impact = ui.slider("hit.power", "冲击力", default=60, min=0, max=100)
    with ui.group("闪光"):
        glow = ui.color("hit.color", "闪光颜色", "#ffa858")
        duration = ui.number("hit.duration", "持续时间 (秒)", default=.4, min=.1, max=1.5, step=.05)
        decay = ui.select("hit.decay", "衰减方式", ["快速", "线性", "余晖"], "快速")
    with ui.group("镜头"):
        shake = ui.toggle("hit.shake", "镜头震动")

with ui.object("freeze", "定格画面", start=7, end=9, at=7.25):
    gray = ui.slider("freeze.gray", "褪色程度", default=70, min=0, max=100)

with ui.object("replay", "回放音效", start=7, end=8):
    echo = ui.toggle("replay.sound", "重播撞击声")


def flash(get_frame, t):
    frame = get_frame(t)
    elapsed = t - 4
    if not 0 <= elapsed < duration.value or not impact.value:
        return frame
    exponent = {"快速": 3, "线性": 1, "余晖": .5}[decay.value]
    power = impact.value / 100 * (1 - elapsed / duration.value) ** exponent
    if shake.value:
        dx = round(18 * power * np.sin(106 * elapsed))
        dy = round(10 * power * np.cos(85 * elapsed))
        h, w = frame.shape[:2]
        frame = np.pad(frame, ((10, 10), (18, 18), (0, 0)), mode="edge")
        frame = frame[10+dy:10+dy+h, 18+dx:18+dx+w]
    tint = np.asarray(ImageColor.getrgb(glow.value), dtype=np.float32)
    return np.minimum(frame + tint * (.65 * power), 255).astype("uint8")


def fade_color(get_frame, t):
    frame = get_frame(t).astype(np.float32)
    mono = frame @ np.array([.299, .587, .114], dtype=np.float32)
    return (frame + (mono[..., None] - frame) * (gray.value / 100)).astype("uint8")


@preview_cache(depends_on=[ASSETS / "run.mp4", ASSETS / "crash.wav", flash, fade_color])
def build():
    source = VideoFileClip(str(ASSETS / "run.mp4"), audio=False)
    live = source.subclipped(2, 7.5).transform(flash)
    detail = source.cropped(x1=150, y1=144, width=640, height=360).resized((960, 540))
    replay = detail.subclipped(4.5, 6)
    still = ImageClip(detail.get_frame(6.25)).with_duration(2).transform(fade_color)
    # Audio is evaluated on video export, including the browser's playable preview.
    sound = AudioFileClip(str(ASSETS / "crash.wav")).with_volume_scaled(impact.value / 100)
    sounds = [sound.with_start(4)]
    if echo.value:
        sounds.append(sound.with_start(7).with_volume_scaled(.6))
    return concatenate_videoclips([live, replay, still]).with_audio(CompositeAudioClip(sounds))
