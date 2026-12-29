"""Local Git history. Checkpoints never use the user's index or change HEAD."""
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
from tempfile import TemporaryDirectory

from .scene import Conflict


REF = 'refs/cutrepo/checkpoints'
IGNORE = Path(__file__).parent / 'templates' / 'project.gitignore'
OID = re.compile(r'(?:[a-f0-9]{40}|[a-f0-9]{64})')


def ts_footage(path, content=None):
    """Distinguish MPEG-TS footage from TypeScript using only the first 8 KiB."""
    if path.suffix.lower() != '.ts':
        return False
    if content is None:
        with path.open('rb') as stream:
            content = stream.read(8192)
    prefix = content[:8192]
    # NULs or repeating 0x47 packet sync bytes (TS, M2TS and 204-byte packets).
    return b'\0' in prefix or any(
        prefix[start:start+3*stride:stride] == b'\x47' * 3
        for start, stride in ((0, 188), (4, 192), (0, 204))
    )


def _git(root, *args, data=b'', index=None, allow=()):
    # A parent shell (including a Git hook) can point Git at another repository.
    env = {k: v for k, v in os.environ.items() if not k.startswith('GIT_')}
    env.update(GIT_OPTIONAL_LOCKS='0', GIT_TERMINAL_PROMPT='0', GIT_NO_REPLACE_OBJECTS='1')
    if index:
        env['GIT_INDEX_FILE'] = str(index)
    try:
        r = subprocess.run(['git', '-c', 'core.hooksPath=/dev/null', '-c', 'core.fsmonitor=false',
                            '-c', 'user.name=CutRepo', '-c', 'user.email=cutrepo@localhost',
                            *args], cwd=root, env=env, input=data, capture_output=True, timeout=60)
    except FileNotFoundError:
        raise ValueError('请安装 Linux 版 Git 后重试') from None
    except subprocess.TimeoutExpired:
        raise ValueError('Git 操作超时') from None
    if r.returncode and r.returncode not in allow:
        raise ValueError('Git 操作失败 · ' + r.stderr.decode(errors='replace')[-400:].strip())
    return r.stdout


def initialize(root):
    """Only for a newly created, empty project."""
    _git(root, 'init', '-q', '-b', 'main', '--template=')
    (root / '.gitignore').write_bytes(IGNORE.read_bytes())
    # A global ignore for agent instructions should keep the guide local.
    files = ['main.py', '.gitignore']
    if not _git(root, 'check-ignore', 'AGENTS.md', allow=(1,)):
        files.append('AGENTS.md')
    _git(root, 'add', '--', *files)
    _git(root, 'commit', '-qm', '初始化 CutRepo 工程', '--no-gpg-sign')


