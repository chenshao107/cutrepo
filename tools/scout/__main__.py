"""Optional, independent footage discovery commands. No CutRepo project required."""
import argparse
import csv
from pathlib import Path
import sys


def passages(files, chars, overlap=0):
    if chars < 0:
        raise ValueError('--chars 不能为负数')
    documents = {}
    for path in files:
        if path == '-' and files.count('-') > 1:
            raise ValueError('标准输入只能读取一次')
        text = sys.stdin.read() if path == '-' else Path(path).read_text(encoding='utf-8')
        size = chars or max(1, len(text))
        for start in range(0, len(text), size):
            part = text[start:start + size + overlap]
            if part.strip():
                documents[path, start] = part
    if not documents:
        raise ValueError('没有非空文本')
    return documents


def main(argv=None):
    parser = argparse.ArgumentParser(prog='python -m tools.scout', description='本地选材工具，各命令独立输出 TSV 到标准输出')
    commands = parser.add_subparsers(dest='action', required=True)
    text = argparse.ArgumentParser(add_help=False)
    text.add_argument('files', nargs='+', help='UTF-8 文本文件，- 表示标准输入')
    text.add_argument('--chars', type=int, default=600, help='每段字符数，默认 600，0 表示每文件一段')
    index = commands.add_parser('keywords', parents=[text], help='按原文顺序列关键词')
    index.add_argument('-n', type=int, default=4, help='每段关键词数量')
    find = commands.add_parser('search', parents=[text], help='本地 BGE 中文语义检索')
    find.add_argument('--model', required=True, help='本地 BGE 中文 ONNX 模型目录')
    find.add_argument('-q', '--query', required=True, action='append', help='用自然语言描述要找的内容，可多次指定')
    find.add_argument('-n', type=int, default=8, help='最多返回多少段')
    audio = commands.add_parser('levels', help='分段计算 RMS 电平与变化')
    audio.add_argument('file', type=Path, help='本地音视频文件，读取第一条音轨')
    audio.add_argument('--window', type=float, default=120, help='窗口秒数，0.25 秒的正整数倍')
    audio.add_argument('--start', type=float, default=0, help='起始秒，默认从头')
    audio.add_argument('--end', type=float, help='结束秒，不含，默认到末尾')
    args = parser.parse_args(argv)
    out = csv.writer(sys.stdout, delimiter='\t', lineterminator='\n')
    try:
        if args.action == 'keywords':
            from .keywords import keywords
            docs = passages(args.files, args.chars)
            tags = keywords(docs, args.n)
            out.writerow(['file', 'start_char', 'end_char', 'keywords'])
            for (path, start), words in tags.items():
                out.writerow([path, start, start + len(docs[path, start]), ' '.join(words)])
        elif args.action == 'search':
            from .search import local_bge, search
            docs = passages(args.files, args.chars, overlap=40)
            encode_queries, encode = local_bge(args.model)
            results = search(docs, args.query, encode, encode_queries=encode_queries, limit=args.n)
            out.writerow(['query', 'file', 'start_char', 'end_char', 'cosine', 'excerpt'])
            for question, hits in results.items():
                for (path, base), score, offset, quote in hits:
                    start = base + offset
                    out.writerow([question, path, start, start + len(quote),
                                  f'{score:.4f}', ' '.join(quote.split())])
        else:
            from .levels import levels
            rows = levels(args.file, window=args.window, start=args.start, end=args.end)
            out.writerow(['file', 'start_s', 'end_s', 'p95_dbfs', 'p95_minus_median_db', 'loudest_s'])
            for left, right, p95, change, peak in rows:
                out.writerow([args.file, f'{left:.6f}', f'{right:.6f}',
                              f'{p95:.2f}', f'{change:.2f}', f'{peak:.6f}'])
    except ImportError as exc:
        parser.error(f'{exc}，请检查 Python 环境或安装 tools/requirements-scout.txt')
    except (OSError, ValueError, RuntimeError) as exc:
        parser.error(str(exc))


if __name__ == '__main__':
    main()
