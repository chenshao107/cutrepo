"""Disposable per-project artifacts for the browser. No Python objects on disk."""
from functools import partial
import hashlib
import inspect
import json
import os
from pathlib import Path
import shutil
from tempfile import NamedTemporaryFile
from time import perf_counter
from zipfile import BadZipFile, LargeZipFile, ZipFile

from . import documents


def preview_cache(*, depends_on=(), params=None, version=1):
    """Declare deterministic build/processor inputs without wrapping user code."""
    if isinstance(depends_on, (str, os.PathLike)):
        depends_on = (depends_on,)
    dependencies = tuple(depends_on)

    def declare(fn):
        fn.__cutrepo_preview__ = (dependencies, params, version)
        return fn
    return declare


def fingerprint(path):
    path = Path(path).absolute()
    documents.track_file(path)
    st = path.stat()
    return str(path), st.st_dev, st.st_ino, st.st_size, st.st_mtime_ns, st.st_ctime_ns


def signature(fn):
    """Unknown Python must re-run. Explicit dependencies can include helper functions."""
    if isinstance(fn, partial):
        base = signature(fn.func)
        return None if base is None else (base, fn.args, fn.keywords)
    declared = getattr(fn, '__cutrepo_preview__', None)
    if declared is None:
        return None
    dependencies, params, version = declared
    parts = []
    for dep in (fn, *dependencies):
        if callable(dep):
            try:
                origin = inspect.getsourcefile(dep)
                if origin:
                    # Watch imported helpers even outside the project tree. Only
                    # their function source participates in this artifact key.
                    documents.track_file(Path(origin).absolute())
                parts.append(inspect.getsource(dep))
            except (TypeError, OSError):
                return None
        else:
            parts.append(fingerprint(dep))
    return parts, params, version


class Preview:
    """One uncompressed archive per reusable output group, published by atomic rename.

    Entries contain payloads with CRCs and JSON metadata. No cache-provided paths
    are extracted. Concurrent renders never share a mutable destination.
    """
    def __init__(self, root):
        self.root = root / 'build'
        self.limit = max(0, int(os.getenv('CUTREPO_PREVIEW_CACHE_MB', '512'))) * 1024**2
        self.stats = {}
        self.controls = {}
        self.start = perf_counter()
        if self.limit > 0:
            self.root.mkdir(parents=True, exist_ok=True)
        # Changes to decoding, drawing or encoding logic invalidate prior results.
        engine = Path(__file__).parent
        digest = hashlib.sha256()
        for path in sorted(engine.glob('*.py')):
            digest.update(path.read_bytes())
        self.engine = digest.hexdigest()

    def _entry(self, kind, key):
        if key is None or self.limit <= 0:
            return None
        try:
            raw = json.dumps([self.engine, kind, key], sort_keys=True, allow_nan=False).encode()
        except (TypeError, ValueError):
            return None  # Opaque closure/partial arguments have no reproducible key.
        return self.root / (hashlib.sha256(raw).hexdigest() + '.zip')

    def _run(self, kind, key, load, generate, save):
        entry = self._entry(kind, key)
        row = self.stats.setdefault(kind, dict(hit=0, miss=0, skipped=0, seconds=0))
        started = perf_counter()
        try:
            if entry is None:
                row['skipped'] += 1
                return generate()
            try:
                with ZipFile(entry) as archive:
                    value = load(archive)
                os.utime(entry, None)
                row['hit'] += 1
                return value
            except (OSError, BadZipFile, EOFError, KeyError, ValueError):
                pass
            row['miss'] += 1
            value = generate()
            try:
                with NamedTemporaryFile(dir=self.root, delete=False) as tmp:
                    path = Path(tmp.name)
                try:
                    with ZipFile(path, 'w') as archive:
                        save(archive, value)
                    if path.stat().st_size <= self.limit:
                        path.replace(entry)
                finally:
                    path.unlink(missing_ok=True)
            except (OSError, LargeZipFile):
                # No free cache space should not invalidate a completed render.
                pass
            return value
        finally:
            row['seconds'] += perf_counter() - started

    def files(self, kind, key, paths, generate):
        def load(archive):
            for i, path in enumerate(paths):
                with archive.open(str(i)) as src, path.open('wb') as dest:
                    shutil.copyfileobj(src, dest)
            return json.loads(archive.read('result'))

        def save(archive, result):
            archive.writestr('result', json.dumps(result))
            for i, path in enumerate(paths):
                archive.write(path, str(i))
        return self._run(kind, key, load, generate, save)

    def waveform(self, path, item, fps, generate):
        key = fingerprint(path), item['media'], fps
        return self._run('waveform', key, lambda z: json.loads(z.read('peaks')),
                         generate, lambda z, peaks: z.writestr('peaks', json.dumps(peaks)))

    def image(self, key, draw):
        from PIL import Image
        from io import BytesIO

        # HTML/SVG may request additional images, stylesheets and fonts.
        # Replay those dependencies even when Chromium never starts.
        assets = {}

        def load(archive):
            for name, version in json.loads(archive.read('inputs')).items():
                path = Path(name).absolute()
                if documents.stamp(path) != version:
                    raise ValueError('图层引用的文件已变化')
                documents.track_file(path)
            with Image.open(BytesIO(archive.read('image'))) as im:
                return im.convert('RGBA')

        def generate():
            with documents.track_inputs() as inputs:
                image = draw()
                assets.update(inputs)
                return image

        def save(archive, image):
            archive.writestr('inputs', json.dumps(assets))
            with archive.open('image', 'w') as out:
                image.save(out, 'PNG', compress_level=1)
        return self._run('document', (key, os.getenv('CUTREPO_CHROMIUM')), load, generate, save)

    def report(self):
        used = 0
        entries = []
        if self.limit > 0:
            for path in self.root.glob('*.zip'):
                if len(path.stem) != 64 or any(c not in '0123456789abcdef' for c in path.stem):
                    continue
                try:
                    entries.append((path.stat().st_mtime_ns, path))
                except OSError:
                    continue
            for _, path in sorted(entries, reverse=True):
                try:
                    size = path.stat().st_size
                    if used + size > self.limit:
                        path.unlink()
                    else:
                        used += size
                except OSError:
                    continue
        for row in self.stats.values():
            row['seconds'] = round(row['seconds'], 4)
        return dict(seconds=round(perf_counter()-self.start, 4), bytes=used, stages=self.stats)


def plate_key(build, source, edit, args, controls):
    """Only an unmodified MediaSource clip or an opted-in build has known inputs."""
    recipe = signature(build)
    raw = getattr(source, '_cutrepo_media', None)
    if raw is not None:
        frame, sound, path, spec = raw
        if (source.frame_function is frame and
                getattr(source.audio, 'frame_function', None) is sound and source.mask is None):
            recipe = ('media', fingerprint(path), spec, recipe)
    if recipe is None:
        return None
    return (recipe, controls, edit.data(), source.size, source.duration, args.start, args.end)
