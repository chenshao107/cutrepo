"""An editable CSV graphic implemented entirely in a creative project."""
from pathlib import Path

from moviepy import ColorClip
from cutrepo import preview_cache, ui
from chart import draw_chart

TITLE = '切片节奏 · CSV'

ui.source_layer('chart', '镜头时长', Path('data/cuts.csv'),
                language='csv', size=(960, 540), render=draw_chart,
                hint='每行一个片段，第二列为帧数。按每秒 30 帧计算。')


@preview_cache()
def build():
    return ColorClip((1120, 640), color=(24, 31, 42), duration=4).with_fps(30)
