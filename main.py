"""The edit lives here. Return any MoviePy clip with finite duration and fps."""
from pathlib import Path
import numpy as np
from moviepy import VideoFileClip, AudioFileClip, CompositeAudioClip, concatenate_videoclips, ImageClip

ASSETS = Path(__file__).parent / "assets"
TITLE = "月球迫降"
# Optional chapter labels for review. No need to describe the layer tree.
CHAPTERS = [(0, "进场"), (4, "撞击"), (5.5, "放大回放"), (7, "定格")]


def flash(get_frame, t):
    """A short warm pulse on impact, written directly in Python."""
    frame = get_frame(t)
    if not 4 <= t < 4.4:
        return frame
    power = (1 - (t - 4) / .4) ** 3
    return np.minimum(frame + np.array([98, 65, 34]) * power, 255).astype("uint8")


def build():
    source = VideoFileClip(str(ASSETS / "run.mp4"), audio=False)
    live = source.subclipped(2, 7.5).transform(flash)
    detail = source.cropped(x1=150, y1=144, width=640, height=360).resized((960, 540))
    replay = detail.subclipped(4.5, 6)
    still = ImageClip(detail.get_frame(6.25)).with_duration(2)
    sound = AudioFileClip(str(ASSETS / "crash.wav"))
    mix = CompositeAudioClip([sound.with_start(4), sound.with_start(7).with_volume_scaled(.6)])
    return concatenate_videoclips([live, replay, still]).with_audio(mix)
