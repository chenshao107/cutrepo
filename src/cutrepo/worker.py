"""One persistent, isolated render process per successfully loaded preview."""
from io import BytesIO
import json
from multiprocessing.connection import Connection
import os
import signal
import socket
import subprocess
import sys
from threading import Lock
import traceback


def serve(pipe):
    stack = source = None
    try:
        from .render import preview_image
        from . import layers
        from .runtime import build
        from . import ui

        project, source, stack = build()
        edit = project.timeline
        clip = edit.apply(source)
        templates = {item.id: (item.motion, info['defaults'])
                     for item, info in zip(stack.items, stack.meta)}
        # A graphic may read script controls while drawing. In that case a
        # trial still must include it in z order, not the cached browser tiles.
        live = any((info.get("media") or {}).get("live") for info in stack.meta)
        composed = revision = None
        saved = {spec['id']: spec['value'] for spec in ui.describe()}
        while True:
            command, target, values = json.loads(pipe.recv_bytes())
            try:
                if command == 'boundary':
                    import numpy as np
                    from PIL import Image
                    ui.update(saved)
                    frame = edit.boundary(source, *target)
                    image = Image.fromarray(np.asarray(frame, dtype=np.uint8)).convert('RGB')
                    image.thumbnail((384, 216))
                    buf = BytesIO()
                    image.save(buf, 'JPEG', quality=88)
                    pipe.send_bytes(b'I' + buf.getvalue())
                    continue
                if command == 'document':
                    ui.update(saved)
                    index, cue = target
                    image = stack.items[index].media.image(cue, values)
                    buf = BytesIO()
                    image.convert('RGBA').save(buf, 'PNG')
                    pipe.send_bytes(b'I' + buf.getvalue())
                    continue
                if command == 'motion':
                    ui.update(saved)
                    motion, defaults = templates[target]
                    count = defaults['end'] - defaults['start']
                    pipe.send_bytes(b'J' + json.dumps(layers.sample(motion, values, count, edit.fps)).encode())
                    continue
                ui.update(values)
                t = target
                if live:
                    state = project.store.read()
                    if revision != state[1]:
                        from .project import Project
                        current = Project(project._meta, state, store=project.store)
                        stack.close()
                        revision = None
                        if any((i.get("media") or {}).get("live") for i in current.layers):
                            composed = stack.apply(clip, project=current)
                        else:
                            composed = clip
                        revision = state[1]
                image = preview_image(composed if live else clip, t)
                if image.height > project.settings.preview_height:
                    image.thumbnail((image.width, project.settings.preview_height))
                buf = BytesIO()
                image.convert('RGB').save(buf, 'JPEG', quality=89)
                pipe.send_bytes(b'I' + buf.getvalue())
            except Exception:
                pipe.send_bytes(b'E' + traceback.format_exc()[-1400:].encode())
    except EOFError:
        pass
    except Exception:
        pipe.send_bytes(b'E' + traceback.format_exc()[-1400:].encode())
    finally:
        if stack is not None:
            stack.close()
        if source is not None:
            source.close()
        pipe.close()


def terminate(process):
    """Stop one dedicated process group, including its media readers."""
    if process is None or process.poll() is not None:
        return
    try:
        os.killpg(process.pid, signal.SIGTERM)
        process.wait(timeout=2)
    except subprocess.TimeoutExpired:
        os.killpg(process.pid, signal.SIGKILL)
        process.wait()
    except ProcessLookupError:
        pass


class Worker:
    def __init__(self, root):
        self.root = root
        self.lock = Lock()
        self.process = None
        self.version = None

    def _start(self):
        parent, child = socket.socketpair()
        with parent, child:
            self.process = subprocess.Popen(
                [sys.executable, '-B', '-m', 'cutrepo.worker', str(child.fileno())],
                cwd=self.root, pass_fds=(child.fileno(),), start_new_session=True)
            self.pipe = Connection(parent.detach())

    def _stop(self):
        if self.process is not None:
            self.pipe.close()
            # A newly prewarmed worker can still be laying out HTML/SVG when
            # the editor closes. Let it reach EOF and close Playwright first.
            try:
                self.process.wait(timeout=4)
            except subprocess.TimeoutExpired:
                terminate(self.process)
            self.process = None

    def reload(self, version, enabled):
        with self.lock:
            self._stop()
            self.version = version
            if enabled:
                self._start()

    def request(self, version, command, target, values):
        with self.lock:
            if version != self.version:
                raise ValueError('工程已更新')
            if self.process is None:
                self._start()
            try:
                self.pipe.send_bytes(json.dumps([command, target, values]).encode())
                if not self.pipe.poll(30):
                    self._stop()
                    raise ValueError('试调渲染超时')
                result = self.pipe.recv_bytes()
            except (EOFError, OSError):
                self._stop()
                raise ValueError('试调进程已退出，请重试') from None
            if result[:1] == b'E':
                raise ValueError(result[1:].decode())
            if result[:1] == b'J':
                return json.loads(result[1:])
            return result[1:]


if __name__ == '__main__':
    serve(Connection(int(sys.argv[1])))
