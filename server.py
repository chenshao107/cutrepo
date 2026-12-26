"""Loopback-only development server for trusted local Python projects."""
import json
import os
from pathlib import Path
import re
import subprocess
import sys
from threading import Lock, Thread
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

os.chdir(Path(__file__).resolve().parent)
CACHE = Path('.review')
CACHE.mkdir(exist_ok=True)
PORT = int(os.environ.get('PORT', 8787))
lock = Lock()
status = {'busy': True, 'error': None}


def changes():
    files = [Path('main.py')]
    for folder in ('assets', 'scenes', 'effects', 'analysis'):
        files.extend(p for p in Path(folder).rglob('*') if p.is_file() and '__pycache__' not in p.parts)
    files.extend(p for p in Path('.').glob('*.py') if p.name not in ('server.py','main.py'))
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
        status.update(busy=True, error=None)
        version = str(time.time_ns())
        target = CACHE / (version + '.mp4')
        try:
            job = subprocess.run([sys.executable, '-B', 'render.py', str(target), '--preview'],
                                 stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, text=True)
            if job.returncode:
                raise RuntimeError(job.stderr[-2000:])
            meta = json.loads(target.with_suffix('.json').read_text())
            if changes() != now:
                last = None
                continue
            with lock:
                status.update(version=version, meta=meta, busy=False)
            for old in sorted(CACHE.glob('[0-9]*.mp4'))[:-2]:
                old.unlink(missing_ok=True)
                old.with_suffix('.json').unlink(missing_ok=True)
        except Exception as exc:
            status.update(busy=False, error=str(exc))


def read_notes():
    path = CACHE / 'notes.json'
    return json.loads(path.read_text()) if path.exists() else []


def save(name, value):
    temp = CACHE / (name + '.tmp')
    temp.write_text(json.dumps(value, indent=2, ensure_ascii=False) + '\n')
    temp.replace(CACHE / (name + '.json'))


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
        if self.path == '/status':
            with lock:
                data = dict(status, notes=read_notes())
            return self.reply(data)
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

    def do_POST(self):
        if not self.local() or self.headers.get('Content-Type') != 'application/json':
            return self.send_error(403)
        if self.path not in ('/state', '/note', '/delete'):
            return self.send_error(404)
        try:
            length = int(self.headers.get('Content-Length', 0))
            if not 0 < length <= 16384:
                raise ValueError
            data = json.loads(self.rfile.read(length))
            with lock:
                if self.path == '/delete':
                    save('notes', [n for n in read_notes() if n['id'] != data['id']])
                else:
                    if data['version'] != status.get('version'):
                        return self.send_error(409)
                    meta = status['meta']
                    t,a,b = (float(data[k]) for k in ('time','start','end'))
                    if not (0 <= t <= meta['duration'] and 0 <= a < b <= meta['duration']):
                        raise ValueError
                    record = dict(version=data['version'], time=t, start=a, end=b,
                                  fps=meta['fps'], entry='main.py')
                    if self.path == '/note':
                        text = data['text'].strip()
                        if not text or len(text)>2000:
                            raise ValueError
                        record.update(id=str(time.time_ns()), text=text)
                        save('notes', read_notes() + [record])
                    else:
                        save('state', record)
        except (KeyError, TypeError, ValueError, AttributeError):
            return self.send_error(400)
        self.reply({'ok': True})


if __name__ == '__main__':
    server = ThreadingHTTPServer(('127.0.0.1', PORT), Handler)
    Thread(target=watch, daemon=True).start()
    print(f'http://localhost:{PORT}', flush=True)
    server.serve_forever()
