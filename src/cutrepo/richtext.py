"""Optional HTML/CSS text renderer. One offline Chromium page per render process."""
import atexit
from functools import lru_cache
from io import BytesIO
import os

from PIL import Image

from .documents import validate_source


_DOCUMENT = """<!doctype html>
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'">
<style>
html, body { margin: 0; overflow: hidden; width: 100%; height: 100%; }
body { display: grid; grid-template: 100% / 100%; place-items: center; }
.caption { width: max-content; text-align: center; white-space: pre; }
</style>
<style id="theme"></style>
<body><div class="caption"></div></body>"""

# Parse in an inert template. Only text, inline formatting, classes and inline
# CSS are copied to the separate render page. Never insert markup into the editor.
_SET_LINE = """async ([markup, css, padding]) => {
  const line = document.querySelector('.caption');
  const template = document.createElement('template');
  template.innerHTML = markup;
  const allowed = new Set('span b i strong em mark u s sub sup small br ruby rt rp'.split(' '));
  function append(parent, fragment) {
    for (const node of fragment.childNodes) {
      if (node.nodeType === Node.TEXT_NODE) {
        parent.append(node.data);
      } else if (allowed.has(node.localName)) {
        const element = document.createElement(node.localName);
        for (const attr of ['class', 'style']) {
          if (node.hasAttribute(attr)) element.setAttribute(attr, node.getAttribute(attr));
        }
        append(element, node);
        parent.append(element);
      }
    }
  }
  line.replaceChildren();
  append(line, template.content);
  document.querySelector('#theme').textContent = css;
  line.style.transform = 'none';
  line.getBoundingClientRect();
  await document.fonts.ready;
  const rect = line.getBoundingClientRect();
  const scale = Math.min(1, (innerWidth-2*padding)/Math.max(rect.width,1),
                            (innerHeight-2*padding)/Math.max(rect.height,1));
  line.style.transform = 'scale(' + scale + ')';
}"""


@lru_cache(maxsize=1)
def browser():
    from playwright.sync_api import sync_playwright

    driver = sync_playwright().start()
    atexit.register(driver.stop)
    instance = driver.chromium.launch(headless=True, executable_path=os.getenv("CUTREPO_CHROMIUM"))
    atexit.register(instance.close)
    return instance


@lru_cache(maxsize=1)
def _page():
    page = browser().new_page(java_script_enabled=False, offline=True, reduced_motion='reduce')
    page.set_content(_DOCUMENT)
    return page


@lru_cache(maxsize=96)
def _render(size, markup, css, padding):
    page = _page()
    width, height = size
    if page.viewport_size != dict(width=width, height=height):
        page.set_viewport_size(dict(width=width, height=height))
    page.evaluate(_SET_LINE, [markup, css, padding])
    png = page.screenshot(omit_background=True, animations='disabled')
    with Image.open(BytesIO(png)) as im:
        return im.convert('RGBA')


def html_text(markup, *, size, css='', padding=0):
    """Draw inline HTML with a project stylesheet targeting .caption and its children."""
    validate_source(markup, 'html')
    width, height = size
    if not 0 <= padding < min(width, height) / 2:
        raise ValueError('文字留白应小于画布短边的一半')
    if not markup:
        return Image.new('RGBA', size)
    return _render((width, height), markup, css, padding).copy()
