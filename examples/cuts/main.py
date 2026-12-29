"""Run from this directory with cutrepo open .  The assets belong to sibling examples."""
from pathlib import Path

from PIL import Image
from cutrepo import Candidate, Delivery, MediaSource, Sequence, clip, shot, ui

TITLE = "迫降回放 · 选题与交付"
assets = Path("../moon/assets")
recording = MediaSource(assets / "run.mp4")
approach = shot("approach", recording, 3, 6)
impact = shot("impact", recording, 6, 7.5)
replay = shot("replay", recording, 5, 7.5)
CANDIDATES = {
    "build-up": Candidate("先看进场", [approach, impact], "先交代落点，再看碰撞。"),
    "hook": Candidate("先看结果", [impact, approach, replay], "先放撞击，补前因，最后回放。"),
}
DELIVERIES = {
    "迫降回放": Delivery(cover=3.2),
    "碰撞短版": Delivery(start=2.5, end=4.5, size=(720, 720), cover=3.2),
    "无贴图审片": Delivery("review"),
}

with ui.group_object("effects", "碰撞音效", volume=.85):
    ui.audio("crash", "撞击", MediaSource(assets / "crash.wav"), anchor=clip("impact"), start=.5)
    ui.audio("echo", "回放", MediaSource("../sound/assets/impact.wav"),
             anchor=clip("replay"), start=1.5, volume=.5)

if ui.edition != "无贴图审片":
    with Image.open(assets / "score.png") as score:
        ui.layer("score", "着陆得分", score.convert("RGBA"), anchor=clip("impact"),
                 start=.6, end=1.9, position=(469, 125))


def build():
    # scene.json trims the extra 12 frames on each side. Slip and roll can use them.
    return Sequence([shot(s.id, s.source, s.start - .5, s.end + .5)
                     for s in (approach, impact, replay)]).compose(fps=24)
