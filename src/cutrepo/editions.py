"""Named exports. Each version builds the same saved project in a fresh interpreter."""
from dataclasses import asdict, dataclass
import json
import math
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory

from .settings import Canvas, Settings


@dataclass(frozen=True)
class Delivery:
    preset: str = 'delivery'
    start: float = 0
    end: float | None = None
    size: tuple[int, int] | None = None
    crf: int | None = None
    cover: float | None = None

    def __post_init__(self):
        if self.crf is not None and self.preset != 'delivery':
            raise ValueError('只有发布预设可设置 CRF')
        Settings(preset=self.preset, crf=18 if self.crf is None else self.crf)
        if self.size is not None:
            if not isinstance(self.size, (list, tuple)) or len(self.size) != 2:
                raise ValueError('版本尺寸需要宽、高两项')
            Canvas(*self.size)
        for t in [self.start] + [n for n in (self.end, self.cover) if n is not None]:
            if type(t) not in (float, int) or not math.isfinite(t) or t < 0:
                raise ValueError('版本时间需要非负秒数')
        if self.end is not None and self.end <= self.start:
            raise ValueError('交付区间无效')
        if self.cover is not None and (self.cover < self.start or self.end is not None and self.cover >= self.end):
            raise ValueError('封面时间须在交付区间内')


def describe(main):
    plans = getattr(main, 'DELIVERIES', {'发布版': Delivery(), '审片版': Delivery('review')})
    specs = {}
    for name, plan in plans.items():
        if (not isinstance(name, str) or not name.strip() or name.startswith('.')
                or name != name.strip() or any(c in '/\\' or ord(c) < 32 for c in name)
                or len(name.encode()) > 220 or not isinstance(plan, Delivery)):
            raise ValueError('DELIVERIES 需要用简单文件名映射到 Delivery')
        specs[name] = asdict(plan)
    return specs


def selected(project, names):
    plans = project.deliveries
    if (not isinstance(names, list) or not names or any(not isinstance(n, str) or n not in plans for n in names)
            or len(set(names)) != len(names)):
        raise ValueError('请选择至少一个有效且不重复的交付版本')
    return {n: plans[n] for n in names}


def run(project, plans, *, start=subprocess.Popen, progress=None):
    from .cli import publish
    root = project.store.root
    folder = root/'output'
    folder.mkdir(exist_ok=True)
    if folder.is_symlink():
        raise ValueError('导出目录不能是符号链接')
    results = []
    for name, spec in plans.items():
        if progress:
            progress(name, results.copy())
        suffix = '.mkv' if spec['preset'] == 'lossless' else '.mp4'
        row = dict(name=name)
        try:
            with TemporaryDirectory(dir=folder, prefix='.cutrepo-') as temp:
                dest = Path(temp)/('render' + suffix)
                args = [sys.executable, '-B', '-m', 'cutrepo.render', str(dest),
                        '--revision', project.revision, '--edition='+name,
                        '--plan', json.dumps(spec, sort_keys=True)]
                job = start(args, cwd=root, start_new_session=True, stdout=subprocess.DEVNULL,
                            stderr=subprocess.PIPE, text=True)
                _, errors = job.communicate()
                if job.returncode:
                    raise ValueError(errors[-800:] or '版本导出失败')
                row['file'] = publish(dest, folder/(name + suffix)).name
                if spec['cover'] is not None:
                    row['cover'] = publish(dest.with_suffix('.png'), folder/(name + '.png')).name
        except (OSError, ValueError) as e:
            row['error'] = str(e)
        results.append(row)
    return results
