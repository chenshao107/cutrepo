"""Local, content-addressed authoring snapshots. Never import a project's scripts."""
from contextlib import ExitStack, contextmanager
from datetime import datetime, timezone
import fcntl
import json
import os
from pathlib import Path
import re
from tempfile import NamedTemporaryFile

from . import feedback
from .scene import Conflict, Store, digest


SKIP = {'node_modules', 'venv', '__pycache__', 'analysis', 'output', 'dist', 'build', 'xdg', 'config'}
SOURCE = {'.py', '.html', '.htm', '.css', '.svg', '.js', '.ts', '.glsl', '.ass', '.srt', '.vtt'}


STATE = {'assets.lock', 'scene.json', 'parameters.json', 'timeline.json', 'layers.json', 'stickers/index.json'}


def _include(path):
    return (not path.is_absolute() and not any(p.startswith('.') or p in SKIP for p in path.parts)
            and (str(path) in STATE or path.suffix.lower() in SOURCE
                 or (path.parent == Path('stickers') and path.suffix.lower() == '.png')))


def _json(obj):
    return json.dumps(obj, ensure_ascii=False, sort_keys=True).encode()


def _write(path, raw):
    path.parent.mkdir(parents=True, exist_ok=True)
    with NamedTemporaryFile(dir=path.parent, delete=False) as tmp:
        tmp.write(raw)
        tmp.flush()
        os.fsync(tmp.fileno())
    try:
        if path.is_file():
            os.chmod(tmp.name, path.stat().st_mode & 0o777)
        os.replace(tmp.name, path)
    finally:
        Path(tmp.name).unlink(missing_ok=True)


