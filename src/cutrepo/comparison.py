"""Read two frozen source trees. Only explicit comparison runs trusted project code."""
import base64
from concurrent.futures import ThreadPoolExecutor
from io import BytesIO
import json
import math
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
from threading import BoundedSemaphore

from .checkpoints import Checkpoints, SKIP
from .history import ts_footage
from .scene import Conflict, digest
from .worker import terminate

MEDIA = set('.mp4 .mkv .mov .avi .webm .m4v .flv .mp3 .m4a .aac .wav .flac .ogg '
            '.png .jpg .jpeg .gif .webp .avif .ttf .otf .woff .woff2'.split())
_slots = BoundedSemaphore(1)


def _media(root):
    for folder, dirs, files in os.walk(root):
        dirs[:] = [d for d in dirs if not d.startswith('.') and d not in SKIP
                   and not (Path(folder)/d/'.git').exists()]
        for name in files:
            path = Path(folder) / name
            if (not name.startswith('.') and not path.is_symlink() and path.is_file()
                    and (path.suffix.lower() in MEDIA or ts_footage(path))):
                rel = path.relative_to(root)
                if rel.parent != Path('stickers') or rel.suffix.lower() != '.png':
                    yield rel


def _worktree(root, files, shared, second):
    # Materialize only managed blobs, without checking out unrelated files, running
    # Git filters or registering a worktree that might survive an interrupted job.
    if 'main.py' not in files:
        raise ValueError('版本缺少 main.py')
    with TemporaryDirectory(dir=root.parent, prefix='.cutrepo-compare-') as folder:
        cwd = Path(folder)
        for name, raw in files.items():
            dest = cwd / name
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_bytes(raw)
        for name in shared:
            dest = cwd / name
            if not dest.exists():
                dest.parent.mkdir(parents=True, exist_ok=True)
                dest.symlink_to(root / name)
        # Local asset aliases are machine-specific. Copy only the small path records.
        aliases = root / '.review/assets/local'
        for path in aliases.glob('*'):
            if path.is_file() and not path.is_symlink() and path.stat().st_size < 16384:
                dest = cwd / path.relative_to(root)
                dest.parent.mkdir(parents=True, exist_ok=True)
                dest.write_bytes(path.read_bytes())
        result = cwd / '.comparison.json'
        with subprocess.Popen([sys.executable, '-B', '-m', 'cutrepo.comparison', str(root),
                               str(second)], cwd=cwd, stdin=subprocess.DEVNULL,
                              stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                              start_new_session=True) as child:
            try:
                child.wait(timeout=60)
            except subprocess.TimeoutExpired:
                terminate(child)
                raise ValueError('单帧渲染超时') from None
        if not result.is_file() or child.returncode:
            raise ValueError('无法加载该版本，请核对脚本、素材和依赖')
        return json.loads(result.read_bytes())


def _describe(project):
    # Compare resolved properties (including script defaults), not source text.
    source_keys = {s['id'] for s in project._meta['controls'] if s['kind'] == 'source'}
    objects = {}
    for key, item in project.objects.items():
        desc = item.describe()
        fields = dict(parent=item.parent, anchor=item.anchor, clipId=item.clip_id,
                      name=item.name, prototype=item.prototype)
        if item.kind == 'clip':
            timing = desc['components']['timing']
            origin = project.timeline.origin(timing['start'])
            if origin:
                fields.update(recording=origin['path'], sourceFrame=origin['frame'])
        if desc['group']:
            fields.update(hidden=desc['group']['hidden'], members=desc['group']['members'])
        for component, props in desc['components'].items():
            for name, value in props.items():
                if component == 'sources' or (component == 'parameters' and
                        (key+'.'+name in source_keys or name in source_keys)):
                    fields['content.'+name] = digest(str(value).encode())
                else:
                    fields[component+'.'+name] = value
        objects[key] = dict(name=item.name, kind=item.kind, fields=fields)
    return dict(objects=objects, settings=project.settings.values())


def _render(second):
    from .runtime import build
    from .render import preview_image
    project, source, stack = build()
    try:
        edit = project.timeline
        result = _describe(project)
        frame = math.floor(second*edit.fps + 1e-7)
        result.update(duration=edit.length/edit.fps, fps=edit.fps, frame=frame)
        if frame >= edit.length:
            result['error'] = '该版本在此时间已结束'
        else:
            clip = stack.apply(edit.apply(source), project=project)
            image = preview_image(clip, frame/edit.fps)
            image.thumbnail((1600, 900))
            with BytesIO() as stream:
                image.save(stream, format='PNG')
                result['image'] = 'data:image/png;base64,' + base64.b64encode(stream.getvalue()).decode()
        return result
    finally:
        stack.close()
        source.close()


def changes(left, right):
    rows = []
    def compare(key, name, kind, before, after):
        fields = []
        for k in sorted(before.keys() | after.keys()):
            if before.get(k) == after.get(k):
                continue
            if k.startswith('content.'):
                fields.append(dict(field=k, content=True))
            else:
                fields.append(dict(field=k, before=before.get(k), after=after.get(k)))
        if fields:
            rows.append(dict(id=key, name=name, kind=kind, op='修改', fields=fields))
    compare(None, '工程设置', 'settings', left['settings'], right['settings'])
    a, b = left['objects'], right['objects']
    for k in sorted(a.keys() | b.keys()):
        if k in a and k in b and a[k]['kind'] == b[k]['kind']:
            compare(k, b[k]['name'], b[k]['kind'], a[k]['fields'], b[k]['fields'])
        else:
            for source, op in ((a, '删除'), (b, '新增')):
                if k in source:
                    rows.append(dict(id=k, name=source[k]['name'], kind=source[k]['kind'], op=op, fields=[]))
    return rows


def compare(root, *, id, time, other=None, against=None):
    if type(time) not in (int, float) or not 0 <= time < 1e9:
        raise ValueError('请指定有效的成片秒数')
    cp = Checkpoints(root)
    if not _slots.acquire(blocking=False):
        raise ValueError('已有对比正在进行，请稍后重试')
    try:
        with cp._locked():
            a = cp._read(id)
            b = cp._read(other) if other is not None else cp._scan()
            if other is None and against is not None and against != cp.revision(b):
                raise Conflict('工程已改变，请更新版本')
        shared = list(_media(cp.root))
        with ThreadPoolExecutor(max_workers=2) as pool:
            jobs = [pool.submit(_worktree, cp.root, files, shared, time) for files in (a, b)]
            left, right = [job.result() for job in jobs]
        rows = changes(left, right) if 'objects' in left and 'objects' in right else None
        for item in (left, right):
            item.pop('objects', None)
            item.pop('settings', None)
        return dict(left=left, right=right, changes=rows, time=time)
    finally:
        _slots.release()


if __name__ == '__main__':
    from . import documents
    documents.shared_root = Path(sys.argv[1])
    try:
        result = _render(float(sys.argv[2]))
    except Exception as exc:
        result = dict(error=f'{type(exc).__name__} · 请检查此版本的素材、脚本和依赖')
    Path('.comparison.json').write_text(json.dumps(result, ensure_ascii=False, allow_nan=False))
