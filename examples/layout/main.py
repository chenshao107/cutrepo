"""A card and an independently selectable arrow. No recording required."""
from pathlib import Path
from moviepy import ColorClip
from cutrepo import preview_cache, ui

ui.html("comment", "弹幕卡片", Path("scenes/comment.html"),
        size=(640, 238), position=(492, 214), rotation=-4)
ui.svg("arrow", "提示箭头", Path("scenes/arrow.svg"),
       size=(206, 152), position=(542, 393), z=1)


@preview_cache()
def build():
    return ColorClip((960, 540), color=(144, 211, 248), duration=4).with_fps(24)
