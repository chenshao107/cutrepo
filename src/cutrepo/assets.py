"""Stable script names for immutable local media. Only assets.lock travels."""
from contextlib import contextmanager
import fcntl
import hashlib
import json
import os
from pathlib import Path
import re
from tempfile import NamedTemporaryFile

from . import documents
from .media import MediaSource
from .scene import Conflict


def _write(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    with NamedTemporaryFile(dir=path.parent, delete=False) as fp:
        tmp = Path(fp.name)
        try:
            fp.write((json.dumps(value, indent=2, ensure_ascii=False, sort_keys=True)+'\n').encode())
            fp.flush()
            os.fsync(fp.fileno())
            tmp.replace(path)
        finally:
            tmp.unlink(missing_ok=True)


def _stamp(st):
    return [st.st_dev, st.st_ino, st.st_size, st.st_mtime_ns, st.st_ctime_ns]


def _hash(fp):
    digest = hashlib.sha256()
    for block in iter(lambda: fp.read(1024*1024), b''):
        digest.update(block)
    return digest.hexdigest()


def _valid(entry):
    return (isinstance(entry, dict) and isinstance(entry.get('path'), str)
            and bool(entry['path']) and not Path(entry['path']).is_absolute()
            and type(entry.get('size')) is int and entry['size'] >= 0
            and isinstance(entry.get('sha256'), str)
            and re.fullmatch('[0-9a-f]{64}', entry['sha256']))


class Assets:
    """Paths passed to the Python API are relative to the project root."""

    def __init__(self, root='.'):
        self.root = Path(root).expanduser().resolve(strict=True)
        self.file = self.root / 'assets.lock'
        self.cache = self.root / '.review' / 'assets'

    def entries(self):
        try:
            data = json.loads(self.file.read_bytes())
        except FileNotFoundError:
            return {}
        if not isinstance(data, dict) or not all(k.strip() and _valid(v) for k, v in data.items()):
            raise ValueError(f'素材清单格式无效：{self.file}')
        return data

    @contextmanager
    def _edit(self):
        self.cache.mkdir(parents=True, exist_ok=True)
        with (self.cache/'write.lock').open('a') as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            data = self.entries()
            yield data
            _write(self.file, data)

    def _digest(self, path):
        stamp = _stamp(path.stat())
        key = hashlib.sha256(os.fsencode(path)).hexdigest()
        cache = self.cache / 'hashes' / key
        try:
            saved = json.loads(cache.read_bytes())
            if saved['stamp'] == stamp and re.fullmatch('[0-9a-f]{64}', saved['sha256']):
                return stamp[2], saved['sha256']
        except (OSError, KeyError, ValueError, TypeError):
            pass
        with path.open('rb') as fp:
            digest = _hash(fp)
            if _stamp(os.fstat(fp.fileno())) != stamp or _stamp(path.stat()) != stamp:
                raise Conflict(f'计算哈希时素材发生变化：{path}')
        try:
            _write(cache, dict(stamp=stamp, sha256=digest))
        except OSError:  # Read-only projects can always recompute.
            pass
        return stamp[2], digest

    def add(self, name, path, *, replace=False):
        if not isinstance(name, str) or not name.strip():
            raise ValueError('需要非空素材名')
        path = (self.root / Path(path).expanduser()).resolve(strict=True)
        if not path.is_file() or path == self.file:
            raise ValueError(f'需要普通素材文件：{path}')
        before = self.entries().get(name)
        size, digest = self._digest(path)
        entry = dict(path=os.path.relpath(path, self.root), size=size, sha256=digest)
        if before == entry:
            return entry
        if before and not replace and before['sha256'] != digest:
            raise Conflict(f'素材名已占用：{name}。有意替换请使用 --replace')
        with self._edit() as data:
            if data.get(name) != before:
                raise Conflict(f'登记时素材记录已变更：{name}')
            data[name] = entry
        return entry

    def _matches(self, path, entry):
        try:
            return (path.is_file() and path.stat().st_size == entry['size']
                    and self._digest(path)[1] == entry['sha256'])
        except FileNotFoundError:
            return False

    def _candidates(self, old, search):
        # Only the old directory itself, project assets and explicitly chosen trees.
        roots = [(self.root/'assets', True, True), (old.parent, False, True)]
        roots.extend(((self.root/Path(p).expanduser()).resolve(), True, True) for p in search)
        roots.extend((Path(p).expanduser().resolve(), True, False)
                     for p in os.environ.get('CUTREPO_ASSET_ROOTS', '').split(os.pathsep) if p)
        seen = set()
        for root, recursive, portable in roots:
            for folder, dirs, files in os.walk(root):
                dirs[:] = sorted(d for d in dirs if d not in {'.git', '.review', '.venv'}) if recursive else []
                for filename in sorted(files):
                    path = Path(folder)/filename
                    if path not in seen and not path.is_symlink():
                        seen.add(path)
                        yield path, portable

    def resolve(self, name, *, search=()):
        """Resolve by name, repairing portable paths only on verified matches."""
        documents.track_file(self.file)
        entry = self.entries().get(name)
        if entry is None:
            raise ValueError(f'未登记素材 {name}，请使用 cutrepo assets add')
        old = Path(os.path.abspath(self.root / entry['path']))
        documents.track_file(old)
        if old.exists():
            if self._matches(old, entry):
                return old
            raise Conflict(f'素材内容已变更：{name} ({old})。有意替换请用 cutrepo assets add --replace')
        alias = self.cache / 'local' / entry['sha256']
        documents.track_file(alias)
        if not search:
            try:
                local = Path(json.loads(alias.read_bytes()))
                if local.is_absolute() and self._matches(local, entry):
                    documents.track_file(local)
                    return local
            except (OSError, ValueError, TypeError):
                pass
        for path, portable in self._candidates(old, search):
            if not self._matches(path, entry):
                continue
            if portable:
                updated = dict(entry, path=os.path.relpath(path, self.root))
                with self._edit() as data:
                    if data.get(name) not in (entry, updated):
                        raise Conflict(f'找回期间素材记录已变更：{name}')
                    data[name] = updated
            else:
                try:
                    _write(alias, str(path))
                except OSError:
                    pass  # A machine-local mapping is only an optimization.
            documents.track_file(path)
            return path
        raise FileNotFoundError(f'找不到素材 {name} ({old})，请用 cutrepo assets relink --search 素材目录')


def asset(name):
    """Resolve a registered image, video or sound in the current project."""
    return MediaSource(Assets().resolve(name))
