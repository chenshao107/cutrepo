"""Build a single trusted project inside its dedicated Python process."""
import json
import math
from pathlib import Path
import sys

from . import layers, ui
from .project import Project
from .scene import Store
from .timeline import Timeline


def build():
    store = Store()
    if not (store.root / 'main.py').is_file():
        raise FileNotFoundError(f'缺少 {store.root}/main.py')
    state = store.read()
    ui.bind(state[0]['parameters'])
    import main
    source = main.build()
    try:
        if not all(v and math.isfinite(v) and v > 0 for v in (source.fps, source.duration)):
            raise ValueError('build() must return a finite clip with a positive fps')
        edit = Timeline.for_clip(source, state=state[0])
        canvas = list(map(int, source.size))
        stack = layers.Stack(ui.layers, edit, canvas, store.root)
        meta = dict(layers=stack.meta, audio=[s.prepare(edit) for s in ui.sounds],
                    controls=ui.describe(), timeline=edit.data(), canvas=canvas)
        return Project(meta, state, store=store), source, stack
    except Exception:
        source.close()
        raise


if __name__ == '__main__':
    project, source, _ = build()
    source.close()
    Path(sys.argv[1]).write_text(json.dumps([project._meta, project.revision]))
