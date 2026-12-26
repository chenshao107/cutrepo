"""Run each build in its own process to reset imports and release media readers."""
import argparse
import json
import math
from pathlib import Path
import ui
import main


def render():
    parser = argparse.ArgumentParser()
    parser.add_argument('output', type=Path)
    parser.add_argument('--frame', type=float)
    parser.add_argument('--start', type=float, default=0)
    parser.add_argument('--end', type=float)
    parser.add_argument('--preview', action='store_true')
    args = parser.parse_args()
    clip = main.build()
    if not all(v and math.isfinite(v) and v > 0 for v in (clip.fps, clip.duration)):
        raise ValueError('build() must return a finite clip with a positive fps')
    dest = args.output
    dest.parent.mkdir(parents=True, exist_ok=True)
    if args.frame is not None:
        if not 0 <= args.frame < clip.duration:
            parser.error('frame time outside clip')
        clip.save_frame(str(dest), t=args.frame)
        return
    end = args.end if args.end is not None else clip.duration
    if not 0 <= args.start < end <= clip.duration:
        parser.error('invalid time range')
    if args.start or args.end is not None:
        clip = clip.subclipped(args.start, end)
    if args.preview and clip.h > 540:
        clip = clip.resized(height=540)
    clip.write_videofile(str(dest), codec='libx264', audio_codec='aac',
                         temp_audiofile=str(dest.with_suffix('.tmp.m4a')),
                         preset='ultrafast' if args.preview else 'medium',
                         ffmpeg_params=['-pix_fmt','yuv420p','-movflags','+faststart',
                                        '-vf','pad=ceil(iw/2)*2:ceil(ih/2)*2'],
                         logger=None)
    if args.preview:
        data = dict(controls=ui.describe(), title=getattr(main,'TITLE','main.py'), chapters=getattr(main,'CHAPTERS',[]),
                    fps=clip.fps, duration=clip.duration, size=list(map(int,clip.size)))
        dest.with_suffix('.json').write_text(json.dumps(data, ensure_ascii=False))


if __name__ == '__main__':
    render()
