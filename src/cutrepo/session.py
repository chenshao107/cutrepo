"""A project session owns its watcher, render jobs, review files and revision."""
import base64
from copy import deepcopy
import json
import math
from pathlib import Path
from typing import NamedTuple
import subprocess
import sys
from tempfile import TemporaryDirectory
from threading import Event, Lock, Thread
import time

from . import audio, documents, scene, timeline, ui
from .project import Project
from .operations import Operations, cut_label, layer_label
from .playback import Playback
from .worker import Worker, terminate


def plate(state):
    track = state['timeline']
    visual = {k: v for k, v in state.get('settings', {}).items() if k not in ('crf', 'preset')}
    return (visual, state['parameters'], track or None)


def atomic_json(path, value):
    temp = path.with_suffix('.tmp')
    temp.write_text(json.dumps(value, indent=2, ensure_ascii=False) + '\n')
    temp.replace(path)


def layer_data(project):
    return dict(layerRevision=project.revision, layerValues=project.values,
                settings=project.settings.values(), fpsLocked=project.fps_locked)


EDIT_ROUTES = {'/candidate', '/groups', '/settings', '/defaults', '/export', '/layers', '/stickers', '/timeline', '/sequence', '/parameters'}


class PlayingCut(NamedTuple):
    version: str
    id: str
    revision: str
    meta: dict
    playback: Playback


