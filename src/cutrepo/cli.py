"""CutRepo commands. A single local service is shared by all open calls."""
import argparse
from http.client import HTTPConnection
from itertools import count
import json
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import time
import webbrowser

from .library import create, data_dir, project_id


def request(port, endpoint, data=None):
    client = HTTPConnection('127.0.0.1', port, timeout=12)
    try:
        if data is None:
            client.request('GET', endpoint)
        else:
            client.request('POST', endpoint, json.dumps(data), {'Content-Type': 'application/json'})
        response = client.getresponse()
        try:
            value = json.load(response)
        except (ValueError, UnicodeError):
            raise ValueError(f'端口 {port} 没有返回有效的 CutRepo 响应') from None
        if response.status != 200:
            raise ValueError(value.get('error', f'请求失败 HTTP {response.status}'))
        return value
    finally:
        client.close()


def connect(port, start=False):
    try:
        info = request(port, '/api/projects')
    except ConnectionRefusedError:
        if not start:
            raise ValueError('CutRepo 服务尚未启动') from None
        folder = data_dir()
        folder.mkdir(exist_ok=True, parents=True)
        log = folder/'server.log'
        with log.open('ab') as stream:
            proc = subprocess.Popen([sys.executable, '-m', 'cutrepo', 'serve', '--port', str(port)],
                                    stdin=subprocess.DEVNULL, stdout=stream, stderr=stream,
                                    start_new_session=True, cwd=folder)
        for _ in range(80):
            time.sleep(.1)
            try:
                return connect(port)
            except ValueError:
                if proc.poll() is not None:
                    break
        raise ValueError(f'服务未启动，请查看 {log}')
    if not isinstance(info, dict) or info.get('app') != 'cutrepo':
        raise ValueError(f'端口 {port} 已被占用')
    return info['projects']


def publish(staged, dest):
    """Publish completed renders without following or replacing existing targets."""
    metadata = staged.with_suffix('.json')
    for number in count(1):
        path = dest if number == 1 else dest.with_stem(f'{dest.stem} ({number})')
        sidecar = path.with_suffix('.json')
        if metadata.is_file():
            try:
                os.link(metadata, sidecar)
            except FileExistsError:
                continue
        try:
            # Same filesystem, exclusive even when another export finishes first.
            os.link(staged, path)
            return path
        except OSError as error:
            if metadata.is_file() and sidecar.samefile(metadata):
                sidecar.unlink()
            if not isinstance(error, FileExistsError):
                raise


def render(args):
    dest = args.output.expanduser().absolute()
    dest.parent.mkdir(parents=True, exist_ok=True)
    if dest.suffix.lower() == '.json':
        raise ValueError('导出文件需要使用视频或图片扩展名')
    with TemporaryDirectory(dir=dest.parent, prefix='.cutrepo-') as folder:
        staged = Path(folder) / ('render' + dest.suffix)
        command = [sys.executable, '-B', '-m', 'cutrepo.render', str(staged)]
        for option in ('frame', 'start', 'end', 'preset', 'crf'):
            if getattr(args, option) is not None:
                command.extend(['--'+option, str(getattr(args, option))])
        if args.preview:
            command.append('--preview')
        status = subprocess.call(command, cwd=args.project.expanduser())
        if not status:
            print(publish(staged, dest))
        return status


