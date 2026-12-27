"""Versioned project state. Legacy files are inputs only, never dual-written."""
import fcntl
import hashlib
import json
import os
from pathlib import Path
from tempfile import NamedTemporaryFile


class Conflict(ValueError):
    pass


def digest(raw):
    return hashlib.sha256(raw).hexdigest()


# Format 1 stores editable strings under "texts", irrespective of syntax.
def decode_layer(data):
    if not isinstance(data, dict) or 'texts' not in data:
        return data
    if 'sources' in data:
        raise ValueError('重复的图层源码')
    result = data.copy()
    result['sources'] = result.pop('texts')
    return result


def encode_layer(data):
    result = data.copy()
    if 'sources' in result:
        result['texts'] = result.pop('sources')
    return result


class Store:
    """All mutable files for one project. The editor never switches its cwd."""
    def __init__(self, root='.'):
        self.root = Path(root).expanduser().resolve()
        self.file = self.root / 'scene.json'
        self.cache = self.root / '.review'
        self.stickers = self.root / 'stickers'

    def read(self):
        if self.file.exists():
            raw = self.file.read_bytes()
            data = json.loads(raw)
            if not isinstance(data, dict) or data.get('format') != 1:
                raise ValueError('无法识别 scene.json 工程版本')
            return data, digest(raw)

        def legacy(name, fallback):
            path = self.root / name
            return json.loads(path.read_bytes()) if path.exists() else fallback

        data = dict(format=1, parameters=legacy('parameters.json', {}),
                    timeline=legacy('timeline.json', None), overrides=legacy('layers.json', {}),
                    images=legacy('stickers/index.json', []), copies={}, removed=[])
        return data, digest(json.dumps(data).encode())

    def save(self, data, revision):
        raw = (json.dumps(data, indent=2, ensure_ascii=False, allow_nan=False) + '\n').encode()
        cache = self.cache
        cache.mkdir(exist_ok=True)
        with (cache / 'scene.lock').open('a') as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            if revision != self.read()[1]:
                raise Conflict('工程已被其他编辑者修改，请重新打开')
            with NamedTemporaryFile(dir=self.root, delete=False) as tmp:
                tmp.write(raw)
                tmp.flush()
                os.fsync(tmp.fileno())
            os.replace(tmp.name, self.file)
        return digest(raw)
