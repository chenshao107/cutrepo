"""Pure Pillow renderer. Change the CSV, the highlight control, or this file."""
import csv
from io import StringIO
from PIL import Image, ImageDraw, ImageFont
from cutrepo import ui

with ui.object('style', '图表配色'):
    accent = ui.color('style.accent', '最长镜头', '#ff694b')


def draw_chart(doc: ui.Document) -> Image.Image:
    rows = list(csv.reader(StringIO(doc.text.rstrip('\r\n'))))
    if not rows or rows[0] != ['beat', 'frames'] or not 2 <= len(rows) <= 9:
        raise ValueError('首行是 beat,frames，下面填写 1 至 8 个片段')
    beats = []
    for i, row in enumerate(rows[1:], 2):
        if (len(row) != 2 or not row[0].strip() or len(row[0]) > 12
                or not row[1].isdecimal() or not 0 < int(row[1]) <= 9999):
            raise ValueError(f'第 {i} 行请输入名称和 1 至 9999 的整数帧数')
        beats.append((row[0], int(row[1])))

    image = Image.new('RGBA', doc.size)
    pen = ImageDraw.Draw(image)
    ink, paper = '#181f2a', '#faf6e9'
    pen.rounded_rectangle((0, 0, 959, 539), 32, fill=paper)
    title = ImageFont.truetype('DejaVuSans-Bold.ttf', 42)
    body = ImageFont.truetype('DejaVuSans-Bold.ttf', 21)
    mono = ImageFont.truetype('DejaVuSansMono.ttf', 19)
    total = sum(n for _, n in beats) / 30
    peak = max(n for _, n in beats)
    pen.text((43, 36), 'Cut rhythm', ink, title)
    pen.text((915, 62), f'{len(beats)} CUTS   /   30 FPS   /   {total:.2f} s', ink, mono, anchor='rm')
    pen.line((44, 110, 916, 110), fill=ink, width=2)
    for i, (name, frames) in enumerate(beats):
        y = 152 + i * 48
        pen.text((44, y), f'{i+1:02}', '#747571', mono, anchor='lm')
        pen.text((96, y), name, ink, body, anchor='lm')
        pen.rounded_rectangle((290, y-10, 778, y+10), 10, fill='#e6e3d9')
        end = 290 + max(2, round(488 * frames / peak))
        pen.rounded_rectangle((290, y-10, end, y+10), 10,
                              fill=accent.value if frames == peak else '#167369')
        pen.text((915, y), f'{frames/30:.2f} s', ink, mono, anchor='rm')
    return image