def main():
    parser = argparse.ArgumentParser(prog='cutrepo')
    commands = parser.add_subparsers(dest='command', required=True)
    port_default = os.environ.get('CUTREPO_PORT', '8787')
    for name, help_text in [('serve','前台运行工程选择页'), ('open','打开工程并输出预览地址'),
                            ('list','列出最近工程'), ('status','查看工程状态'),
                            ('close','关闭指定工程的进程'), ('stop','停止整个服务'),
                            ('init','在空目录创建工程'), ('render','导出成片或单帧')]:
        cmd = commands.add_parser(name, help=help_text)
        if name not in ('init', 'render'):
            cmd.add_argument('--port', type=int, default=port_default)
        if name in ('open', 'close', 'status', 'init'):
            cmd.add_argument('path', nargs='?', default='.', type=Path)
        if name == 'open':
            cmd.add_argument('--workspace', type=Path, help='VS Code 打开的单文件夹工作区根目录')
            cmd.add_argument('--browser', action='store_true', help='同时打开浏览器')
        if name == 'serve':
            cmd.add_argument('projects', nargs='*', type=Path, help='添加到最近工程，按需加载')
        if name == 'render':
            cmd.add_argument('--project', default='.', type=Path)
            cmd.add_argument('output', type=Path)
            cmd.add_argument('--preview', action='store_true', help='生成编辑预览和元数据')
            cmd.add_argument('--preset', choices=['delivery','review','lossless'],
                             help='发布 MP4、审片 MP4、无损 MKV，默认使用工程设置')
            cmd.add_argument('--crf', type=int, help='发布 MP4 质量 0–51，越小质量越高')
            for option in ('frame', 'start', 'end'):
                cmd.add_argument('--'+option, type=float)
    deliver = commands.add_parser('deliver', help='按名称批量交付，省略名称时导出全部')
    deliver.add_argument('--project', default='.', type=Path)
    deliver.add_argument('names', nargs='*')
    deliver.add_argument('--list', action='store_true')
    loudness = commands.add_parser('loudness', help='测量当前混音或指定成片的响度和真峰值')
    loudness.add_argument('--project', default='.', type=Path)
    loudness.add_argument('--file', type=Path)
    preview = commands.add_parser('preview', help='控制已打开工程的网页预览')
    preview.add_argument('action', choices=['auto', 'manual', 'refresh', 'pause', 'resume'])
    preview.add_argument('path', nargs='?', default='.', type=Path)
    preview.add_argument('--port', default=port_default, type=int)
    preview.add_argument('--seconds', type=int, help='暂停时长，默认 600 秒，最长 86400 秒')
    assets = commands.add_parser('assets', help='登记、查看或找回工程素材')
    actions = assets.add_subparsers(dest='action', required=True)
    for name in ('add', 'list', 'relink'):
        action = actions.add_parser(name)
        action.add_argument('--project', default='.', type=Path)
        if name == 'add':
            action.add_argument('name')
            action.add_argument('file', type=Path, help='相对于当前终端目录')
            action.add_argument('--replace', action='store_true', help='接受不同内容的新版本')
        elif name == 'relink':
            action.add_argument('names', nargs='*', help='默认检查全部素材')
            action.add_argument('--search', action='append', type=Path, default=[],
                                help='递归查找并修复清单，可多次指定')
    checkpoint = commands.add_parser('checkpoint', help='创建、核对和恢复工程检查点')
    actions = checkpoint.add_subparsers(dest='action', required=True)
    for name in ('create', 'list', 'diff', 'restore', 'migrate', 'compare'):
        action = actions.add_parser(name)
        action.add_argument('--project', default='.', type=Path)
        if name == 'create':
            action.add_argument('label')
            action.add_argument('--note', dest='notes', action='append', help='关联反馈 ID，默认全部待处理反馈')
        if name == 'compare':
            action.add_argument('--time', type=float, required=True, help='成片时间，单位为秒')
            action.add_argument('--seconds', type=float, default=0, help='带声对比片长，最多 10 秒，默认单帧')
            action.add_argument('--other', help='另一版本 ID，默认与当前磁盘内容对比')
            action.add_argument('--output', type=Path, required=True, help='存放 A/B 帧的新目录')
        if name in ('diff', 'restore', 'compare'):
            action.add_argument('id')
        if name == 'restore':
            action.add_argument('--against', required=True, help='上次 diff 返回的工程版本')
    notes = commands.add_parser('notes', help='读取或归档工程的审片反馈')
    actions = notes.add_subparsers(dest='action', required=True)
    for name in ('list', 'resolve'):
        action = actions.add_parser(name)
        action.add_argument('--project', default='.', type=Path)
        if name == 'resolve':
            action.add_argument('ids', nargs='+', help='已完成的反馈 ID')
    args = parser.parse_args()
    try:
        if args.command == 'deliver':
            from .project import Project
            from . import editions
            project = Project.open(args.project)
            if args.list:
                print(json.dumps(project.deliveries, ensure_ascii=False, indent=2))
                return
            rows = editions.run(project, editions.selected(project, args.names or list(project.deliveries)))
            print(json.dumps(rows, ensure_ascii=False, indent=2))
            return int(any('error' in row for row in rows))
        if args.command == 'loudness':
            from .loudness import inspect, measure
            report = measure(file=args.file.expanduser()) if args.file else inspect(args.project.expanduser())
            print(json.dumps(report, ensure_ascii=False, indent=2))
            return
        if args.command == 'checkpoint':
            from .checkpoints import Checkpoints
            if args.action == 'compare':
                from .comparison import compare
                import base64
                result = compare(args.project, id=args.id, time=args.time, other=args.other, seconds=args.seconds)
                dest = args.output.expanduser()
                dest.mkdir(parents=True, exist_ok=False)
                for side in ('left', 'right'):
                    image = result[side].pop('video' if args.seconds else 'image', None)
                    if image:
                        path = dest/(side+('.mp4' if args.seconds else '.png'))
                        path.write_bytes(base64.b64decode(image.split(',', 1)[1]))
                        result[side]['file'] = str(path)
                print(json.dumps(result, ensure_ascii=False, indent=2))
                return int(any('error' in result[k] for k in ('left', 'right')))
            options = {k: v for k, v in vars(args).items() if k in ('label', 'notes', 'id', 'against')}
            result = Checkpoints(args.project).run(args.action, **options)
            print(json.dumps(result, ensure_ascii=False, indent=2))
            return
        if args.command == 'assets':
            from .assets import Assets
            items = Assets(args.project)
            if not (items.root / 'main.py').is_file():
                raise ValueError(f'找不到工程 {items.root}/main.py')
            if args.action == 'add':
                result = items.add(args.name, args.file.expanduser().resolve(strict=True),
                                   replace=args.replace)
            elif args.action == 'list':
                result = items.entries()
            else:
                result = {}
                failed = False
                roots = [p.expanduser().resolve() for p in args.search]
                for name in args.names or items.entries():
                    try:
                        result[name] = str(items.resolve(name, search=roots))
                    except (OSError, ValueError) as exc:
                        failed = True
                        result[name] = {'error': str(exc)}
                print(json.dumps(result, ensure_ascii=False, indent=2))
                return int(failed)
            print(json.dumps(result, ensure_ascii=False, indent=2))
            return
        if args.command == 'notes':
            from . import feedback
            root = args.project.expanduser().resolve()
            if not (root / 'main.py').is_file():
                raise ValueError(f'找不到工程 {root}/main.py')
            cache = root / '.review'
            result = feedback.pending(cache) if args.action == 'list' else feedback.resolve(cache, args.ids)
            print(json.dumps(result, ensure_ascii=False, indent=2))
            return
        if args.command == 'render':
            return render(args)
        if args.command == 'init':
            root = args.path.expanduser().resolve()
            create(root)
            print(root)
            return
        port = args.port
        if not 1 <= port <= 65535:
            parser.error('无效的端口')
        if args.command == 'serve':
            from .server import serve
            return serve(port, [p.expanduser() for p in args.projects])
        if args.command == 'open' and not (args.path.expanduser()/'main.py').is_file():
            parser.error('目录中没有 main.py，创建工程请使用 cutrepo init')
        projects = connect(port, start=args.command == 'open')
        if args.command == 'list':
            print(json.dumps(projects, indent=2, ensure_ascii=False))
        elif args.command == 'stop':
            request(port, '/api/stop', {})
        else:
            root = args.path.expanduser().resolve()
            key = project_id(root)
            if args.command == 'open':
                from . import editor
                editor.bind(root, port, args.workspace)
                result = request(port, '/api/open', {'path': str(root)})
                url = f"http://localhost:{port}{result['url']}"
                print(url)
                if args.browser:
                    webbrowser.open(url)
            elif args.command == 'close':
                request(port, '/api/close', {'id': key})
            elif args.command == 'preview':
                data = dict(action=args.action)
                if args.seconds is not None:
                    if args.action != 'pause' or not 1 <= args.seconds <= 86400:
                        parser.error('--seconds 仅用于 pause，取值 1 至 86400')
                    data['seconds'] = args.seconds
                print(json.dumps(request(port, f'/projects/{key}/preview', data)))
            elif args.command == 'status':
                print(json.dumps(request(port, f'/projects/{key}/status'), ensure_ascii=False, indent=2))
    except (OSError, ValueError) as exc:
        parser.error(str(exc))
