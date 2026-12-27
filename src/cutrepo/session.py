"""A project session owns its watcher, render jobs, review files and revision."""
import base64
import json
import subprocess
import sys
from threading import Event, Lock, Thread
import time

from . import scene, timeline, ui
from .project import Project
from .worker import Worker, terminate


def plate(state):
    track = state['timeline']
    return (state['parameters'], timeline.Timeline.from_data(track).document() if track else None)


def atomic_json(path, value):
    temp = path.with_suffix('.tmp')
    temp.write_text(json.dumps(value, indent=2, ensure_ascii=False) + '\n')
    temp.replace(path)


def layer_data(project):
    return dict(layerRevision=project.revision, layerValues=project.values)


EDIT_ROUTES = {'/layers', '/stickers', '/timeline', '/sequence', '/parameters'}


class Session:
    def __init__(self, root):
        self.store = scene.Store(root)
        self.store.cache.mkdir(exist_ok=True)
        self.worker = Worker(root)
        self.status = dict(busy=True, error=None)
        self.job = None
        self.playhead = None
        self.documents = set()
        self.lock = Lock()
        self.closed = Event()
        self.thread = Thread(target=self.watch, daemon=True)
        self.thread.start()

    def close(self):
        with self.lock:
            self.closed.set()
            job = self.job
        terminate(job)
        self.worker.reload(None, False)
        self.thread.join(timeout=4)

    def changes(self):
        root = self.store.root
        files = {root / p for p in self.documents}
        for folder in ('assets', 'scenes', 'effects', 'analysis'):
            files.update(p for p in (root / folder).rglob('*') if p.is_file() and '__pycache__' not in p.parts)
        files.update(p for p in root.iterdir() if p.suffix.lower() in ('.py', '.html', '.svg'))
        return plate(self.store.read()[0]), sorted((str(p), p.stat().st_mtime_ns, p.stat().st_size) for p in files if p.exists())

    def watch(self):
        status = self.status
        last = None
        while not self.closed.wait(.4):
            try:
                now = self.changes()
            except (ValueError, TypeError, KeyError, OSError) as exc:
                with self.lock:
                    status.update(busy=False, error=str(exc))
                last = None
                continue
            if now == last:
                continue
            last = now
            with self.lock:
                status.update(busy=True, error=None)
            version = str(time.time_ns())
            target = self.store.cache / (version + '.mp4')
            try:
                with self.lock:
                    if self.closed.is_set():
                        return
                    focus = []
                    if self.playhead is not None and status.get('version'):
                        status['focus'] = dict(version=version, time=self.playhead)
                        focus = ['--focus', str(self.playhead)]
                    job = self.job = subprocess.Popen(
                        [sys.executable, '-B', '-m', 'cutrepo.render', str(target), '--preview', '--interactive', *focus],
                        cwd=self.store.root, start_new_session=True, stdout=subprocess.DEVNULL,
                        stderr=subprocess.PIPE, text=True)
                _, errors = job.communicate()
                if self.closed.is_set():
                    return
                if job.returncode:
                    raise RuntimeError(errors[-2000:])
                meta = json.loads(target.with_suffix('.json').read_text())
                if self.changes() != now:
                    last = None
                    continue
                # Path-backed layers can live outside the standard watched directories.
                documents = {field['content']['path'] for item in meta['layers']
                             for field in (item.get('media') or {}).get('fields', {}).values()
                             if field.get('content') and field['content']['path'].lower().endswith(('.html', '.svg'))}
                if documents != self.documents:
                    self.documents = documents
                    last = self.changes()
                with self.lock:
                    if self.closed.is_set():
                        return
                    self.worker.reload(version, bool(meta["controls"]) or any(i.get("component") for i in meta["layers"]))
                    status.update(version=version, meta=meta, busy=False, plate=now[0])
                for old in sorted(self.store.cache.glob('[0-9]*.mp4'))[:-2]:
                    for image in self.store.cache.glob(old.stem + '.*.png'):
                        image.unlink(missing_ok=True)
                    old.with_suffix('.jpg').unlink(missing_ok=True)
                    for sheet in self.store.cache.glob(old.stem + '.*.webp'):
                        sheet.unlink(missing_ok=True)
                    old.with_suffix('.motion.json').unlink(missing_ok=True)
                    old.unlink(missing_ok=True)
                    old.with_suffix('.json').unlink(missing_ok=True)
            except Exception as exc:
                with self.lock:
                    status.update(busy=False, error=str(exc))
            finally:
                with self.lock:
                    status.pop('focus', None)
                    target.with_suffix('.focus.jpg').unlink(missing_ok=True)
                    target.with_suffix('.focus.tmp').unlink(missing_ok=True)

    def read_notes(self):
        path = self.store.cache / 'notes.json'
        return json.loads(path.read_text()) if path.exists() else []

    def save(self, name, value):
        atomic_json(self.store.cache / (name + '.json'), value)

    def current_project(self, data):
        status = self.status
        if (status['busy'] or not status.get('version') or status.get('error')
                or data['version'] != status['version']):
            raise scene.Conflict('预览版本已更新')
        state = self.store.read()
        if data['revision'] != state[1] or plate(state[0]) != status['plate']:
            raise scene.Conflict('工程已更新')
        return Project(status['meta'], state, store=self.store)

    def edit_project(self, path, data):
        """Apply one transaction under the server lock. Sequence drafts never persist."""
        status = self.status
        project = self.current_project(data)
        result = {'ok': True}
        if path == '/stickers':
            if 'remove' in data or 'duplicate' in data:
                key = data.get('remove', data.get('duplicate'))
                if key not in project.values:
                    raise ValueError('未知图层')
                if 'remove' in data:
                    project.delete(key)
                    key = None
                else:
                    key = project.duplicate(key).id
            else:
                image = base64.b64decode(data['image'], validate=True)
                key = project.add_image(image, data['name'], data['anchor'], data['start']).id
            result['selected'] = key
        elif path == '/layers':
            if not data['values']:
                raise ValueError('空图层调整')
            for key, style in data['values'].items():
                project.update(key, **style)
        elif path == '/parameters':
            for key, value in ui.validate_all(status['meta']['controls'], data['values']).items():
                project.set_parameter(key, value)
        elif path in ('/timeline', '/sequence'):
            project.set_timeline(timeline.Timeline(**data['timeline']))
            if path == '/sequence':
                focus = project.edit(**data['command'])
                return dict(timeline=project.timeline.data(), selected=focus.id)
        project.save()
        if path in ('/timeline', '/parameters'):
            status.update(busy=plate(self.store.read()[0]) != status['plate'], error=None)
        else:
            result.update(layer_data(project))
        return result
