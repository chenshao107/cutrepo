"""Non-destructive edits on build()'s result. All intervals are half-open frames."""
from bisect import bisect_right
import json
import math
from pathlib import Path

FILE = Path(__file__).with_name("timeline.json")


class Timeline:
    def __init__(self, fps, frames, segments=None):
        if (type(fps) not in (int, float) or not math.isfinite(fps) or fps <= 0
                or type(frames) is not int or frames <= 0):
            raise ValueError("时间线需要正帧率和有效帧数")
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

    @classmethod
    def for_clip(cls, clip, path=FILE):
        fps = float(clip.fps)
        frames = math.floor(clip.duration * fps + 1e-7)
        if not path.exists():
            return cls(fps, frames)
        data = json.loads(path.read_text())
        if (data.get("fps"), data.get("frames")) != (fps, frames):
            raise ValueError("build() 输出的帧率或长度已改变。请备份并移走 timeline.json，重新核对剪辑点。")
        if not isinstance(data.get("segments"), list):
            raise ValueError("timeline.json 缺少 segments 列表")
        return cls(fps, frames, data["segments"])

    def data(self):
        return dict(fps=self.fps, frames=self.frames, segments=self.segments)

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
            audio = AudioClip(lambda t: self.audio(source.audio,t),
                              duration=duration, fps=getattr(source.audio,'fps',None) or 44100)
            clip = clip.with_audio(audio)
        return clip
