"""Run each build in its own process to reset imports and release media readers."""
import argparse
import json
import sys
from pathlib import Path
from . import ui, documents, audio as sound
from .runtime import build
from .incremental import Preview, plate_key


def _watch_imports():
    # The interactive renderer is a one-shot subprocess. Capture local Python
    # modules before their code runs, including helpers outside the root folder.
    prefix = str(Path.cwd()) + '/'

    def record(event, args):
        if event != 'exec':
            return
        name = args[0].co_filename
        if name.endswith('.py') and name.startswith(prefix):
            documents.track_file(Path(name))

    sys.addaudithook(record)


def render():
    parser = argparse.ArgumentParser()
    parser.add_argument('output', type=Path)
    parser.add_argument('--frame', type=float)
    parser.add_argument('--focus', type=float, help=argparse.SUPPRESS)
    parser.add_argument('--start', type=float, default=0)
    parser.add_argument('--end', type=float)
    parser.add_argument('--preview', action='store_true')
    parser.add_argument('--interactive', action='store_true',
                        help='Write a clean preview plate and separate browser layers')
    parser.add_argument('--preset', choices=['delivery', 'review', 'lossless'])
    parser.add_argument('--crf', type=int)
    parser.add_argument('--edition', help=argparse.SUPPRESS)
    parser.add_argument('--plan', help=argparse.SUPPRESS)
    parser.add_argument('--revision', help=argparse.SUPPRESS)
    args = parser.parse_args()
    if (args.preview or args.frame is not None) and (args.preset or args.crf is not None):
        parser.error('预设和 CRF 仅用于成片导出')
    if args.interactive and not args.preview:
        parser.error('--interactive requires --preview')
    with documents.track_inputs() as inputs:
        if args.interactive:
            _watch_imports()
        try:
            run(args, parser)
        except ModuleNotFoundError as exc:
            if exc.name and all(part.isidentifier() for part in exc.name.split('.')):
                missing = Path(*exc.name.split('.'))
                documents.watch(missing.with_suffix('.py'))
                documents.watch(missing/'__init__.py')
            raise
        except SyntaxError as exc:
            if exc.filename:
                documents.watch(exc.filename)
            raise
        finally:
            if args.interactive and inputs:
                args.output.with_suffix('.inputs.json').write_text(json.dumps(inputs))


def run(args, parser):
    cache = Preview(Path('.review')) if args.interactive else None
    project, source, stack = build(args.edition)
    try:
        if args.revision and args.revision != project.revision:
            parser.error('工程已更新，请重新导出')
        export(args, parser, project, source, stack, cache)
    finally:
        stack.close()
        source.close()


def preview_image(clip, t):
    import numpy as np
    from PIL import Image
    # MoviePy ColorClip may yield int64 RGB arrays.
    return Image.fromarray(np.asarray(clip.get_frame(t), dtype=np.uint8)).convert('RGB')


