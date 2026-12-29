"""Editable static documents. The engine owns timing, renderers own the syntax."""
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass, replace
from functools import lru_cache
from pathlib import Path
import re
from typing import Callable

from PIL import Image

from . import locations


def validate_source(value, language):
    if language is None:  # Original single-line subtitle fields.
        if (not isinstance(value, str) or len(value) > 4096
                or re.search(r'[\x00\r\n\ud800-\udfff]', value)):
            raise ValueError('文字须为 4096 字以内的单行文本')
    else:
        if not isinstance(language, str) or not re.fullmatch('[a-zA-Z0-9_+.-]{1,32}', language):
            raise ValueError('请指定源码语言，如 html、css 或 json')
        if (not isinstance(value, str) or len(value) > 65536
                or re.search(r'[\x00\r\ud800-\udfff]', value)):
            raise ValueError('源码最多 65536 字，换行请用 LF')
    return value


_inputs = ContextVar('document_inputs', default=None)


@contextmanager
def track_inputs():
    """Collect file versions before reading, including on a failed first build."""
    inputs = {}
    token = _inputs.set(inputs)
    try:
        yield inputs
    finally:
        _inputs.reset(token)
        parent = _inputs.get()
        if parent is not None:
            for name, version in inputs.items():
                parent.setdefault(name, version)


def stamp(path):
    try:
        stat = path.stat()
    except FileNotFoundError:
        return None
    return [stat.st_mtime_ns, stat.st_size]


def track_file(file):
    """Track trusted media outside the project as well as local document inputs."""
    inputs = _inputs.get()
    if inputs is not None:
        name = file.relative_to(Path.cwd()) if file.is_relative_to(Path.cwd()) else file
        inputs.setdefault(str(name), stamp(file))


def watch(path):
    """Declare an input read by custom Python, even before the file exists."""
    file = Path(path).expanduser().absolute()
    track_file(file)
    return file


# A comparison worker links original media into two disposable source trees.
shared_root = None


def local_path(path):
    path = Path(path)
    resolved = path.resolve()
    if shared_root is not None and path.is_symlink():
        local = path.parent.resolve() / path.name
        if local.is_relative_to(Path.cwd()) and resolved == shared_root / local.relative_to(Path.cwd()):
            return local
    return resolved


def project_file(path):
    file = local_path(path)
    if not file.is_relative_to(Path.cwd()):
        raise ValueError(f'请选择工程内的文件 · {path}')
    track_file(file)
    if not file.is_file():
        raise ValueError(f'请选择工程内的文件 · {path}')
    return file.relative_to(Path.cwd())


@dataclass(frozen=True)
class Document:
    """The current instance's effective source, including any unsaved preview."""
    text: str
    size: tuple[int, int]
    key: str
    path: Path | None


@dataclass(frozen=True)
class SourceCue:
    """One editable string and its bound drawing function in an image sequence."""
    key: str
    default: str
    render: Callable[[str], Image.Image]
    hint: str = ''
    language: str | None = None
    path: str | None = None
    renderer: dict | None = None

    def __post_init__(self):
        if (not isinstance(self.key, str) or not self.key.strip()
                or not callable(self.render) or not isinstance(self.hint, str)):
            raise ValueError('请提供有效的源码 ID 和绘制函数')
        validate_source(self.default, self.language)

    def describe(self):
        ref = dict(path=self.path, line=1) if self.path else locations.literal(self.default)
        return dict(key=self.key, hint=self.hint, language=self.language, content=ref,
                    renderer=self.renderer or locations.function(self.render))


class SourceSequence:
    """Bind one renderer to a still or a timed set of named documents."""

    def __init__(self, source, *, render, language, size, key, hint, depends_on, cache, controls):
        if not callable(render):
            raise ValueError('render 必须是接受一个 Document 的绘制函数')
        if (not isinstance(size, (tuple, list)) or len(size) != 2
                or any(type(n) is not int or n <= 0 for n in size)):
            raise ValueError('size 必须是两个正整数')
        if type(cache) is not bool:
            raise ValueError('cache 必须是布尔值')
        if not language:
            raise ValueError('请指定源码语言，纯文本可用 text')
        self.size = tuple(size)
        self.language = language
        self.cues = {}
        self.renderer = render if cache else None
        from .media import MediaSource
        if isinstance(depends_on, (str, Path, MediaSource)):
            depends_on = (depends_on,)
        self.dependencies = [dep.path if isinstance(dep, MediaSource) else project_file(dep)
                             for dep in depends_on]
        for dep in self.dependencies:
            if dep.is_absolute():
                track_file(dep)
        origin = locations.function(render)
        if origin:
            project_file(origin['path'])

        def draw(doc, revision):
            try:
                image = render(doc)
            except Exception as exc:
                raise ValueError(f'{doc.path or doc.key} · {exc}') from exc
            if not isinstance(image, Image.Image) or image.size != self.size:
                raise ValueError(f'{doc.key} 的渲染器须返回 {self.size} 的 Pillow 图像')
            return image if image.mode == 'RGBA' else image.convert('RGBA')

        # Share up to eight images across instances, about 32 MiB or one large frame.
        frame_bytes = self.size[0] * self.size[1] * 4
        capacity = max(1, min(8, (32 * 1024**2) // frame_bytes))
        cached = lru_cache(maxsize=capacity)(draw) if cache else draw

        if isinstance(source, (str, Path)):
            source = {0: (key, source)}
        if not isinstance(source, dict):
            raise ValueError('请传入源码、Path 或按秒排列的序列')
        for time, entry in source.items():
            if entry is None:
                self.cues[time] = None
                continue
            if not isinstance(entry, tuple) or len(entry) != 2:
                raise ValueError('每个时间点应提供 (ID, 源码或 Path) 或 None')
            name, raw = entry
            path = None
            if isinstance(raw, Path):
                path = project_file(raw)
                raw = path.read_text(encoding='utf-8')
            document = Document(raw, self.size, name, path)

            def paint(text, doc=document):
                return cached(replace(doc, text=text), controls())

            self.cues[time] = SourceCue(name, raw, paint, hint, language,
                                        str(path) if path else None, origin)
        if not any(cue is not None for cue in self.cues.values()):
            raise ValueError('图层至少需要一段源码')
