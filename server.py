"""Loopback-only development server for trusted local Python projects."""
import base64
import json
from PIL import Image
import os
from pathlib import Path
import re
import subprocess
import sys
from threading import Lock, Thread
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import layers
import ui
import timeline
from worker import Worker

worker = Worker()
os.chdir(Path(__file__).resolve().parent)
CACHE = Path('.review')
CACHE.mkdir(exist_ok=True)
PORT = int(os.environ.get('PORT', 8787))
lock = Lock()
status = {'busy': True, 'error': None}


def changes():
    files = [ui.PARAMS, timeline.FILE]
    for folder in ('assets', 'scenes', 'effects', 'analysis'):
        files.extend(p for p in Path(folder).rglob('*') if p.is_file() and '__pycache__' not in p.parts)
    files.extend(p for p in Path('.').glob('*.py') if p.name not in ('server.py', 'worker.py', 'test_review.py'))
    return sorted((str(p), p.stat().st_mtime_ns, p.stat().st_size) for p in files if p.exists())


def watch():
    last = None
    while True:
        time.sleep(.45)
        try:
            now = changes()
        except OSError:
            continue
        if now == last:
            continue
        last = now
        with lock:
            status.update(busy=True, error=None)
        version = str(time.time_ns())
        target = CACHE / (version + '.mp4')
        try:
            job = subprocess.run([sys.executable, '-B', 'render.py', str(target), '--preview', '--interactive'],
                                 stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, text=True)
            if job.returncode:
                raise RuntimeError(job.stderr[-2000:])
            meta = json.loads(target.with_suffix('.json').read_text())
            if changes() != now:
                last = None
                continue
            worker.reload(version, bool(meta["controls"]))
            with lock:
                status.update(version=version, meta=meta, busy=False)
            for old in sorted(CACHE.glob('[0-9]*.mp4'))[:-2]:
                for image in CACHE.glob(old.stem + '.*.png'):
                    image.unlink(missing_ok=True)
                old.with_suffix('.motion.json').unlink(missing_ok=True)
                old.unlink(missing_ok=True)
                old.with_suffix('.json').unlink(missing_ok=True)
        except Exception as exc:
            with lock:
                status.update(busy=False, error=str(exc))


def read_notes():
    path = CACHE / 'notes.json'
    return json.loads(path.read_text()) if path.exists() else []


def save(name, value):
    atomic_json(CACHE / (name + '.json'), value)


def atomic_json(path, value):
    temp = path.with_suffix('.tmp')
    temp.write_text(json.dumps(value, indent=2, ensure_ascii=False) + '\n')
    temp.replace(path)


def project_meta():
    meta = status['meta']
    return dict(meta, layers=meta['layers'] + layers.imported())


