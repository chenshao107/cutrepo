"""Versioned project state. Legacy files are inputs only, never dual-written."""
import fcntl
import hashlib
import json
import os
from pathlib import Path
from tempfile import NamedTemporaryFile

ROOT = Path(__file__).parent
FILE = ROOT / 'scene.json'


class Conflict(ValueError):
    pass


def digest(raw):
    return hashlib.sha256(raw).hexdigest()


def read():
    if FILE.exists():
        raw = FILE.read_bytes()
        data = json.loads(raw)
        if not isinstance(data, dict) or data.get('format') != 1:
            raise ValueError('无法识别 scene.json 工程版本')
        return data, digest(raw)

    def legacy(name, fallback):
        path = ROOT / name
        return json.loads(path.read_bytes()) if path.exists() else fallback

    data = dict(format=1, parameters=legacy('parameters.json', {}),
                timeline=legacy('timeline.json', None), overrides=legacy('layers.json', {}),
                images=legacy('stickers/index.json', []), copies={}, removed=[])
    return data, digest(json.dumps(data).encode())


def save(data, revision):
    raw = (json.dumps(data, indent=2, ensure_ascii=False, allow_nan=False) + '\n').encode()
    cache = ROOT / '.review'
    cache.mkdir(exist_ok=True)
    with (cache / 'scene.lock').open('a') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        if revision != read()[1]:
            raise Conflict('工程已被其他编辑者修改，请重新打开')
        with NamedTemporaryFile(dir=ROOT, delete=False) as tmp:
            tmp.write(raw)
            tmp.flush()
            os.fsync(tmp.fileno())
        os.replace(tmp.name, FILE)
    return digest(raw)
