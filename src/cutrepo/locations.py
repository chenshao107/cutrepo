"""Project-relative source locations. Never evaluate source to find a declaration."""
import ast
from collections import defaultdict
from functools import lru_cache, partial
from inspect import unwrap
import json
from pathlib import Path
import sys


def location(file, line):
    try:
        path = Path(file).resolve().relative_to(Path.cwd())
    except (ValueError, OSError):
        return None
    if path.suffix != '.py' or any(part.startswith('.') for part in path.parts):
        return None
    return dict(path=str(path), line=line)


def caller():
    frame = sys._getframe(1)
    while frame:
        if not frame.f_globals.get('__name__', '').startswith('cutrepo.'):
            ref = location(frame.f_code.co_filename, frame.f_lineno)
            if ref:
                return ref
        frame = frame.f_back


def function(fn):
    if fn is None:
        return None
    while isinstance(fn, partial):
        fn = fn.func
    fn = unwrap(fn)
    method = getattr(fn, '__code__', None) or getattr(fn.__call__, '__code__', None)
    if method:
        return location(method.co_filename, method.co_firstlineno)


@lru_cache(maxsize=1)
def _literals(root):
    # One build per interpreter. Only inspect loaded project Python modules.
    index = defaultdict(list)
    paths = {p for m in tuple(sys.modules.values())
             if isinstance(p := getattr(m, '__file__', None), str)
             and p.startswith(str(root) + '/') and location(p, 1)}
    for path in sorted(paths):
        try:
            tree = ast.parse(Path(path).read_bytes())
        except (SyntaxError, OSError):
            continue
        for node in ast.walk(tree):
            if isinstance(node, ast.Constant) and isinstance(node.value, str):
                index[node.value].append(dict(path=str(Path(path).relative_to(root)), line=node.lineno))
    return index


def literal(value):
    matches = _literals(Path.cwd()).get(value, ())
    if len(matches) == 1:
        return matches[0]


def json_field(path, keys):
    """Walk the actual object keys, even with repeated names or escaped markup."""
    raw = path.read_text()
    decoder = json.JSONDecoder()
    pos = 0
    for key in keys:
        pos = raw.index('{', pos) + 1
        while True:
            name, pos = decoder.raw_decode(raw, raw.index('"', pos))
            pos = raw.index(':', pos) + 1
            while raw[pos].isspace():
                pos += 1
            if name == key:
                break
            _, pos = decoder.raw_decode(raw, pos)
            pos = raw.index(',', pos) + 1
    start = raw.rfind('\n', 0, pos) + 1
    return dict(path=path.name, line=raw.count('\n', 0, pos)+1,
                column=len(raw[start:pos].encode('utf-16-le'))//2 + 1)
