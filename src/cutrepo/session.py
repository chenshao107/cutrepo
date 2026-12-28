"""A project session owns its watcher, render jobs, review files and revision."""
import base64
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
from threading import Event, Lock, Thread
import time

from . import audio, documents, scene, timeline, ui
from .project import Project
from .worker import Worker, terminate


def plate(state):
    track = state['timeline']
    visual = {k: v for k, v in state.get('settings', {}).items() if k not in ('crf', 'preset')}
    return (visual, state['parameters'], timeline.Timeline.from_data(track).document() if track else None)


def atomic_json(path, value):
    temp = path.with_suffix('.tmp')
    temp.write_text(json.dumps(value, indent=2, ensure_ascii=False) + '\n')
    temp.replace(path)


def layer_data(project):
    return dict(layerRevision=project.revision, layerValues=project.values,
                settings=project.settings.values(), fpsLocked=project.fps_locked)


EDIT_ROUTES = {'/settings', '/defaults', '/export', '/layers', '/stickers', '/timeline', '/sequence', '/parameters'}


class Session:
    def __init__(self, root):
        self.store = scene.Store(root)
        self.store.cache.mkdir(exist_ok=True)
        self.worker = Worker(root)
        self.decode_audio = audio.decoder()
        self.status = dict(busy=True, error=None)
        self.job = self.export_job = None
        self.playhead = None
        self.dependencies = set()
        self.lock = Lock()
        self.closed = Event()
        self.thread = Thread(target=self.watch, daemon=True)
        self.thread.start()

    def close(self):
        with self.lock:
            self.closed.set()
            job = self.job
        terminate(job)
        terminate(self.export_job)
        self.worker.reload(None, False)
        self.thread.join(timeout=4)

    def changes(self):
        root = self.store.root
        files = set(root.glob("*.py"))
        for folder in ('assets', 'scenes', 'effects', 'analysis'):
            files.update(p for p in (root / folder).rglob('*') if p.is_file() and '__pycache__' not in p.parts)
        return (plate(self.store.read()[0]), {p: documents.stamp(p) for p in files},
                {name: documents.stamp(root / name) for name in self.dependencies})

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
                report = target.with_suffix('.inputs.json')
                inputs = json.loads(report.read_bytes()) if report.exists() else {}
                # Compare one post-build snapshot with what the renderer actually read.
                # Keep prior inputs on failure so fixing any of them can trigger recovery.
                if job.returncode:
                    inputs = {**now[2], **inputs}
                self.dependencies = set(inputs)
                last = (now[0], now[1], inputs)
                if self.changes() != last:
                    last = None
                    continue
                if job.returncode:
                    raise RuntimeError(errors[-2000:])
                meta = json.loads(target.with_suffix('.json').read_text())
                with self.lock:
                    if self.closed.is_set():
                        return
                    self.worker.reload(version, bool(meta["controls"]) or any(i.get("component") for i in meta["layers"]))
                    self.decode_audio = audio.decoder()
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
                    target.with_suffix('.inputs.json').unlink(missing_ok=True)
                    target.with_suffix('.focus.jpg').unlink(missing_ok=True)
                    target.with_suffix('.focus.tmp').unlink(missing_ok=True)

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
        if path == '/settings':
            project.configure(**data['values'])
        elif path == '/defaults':
            from .settings import save_defaults
            save_defaults(project.settings)
            return result
        elif path == '/export':
            if status.get('delivery', {}).get('busy'):
                raise ValueError('已有导出任务')
            status['delivery'] = dict(busy=True)
            Thread(target=self.export, args=(project,), daemon=True).start()
            return result
        elif path == '/stickers':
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
        if path in ('/timeline', '/parameters', '/settings'):
            status.update(busy=plate(self.store.read()[0]) != status['plate'], error=None)
        else:
            result.update(layer_data(project))
        return result

    def export(self, project):
        from .cli import publish
        folder = self.store.root / 'output'
        names = dict(delivery='final.mp4', review='review.mp4', lossless='master.mkv')
        name = names[project.settings.preset]
        try:
            folder.mkdir(exist_ok=True)
            if folder.is_symlink():
                raise ValueError('导出目录不能是符号链接')
            with TemporaryDirectory(dir=folder, prefix='.cutrepo-') as tmp:
                staged = Path(tmp) / name
                with self.lock:
                    if self.closed.is_set():
                        return
                    job = self.export_job = subprocess.Popen(
                        [sys.executable, '-B', '-m', 'cutrepo.render', str(staged),
                         '--revision', project.revision], cwd=self.store.root,
                        start_new_session=True, stdout=subprocess.DEVNULL,
                        stderr=subprocess.PIPE, text=True)
                _, errors = job.communicate()
                if job.returncode:
                    raise RuntimeError(errors[-1200:] or '导出失败')
                result = dict(file=publish(staged, folder/name).name)
        except Exception as exc:
            result = dict(error=str(exc))
        with self.lock:
            self.export_job = None
            self.status['delivery'] = dict(busy=False, **result)