class History:
    def __init__(self, root):
        self.root = root
        self.private = root / '.cutrepo' / 'history.git'

    def ensure(self, create=False):
        marker = self.root / '.git'
        if self.private.resolve() != self.private or marker.is_symlink():
            raise ValueError('Git 目录不能经过符号链接')
        if not self.private.exists() and not marker.exists():
            if not create:
                return False
            parent = _git(self.root, 'rev-parse', '--show-toplevel', allow=(128,)).strip()
            if parent and not _git(self.root, 'check-ignore', '.', allow=(1,)):
                # Do not turn a tracked subdirectory into a nested repository.
                _git(self.root, 'init', '--bare', '-q', '--template=', str(self.private))
            else:
                _git(self.root, 'init', '-q', '-b', 'main', '--template=')
                (marker / 'info').mkdir(exist_ok=True)
                (marker / 'info' / 'exclude').write_bytes(IGNORE.read_bytes())
        if self.private.exists():
            if not (self.private / 'HEAD').is_file():
                raise ValueError('检查点仓库不可用')
        elif Path(os.fsdecode(_git(self.root, 'rev-parse', '--show-toplevel').strip())).resolve() != self.root:
            raise ValueError('Git 工作区不属于当前工程')
        return True

    def git(self, *args, **kwargs):
        prefix = [f'--git-dir={self.private}', f'--work-tree={self.root}'] if self.private.exists() else []
        return _git(self.root, *prefix, *args, **kwargs)

    def ignored(self, names):
        if not names or not self.ensure():
            return set()
        paths = b''.join(os.fsencode('./'+n) + b'\0' for n in names)
        # A private checkpoint repo has no parent index or ancestor .gitignore.
        # Ask the actual worktree when available, including its tracked exceptions.
        args = ('check-ignore', '-z', '--stdin')
        if self.private.exists() and _git(self.root, 'rev-parse', '--show-toplevel', allow=(128,)).strip():
            raw = _git(self.root, *args, data=paths, allow=(1,))
        else:
            raw = self.git(*args, data=paths, allow=(1,))
        return {os.fsdecode(n).removeprefix('./') for n in raw.split(b'\0') if n}

    def tip(self, ref):
        return self.git('rev-parse', '--verify', '--quiet', ref, allow=(1,)).decode().strip()

    def rows(self):
        if not self.ensure():
            return []
        rows = []
        for ref in (REF, 'HEAD'):
            if ref == 'HEAD' and self.private.exists():
                continue
            tip = self.tip(ref)
            if not tip:
                continue
            raw = self.git('log', '--no-show-signature', '--format=%H%x00%cI%x00%s', tip, '--')
            for line in raw.decode(errors='replace').split('\n'):
                if not line:
                    continue
                key, when, subject = line.split('\0', 2)
                if ref == REF:
                    meta = json.loads(subject)
                    rows.append(dict(meta, id=key, kind='checkpoint'))
                else:
                    rows.append(dict(id=key, label=subject or key[:10], time=when, notes=[], kind='commit'))
        return rows

    def record(self, files, label, notes, *, legacy=None, when=None):
        self.ensure(create=True)
        parent = self.tip(REF)
        # Write raw contents, including unsaved-to-Git edits, without clean filters.
        entries = bytearray()
        for name, content in files.items():
            oid = self.git('hash-object', '-w', '--stdin', data=content).strip()
            entries.extend(b'100644 ' + oid + b'\t' + os.fsencode(name) + b'\0')
        with TemporaryDirectory() as temp:
            index = Path(temp) / 'index'
            self.git('update-index', '-z', '--index-info', data=entries, index=index)
            tree = self.git('write-tree', index=index).strip().decode()
        meta = dict(label=label, notes=notes, time=when or datetime.now(timezone.utc).isoformat())
        if legacy:
            meta['legacy'] = legacy
        args = ['-p', parent] if parent else []
        oid = self.git('commit-tree', tree, *args, '-m', json.dumps(meta)).strip().decode()
        try:
            self.git('update-ref', '--no-deref', REF, oid, parent)
        except ValueError as exc:
            raise Conflict('检查点历史已更新或无法写入') from exc
        return dict(meta, id=oid, kind='checkpoint')

    def read(self, key, include):
        if not OID.fullmatch(key) or not any(row['id'] == key for row in self.rows()):
            raise ValueError('请选择当前工程的提交或检查点')
        entries = {}
        for entry in self.git('ls-tree', '-rz', key).split(b'\0'):
            if not entry:
                continue
            info, raw = entry.split(b'\t', 1)
            mode, kind, oid = info.split()
            path = Path(os.fsdecode(raw))
            if include(path):
                if mode not in (b'100644', b'100755') or kind != b'blob' or os.fsencode(path) != raw:
                    raise ValueError(f'不支持的工程路径 {path}')
                entries[str(path)] = oid
        files = {}
        raw = self.git('cat-file', '--batch', data=b''.join(oid+b'\n' for oid in entries.values()))
        pos = 0
        for name, oid in entries.items():
            end = raw.index(b'\n', pos)
            header = raw[pos:end].split()
            if len(header) != 3 or header[:2] != [oid, b'blob']:
                raise ValueError('Git 对象丢失')
            pos = end + 1
            size = int(header[2])
            content = raw[pos:pos+size]
            algo = hashlib.sha1 if len(oid) == 40 else hashlib.sha256
            if algo(b'blob %d\0' % size + content).hexdigest().encode() != oid:
                raise ValueError('Git 对象损坏')
            if not ts_footage(Path(name), content):
                files[name] = content
            pos += size + 1
        return files
