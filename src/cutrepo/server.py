"""One loopback HTTP listener. All project operations are scoped by URL."""
from bisect import bisect_right
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
import re
import signal
from threading import Thread

from PIL import Image

from . import audio, editor, feedback, scene, ui
from .library import Library, create, project_path
from .session import EDIT_ROUTES, layer_data

WEB = Path(__file__).parent / 'web'


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def local(self):
        # SSH may map a different local port. Still require a loopback Host
        # and an exact Origin match including the browser-facing port.
        host = self.headers.get('Host', '')
        match = re.fullmatch(r'(?:localhost|127[.]0[.]0[.]1|\[::1\]):([0-9]{1,5})', host)
        if not match or not 0 < int(match[1]) <= 65535:
            return False
        return self.headers.get('Origin', 'http://' + host) == 'http://' + host

    def reply(self, data, mime='application/json', code=200):
        body = data if isinstance(data, bytes) else json.dumps(data).encode()
        self.send_response(code)
        self.send_header("X-Frame-Options", "DENY")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header('Content-Type', mime)
        self.send_header('Content-Length', str(len(body)))
        self.send_header('Cache-Control', 'no-store')
        try:
            self.end_headers()
            self.wfile.write(body)
        except (BrokenPipeError, ConnectionResetError):
            # The page may reload while a preview is rendering. Don't send a second response.
            self.close_connection = True

    def resolve(self):
        match = re.fullmatch(r'/projects/([0-9a-f]{20})(/.*)', self.path)
        if not match:
            self.send_error(404)
            return False
        self.session = self.server.library.lookup(match[1])
        if self.session is None:
            if self.command == 'GET' and match[2] == '/':
                self.send_response(303)
                self.send_header('Location', '/')
                self.end_headers()
            else:
                self.reply({'error': '请从工程列表重新打开'}, code=410)
            return False
        self.path = match[2]
        return True

    def snapshot(self):
        status = self.session.status
        data = dict(status, notes=feedback.pending(self.session.store.cache),
                    projectPath=str(self.session.store.root))
        data['preview'] = self.session.preview()
        focus = data.get('focus')
        if focus and not (self.session.store.cache / (focus['version'] + '.focus.jpg')).is_file():
            data.pop('focus')
        if 'meta' in status:
            try:
                project = self.session.display_project()
                data['meta'] = dict(status['meta'], layers=project.layers, audio=project.audio,
                                    objectGroups=project.groups, candidates=project.candidates)
                data.update(layer_data(project))
            except (ValueError, TypeError, KeyError, OSError) as exc:
                data.update(error=str(exc), layerError=True)
        if 'meta' in data and not data.get('layerError'):
            data['meta'].pop('playback', None)
            revision = data.get('cut', {}).get('revision', data['layerRevision'])
            try:
                history = self.session.operations.describe(revision, self.session.published[1])
                data['history'] = history
                data['undoCut'] = bool(history['entries'] and history['entries'][0]['id'] != history['current'])
            except (ValueError, OSError) as exc:
                data['historyError'] = str(exc)
        return data

    def do_GET(self):
        if not self.local():
            return self.send_error(403)
        if self.path == '/':
            return self.reply((WEB/'home.html').read_bytes(), 'text/html; charset=utf-8')
        if self.path == '/logo.svg':
            return self.reply((WEB/'logo.svg').read_bytes(), 'image/svg+xml')
        if self.path == '/api/projects':
            return self.reply(dict(app='cutrepo', projects=self.server.library.listing()))
        cover = re.fullmatch(r'/covers/([a-f0-9]{20})/([0-9]+)\.jpg', self.path)
        if cover:
            body = self.server.library.cover(*cover.groups())
            if body:
                return self.reply(body, 'image/jpeg')
            return self.send_error(404)
        if not self.resolve():
            return
        if self.path == '/':
            return self.reply((WEB/'index.html').read_bytes(), 'text/html; charset=utf-8')
        if self.path in ('/controls.css', '/layers.css', '/workspace.css', '/editor.js'):
            mime = 'text/javascript' if self.path.endswith('js') else 'text/css'
            return self.reply((WEB / self.path[1:]).read_bytes(), mime + '; charset=utf-8')
        status = self.session.status
        if self.path.endswith('.focus.jpg'):
            with self.session.lock:
                focus = status.get('focus')
                if focus and self.path == '/' + focus['version'] + '.focus.jpg':
                    path = self.session.store.cache / self.path[1:]
                    if path.is_file():
                        return self.reply(path.read_bytes(), 'image/jpeg')
            return self.send_error(404)
        batch = re.fullmatch(r'/export/([0-9]{1,6})/(file|cover)', self.path)
        if self.path == '/export' or batch:
            job = status.get('delivery', {})
            name = job.get('file')
            if batch:
                rows = job.get('results', [])
                i = int(batch[1])
                name = rows[i].get(batch[2]) if i < len(rows) else None
            folder = self.session.store.root / 'output'
            if name and not folder.is_symlink():
                path = folder / name
                if path.is_file() and not path.is_symlink():
                    return self.video(path, download=True)
            return self.send_error(404)
        source = re.fullmatch(r'/recording/([0-9]+)/([0-9]{1,8})[.]mp4', self.path)
        if source:
            with self.session.lock:
                meta = self.session.base_meta
                index = int(source[2])
                if source[1] != status.get('version'):
                    prior = self.session.previous_playback
                    meta = prior.meta if prior and prior.version == source[1] else None
                if not meta or index >= len(meta['timeline']['shots']):
                    return self.send_error(404)
                shot = meta['timeline']['shots'][index]
                if not shot.get('direct') or 'available' not in shot:
                    return self.send_error(404)
                path = self.session.store.root / shot['path']
            return self.video(path)
        track = re.fullmatch(r'/cut/([0-9]+)[.]wav', self.path)
        if track:
            with self.session.lock:
                playback = self.session.playback
                if not playback or track[1] != status['cut']['id']:
                    prior = self.session.previous_playback
                    if not prior or prior.id != track[1]:
                        return self.send_error(404)
                    playback = prior.playback
            return self.stream(playback.size, playback.chunk, 'audio/wav')
        if self.path == '/status':
            with self.session.lock:
                data = self.snapshot()
            return self.reply(data)
        if re.fullmatch(r'/[0-9]+[.][0-9]+[.][0-9]+[.]webp', self.path):
            path = self.session.store.cache / self.path[1:]
            if path.is_file():
                return self.reply(path.read_bytes(), 'image/webp')
        if re.fullmatch(r'/[0-9]+[.](?:motion|strip)[.]json', self.path):
            path = self.session.store.cache / self.path[1:]
            if path.is_file():
                return self.reply(path.read_bytes())
        if re.fullmatch(r'/stickers/png_[0-9a-f]{32}[.]png', self.path):
            path = self.session.store.stickers / self.path.split('/')[-1]
            if path.is_file():
                return self.reply(path.read_bytes(), 'image/png')
        if re.fullmatch(r'/[0-9]+[.][0-9]+[.]png', self.path):
            path = self.session.store.cache / self.path[1:]
            if path.is_file():
                return self.reply(path.read_bytes(), 'image/png')
        if re.fullmatch(r'/[0-9]+\.mp4', self.path):
            path = self.session.store.cache / self.path[1:]
            if path.is_file():
                return self.video(path)
        self.send_error(404)

    def video(self, path, download=False):
        # Browser seeking requires HTTP byte ranges.
        with path.open('rb') as src:
            def read(start, end):
                src.seek(start)
                return src.read(end-start)
            mime = {'.png': 'image/png', '.mkv': 'video/x-matroska'}
            return self.stream(os.fstat(src.fileno()).st_size, read, mime.get(path.suffix, 'video/mp4'),
                               path.name if download else None)

    def stream(self, size, read, mime, filename=None):
        match = re.fullmatch(r'bytes=(\d+)-(\d*)', self.headers.get('Range', ''))
        start = int(match[1]) if match else 0
        end = min(size-1, int(match[2])) if match and match[2] else size-1
        if start > end:
            return self.send_error(416)
        self.send_response(206 if match else 200)
        self.send_header('Content-Type', mime)
        if filename:
            from urllib.parse import quote
            self.send_header('Content-Disposition', "attachment; filename*=UTF-8''" + quote(filename))
        self.send_header('Accept-Ranges', 'bytes')
        if match:
            self.send_header('Content-Range', f'bytes {start}-{end}/{size}')
        self.send_header('Content-Length', str(end-start+1))
        self.end_headers()
        left = end-start+1
        try:
            while left:
                chunk = read(start, min(end+1, start+131072))
                if not chunk:
                    break
                self.wfile.write(chunk)
                start += len(chunk)
                left -= len(chunk)
        except (ValueError, OSError):
            self.close_connection = True

    def control(self, data):
        status = self.session.status
        with self.session.lock:
            self.session.require_current(data['version'])
            meta = status['meta']
            values = ui.validate_all(meta['controls'], data['values'])
            t = float(data['time'])
            if not 0 <= t <= meta['duration']:
                raise ValueError('无效时间')
            t = min(t, max(0, meta['duration'] - 1 / meta['fps']))
        image = self.session.worker.request(data['version'], 'frame', t, values)
        return self.reply(image, 'image/jpeg')

    def do_POST(self):
        if not self.local() or self.headers.get('Content-Type') != 'application/json':
            return self.send_error(403)
        management = self.path in ('/api/open', '/api/create', '/api/close', '/api/forget', '/api/stop')
        if not management:
            if not self.resolve():
                return
            if self.path not in EDIT_ROUTES | {'/cut', '/boundary', '/loudness', '/audition', '/git', '/checkpoint', '/preview', '/state', '/note', '/delete', '/frame', '/motion', '/text', '/source', '/audio'}:
                return self.send_error(404)
            status = self.session.status
        try:
            length = int(self.headers.get('Content-Length', 0))
            limit = {'/candidate': 1048576, '/timeline': 1048576, '/sequence': 1048576, '/layers': 1048576,
                     '/audio': 1048576, '/text': 1048576, '/frame': 1048576, '/parameters': 1048576,
                     '/stickers': 12*1024**2}.get(self.path, 16384)
            if not 0 < length <= limit:
                raise ValueError
            data = json.loads(self.rfile.read(length))
            if management:
                return self.manage(data)
            if self.path == '/cut':
                with self.session.lock:
                    try:
                        selected = self.session.cut(data)
                    except ValueError as exc:
                        return self.reply(dict(error=str(exc)), code=409 if isinstance(exc, scene.Conflict) else 422)
                    snapshot = self.snapshot()
                    if snapshot['version'] != data['version']:
                        motion = self.session.store.cache / (snapshot['version'] + '.motion.json')
                        if motion.is_file():
                            snapshot['motion'] = json.loads(motion.read_bytes())
                return self.reply(dict(selected=selected, status=snapshot))
            if self.path == '/boundary':
                with self.session.lock:
                    self.session.cut_project(data)
                    version = status['version']
                target = [data['owner'], data['frame']]
                image = self.session.worker.request(version, 'boundary', target, {})
                return self.reply(image, 'image/jpeg')
            if self.path == '/loudness':
                from .loudness import inspect
                with self.session.lock:
                    project = self.session.current_project(data)
                if not self.session.meter.acquire(blocking=False):
                    return self.reply(dict(error='正在检查响度'), code=409)
                try:
                    report = inspect(project.store.root, project.revision)
                    with self.session.lock:
                        self.session.current_project(data)
                    return self.reply(report)
                finally:
                    self.session.meter.release()
            if self.path == '/audition':
                from .candidates import preview, resolve
                with self.session.lock:
                    project = self.session.current_project(data)
                    idea = project._meta['candidates'][data['key']]
                    item, = resolve(idea, dict(shots=[data['shot']]))['shots']
                try:
                    return self.reply(preview(project.store.root, item, data['offset']), 'video/mp4')
                except ValueError as exc:
                    return self.reply(dict(error=str(exc)), code=422)
            if self.path == '/git':
                try:
                    editor.open_git(self.session.store.root, self.server.server_port)
                except (ValueError, OSError) as exc:
                    return self.reply({'error': str(exc)}, code=422)
                return self.reply({'ok': True})
            if self.path == '/checkpoint':
                from .checkpoints import Checkpoints
                try:
                    if data['action'] == 'compare':
                        from .comparison import compare
                        data.pop('action')
                        result = compare(self.session.store.root, **data)
                    else:
                        with self.session.lock:
                            if data['action'] == 'restore' and (status['busy'] or status.get('delivery', {}).get('busy')):
                                raise scene.Conflict('渲染期间不能恢复工程')
                            result = Checkpoints(self.session.store.root).run(**data)
                except (ValueError, OSError) as exc:
                    return self.reply({'error': str(exc)}, code=409 if isinstance(exc, scene.Conflict) else 422)
                return self.reply(result)
            if self.path == '/preview':
                return self.reply(self.session.configure_preview(data['action'], data.get('seconds', 600)))
            if self.path == '/audio':
                with self.session.lock:
                    project = self.session.display_project()
                    if (data['revision'] != project.revision or
                            data['version'] != status['version'] and
                            not self.session.matches_playback(data['version'], data['revision'])):
                        raise scene.Conflict('音频预览已更新')
                    read = self.session.decode_audio
                pcm = audio.preview(project, read, data['block'], data['values'])
                return self.reply(pcm, 'application/octet-stream')
            if self.path == '/source':
                with self.session.lock:
                    project = self.session.cut_project(data) if self.session.playback else self.session.current_project(data)
                    refs = project.sources(data['id'], cue=data.get('textKey'))
                if 'target' in data:
                    try:
                        editor.open_source(project.store.root, self.server.server_port, refs[data['target']])
                    except ValueError as exc:
                        return self.reply({'error': str(exc)}, code=422)
                return self.reply(refs)
            if self.path == '/text':
                with self.session.lock:
                    project = self.session.current_project(data)
                    info = next(i for i in project.layers if i['id'] == data['id'])
                    cue = data['cue']
                    if type(cue) is not int:
                        raise ValueError('无效源码索引')
                    field = info['media']['fields'][str(cue)]
                    line = ui.validate_source(data['text'], field.get('language'))
                try:
                    image = self.session.worker.request(data['version'], 'document', [info['index'], cue],
                                                        {field['key']: line})
                except ValueError as exc:
                    return self.reply({'error': str(exc).strip().splitlines()[-1]}, code=422)
                return self.reply(image, 'image/png')
            if self.path == '/motion':
                with self.session.lock:
                    project = self.session.current_project(data)
                    info = next(i for i in project.layers if i['id'] == data['id'])
                    params = ui.validate_all(info['component']['fields'], data['params'])
                return self.reply(self.session.worker.request(data['version'], 'motion', info['prototype'], params))
            if self.path in EDIT_ROUTES:
                with self.session.lock:
                    try:
                        result = self.session.edit_project(self.path, data)
                    except scene.Conflict:
                        raise
                    except ValueError as exc:
                        if self.path in ('/settings', '/defaults', '/export', '/groups', '/sequence'):
                            return self.reply({'error': str(exc)}, code=422)
                        raise
                return self.reply(result)
            if self.path == '/frame':
                try:
                    return self.control(data)
                except ValueError as exc:
                    return self.reply({'error': str(exc)})
            with self.session.lock:
                cache = self.session.store.cache
                if self.path == '/delete':
                    feedback.delete(cache, data['id'])
                elif self.path == '/note' and 'editId' in data:
                    if not isinstance(data['editId'], str):
                        raise ValueError
                    feedback.save(cache, data['text'], edit_id=data['editId'])
                else:
                    if (data['version'] != status.get('version') and
                            not self.session.matches_playback(data['version'], data.get('layerRevision'))):
                        return self.send_error(409)
                    if status.get('cut', {}).get('runs') and self.session.view[1] != data.get('layerRevision'):
                        return self.send_error(409)
                    project = self.session.display_project()
                    meta = status['meta']
                    t,a,b = (float(data[k]) for k in ('time','start','end'))
                    if not (0 <= t <= meta['duration'] and 0 <= a < b <= meta['duration']):
                        raise ValueError
                    record = dict(version=data['version'], time=t, start=a, end=b,
                                  fps=meta['fps'], entry='main.py')
                    edit = project.timeline
                    record['build_time'] = edit.source_time(min(t, (edit.length-1)/edit.fps))
                    frame = min(edit.length-1, int(t*edit.fps+1e-7))
                    record['clip'] = edit.ids[bisect_right(edit.offsets, frame)-1]
                    if origin := edit.origin(frame):
                        record['origin'] = origin
                    selected = data.get('object')
                    if selected is not None:
                        if selected not in project.objects:
                            return self.send_error(400)
                        record['object'] = selected
                    record['layerRevision'] = data.get('layerRevision')
                    if self.path == '/note':
                        scope = data.get('scope', 'range')
                        if scope not in ('point', 'range'):
                            raise ValueError
                        record['scope'] = scope
                        cue = data.get('cue')
                        if cue is not None:
                            layer = next(item for item in project.layers if item['id'] == selected)
                            field = next(f for f in layer['media']['fields'].values() if f['key'] == cue)
                            record['cue'] = field['key']
                        feedback.save(cache, data['text'], anchor=record)
                    else:
                        self.session.playhead = t
                        self.session.save('state', record)
        except (scene.Conflict, feedback.Changed):
            return self.send_error(409)
        except (KeyError, TypeError, ValueError, AttributeError, OSError, StopIteration, Image.DecompressionBombError):
            return self.send_error(400)
        self.reply({'ok': True})

    def manage(self, data):
        library = self.server.library
        try:
            if self.path == '/api/stop':
                # Send the complete response before the last non-daemon thread exits.
                self.reply({'ok': True})
                self.wfile.flush()
                self.server.shutdown()
                return
            elif self.path in ('/api/close', '/api/forget'):
                library.close(data['id'], forget=self.path == '/api/forget')
            else:
                root = project_path(data['path'])
                if self.path == '/api/create':
                    create(root)
                key = library.register(root, start=True)
                return self.reply(dict(id=key, url=f'/projects/{key}/'))
        except (OSError, ValueError) as exc:
            return self.reply(dict(error=str(exc)), code=400)
        return self.reply({'ok': True})


def serve(port, roots):
    with ThreadingHTTPServer(('127.0.0.1', port), Handler) as server:
        library = server.library = Library()
        for root in roots:
            library.register(root)

        def stop(*_):
            Thread(target=server.shutdown, daemon=True).start()

        signal.signal(signal.SIGTERM, stop)
        signal.signal(signal.SIGINT, stop)
        print(f'http://localhost:{server.server_port}/', flush=True)
        try:
            server.serve_forever(poll_interval=.2)
        finally:
            library.shutdown()
