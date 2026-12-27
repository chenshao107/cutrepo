"""Generate a portable, offline catalogue next to a user's local media.

Optional convention: a folder README.md gives context to its files, with the
first heading as a title. No registration, upload, external services or DB.
"""
import argparse
from html import escape
import os
from pathlib import Path
import re
from urllib.parse import quote

KINDS = {ext: tag for tag, formats in {
    'img': 'jpg jpeg png webp gif avif',
    'video': 'mp4 m4v mov webm mkv',
    'audio': 'wav mp3 m4a flac ogg',
}.items() for ext in formats.split()}
LABELS = {'img': '图片', 'video': '视频', 'audio': '声音'}
HEADER = '<!doctype html>\n<!-- CutRepo local media index -->\n'


def card(root, path):
    relative = path.relative_to(root).as_posix()
    src = quote(relative)
    tag = KINDS[path.suffix[1:].lower()]
    notes = path.parent / 'README.md'
    title, description = path.stem, ''
    if notes.is_file() and not notes.is_symlink() and notes.parent != root:
        description = notes.read_text(encoding='utf-8').strip()
        if description.startswith('# '):
            heading, _, description = description.partition('\n')
            title = heading[2:].strip()
    links = []
    lines = []
    for line in description.splitlines():
        if re.fullmatch(r'https?://[^\s<>"]+', line.strip()):
            links.append(f'<a href="{escape(line.strip())}" target="_blank" rel="noreferrer">出处 ↗</a>')
        elif line.strip():
            lines.append(escape(line))
    if tag == 'img':
        preview = f'<img alt="{escape(title)}" loading="lazy" src="{src}">'
    else:
        preview = f'<{tag} controls preload="metadata" src="{src}"></{tag}>'
    return f"""<article data-kind="{tag}">
      <div class="preview">{preview}</div>
      <div class="info"><small>{LABELS[tag]}　{escape(path.suffix[1:].upper())}　{path.stat().st_size/1024:,.0f} KB</small>
      <h2>{escape(title)}</h2><p>{'<br>'.join(lines)}</p>
      <footer><a href="{src}" target="_blank" rel="noopener">打开文件</a>{' '.join(links)}
      <button type="button">复制相对路径</button></footer><code>{escape(relative)}</code></div>
    </article>"""


def make_index(root):
    root = Path(root).expanduser().resolve(strict=True)
    dest = root / 'cutrepo-materials.html'
    if dest.is_symlink():
        raise FileExistsError(f'保留已有文件，请另存后再生成 {dest}')
    if dest.exists():
        with dest.open('rb') as existing:
            if existing.read(len(HEADER)) != HEADER.encode():
                raise FileExistsError(f'保留已有文件，请另存后再生成 {dest}')
    cards = []
    for directory, dirs, files in os.walk(root):
        dirs[:] = sorted(d for d in dirs if not d.startswith('.'))
        for name in sorted(files):
            path = Path(directory) / name
            if name.startswith('.') or path.suffix[1:].lower() not in KINDS:
                continue
            if not path.is_symlink() and path.is_file():
                cards.append(card(root, path))
    template = Path(__file__).with_name('materials.html').read_text(encoding='utf-8')
    dest.write_text(HEADER + template.replace('<!-- cards -->', '\n'.join(cards)), encoding='utf-8')
    return dest


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description='按普通文件和可选的 README.md 生成本地素材索引')
    parser.add_argument('directory', type=Path)
    print(make_index(parser.parse_args().directory))