def export(args, parser, project, source, stack, cache):
    import main
    edit = project.timeline
    dest = args.output
    dest.parent.mkdir(parents=True, exist_ok=True)
    canvas = list(map(int, source.size))
    plan = {}
    if args.edition:
        plan = project.deliveries[args.edition]
        if json.dumps(plan, sort_keys=True) != args.plan:
            parser.error('交付方案已更新，请重新选择')
        args.preset, args.crf = plan['preset'], plan['crf']
        args.start, args.end = plan['start'], plan['end']
    options = project.settings.updated({k:v for k,v in
        {'preset': args.preset, 'crf': args.crf}.items() if v is not None})
    if args.crf is not None and options.preset != 'delivery':
        parser.error('--crf 仅适用于 delivery')
    height = options.preview_height
    if args.interactive:
        if args.focus is not None and 0 <= args.focus < edit.length / edit.fps:
            # The focused frame always uses the new composition, even on a plate hit.
            try:
                composed = stack.apply(edit.apply(source), project=project)
                image = preview_image(composed, args.focus)
                image.thumbnail((image.width, height))
                tmp = dest.with_suffix('.focus.tmp')
                image.save(tmp, 'JPEG', quality=90)
                tmp.replace(dest.with_suffix('.focus.jpg'))
            finally:
                stack.close()
        cache.controls = {s['id']: s['value'] for s in ui.describe()}
        stack.assets(dest, cache)
        read = sound.decoder()
        for item in project._meta['audio']:
            item['peaks'] = cache.waveform(
                project.store.root / item['path'], item, edit.fps,
                lambda: sound.waveform(project.store.root, item, edit.fps, read))

    def encode():
        # MoviePy transforms can probe a frame or a sample during construction.
        # A cached base must skip those probes as well as the actual encoding.
        clip = edit.apply(source)
        if not args.interactive:
            clip = stack.apply(clip, project=project)
        if plan.get('size'):
            from .settings import Canvas
            clip = Canvas(*plan['size'], fps=edit.fps, background=options.canvas.background).fit(clip)
        if args.frame is not None:
            if not 0 <= args.frame < clip.duration:
                parser.error('frame time outside clip')
            clip.save_frame(str(dest), t=args.frame)
            return
        if not args.interactive and project.audio:
            clip = sound.Mixer(project, sound.decoder()).apply(clip)
        end = args.end if args.end is not None else clip.duration
        if not 0 <= args.start < end <= clip.duration:
            parser.error('invalid time range')
        if plan.get('cover') is not None:
            if not args.start <= plan['cover'] < end:
                parser.error('封面时间超出成片范围')
            preview_image(clip, plan['cover']).save(dest.with_suffix('.png'))
        if args.start or args.end is not None:
            clip = clip.subclipped(args.start, end)
        if not args.preview:
            from .delivery import encode as deliver
            return deliver(clip, dest, options)
        if clip.h > height:
            clip = clip.resized(height=height)
        if args.interactive:
            from .overview import Overview
            overview = Overview(edit)
            clip = overview.observe(clip)
        # VS Code's integrated browser decodes H.264 but can silently drop AAC.
        audio, suffix = 'libmp3lame', '.tmp.mp3'
        clip.write_videofile(str(dest), codec='libx264', audio_codec=audio,
                             temp_audiofile=str(dest.with_suffix(suffix)),
                             preset='ultrafast',
                             ffmpeg_params=['-pix_fmt','yuv420p','-movflags','+faststart',
                                            '-vf','pad=ceil(iw/2)*2:ceil(ih/2)*2'],
                             logger=None)
        if args.interactive:
            overview.save(dest.with_suffix(".strip.json"))
            t = min(clip.duration*.42, max(0, clip.duration-1/clip.fps))
            cover = preview_image(clip, t)
            cover.thumbnail((480, 270))
            cover.save(dest.with_suffix('.jpg'), quality=85)
        return dict(fps=clip.fps, duration=clip.duration, size=list(map(int, clip.size)))

    if args.interactive and args.frame is None:
        key = plate_key(main.build, source, edit, args, cache.controls)
        if key is not None:
            key = (key, height, options.canvas.background)
        info = cache.files('plate', key, [dest, dest.with_suffix('.jpg'), dest.with_suffix('.strip.json')], encode)
    else:
        info = encode()
    if args.preview and info:
        data = dict(**edit.metadata(ui.describe(), getattr(main, 'CHAPTERS', [])),
                    deliveries=project.deliveries, objectGroups=ui.object_groups, candidates=project._meta['candidates'],
                    canvas=canvas, settingsDefaults=project.settings_defaults.values(), audio=project._meta['audio'],
                    audioClock=dict(rate=sound.RATE, block=sound.BLOCK),
                    layers=stack.meta if args.interactive else [],
                    title=getattr(main, 'TITLE', 'main.py'), **info)
        if args.interactive:
            data['build'] = cache.report()
            data['playback'] = dict(controls=ui.describe(), chapters=getattr(main, 'CHAPTERS', []),
                                    sound=source.audio is not None, background=options.canvas.background)
        dest.with_suffix('.json').write_text(json.dumps(data, ensure_ascii=False))


if __name__ == '__main__':
    render()
