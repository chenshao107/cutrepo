"""Non-destructive edits on build()'s result. All intervals are half-open frames."""
from bisect import bisect_right
import json
import math
import uuid
from . import scene




class Timeline:
    def __init__(self, fps, frames, segments=None, ids=None, shots=None):
        if (type(fps) not in (int, float) or not math.isfinite(fps) or fps <= 0
                or type(frames) is not int or frames <= 0):
            raise ValueError("时间线需要正帧率和有效帧数")
        self.shots = shots or []
        if segments is None and self.shots:
            segments = [[s['offset'], s['end']] for s in self.shots]
            ids = [s['id'] for s in self.shots]
        if segments is None:
            segments = [[0, frames]]
        if not isinstance(segments, list) or not segments:
            raise ValueError("至少保留一个片段")
        self.fps, self.frames = fps, frames
        self.offsets, self.segments = [], []
        self.length = 0
        for pair in segments:
            if (not isinstance(pair, list) or len(pair) != 2
                    or any(type(i) is not int for i in pair)
                    or not 0 <= pair[0] < pair[1] <= frames):
                raise ValueError("无效的源帧区间")
            self.offsets.append(self.length)
            self.segments.append(pair.copy())
            self.length += pair[1] - pair[0]

        if ids is None:
            ids = [f"clip_{i}" for i in range(len(segments))]
        if (not isinstance(ids, list) or len(ids) != len(segments)
                or not all(isinstance(k, str) and k for k in ids) or len(set(ids)) != len(ids)):
            raise ValueError("片段 ID 为空或重复")
        self.ids = ids.copy()

    @classmethod
    def from_data(cls, data, shots=None):
        if "clips" in data:
            clips = data["clips"]
            return cls(data["fps"], data["frames"],
                       [[c["in"], c["out"]] for c in clips], [c["id"] for c in clips], shots=shots)
        return cls(**dict(data, shots=shots or data.get("shots")))

    @classmethod
    def for_clip(cls, clip, path=None, *, state=None, shots=None):
        fps = float(clip.fps)
        frames = math.floor(clip.duration * fps + 1e-7)
        if path is not None:
            data = json.loads(path.read_text()) if path.exists() else None
        else:
            data = (scene.Store().read()[0] if state is None else state)["timeline"]
        if data is None:
            return cls(fps, frames, shots=shots)
        if (data.get("fps"), data.get("frames")) != (fps, frames):
            raise ValueError("build() 输出的帧率或长度已改变，请核对工程切点")
        result = cls.from_data(data, shots)
        if 'basis' in data and result.basis() != data['basis']:
            raise ValueError('镜头顺序或取材范围已变化，请核对已保存切点')
        return result

    def basis(self):
        return [[s['id'], s['first'], s['end']] for s in self.shots]

    def origin(self, frame):
        """Output frame -> original recording on the project fps grid, if known."""
        if type(frame) is not int or not 0 <= frame < self.length:
            raise ValueError('成片帧超出范围')
        i = bisect_right(self.offsets, frame) - 1
        src = self.segments[i][0] + frame - self.offsets[i]
        for s in self.shots:
            if s['offset'] <= src < s['end']:
                f = s['first'] + src - s['offset']
                return dict(clip=self.ids[i], shot=s['id'], path=s['path'], frame=f, time=f/self.fps)

    def occurrences(self, path, frame):
        """All output frames showing this frame of the named source."""
        import os
        for offset, (a, b) in zip(self.offsets, self.segments):
            for s in self.shots:
                f = frame - s['first'] + s['offset']
                if (s['path'] == os.fspath(path) and s['offset'] <= f < s['end']
                        and a <= f < b):
                    yield offset + f - a

    def data(self):
        return dict(fps=self.fps, frames=self.frames, segments=self.segments, ids=self.ids, shots=self.shots)

    def document(self):
        default = Timeline(self.fps, self.frames, shots=self.shots)
        if self.segments == default.segments and self.ids == default.ids:
            return None
        return dict(fps=self.fps, frames=self.frames,
                    **(dict(basis=self.basis()) if self.shots else {}),
                    clips=[{"id": k, "in": a, "out": b}
                           for k, (a, b) in zip(self.ids, self.segments)])

    def edit(self, op, *, id=None, start=None, end=None, index=None):
        """Return a validated new timeline and focused clip ID. All times are frames."""
        rows = list(zip(self.ids, self.segments))

        def fresh():
            return "clip_" + uuid.uuid4().hex

        if op == "reset":
            original = Timeline(self.fps, self.frames, shots=self.shots)
            return original, original.ids[0]
        if op in ("split", "remove", "keep"):
            if op == "split":
                end = start
                if type(start) is not int or not 0 < start < self.length or start in self.offsets:
                    raise ValueError("请在片段内分割")
            elif type(start) is not int or type(end) is not int or not 0 <= start < end <= self.length:
                raise ValueError("选区无效")
            intervals = [(start, end)] if op == "keep" else [(0, start), (end, self.length)]
            result, seen = [], set()
            focus = 0
            for left, right in intervals:
                focus = len(result)
                for (key, (a, b)), offset in zip(rows, self.offsets):
                    lo, hi = max(a, a+left-offset), min(b, a+right-offset)
                    if lo < hi:
                        result.append((fresh() if key in seen else key, [lo, hi]))
                        seen.add(key)
            rows = result
        else:
            focus = self.ids.index(id)
            if op == "move" and type(index) is int and 0 <= index < len(rows):
                rows.insert(index, rows.pop(focus))
                focus = index
            elif op == "trim":
                rows[focus] = (id, [start, end])
            elif op == "duplicate":
                focus += 1
                rows.insert(focus, (fresh(), self.segments[focus-1]))
            elif op == "delete":
                rows.pop(focus)
            else:
                raise ValueError("不支持的片段操作")
        edit = Timeline(self.fps, self.frames, [p for _, p in rows], [k for k, _ in rows], shots=self.shots)
        return edit, edit.ids[min(focus, len(rows)-1)]

    def source_time(self, t):
        # Preserve sub-frame times; stabilize exact boundaries after float conversion.
        frame = min(self.length-1, max(0, math.floor(t*self.fps + 1e-7)))
        i = bisect_right(self.offsets, frame) - 1
        return (self.segments[i][0] + frame - self.offsets[i]
                + max(0, t*self.fps-frame)) / self.fps

    def project(self, start, end):
        """Find every output appearance of a source interval, including copies."""
        for offset, (a, b) in zip(self.offsets, self.segments):
            l = max(start, a / self.fps)
            r = min(end, b / self.fps)
            if l < r:
                delta = (offset-a) / self.fps
                yield l+delta, r+delta, delta

    def metadata(self, controls, chapters):
        duration = self.frames / self.fps
        for spec in controls:
            obj = spec["object"] = spec["object"].copy()
            spans = list(self.project(obj["start"], obj["end"] or duration))
            obj["spans"] = [[l,r] for l,r,_ in spans]
            for item in (spec, obj):
                t = item.get("at")
                if t is not None:
                    item["at"] = next((t+d for l,r,d in spans if l <= t+d < r), None)
            if spans:
                obj["start"], obj["end"] = spans[0][0], spans[-1][1]
        marks = []
        for i,(start,name) in enumerate(chapters):
            end = chapters[i+1][0] if i+1 < len(chapters) else duration
            marks.extend((l,name) for l,_,_ in self.project(start,end))
        merged = []
        for t,name in sorted(marks):
            if not merged or merged[-1][1] != name:
                merged.append((t,name))
        return dict(timeline=self.data(), controls=controls, chapters=merged)

    def audio(self, source, times):
        # MoviePy passes a vector of sample times. Query each run separately:
        # decoders may not support a backwards seek inside a single request.
        import numpy as np
        scalar = np.ndim(times) == 0
        tt = np.atleast_1d(times)
        indexes = np.searchsorted(self.offsets, tt*self.fps+1e-7, side="right")-1
        out = np.zeros((len(tt), source.nchannels))
        for idx in np.unique(indexes):
            if idx < 0:
                continue
            shift = (self.segments[idx][0] - self.offsets[idx]) / self.fps
            valid = (indexes == idx) & (tt < self.length/self.fps)
            if source.duration is not None:
                valid &= tt + shift < source.duration
            if valid.any():
                samples = source.get_frame(np.maximum(0,tt[valid]+shift))
                out[valid] = np.asarray(samples).reshape(-1,source.nchannels)
        if scalar:
            return out[0]
        return out[:,0] if source.nchannels == 1 else out

    def apply(self, source):
        from moviepy import AudioClip
        if self.segments == [[0,self.frames]]:
            return source
        duration = self.length/self.fps
        if duration*self.fps < self.length:
            duration = math.nextafter(duration, math.inf)
        clip = source.without_audio().time_transform(self.source_time, apply_to=['mask'])
        clip = clip.with_duration(duration)
        if source.audio is not None:
            # AudioClip(frame_function=...) probes t=0, which could eagerly
            # decode and normalize a whole recording for a silent preview still.
            audio = AudioClip(duration=duration, fps=getattr(source.audio,'fps',None) or 44100)
            audio.nchannels = source.audio.nchannels
            audio.frame_function = lambda t: self.audio(source.audio, t)
            clip = clip.with_audio(audio)
        return clip
