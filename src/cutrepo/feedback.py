"""Project-local review notes. The browser and offline CLI share the same lock."""
from contextlib import contextmanager
from datetime import datetime, timezone
import fcntl
import json
from uuid import uuid4

from .session import atomic_json


def _read(path):
    if not path.exists():
        return []
    rows = json.loads(path.read_text())
    if not isinstance(rows, list) or any(not isinstance(n, dict) or not isinstance(n.get('id'), str)
                                         for n in rows):
        raise ValueError(f'无法读取反馈列表 {path}')
    return rows


def pending(cache):
    return _read(cache / 'notes.json')


@contextmanager
def _update(cache):
    cache.mkdir(exist_ok=True)
    with (cache / 'notes.lock').open('a') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        notes = pending(cache)
        yield notes
        atomic_json(cache / 'notes.json', notes)


class Changed(ValueError):
    """The requested snapshot is no longer pending."""


def _find(notes, key):
    for i, note in enumerate(notes):
        if note['id'] == key:
            return i
    raise Changed(f'反馈 {key} 已变化或已处理，请重新读取待办')


def save(cache, text, *, anchor=None, edit_id=None):
    text = text.strip()
    if not text or len(text) > 2000:
        raise ValueError('反馈长度应为 1 到 2000 字')
    with _update(cache) as notes:
        # An ID refers to one immutable request. An old batch cannot resolve a rewrite.
        if edit_id is None:
            notes.append(dict(anchor, id=uuid4().hex, text=text))
        else:
            i = _find(notes, edit_id)
            notes[i] = dict(notes[i], id=uuid4().hex, text=text)


def delete(cache, key):
    with _update(cache) as notes:
        del notes[_find(notes, key)]


def resolve(cache, ids):
    keys = set(ids)
    if not keys:
        raise ValueError('请指定已完成的反馈 ID')
    with _update(cache) as notes:
        for key in keys:
            _find(notes, key)
        path = cache / 'notes-archive.json'
        archive = _read(path)
        archived = {n['id'] for n in archive}
        now = datetime.now(timezone.utc).isoformat()
        # Write history first. Retrying after an interrupted write cannot duplicate it.
        archive.extend(dict(n, resolvedAt=now) for n in notes
                       if n['id'] in keys and n['id'] not in archived)
        atomic_json(path, archive)
        notes[:] = [n for n in notes if n['id'] not in keys]
        return dict(resolved=sorted(keys), remaining=len(notes))
