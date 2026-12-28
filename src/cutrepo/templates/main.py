"""Replace build() with your own MoviePy composition."""
from pathlib import Path
from moviepy import ColorClip
from cutrepo import Canvas, ui

TITLE = Path(__file__).parent.name
canvas = ui.canvas(Canvas.landscape())


def build():
    return ColorClip(canvas.size, color=(25, 31, 42), duration=3).with_fps(canvas.fps)
