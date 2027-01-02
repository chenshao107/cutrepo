"""Bounded local edit history. Only scene.json is restored, never Python or media."""
from contextlib import closing, contextmanager
import json
import sqlite3
import time
import zlib

from . import scene


def encode(data):
    return zlib.compress(json.dumps(data, ensure_ascii=False, allow_nan=False).encode(), 1)


def source_key(inputs):
    return scene.digest(json.dumps(inputs, sort_keys=True).encode())


class Operations:
    limit = 100

    def __init__(self, root):
        self.path = root / '.cutrepo' / 'operations.sqlite3'

    @contextmanager
    def database(self, write=False):
        if self.path.resolve() != self.path:
            raise ValueError('操作历史路径不能经过符号链接')
        if write:
            self.path.parent.mkdir(exist_ok=True)
        try:
            with closing(sqlite3.connect(self.path)) as db, db:
                if write:
                    db.execute('BEGIN IMMEDIATE')
                    db.execute('CREATE TABLE IF NOT EXISTS steps (id INTEGER PRIMARY KEY AUTOINCREMENT, '
                               'label TEXT, stamp INTEGER, clip TEXT, state BLOB)')
                    db.execute('CREATE TABLE IF NOT EXISTS head (pos INTEGER, revision TEXT, source TEXT)')
                yield db
        except sqlite3.Error as exc:
            raise ValueError(f'无法读写操作历史：{exc}') from exc

    @staticmethod
    def cursor(db, revision, inputs):
        row = db.execute('SELECT pos FROM head WHERE revision=? AND source=?',
                         (revision, source_key(inputs))).fetchone()
        return row[0] if row else None

    def describe(self, revision, inputs):
        if not self.path.exists():
            return dict(current=None, entries=[])
        with self.database() as db:
            db.execute('BEGIN')
            pos = self.cursor(db, revision, inputs)
            if pos is None:
                return dict(current=None, entries=[], boundary=True)
            rows = db.execute('SELECT id,label,stamp FROM steps ORDER BY id')
            return dict(current=pos, entries=[dict(id=i, label=name, time=t) for i, name, t in rows])

    @staticmethod
    def insert(db, label, data, clip):
        return db.execute('INSERT INTO steps(label,stamp,clip,state) VALUES(?,?,?,?)',
                          (label, time.time_ns() // 1000000, clip, encode(data))).lastrowid

    def save(self, project, inputs, before, label, clip=None, intermediate=()):
        """Commit history only after the scene's optimistic write succeeds."""
        if project._data == before:
            return
        with self.database(True) as db:
            pos = self.cursor(db, project.revision, inputs)
            if pos is None:
                db.execute('DELETE FROM steps')
                pos = self.insert(db, '编辑起点', before, None)
            db.execute('DELETE FROM steps WHERE id > ?', (pos,))
            previous = before
            for name, state in intermediate:
                if state != previous:
                    pos = self.insert(db, name, state, None)
                    previous = state
            project.save()
            if project._data != previous:
                pos = self.insert(db, label, project._data, clip)
            db.execute('DELETE FROM steps WHERE id NOT IN (SELECT id FROM steps ORDER BY id DESC LIMIT ?)',
                       (self.limit + 1,))
            db.execute('DELETE FROM head')
            db.execute('INSERT INTO head VALUES(?,?,?)', (pos, project.revision, source_key(inputs)))

    @contextmanager
    def travel(self, project, inputs, command):
        with self.database(True) as db:
            pos = self.cursor(db, project.revision, inputs)
            if pos is None or command.get('cursor', pos) != pos:
                raise scene.Conflict('历史已变化，请核对当前工程')
            if command['op'] == 'undo':
                target = db.execute('SELECT max(id) FROM steps WHERE id < ?', (pos,)).fetchone()[0]
            elif command['op'] == 'redo':
                target = db.execute('SELECT min(id) FROM steps WHERE id > ?', (pos,)).fetchone()[0]
            else:
                target = command.get('target')
            if type(target) is not int or target == pos:
                raise scene.Conflict('没有可恢复的操作')
            row = db.execute('SELECT state,clip FROM steps WHERE id=?', (target,)).fetchone()
            if not row:
                raise scene.Conflict('操作记录已过期')
            try:
                state = json.loads(zlib.decompress(row[0]))
            except (zlib.error, ValueError) as exc:
                raise ValueError('历史记录损坏，未修改工程') from exc
            focus = db.execute('SELECT clip FROM steps WHERE id=?', (pos,)).fetchone()[0]
            yield state, (focus if target < pos else row[1])
            revision = project.store.save(state, project.revision)
            db.execute('UPDATE head SET pos=?, revision=?', (target, revision))
            project.revision = revision


def cut_label(command, previous):
    op = command['op']
    name = dict(trim='修剪', split='分割', keep='仅留选区', remove='删除选区', delete='删除片段',
                duplicate='复制片段', move='移动片段', slip='滑移', roll='滚动修剪', reset='恢复原片')[op]
    key = command.get('id')
    if key not in previous['ids'] or op in ('keep', 'remove', 'reset'):
        return name
    i = previous['ids'].index(key)
    if op == 'trim':
        a, b = previous['segments'][i]
        delta = command['end'] - command['start'] - (b - a)
        if delta:
            name = ('延长' if delta > 0 else '缩短') + f' {abs(delta)} 帧'
    return f'{name} · {i+1:02d} {key[:20]}'


def layer_label(project, changes):
    key = next(iter(changes))
    old = project.values[key]
    patch = scene.decode_layer(changes[key])
    fields = {k for k, v in patch.items() if old.get(k) != v}
    actions = [('sources', '编辑文字或源码'), ('scale', '缩放'), ('rotation', '旋转'),
               ('opacity', '调整透明度'), ('volume', '调整音量'), ('muted', '切换静音'),
               ('visible', '切换显隐'), ('locked', '切换锁定'), ('z', '调整层级'),
               ('start', '调整入点'), ('end', '调整出点'), ('x', '移动'), ('y', '移动')]
    verb = next((v for k, v in actions if k in fields), '调整属性')
    if 'scale' in fields:
        verb = f"缩放 {old['scale']:.0%} → {patch['scale']:.0%}"
    name = project.objects[key].name
    return verb + ' · ' + name[:40] + (f' 等 {len(changes)} 项' if len(changes) > 1 else '')
