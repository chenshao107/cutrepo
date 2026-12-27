"""One persistent, isolated render process per successfully loaded preview."""
from io import BytesIO
from multiprocessing import get_context
from threading import Lock
import traceback


def serve(pipe):
    try:
        import main
        import ui
        from PIL import Image

        from timeline import Timeline
        source = main.build()
        clip = Timeline.for_clip(source).apply(source)
        while True:
            t, values = pipe.recv()
            try:
                ui.update(values)
                image = Image.fromarray(clip.get_frame(t))
                if image.height > 540:
                    image.thumbnail((image.width, 540))
                buf = BytesIO()
                image.convert('RGB').save(buf, 'JPEG', quality=89)
                pipe.send(buf.getvalue())
            except Exception:
                pipe.send(traceback.format_exc()[-1400:])
    except EOFError:
        pass
    except Exception:
        pipe.send(traceback.format_exc()[-1400:])
    finally:
        pipe.close()


class Worker:
    def __init__(self):
        self.lock = Lock()
        self.process = None
        self.version = None

    def _start(self):
        ctx = get_context('spawn')
        self.pipe, child = ctx.Pipe()
        self.process = ctx.Process(target=serve, args=(child,), daemon=True)
        self.process.start()
        child.close()

    def _stop(self):
        if self.process is not None:
            self.pipe.close()
            self.process.terminate()
            self.process.join(timeout=2)
            if self.process.is_alive():
                self.process.kill()
                self.process.join()
            self.process = None

    def reload(self, version, enabled):
        with self.lock:
            self._stop()
            self.version = version
            if enabled:
                self._start()

    def frame(self, version, t, values):
        with self.lock:
            if version != self.version:
                raise ValueError('工程已更新')
            if self.process is None:
                self._start()
            try:
                self.pipe.send((t, values))
                if not self.pipe.poll(30):
                    self._stop()
                    raise ValueError('单帧渲染超时')
                result = self.pipe.recv()
            except (EOFError, OSError):
                self._stop()
                raise ValueError('单帧进程已退出，请重试') from None
            if isinstance(result, str):
                raise ValueError(result)
            return result
