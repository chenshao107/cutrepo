"""Render static documents in an isolated, offline Chromium page."""
from contextvars import copy_context
from io import BytesIO
from pathlib import Path
from urllib.parse import quote, unquote, urlsplit

from PIL import Image

from .richtext import browser
from .documents import track_file, validate_source, local_path


_ORIGIN = 'https://cutrepo.invalid'
_CSP = ("default-src 'none'; style-src 'self' 'unsafe-inline'; "
        "img-src 'self' data:; font-src 'self' data:; base-uri 'none'; form-action 'none'")
_TYPES = {
    '.png': 'image/png', '.jpg': 'image/jpeg', '.jpeg': 'image/jpeg',
    '.webp': 'image/webp', '.svg': 'image/svg+xml', '.avif': 'image/avif',
    '.woff': 'font/woff', '.woff2': 'font/woff2', '.ttf': 'font/ttf',
    '.otf': 'font/otf', '.css': 'text/css',
}

# Parse off the live DOM. The browser handles CSS, SVG paint servers and layout.
_DOCUMENT = """([source, kind, padding]) => {
  const parser = new DOMParser();
  const svg = kind === 'svg';
  if (svg) {
    const xml = parser.parseFromString(source, 'image/svg+xml');
    const error = xml.querySelector('parsererror');
    if (error) return {error: error.textContent.slice(0, 240)};
    if (xml.documentElement.localName !== 'svg') return {error: '根元素须为 <svg>'};
    source = xml.documentElement.outerHTML;
  }
  const doc = parser.parseFromString(source, 'text/html');
  for (const el of doc.querySelectorAll('script,base,meta,iframe,frame,object,embed,video,audio,animate,animateTransform,animateMotion,set,discard'))
    el.remove();
  for (const el of doc.querySelectorAll('link:not([rel="stylesheet"])')) el.remove();
  for (const img of doc.images) img.loading = 'eager';
  const defaults = doc.createElement('style');
  defaults.textContent = 'html,body{margin:0;width:100%;height:100%;overflow:hidden;}'
    + 'body{box-sizing:border-box;padding:' + padding + 'px}'
    + (svg ? 'body>svg{display:block;width:100%;height:100%}' : '');
  doc.head.prepend(defaults);
  const still = doc.createElement('style');
  still.textContent = '*,*::before,*::after{animation:none!important;transition:none!important}';
  doc.head.append(still);
  return {html: '<!doctype html>' + doc.documentElement.outerHTML};
}"""


def asset(root, url):
    parsed = urlsplit(url)
    if (parsed.scheme, parsed.netloc) != ('https', 'cutrepo.invalid'):
        return None
    path = local_path(root / unquote(parsed.path).lstrip('/'))
    if not path.is_relative_to(root/'assets') or path.suffix.lower() not in _TYPES:
        return None
    return path if path.is_file() else None


def _render(root, source_path, size, kind, source, padding):
    page = browser().new_page(viewport=dict(width=size[0], height=size[1]),
                              java_script_enabled=False, offline=True, reduced_motion='reduce')
    address = _ORIGIN + '/' + quote(str(source_path or 'inline.' + kind))
    context = copy_context()
    failed = []
    doc = {}

    def handle(route):
        request = route.request
        if request.resource_type == 'document' and request.url == address and 'html' in doc:
            return route.fulfill(body=doc['html'], content_type='text/html; charset=utf-8',
                                 headers={'Content-Security-Policy': _CSP})
        path = asset(root, request.url)
        if path and request.resource_type in ('image', 'font', 'stylesheet'):
            context.run(track_file, path)
            return route.fulfill(path=path, content_type=_TYPES[path.suffix.lower()])
        failed.append(unquote(urlsplit(request.url).path))
        route.abort()

    try:
        page.route('**/*', handle)
        doc = page.evaluate(_DOCUMENT, [source, kind, padding])
        if 'error' in doc:
            raise ValueError('SVG 格式错误 · ' + ' '.join(doc['error'].split()))
        page.goto(address, wait_until='load', timeout=10000)
        missing = page.evaluate("""async () => {
          await document.fonts.ready;
          return Array.from(document.images).find(img => !img.naturalWidth)?.getAttribute('src');
        }""")
        png = page.screenshot(omit_background=True, animations='disabled', timeout=10000)
        if failed or missing:
            raise ValueError('无法加载图层资源，请检查 assets/ 下的文件 · ' + (missing or failed[0]))
        with Image.open(BytesIO(png)) as image:
            return image.convert('RGBA')
    finally:
        page.close()


def draw(source, *, size, kind, source_path=None, padding=0):
    validate_source(source, kind)
    if not 0 <= padding < min(size)/2:
        raise ValueError('留白应小于画布短边的一半')
    if not source.strip():
        return Image.new('RGBA', size)
    return _render(Path.cwd(), source_path, tuple(size), kind, source, padding)
