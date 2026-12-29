"""Short-lived, seekable playback of saved edits while the plate catches up."""
from bisect import bisect_right
import struct

import numpy as np

from . import audio
from .timeline import Timeline


def plan(edit, plate, sound):
    """Resolve every run against a native shot or an existing plate interval."""
    runs = []
    native = {s['id']: i for i, s in enumerate(edit.shots)
              if s.get('direct') and 'available' in s}
    for owner, (a, b) in zip(edit.owners, edit.segments):
        if owner in native:
            index = native[owner]
            shot = edit.shots[index]
            start = a - shot['offset'] + shot['first']
            runs.append(dict(shot=index, first=start, count=b-a, sound=shot['sound']))
            continue
        # A Python composite is reusable only where it was actually rendered.
        while a < b:
            best = max(((end, offset + a - start)
                        for key, (start, end), offset in zip(plate.owners, plate.segments, plate.offsets)
                        if owner == key and start <= a < end), default=None)
            if best is None:
                return None
            end, first = best
            stop = min(end, b)
            runs.append(dict(shot=None, first=first, count=stop-a, sound=sound))
            a = stop
    return runs


class Playback:
    """A range request reads PCM only for the requested part of the new cut.

    One continuous sample clock also works in browsers lacking AAC support.
    No temporary media is written and no paths come from the client.
    """

    def __init__(self, edit, meta, version, store, read):
        self.fps = edit.fps
        self.read = read
        self.runs = plan(edit, Timeline(**meta['timeline']), meta['playback']['sound'])
        self.files, self.offsets = [], []
        frames = 0
        for run in self.runs or ():
            index = run['shot']
            path = (store.cache / (version + '.mp4') if index is None
                    else store.root / edit.shots[index]['path'])
            self.files.append(path)
            self.offsets.append(frames)
            frames += run['count']
        size = round(frames * audio.RATE / self.fps) * 4
        if not size or size > 2**32 - 37:
            self.runs = None
            return
        self.size = size + 44
        self.header = struct.pack('<4sI4s4sIHHIIHH4sI', b'RIFF', 36+size, b'WAVE',
                                  b'fmt ', 16, 1, 2, audio.RATE, audio.RATE*4, 4, 16, b'data', size)

    def chunk(self, start, end):
        """Return bytes [start, end), including unaligned browser probes."""
        header = self.header[start:end]
        if end <= 44:
            return header
        start, end = max(0, start-44), end-44
        pos = np.arange(start//4, (end+3)//4)
        pcm = np.zeros((len(pos), 2), dtype=np.float32)
        frames = pos * self.fps / audio.RATE + 1e-7
        i = bisect_right(self.offsets, frames[0])-1
        left = 0
        while left < len(pos):
            run = self.runs[i]
            offset = self.offsets[i]
            right = np.searchsorted(frames, offset + run['count'])
            if run['sound']:
                local = pos[left:right] + (run['first']-offset) * audio.RATE / self.fps
                samples = np.floor(local + .5 + 1e-7).astype(np.int64)
                pcm[left:right] = audio.read_samples(self.read, self.files[i], samples)
            left, i = right, i+1
        raw = (pcm.clip(-1, 1)*32767).astype('<i2').tobytes()
        return header + raw[start % 4:start % 4 + end - start]
