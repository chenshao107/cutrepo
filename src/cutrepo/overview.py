"""Bounded thumbnail and peak data collected from the existing preview encode."""
import base64
from io import BytesIO
import json

import numpy as np
from PIL import Image


class Overview:
    def __init__(self, edit):
        self.edit = edit
        self.peaks = np.zeros(min(2048, edit.length * 8))
        self.tiles = {}
        # Include short cuts as well as evenly spaced samples on longer takes.
        self.wanted = set(edit.offsets[:48])
        self.wanted.update(i*edit.length//32 for i in range(32))

    def observe(self, clip):
        output = clip.copy()

        def picture(t):
            frame = clip.get_frame(t)
            index = int(t * clip.fps + 1e-7)
            if index in self.wanted:
                self.wanted.remove(index)
                image = Image.fromarray(np.asarray(frame, dtype=np.uint8)).convert('RGB')
                image.thumbnail((128, 72))
                buffer = BytesIO()
                image.save(buffer, 'JPEG', quality=72)
                self.tiles[index] = base64.b64encode(buffer.getvalue()).decode()
            return frame

        output.frame_function = picture
        if clip.audio is not None:
            output.audio = clip.audio.copy()

            def sound(t):
                data = clip.audio.get_frame(t)
                if np.ndim(t) == 1 and len(t) and np.shape(data)[:1] == (len(t),):
                    levels = np.abs(np.asarray(data).reshape(len(t), -1)).max(axis=1)
                    bins = (np.asarray(t) * len(self.peaks) / clip.duration).astype(int)
                    np.maximum.at(self.peaks, bins.clip(0, len(self.peaks)-1), levels)
                return data

            output.audio.frame_function = sound
        return output

    def save(self, path):
        scale = max(.01, float(self.peaks.max()))
        data = dict(length=self.edit.length, owners=self.edit.owners, segments=self.edit.segments,
                    tiles=sorted(self.tiles.items()),
                    peaks=np.rint(self.peaks * (255 / scale)).astype('uint8').tolist()
                    if self.peaks.any() else [])
        path.write_text(json.dumps(data))
