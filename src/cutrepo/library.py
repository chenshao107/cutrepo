"""Remember paths independently from live editor sessions."""
from hashlib import sha256
import json
import os
from pathlib import Path
from threading import Lock

from .session import Session, atomic_json


def data_dir():
    return Path(os.environ.get('XDG_DATA_HOME') or Path.home()/'.local/share') / 'cutrepo'


def project_id(root):
    return sha256(os.fsencode(root)).hexdigest()[:20]


def project_path(path):
    if not isinstance(path, str) or not path.strip():
        raise ValueError('请输入工程路径')
    root = Path(path).expanduser()
    if not root.is_absolute():
        raise ValueError('请输入 Linux 绝对路径或以 ~/ 开头的路径')
    return root.resolve()


def create(root):
    """Never replace files or add scripts to a populated directory."""
    root.mkdir(parents=True, exist_ok=True)
    if any(root.iterdir()):
        raise ValueError('新工程需使用空目录，已有工程请直接打开')
    from .settings import Settings, new_settings
    prefs = new_settings()
    templates = Path(__file__).parent / 'templates'
    template = (templates/'main.py').read_text()
    guide = (templates/'project.agents.md').read_bytes()
    if prefs != Settings():
        template = template.replace('Canvas.landscape()', repr(prefs.canvas))
        template += (f'\nPREVIEW_HEIGHT = {prefs.preview_height}\n'
                     f'EXPORT_PRESET = {prefs.preset!r}\nEXPORT_CRF = {prefs.crf}\n')
    with (root/'main.py').open('x') as target:
        target.write(template)
    with (root/'AGENTS.md').open('xb') as target:
        target.write(guide)
    from .history import initialize
    initialize(root.resolve())


class Library:
    def __init__(self):
        self.file = data_dir()/'recent.json'
        self.file.parent.mkdir(parents=True, exist_ok=True)
        self.lock = Lock()
        self.active = {}
        self.roots = {}
        if self.file.exists():
            for path in json.loads(self.file.read_text()):
                root = project_path(path)
                self.roots[project_id(root)] = root

    def _save(self):
        atomic_json(self.file, list(map(str, self.roots.values())))

    def register(self, root, *, start=False):
        root = root.resolve()
        if not (root/'main.py').is_file():
            raise ValueError(f'该目录没有 main.py  ·  {root}')
        key = project_id(root)
        with self.lock:
            if start or key not in self.roots:
                self.roots = {key: root, **self.roots}
                self._save()
            if start and key not in self.active:
                self.active[key] = Session(root)
        return key

    def lookup(self, key):
        with self.lock:
            return self.active.get(key)

    def close(self, key, *, forget=False):
        with self.lock:
            session = self.active.pop(key, None)
            if session:
                session.close()
            if forget:
                self.roots.pop(key, None)
                self._save()

    def shutdown(self):
        for key in list(self.active):
            self.close(key)

    def cover(self, key, version):
        with self.lock:
            root = self.roots.get(key)
            if root:
                path = root/'.review'/(version+'.jpg')
                if path.is_file() and not path.is_symlink():
                    return path.read_bytes()

    def listing(self):
        with self.lock:
            items = []
            for key, root in self.roots.items():
                session = self.active.get(key)
                status = session.status if session else {}
                meta = status.get('meta', {})
                version = status.get('version')
                cache = root/'.review'
                if not version:
                    try:
                        cover = max((p for p in cache.glob('*.jpg') if p.stem.isdecimal()), default=None)
                        if cover:
                            meta = json.loads(cover.with_suffix('.json').read_bytes())
                            version = cover.stem
                    except (ValueError, OSError):
                        pass
                items.append(dict(id=key, cover=version, path=str(root), title=meta.get('title', root.name),
                                  duration=meta.get('duration'), exists=(root/'main.py').is_file(),
                                  active=bool(session), busy=bool(status.get('busy')), error=bool(status.get('error'))))
            return items