class Session:
    def __init__(self, root):
        self.store = scene.Store(root)
        self.store.cache.mkdir(exist_ok=True)
        self.worker = Worker(root)
        self.decode_audio = audio.decoder()
        self.status = dict(busy=True, error=None, stale=False)
        self.job = self.export_job = None
        self.playhead = None
        self.base_meta = self.playback = self.cut_state = None
        self.cut_deadline = 0.
        self.previous_playback = self.base_view = None
        self.operations = Operations(self.store.root)
        self.manual = (self.store.cache / 'manual-preview').is_file()
        self.pause_until = 0.
        self.refresh = False
        self.cancelled = False
        self.published = self.view = None
        self.dependencies = set()
        self.meter = Lock()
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

    def changes(self, state):
        root = self.store.root
        return (plate(state[0]), {name: documents.stamp(root / name)
                                  for name in self.dependencies | {'main.py'}})

    def preview(self):
        remaining = max(0, math.ceil(self.pause_until - time.monotonic()))
        return dict(mode='manual' if self.manual else 'auto', paused=bool(remaining),
                    remaining=remaining, stale=self.status.get('stale', False))

    def configure_preview(self, action, seconds=600):
        """The user preference survives restarts. A temporary hold never does."""
        with self.lock:
            if action in ('auto', 'manual'):
                marker = self.store.cache / 'manual-preview'
                if action == 'manual':
                    marker.touch()
                else:
                    marker.unlink(missing_ok=True)
                self.manual = action == 'manual'
            elif action == 'pause':
                if type(seconds) is not int or not 1 <= seconds <= 86400:
                    raise ValueError('暂停时长应为 1 至 86400 秒')
                self.pause_until = time.monotonic() + seconds
            elif action == 'resume':
                self.pause_until = 0.
            elif action == 'refresh':
                self.refresh = True
                self.status['busy'] = True
            else:
                raise ValueError('未知预览操作')
            # Cancelling a preview never interrupts the separate export process.
            job = None
            if action == 'pause' or (action == 'manual' and self.view is not None):
                self.refresh = False
                if self.job:
                    self.cancelled = True
                    job = self.job
            result = self.preview()
        terminate(job)
        return result

    def display_project(self):
        """Keep the last coherent timeline and overlays while new inputs are pending."""
        return Project(self.status['meta'], self.view, store=self.store)

    def watch(self):
        status = self.status
        attempted = None
        while not self.closed.wait(.4):
            target = None
            try:
                with self.lock:
                    state = self.store.read()
                    now = self.changes(state)
                    paused = self.pause_until > time.monotonic()
                    changed = now != self.published
                    if not changed and not paused:
                        self.view = state  # layer-only edits require no video build
                        if self.cut_state:
                            self.clear_cut()
                    status['stale'] = self.view is not None and (changed or self.view[1] != state[1])
                    if not self.refresh:
                        if not changed:
                            status.update(busy=False, error=None)
                            attempted = now
                            continue
                        if (now == attempted or paused or (self.manual and self.view is not None)
                                or (self.cut_state and time.monotonic() < self.cut_deadline)):
                            status['busy'] = False
                            continue
                    self.refresh = self.cancelled = False
                    status.update(busy=True, error=None)
                    attempted = now
                    version = str(time.time_ns())
                    target = self.store.cache / (version + '.mp4')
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
                with self.lock:
                    self.job = None
                    if self.closed.is_set():
                        return
                    if self.cancelled:
                        attempted = None
                        status['busy'] = self.refresh
                        continue
                    report = target.with_suffix('.inputs.json')
                    inputs = json.loads(report.read_bytes()) if report.exists() else {}
                    if job.returncode:
                        inputs = {**now[1], **inputs}
                    attempted = (now[0], {**inputs, 'main.py': now[1]['main.py']})
                    state = self.store.read()
                    previous = self.dependencies
                    self.dependencies = set(inputs)
                    if self.changes(state) != attempted:
                        self.dependencies = previous
                        attempted = None
                        continue
                    if job.returncode:
                        raise RuntimeError(errors[-2000:])
                    meta = json.loads(target.with_suffix('.json').read_text())
                    self.worker.reload(version, bool(meta["controls"]) or any(i.get("component") for i in meta["layers"]))
                    self.decode_audio = audio.decoder()
                    self.published, self.view = attempted, state
                    # Keep the playing transport alive until the client pauses.
                    self.previous_playback = None
                    if self.playback and self.cut_state == (state[1], attempted):
                        self.retain_playback()
                    self.base_meta = meta
                    self.clear_cut()
                    status.update(version=version, meta=meta, busy=self.refresh, stale=False)
                for old in sorted(self.store.cache.glob('[0-9]*.mp4'))[:-2]:
                    self.cleanup(old)
            except Exception as exc:
                with self.lock:
                    self.job = None
                    status.update(busy=False, error=str(exc), stale=self.view is not None)
            finally:
                if target is not None:
                    with self.lock:
                        status.pop('focus', None)
                    if status.get('version') != version:
                        self.cleanup(target)
                    else:
                        for suffix in ('.inputs.json', '.focus.jpg', '.focus.tmp'):
                            target.with_suffix(suffix).unlink(missing_ok=True)

    @staticmethod
    def cleanup(target):
        for file in target.parent.glob(target.stem + '.*'):
            if file.suffix in {'.mp4', '.mp3', '.jpg', '.json', '.png', '.webp', '.tmp'} and file.is_file():
                file.unlink(missing_ok=True)

    def retain_playback(self):
        if self.playback:
            cut = self.status['cut']
            self.previous_playback = PlayingCut(self.status['version'], cut['id'], cut['revision'],
                                                self.base_meta, self.playback)

    def clear_cut(self):
        self.status.pop('cut', None)
        self.status['meta'] = self.base_meta
        self.cut_state = self.playback = None

    def cut_project(self, data):
        """Only the editor's own saved cuts may advance ahead of the plate."""
        state = self.store.read()
        version = self.status.get('version')
        if (not self.base_meta or self.pause_until > time.monotonic()
                or state[1] != data['revision'] or (data['version'] != version and
                    not self.matches_playback(data['version'], data['revision']))):
            raise scene.Conflict('剪辑版本已变化')
        if self.cut_state:
            if (state[1], self.changes(state)) != self.cut_state:
                raise scene.Conflict('工程已从别处修改')
        else:
            self.require_current(version)
            if self.changes(state) != self.published:
                raise scene.Conflict('工程已更新')
        meta = self.base_meta
        if self.cut_state:
            meta = dict(meta, timeline=self.status['cut']['timeline'])
        return Project(meta, state, store=self.store)

    def matches_playback(self, version, revision):
        previous = self.previous_playback
        return bool(previous and previous.version == version and previous.revision == revision
                    and self.view[1] == revision and not self.cut_state)

    def cut(self, data):
        """Apply a command or restore a saved scene, preserving instant playback."""
        project = self.cut_project(data)
        before = deepcopy(project._data)
        previous = project.timeline.data()
        command = data['command']
        inputs = self.published[1]
        raw = self.base_meta['playback']

        def prepare(edit):
            playback = Playback(edit, self.base_meta, self.status['version'], self.store, self.decode_audio)
            projected = edit.metadata(deepcopy(raw['controls']), raw['chapters'])
            return playback, projected

        if command['op'] in ('undo', 'redo', 'jump'):
            with self.operations.travel(project, inputs, command) as (saved, selected):
                rebuild = plate(saved)[:2] != self.published[0][:2]
                if not rebuild:
                    base = project.timeline
                    edit = (timeline.Timeline.from_data(saved['timeline'], base.shots)
                            if saved['timeline'] else timeline.Timeline(base.fps, base.frames, shots=base.shots))
                    Project(dict(self.base_meta, timeline=edit.data()), (saved, project.revision), store=self.store)
                    playback, projected = prepare(edit)
                    if selected not in edit.ids:
                        selected = command.get('id') if command.get('id') in edit.ids else edit.ids[0]
            if rebuild:
                # The current plate has different controls or canvas geometry.
                if self.cut_state:
                    self.view = self.base_view
                self.clear_cut()
                self.status.update(stale=True, busy=not self.manual, error=None)
                return None
            project._data = saved
        else:
            if command['op'] == 'duplicate' and data.get('withAttached'):
                selected = project.duplicate(command['id'], with_attached=True).id
            else:
                selected = project.edit(**command).id
            edit = project.timeline
            if edit.data() == previous:
                return selected
            playback, projected = prepare(edit)
            self.operations.save(project, inputs, before, cut_label(command, previous), command.get('id'))
        state = project._data, project.revision
        changed = plate(state[0]) != self.published[0]
        self.status.update(stale=changed, error=None)
        self.retain_playback()
        if not changed:
            self.view = state
            self.clear_cut()
        else:
            if not self.cut_state:
                self.base_view = self.view
            self.cut_deadline = time.monotonic() + 1.2
            self.cut_state = project.revision, (plate(state[0]), self.published[1])
            self.status['cut'] = dict(id=str(time.time_ns()), revision=project.revision,
                                      timeline=edit.data(), runs=playback.runs,
                                      background=raw['background'])
            if playback.runs:
                self.playback = playback
                self.view = state
                self.status['meta'] = dict(self.base_meta, **projected, duration=edit.length/edit.fps)
            else:
                self.playback = None
                self.view = self.base_view
                self.status["meta"] = self.base_meta
        if self.job and not self.cancelled:
            self.cancelled = True
            Thread(target=terminate, args=(self.job,), daemon=True).start()
        return selected

    def require_current(self, version):
        status = self.status
        if (status['busy'] or not status.get('version') or status.get('error')
                or self.pause_until > time.monotonic() or status['stale']
                or version != status['version']):
            raise scene.Conflict('请恢复或更新预览后再编辑')

    def save(self, name, value):
        atomic_json(self.store.cache / (name + '.json'), value)

    def current_project(self, data):
        status = self.status
        self.require_current(data['version'])
        state = self.store.read()
        if data['revision'] != state[1] or self.changes(state) != self.published:
            raise scene.Conflict('工程已更新')
        return Project(status['meta'], state, store=self.store)

    def edit_project(self, path, data):
        """Apply one transaction under the server lock. Sequence drafts never persist."""
        status = self.status
        project = self.current_project(data)
        result = {'ok': True}
        before = deepcopy(project._data)
        intermediate = []
        label = {'/candidate': '调整候选片段', '/settings': '修改工程设置', '/parameters': '应用脚本参数',
                 '/timeline': '编辑时间线', '/groups': '调整编组'}.get(path)
        if path == '/candidate':
            project.set_candidate(data['key'], selected=data['selected'], shots=data['shots'])
        elif path == '/settings':
            project.configure(**data['values'])
        elif path == '/defaults':
            from .settings import save_defaults
            save_defaults(project.settings)
            return result
        elif path == '/export':
            if status.get('delivery', {}).get('busy'):
                raise ValueError('已有导出任务')
            from .editions import selected
            batch = selected(project, data['editions']) if 'editions' in data else None
            status['delivery'] = dict(busy=True)
            if batch:
                task = Thread(target=self.batch, args=(project, batch, self.published), daemon=True)
            else:
                task = Thread(target=self.export, args=(project,), daemon=True)
            task.start()
            return result
        elif path == '/groups':
            op = data['op']
            if op == 'create':
                from uuid import uuid4
                key = 'group_' + uuid4().hex
                project.group(key, data['name'], data['members'])
            else:
                key = data['group']
                if key not in project.groups:
                    raise ValueError('未知编组')
                if op == 'duplicate':
                    key = project.duplicate(key).id
                elif op == 'mix':
                    project.mix_group(key, **data['changes'])
                elif op == 'transform':
                    project.transform_group(key, **data['changes'])
                elif op == 'ungroup':
                    project.ungroup(key)
                else:
                    raise ValueError('未知编组操作')
            result['selected'] = project.groups[key]['members'][0] if key in project.groups else None
        elif path == '/stickers':
            label = '添加贴图 · ' + str(data.get('name', 'PNG'))[:40]
            if 'remove' in data or 'duplicate' in data:
                key = data.get('remove', data.get('duplicate'))
                if key not in project.values:
                    raise ValueError('未知图层')
                label = ('删除' if 'remove' in data else '复制') + ' · ' + project.objects[key].name[:40]
                if 'remove' in data:
                    project.delete(key)
                    key = None
                else:
                    key = project.duplicate(key).id
            else:
                image = base64.b64decode(data['image'], validate=True)
                anchor, start = data['anchor'], data['start']
                if anchor == 'clip':
                    from bisect import bisect_right
                    edit = project.timeline
                    if type(start) is not int or not 0 <= start < edit.length:
                        raise ValueError('无效播放头')
                    i = bisect_right(edit.offsets, start) - 1
                    anchor = timeline.clip(edit.ids[i])
                    start += edit.segments[i][0] - edit.offsets[i] - edit.bindings[i][anchor.id]
                key = project.add_image(image, data['name'], anchor, start).id
            result['selected'] = key
        elif path == '/layers':
            if not data['values']:
                raise ValueError('空图层调整')
            # Replay validated draft deltas in memory. Only the final scene is published.
            steps = data.get('steps', [])
            if not isinstance(steps, list) or len(steps) > self.operations.limit:
                raise ValueError('图层历史过长')
            draft = project
            if steps:
                draft = Project(project._meta, (deepcopy(before), project.revision), store=self.store)
            for changes in steps:
                if not changes:
                    raise ValueError('空历史操作')
                name = layer_label(draft, changes)
                for key, style in changes.items():
                    draft.update(key, **style)
                intermediate.append((name, deepcopy(draft._data)))
            label = layer_label(draft, data['values'])
            for key, style in data['values'].items():
                project.update(key, **style)
        elif path == '/parameters':
            for key, value in ui.validate_all(status['meta']['controls'], data['values']).items():
                project.set_parameter(key, value)
        elif path in ('/timeline', '/sequence'):
            existing = {k for row in project.timeline.bindings for k in row}
            project.set_timeline(timeline.Timeline.from_data(data['timeline'], project.timeline.shots))
            pending = data.get('attachments', {})
            if pending.keys() & existing:
                raise ValueError('不能将副本绑定到已有片段')
            if path == '/sequence':
                command = data['command']
                tracks = {}
                if command['op'] == 'duplicate' and data.get('withAttached'):
                    tracks = project.attachments(command['id'], pending)
                focus = project.edit(**command)
                if tracks:
                    pending[focus.id] = tracks
                return dict(timeline=project.timeline.data(), selected=focus.id, attachments=pending)
            if pending:
                project.copy_attachments(pending)
        if label is None:
            raise ValueError('未知编辑操作')
        self.operations.save(project, self.published[1], before, label, intermediate=intermediate)
        state = self.store.read()
        if plate(state[0]) != self.published[0]:
            status.update(stale=True, busy=not self.manual, error=None)
            result['deferred'] = self.manual
        else:
            self.view = state
            result.update(layer_data(project))
        return result

    def batch(self, project, plans, snapshot):
        from .editions import run

        def start(*args, **kwargs):
            with self.lock:
                if self.closed.is_set():
                    raise RuntimeError('工程已关闭')
                if self.changes(self.store.read()) != snapshot:
                    raise ValueError('工程依赖已改变，请刷新后重试')
                self.export_job = subprocess.Popen(*args, **kwargs)
                return self.export_job

        def progress(name, rows):
            with self.lock:
                self.status['delivery'] = dict(busy=True, active=name, results=rows)
        try:
            result = dict(results=run(project, plans, start=start, progress=progress))
        except Exception as exc:
            result = dict(error=str(exc))
        with self.lock:
            self.export_job = None
            self.status['delivery'] = dict(busy=False, **result)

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
