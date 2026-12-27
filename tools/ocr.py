"""Sample local video into a searchable TSV. Times and pixel boxes refer to the input."""
import argparse
import csv
import math
from pathlib import Path
import sys
import time
from tempfile import NamedTemporaryFile


def samples(frames, origin, start, end, every):
    """First available frame at or after each tick. Never emit one frame twice."""
    tick = 0
    for frame in frames:
        if frame.pts is None:
            continue
        t = float(frame.pts * frame.time_base) - origin
        if end is not None and t >= end - 1e-9:
            break
        if t + 1e-9 < start + tick * every:
            continue
        yield t, frame
        # Keep the original grid even for variable frame rates and timestamp gaps.
        tick = math.floor((t - start + 1e-9) / every) + 1


def read_frames(av, video, start, end, every):
    with av.open(str(video)) as container:
        if not container.streams.video:
            raise ValueError('文件中没有视频轨')
        stream = container.streams.video[0]
        stream.thread_type = 'AUTO'
        origin = (container.start_time or 0) / av.time_base
        if start:
            container.seek(int((origin + start) / stream.time_base), stream=stream)
        yield from samples(container.decode(stream), origin, start, end, every)


def recognize(frame, engine, crop):
    x, y, w, h = crop or (0, 0, frame.width, frame.height)
    if x < 0 or y < 0 or w <= 0 or h <= 0 or x+w > frame.width or y+h > frame.height:
        raise ValueError(f'识别区域 {x,y,w,h} 超出当前画幅 {frame.width}×{frame.height}')
    pixels = frame.to_ndarray(format='bgr24')[y:y+h, x:x+w]
    result, _ = engine(pixels)
    for points, text, score in result or ():
        text = ' '.join(text.split())
        if not text:
            continue
        xs, ys = zip(*points)
        left, top = max(0, math.floor(min(xs))), max(0, math.floor(min(ys)))
        right, bottom = min(w, math.ceil(max(xs))), min(h, math.ceil(max(ys)))
        yield text, f'{score:.3f}', x+left, y+top, right-left, bottom-top


def collect(frames, engine, output, crop=None, keep_all=False):
    writer = csv.writer(output, delimiter='\t', lineterminator='\n')
    writer.writerow(('seconds', 'text', 'score', 'x', 'y', 'width', 'height'))
    previous = set()
    count = rows = 0
    for t, frame in frames:
        current = set()
        for hit in recognize(frame, engine, crop):
            text = hit[0]
            if keep_all or (text not in previous and text not in current):
                writer.writerow((f'{t:.3f}', *hit))
                rows += 1
            current.add(text)
        previous = current
        count += 1
        if count % 50 == 0:
            output.flush()
            print(f'{t:.3f}s，已采样 {count} 帧，写入 {rows} 行', file=sys.stderr)
    if not count:
        raise ValueError('指定时间段没有可采样的帧')
    return count, rows


def main():
    p = argparse.ArgumentParser(description='本地视频文字采集，生成带原片时间和坐标的 TSV')
    p.add_argument('video', type=Path)
    p.add_argument('output', type=Path, help='新建 TSV 文件，已有文件不会覆盖')
    p.add_argument('--start', type=float, default=0, help='原片起始秒，默认从头')
    p.add_argument('--end', type=float, help='原片结束秒，不含，默认到片尾')
    p.add_argument('--every', type=float, default=2, help='采样间隔秒，可为小数，默认 2')
    p.add_argument('--crop', type=int, nargs=4, metavar=('X', 'Y', 'W', 'H'),
                   help='只识别指定区域，单位为原片像素')
    p.add_argument('--all', action='store_true', help='保留同帧和相邻采样中的重复文字')
    args = p.parse_args()
    if not args.video.is_file():
        p.error('请输入本地视频文件')
    if not math.isfinite(args.start) or args.start < 0:
        p.error('--start 必须是非负秒数')
    if args.end is not None and (not math.isfinite(args.end) or args.end <= args.start):
        p.error('--end 必须大于 --start')
    if not math.isfinite(args.every) or args.every <= 0:
        p.error('--every 必须是正数')
    if args.output.exists():
        p.error(f'文件已存在，请换一个输出路径 {args.output}')
    try:
        import av
        from rapidocr_onnxruntime import RapidOCR
    except ImportError as exc:
        p.error(f'{exc}，请安装 tools/requirements-ocr.txt 中的可选依赖')

    begin = time.monotonic()
    # Avoid enlarging a narrow chat strip to the detector's full-frame minimum.
    engine = RapidOCR(intra_op_num_threads=4, inter_op_num_threads=1, use_cls=False,
                      det_limit_side_len=128)
    frames = read_frames(av, args.video, args.start, args.end, args.every)
    try:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        # Publish only complete results, and never overwrite a concurrent run.
        with NamedTemporaryFile('w', dir=args.output.parent, encoding='utf-8', newline='') as f:
            count, rows = collect(frames, engine, f, args.crop, args.all)
            f.flush()
            args.output.hardlink_to(f.name)
    except (OSError, ValueError, av.FFmpegError) as exc:
        p.error(f'采集未完成，{exc}')
    print(f'采样 {count} 帧，写入 {rows} 行，耗时 {time.monotonic()-begin:.1f}s，{args.output}',
          file=sys.stderr)


if __name__ == '__main__':
    main()
