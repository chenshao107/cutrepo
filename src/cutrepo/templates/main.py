"""Replace build() with your own MoviePy composition."""
from pathlib import Path
from moviepy import ColorClip

TITLE = Path(__file__).parent.name


def build():
    return ColorClip((1280, 720), color=(25, 31, 42), duration=3).with_fps(24)