def layer_data(meta):
    changes, revision = layers.read()
    values = {item['id']: layers.resolve(item['defaults'], changes.get(item['id'], {}))
              for item in meta['layers']}
    return dict(layerRevision=revision, layerValues=values)


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def local(self):
        host = self.headers.get('Host')
        return host in (f'localhost:{PORT}', f'127.0.0.1:{PORT}') and self.headers.get(
            'Origin', 'http://' + host) == 'http://' + host

    def reply(self, data, mime='application/json'):
        body = data if isinstance(data, bytes) else json.dumps(data).encode()
        self.send_response(200)
        self.send_header('Content-Type', mime)
        self.send_header('Content-Length', str(len(body)))
        self.send_header('Cache-Control', 'no-store')
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        if not self.local():
            return self.send_error(403)
        if self.path == '/':
            return self.reply(Path('web/index.html').read_bytes(), 'text/html; charset=utf-8')
        if self.path in ('/controls.js', '/controls.css', '/timeline.js', '/layers.js', '/layers.css'):
            mime = 'text/javascript' if self.path.endswith('js') else 'text/css'
            return self.reply((Path('web') / self.path[1:]).read_bytes(), mime + '; charset=utf-8')
        if self.path == '/status':
            with lock:
                data = dict(status, notes=read_notes())
                if 'meta' in status:
                    try:
                        data['meta'] = project_meta()
                        data.update(layer_data(data['meta']))
                    except (ValueError, OSError) as exc:
                        data.update(error=str(exc), layerError=True)
            return self.reply(data)
        if re.fullmatch(r'/[0-9]+[.]motion[.]json', self.path):
            path = CACHE / self.path[1:]
            if path.is_file():
                return self.reply(path.read_bytes())
        if re.fullmatch(r'/stickers/png_[0-9a-f]{32}[.]png', self.path):
            path = layers.STICKERS / self.path.split('/')[-1]
            if path.is_file():
                return self.reply(path.read_bytes(), 'image/png')
        if re.fullmatch(r'/[0-9]+[.][0-9]+[.]png', self.path):
            path = CACHE / self.path[1:]
            if path.is_file():
                return self.reply(path.read_bytes(), 'image/png')
        if re.fullmatch(r'/[0-9]+\.mp4', self.path):
            path = CACHE / self.path[1:]
            if path.is_file():
                return self.video(path)
        self.send_error(404)

    def video(self, path):
        # Browser seeking requires HTTP byte ranges.
        with path.open('rb') as src:
            size = os.fstat(src.fileno()).st_size
            match = re.fullmatch(r'bytes=(\d+)-(\d*)', self.headers.get('Range', ''))
            start = int(match[1]) if match else 0
            end = min(size-1, int(match[2])) if match and match[2] else size-1
            if start > end:
                return self.send_error(416)
            self.send_response(206 if match else 200)
            self.send_header('Content-Type', 'video/mp4')
            self.send_header('Accept-Ranges', 'bytes')
            if match:
                self.send_header('Content-Range', f'bytes {start}-{end}/{size}')
            self.send_header('Content-Length', str(end-start+1))
            self.end_headers()
            src.seek(start)
            left = end-start+1
            try:
                while left:
                    chunk = src.read(min(131072, left))
                    if not chunk:
                        break
                    self.wfile.write(chunk)
                    left -= len(chunk)
            except (BrokenPipeError, ConnectionResetError):
                pass

    def control(self, data):
        with lock:
            if not status.get('version') or data['version'] != status['version']:
                raise ValueError('预览版本已更新，请重试')
            meta = status['meta']
            values = ui.validate_all(meta['controls'], data['values'])
            if self.path == '/parameters':
                if status['busy']:
                    raise ValueError('正在更新视频，请稍后重试')
                # Preserve overrides from modules temporarily disabled by the author.
                previous = ui.read()
                for spec in meta['controls']:
                    key = spec['id']
                    if values[key] == spec['default']:
                        previous.pop(key, None)
                    else:
                        previous[key] = values[key]
                atomic_json(ui.PARAMS, previous)
                status.update(busy=True, error=None)
                return self.reply({'ok': True})
            t = float(data['time'])
            if not 0 <= t <= meta['duration']:
                raise ValueError('无效时间')
            t = min(t, max(0, meta['duration'] - 1 / meta['fps']))
        image = worker.frame(data['version'], t, values)
        return self.reply(image, 'image/jpeg')

    def do_POST(self):
        if not self.local() or self.headers.get('Content-Type') != 'application/json':
            return self.send_error(403)
        if self.path not in ('/state', '/note', '/delete', '/parameters', '/frame', '/timeline', '/layers', '/stickers'):
            return self.send_error(404)
        try:
            length = int(self.headers.get('Content-Length', 0))
            limit = {'/layers': 1048576, '/stickers': 12*1024**2}.get(self.path, 16384)
            if not 0 < length <= limit:
                raise ValueError
            data = json.loads(self.rfile.read(length))
            if self.path in ('/layers', '/stickers'):
                with lock:
                    if (status['busy'] or not status.get('version') or status.get('error')
                            or data['version'] != status['version']):
                        return self.send_error(409)
                    meta = project_meta()
                    changes, revision = layers.read()
                    if data['revision'] != revision:
                        return self.send_error(409)
                    if self.path == '/stickers':
                        entries = layers.imported()
                        if 'remove' in data:
                            key = data['remove']
                            if key not in {item['id'] for item in entries}:
                                return self.send_error(400)
                            entries = [item for item in entries if item['id'] != key]
                            key = None
                        else:
                            image = base64.b64decode(data['image'], validate=True)
                            item = layers.import_png(image, data['name'], data['anchor'],
                                                     data['start'], meta)
                            entries.append(item)
                            key = item['id']
                        atomic_json(layers.CATALOG, entries)
                        return self.reply({'selected': key})
                    values = data['values']
                    known = {item['id']: item['defaults'] for item in meta['layers']}
                    if not isinstance(values, dict) or not values or not values.keys() <= known.keys():
                        return self.send_error(400)
                    for key, style in values.items():
                        patch = layers.overrides(known[key], style)
                        if patch:
                            changes[key] = patch
                        else:
                            changes.pop(key, None)
                    atomic_json(layers.FILE, changes)
                    result = layer_data(meta)
                return self.reply(result)
            if self.path == '/timeline':
                with lock:
                    if (status['busy'] or not status.get('version')
                            or data['version'] != status['version']):
                        return self.send_error(409)
                    source = status['meta']['timeline']
                    if not isinstance(data.get('segments'), list):
                        return self.send_error(400)
                    edit = timeline.Timeline(source['fps'], source['frames'], data['segments'])
                    if edit.segments == [[0, edit.frames]]:
                        timeline.FILE.unlink(missing_ok=True)
                    else:
                        atomic_json(timeline.FILE, edit.data())
                    status.update(busy=True, error=None)
                return self.reply({'ok': True})
            if self.path in ('/frame', '/parameters'):
                try:
                    return self.control(data)
                except ValueError as exc:
                    return self.reply({'error': str(exc)})
            with lock:
                if self.path == '/delete':
                    save('notes', [n for n in read_notes() if n['id'] != data['id']])
                else:
                    if data['version'] != status.get('version'):
                        return self.send_error(409)
                    meta = project_meta()
                    t,a,b = (float(data[k]) for k in ('time','start','end'))
                    if not (0 <= t <= meta['duration'] and 0 <= a < b <= meta['duration']):
                        raise ValueError
                    record = dict(version=data['version'], time=t, start=a, end=b,
                                  fps=meta['fps'], entry='main.py')
                    edit = timeline.Timeline(**meta['timeline'])
                    record['build_time'] = edit.source_time(min(t, (edit.length-1)/edit.fps))
                    selected = data.get('object')
                    if selected is not None:
                        if selected not in ([spec['object']['id'] for spec in meta['controls']]
                                            + [layer['id'] for layer in meta['layers']]):
                            return self.send_error(400)
                        record['object'] = selected
                    if meta['layers']:
                        record['layerRevision'] = data.get('layerRevision')
                    if self.path == '/note':
                        text = data['text'].strip()
                        if not text or len(text)>2000:
                            raise ValueError
                        record.update(id=str(time.time_ns()), text=text)
                        save('notes', read_notes() + [record])
                    else:
                        save('state', record)
        except (KeyError, TypeError, ValueError, AttributeError, OSError, Image.DecompressionBombError):
            return self.send_error(400)
        self.reply({'ok': True})


if __name__ == '__main__':
    server = ThreadingHTTPServer(('127.0.0.1', PORT), Handler)
    Thread(target=watch, daemon=True).start()
    print(f'http://localhost:{PORT}', flush=True)
    server.serve_forever()