class Checkpoints:
    def __init__(self, root='.'):
        self.store = Store(root)
        self.root = self.store.root
        self.home = self.root / '.cutrepo' / 'checkpoints'
        self.blobs = self.home / 'blobs'
        self.index = self.home / 'index'

    def _safe(self, path):
        if path.resolve() != path or not path.is_relative_to(self.root):
            raise ValueError(f'检查点路径不能经过符号链接 {path}')
        return path

    @contextmanager
    def _locked(self):
        if not self.root.is_dir():
            raise ValueError('工程目录不存在')
        with ExitStack() as stack:
            for name in ('scene.lock', 'assets/write.lock'):
                path = self._safe(self.store.cache / name)
                path.parent.mkdir(exist_ok=True, parents=True)
                lock = stack.enter_context(path.open('a'))
                fcntl.flock(lock, fcntl.LOCK_EX)
            self._safe(self.index)
            self._safe(self.blobs)
            yield

    def _scan(self):
        files = {}
        def fail(error):
            raise error
        for folder, dirs, names in os.walk(self.root, onerror=fail):
            dirs[:] = [d for d in dirs if not d.startswith('.') and d not in SKIP
                       and not (Path(folder)/d).is_symlink()]
            for name in names:
                path = Path(folder) / name
                relative = path.relative_to(self.root)
                if _include(relative):
                    if not self._safe(path).is_file():
                        raise ValueError(f'无效工程文件 {relative}')
                    files[str(relative)] = digest(path.read_bytes())
        return files

    def _blob(self, key):
        if not re.fullmatch('[0-9a-f]{64}', key):
            raise ValueError('无效的文件摘要')
        return self._safe(self.blobs / key)

    def _read(self, key):
        if not re.fullmatch('[0-9a-f]{24}', key):
            raise ValueError('无效的检查点 ID')
        raw = self._safe(self.index / key).read_bytes()
        if digest(raw)[:24] != key:
            raise ValueError('检查点清单已损坏')
        data = json.loads(raw)
        for name in data['files']:
            if not _include(Path(name)) or str(Path(name)) != name:
                raise ValueError('无效的工程文件名')
            self._safe(self.root / name)
        return data

    def _capture(self, label, files, notes):
        if not isinstance(label, str) or not label.strip() or len(label) > 160:
            raise ValueError('请填写 1 至 160 字的检查点名称')
        for name, key in files.items():
            blob = self._blob(key)
            if not blob.exists():
                raw = self._safe(self.root / name).read_bytes()
                if digest(raw) != key:
                    raise Conflict('保存检查点期间文件已改变')
                _write(blob, raw)
            elif digest(blob.read_bytes()) != key:
                raise ValueError('检查点内容已损坏')
        if files != self._scan():
            raise Conflict('工程已更新，请重新检查')
        data = dict(label=label, time=datetime.now(timezone.utc).isoformat(),
                    notes=notes, files=files)
        raw = _json(data)
        key = digest(raw)[:24]
        _write(self.index / key, raw)
        return dict(id=key, label=label, time=data['time'], notes=notes,
                    revision=digest(_json(files)))

    def _objects(self, files, path=None):
        if 'scene.json' not in files:
            return {}
        try:
            data = json.loads((path or self._blob(files['scene.json'])).read_bytes())
            result = {}
            for section in ('overrides', 'parameters', 'copies', 'groups'):
                for key, value in data.get(section, {}).items():
                    result.setdefault(key, {})[section] = value
            for key in data.get('removed', []):
                result.setdefault(key, {})['removed'] = True
            for key in data.get('hiddenGroups', []):
                result.setdefault(key, {})['hidden'] = True
            for img in data.get('images', []):
                result.setdefault(img['id'], {})['image'] = img
            for key in ('timeline', 'settings'):
                if data.get(key):
                    result['@'+key] = data[key]
            return result
        except (ValueError, AttributeError, KeyError, TypeError):
            return {'@scene': files['scene.json']}

    def _restore(self, old, target):
        # Verify all input bytes before modifying the first file.
        for sha in set(target.values()):
            if digest(self._blob(sha).read_bytes()) != sha:
                raise ValueError('检查点内容已损坏')
        done = []
        try:
            for name in sorted(old.keys() | target.keys(), key=lambda n: (n == 'scene.json', n)):
                if old.get(name) == target.get(name):
                    continue
                path = self._safe(self.root / name)
                if (digest(path.read_bytes()) if path.exists() else None) != old.get(name):
                    raise Conflict(f'{name} 已被修改，恢复已停止')
                if name in target:
                    _write(path, self._blob(target[name]).read_bytes())
                else:
                    path.unlink()
                done.append(name)
            if self._scan() != target:
                raise Conflict('恢复期间工程已改变')
        except Exception:
            for name in reversed(done):
                path = self._safe(self.root / name)
                if (digest(path.read_bytes()) if path.exists() else None) != target.get(name):
                    continue  # Do not overwrite a concurrent edit during rollback.
                if name in old:
                    _write(path, self._blob(old[name]).read_bytes())
                else:
                    path.unlink()
            raise

    def run(self, action, *, id=None, label=None, against=None, notes=None):
        with self._locked():
            if action == 'list':
                rows = []
                for file in self.index.glob('*'):
                    data = self._read(file.name)
                    data.pop('files')
                    rows.append(dict(id=file.name, **data))
                return sorted(rows, key=lambda r: r['time'], reverse=True)
            files = self._scan()
            if action == 'create':
                if 'main.py' not in files:
                    raise ValueError('工程缺少 main.py')
                pending = [n['id'] for n in feedback.pending(self.store.cache)]
                if notes is not None and (not isinstance(notes, list) or not set(notes) <= set(pending)):
                    raise ValueError('请指定待处理的反馈 ID')
                return self._capture(label, files, pending if notes is None else notes)
            target = self._read(id)['files']
            version = digest(_json(files))
            if action == 'diff':
                changes = {n: ('新增' if n not in target else '删除' if n not in files else '修改')
                           for n in sorted(target.keys() | files.keys()) if files.get(n) != target.get(n)}
                before = self._objects(target)
                after = self._objects(files, self.root / 'scene.json')
                return dict(against=version, changes=changes,
                            objects=sorted(k for k in before.keys() | after.keys() if before.get(k) != after.get(k)))
            if action != 'restore' or against != version:
                raise Conflict('请先核对当前工程差异，使用最新的 against 版本恢复')
            backup = self._capture('恢复前 · ' + id, files, [])
            self._restore(files, target)
            return dict(restored=id, backup=backup['id'])
