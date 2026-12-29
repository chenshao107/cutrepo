"""Build a single trusted project inside its dedicated Python process."""
import json
import math
from pathlib import Path
import sys

from . import candidates, editions, layers, ui
from .project import Project
from .sequence import provenance
from .scene import Store
from .settings import Canvas, Settings
from .timeline import Timeline


def build(edition=None):
    ui.edition = edition
    store = Store()
    if not (store.root / 'main.py').is_file():
        raise FileNotFoundError(f'缺少 {store.root}/main.py')
    state = store.read()
    patch = state[0].get('settings', {})
    ui.bind(state[0]['parameters'], patch)
    import main
    source = main.build()
    try:
        declared = ui._canvas_default or getattr(main, 'canvas', None)
        explicit = isinstance(declared, Canvas)
        fps = declared.fps if explicit else getattr(source, 'fps', None)
        if not all(v and math.isfinite(v) and v > 0 for v in (fps, source.duration)):
            raise ValueError('build() must return a finite clip with a positive fps')
        if not explicit:
            declared = Canvas(*map(int, source.size), float(source.fps))
        defaults = Settings(declared, getattr(main, 'PREVIEW_HEIGHT', 540),
                            getattr(main, 'EXPORT_PRESET', 'delivery'), getattr(main, 'EXPORT_CRF', 18))
        effective = defaults.updated(patch)
        shots = provenance(source) if getattr(source, "fps", None) == effective.canvas.fps else []
        if explicit or effective.canvas != declared:
            raw = source
            source = effective.canvas.fit(raw)
            if source is not raw and shots:
                source._cutrepo_unfitted = (raw, effective.canvas)
        edit = Timeline.for_clip(source, state=state[0], shots=shots)
        canvas = list(map(int, source.size))
        stack = layers.Stack(ui.layers, edit, canvas, store.root)
        meta = dict(deliveries=editions.describe(main), candidates=candidates.describe(getattr(main, 'CANDIDATES', {})),
                    objectGroups=ui.object_groups, layers=stack.meta, audio=[s.prepare(edit) for s in ui.sounds],
                    controls=ui.describe(), timeline=edit.data(), canvas=canvas,
                    settingsDefaults=defaults.values())
        return Project(meta, state, store=store), source, stack
    except Exception:
        source.close()
        raise


if __name__ == '__main__':
    project, source, _ = build()
    source.close()
    Path(sys.argv[1]).write_text(json.dumps([project._meta, project.revision]))
