import { $, errorMessage } from "./dom";
import type { Controls } from "./controls";
import { iconButton } from "./icons";
import { createSourceEditor } from "./editor";
import type {
  Inspector,
  LayerInfo,
  LayerState,
  LayerStyle,
  Media,
  Motion,
  ReadyStatus,
  SourceField,
  Sources,
  Span,
  Status,
  Timeline,
  WireStyle,
} from "./model";

export type Layers = ReturnType<typeof setupLayers>;
type Styles = Record<string, LayerStyle>;
type Line = SourceField & { start: number; end: number };
const properties = [
  "start",
  "end",
  "x",
  "y",
  "rotation",
  "opacity",
  "scale",
] as const satisfies readonly (keyof LayerStyle)[];
function bindProperty(input: HTMLInputElement) {
  const key = properties.find((name) => name === input.dataset.prop);
  if (!key) throw Error("未知图层属性 " + input.dataset.prop);
  return { input, key };
}
type CatalogEdit =
  | { remove: string }
  | { duplicate: string }
  | { image: string; name: string; anchor: string; start: number };
interface Edit {
  text: string;
  pending: boolean;
  image?: HTMLImageElement;
  timer?: number;
}
interface LayerView extends LayerInfo {
  index: number;
  group: HTMLElement;
  row: HTMLButtonElement;
  eye: HTMLButtonElement;
  lock: HTMLButtonElement;
  label: HTMLElement;
  lane: HTMLElement;
  box: HTMLElement;
  img: HTMLImageElement | HTMLCanvasElement;
  prefix: string;
  legacy: boolean;
  spans: Span[];
  last?: string;
  drawn?: number;
  displayed?: HTMLImageElement;
  lines?: Line[];
  lastSources?: Sources;
  edits?: Map<number, Edit>;
  samples?: Motion | null;
  requested?: LayerStyle["params"];
  timer?: number;
  pending?: boolean;
}
interface Drag {
  item: LayerView;
  op: string;
  span?: Span;
  points: number[];
  cx: number;
  cy: number;
  ratio: number;
  x: number;
  y: number;
  old: Styles;
}
// Overlay media follow the plate clock, including during manual seeks and cuts.
export function setupLayers({
  video,
  seek,
  current,
  controls,
  changed,
}: Inspector & { controls: Controls }) {
  const overlay = $("overlay"),
    lanes = $("lanes");
  const inputs = [...document.querySelectorAll<HTMLInputElement>("[data-prop]")].map(bindProperty);
  let motion: Record<string, Motion> = {};
  const undo: Styles[] = [],
    redo: Styles[] = [];
  let items: LayerView[] = [],
    values: Styles = {},
    saved: Styles = {},
    revision = "",
    version = "",
    selection: string | null = null,
    geometry: Timeline;
  let W: number,
    H: number,
    fps: number,
    total: number,
    parts: { a: number; b: number; offset: number }[],
    blocked = false,
    saving = false,
    drag: Drag | null = null,
    snap = true,
    conflict = false;
  const same = (a: unknown, b: unknown) => JSON.stringify(a) === JSON.stringify(b);
  const dirty = () => saving || !same(values, saved);
  const selected = () => items.find((x) => x.id === selection);
  const clamp = (x: number, a: number, b: number) => Math.min(b, Math.max(a, x));
  const round = (x: number) => Math.round(x * 1000) / 1000;
  const pct = (f: number) => (100 * f) / total + "%";
  const now = () => clamp(Math.floor(video.currentTime * fps + 1e-3), 0, total - 1);
  const order = () =>
    [...items].sort((a, b) => values[a.id].z - values[b.id].z || a.index - b.index);
  const limit = (item: LayerInfo) => (item.anchor === "source" ? geometry.frames : total);
  const el = <T extends keyof HTMLElementTagNameMap>(tag: T, cls: string, parent: HTMLElement) => {
    const node = document.createElement(tag);
    node.className = cls;
    parent.append(node);
    return node;
  };

  // Source spans may appear several times, or disappear after trimming.
  function spans(item: LayerInfo): Span[] {
    const { start, end } = values[item.id];
    if (item.anchor === "output") return start < total ? [[start, Math.min(end, total)]] : [];
    return parts.flatMap(({ a, b, offset }) => {
      const l = Math.max(a, start),
        r = Math.min(b, end);
      return l < r ? [[offset + l - a, offset + r - a]] : [];
    });
  }
  function nativeFrame(item: { anchor: string }, f: number) {
    if (item.anchor === "output") return f;
    if (f >= total) return parts.at(-1)!.b;
    const part = parts.find((p) => p.offset <= f && f < p.offset + p.b - p.a);
    if (!part) throw Error("播放头超出时间线");
    return part.a + f - part.offset;
  }
  function fit() {
    if (!W || !video.clientWidth) return;
    const k = Math.min(video.clientWidth / W, video.clientHeight / H);
    overlay.style.width = W * k + "px";
    overlay.style.height = H * k + "px";
  }
  new ResizeObserver(fit).observe(video);
  document.addEventListener("fullscreenchange", paint);

  function pose(item: LayerView, f: number) {
    const base = values[item.id];
    if (!item.animated) return base;
    const samples = item.samples ?? motion[item.prototype];
    if (!samples) return base;
    const i = clamp(nativeFrame(item, f) - base.start, 0, samples.length - 1);
    const [dx, dy, scale, rotation, opacity] = samples[i];
    return {
      ...base,
      x: base.x + dx,
      y: base.y + dy,
      scale: base.scale * scale,
      rotation: base.rotation + rotation,
      opacity: base.opacity * opacity,
    };
  }
  function position(item: LayerView, v: LayerStyle) {
    const style = item.box.style;
    style.left = (v.x / W) * 100 + "%";
    style.top = (v.y / H) * 100 + "%";
    style.width = ((item.width * v.scale) / W) * 100 + "%";
    style.height = ((item.height * v.scale) / H) * 100 + "%";
    style.transform = "translate(-50%, -50%) rotate(" + v.rotation + "deg)";
    item.img.style.opacity = String(v.opacity);
  }
  // One clock for the plate and all overlays. Fetch only the current and next
  // sheet, even for a long take. Copies share the same browser image cache.
  const sheets = new Map<string, HTMLImageElement>();
  function sheet(url: string) {
    let image = sheets.get(url);
    if (!image) {
      image = new Image();
      image.onload = paint;
      image.onerror = () => {
        if (sheets.has(url)) $("png-message").textContent = "视频图层读取失败，请刷新工程";
      };
      image.src = url;
    }
    sheets.delete(url);
    sheets.set(url, image);
    // Keep room for two sheets per layer to avoid evicting in-flight images
    // when many videos are visible at once.
    if (sheets.size > Math.max(8, 2 * items.length)) sheets.delete(sheets.keys().next().value!);
    return image;
  }
  function mediaTile(media: Media, index: number) {
    return media.cues ? media.cues.findLastIndex((start) => start <= index) : index - media.first;
  }
  function paintMedia(item: LayerView, f: number, v: LayerStyle, span: number) {
    if (!item.media || !(item.img instanceof HTMLCanvasElement)) return;
    const media = item.media;
    const { first, width, height, grid, cues } = item.media;
    const count = grid * grid;
    const source = (frame: number) => (v.in_point ?? 0) + nativeFrame(item, frame) - v.start;
    const fetchTile = (tile: number) =>
      item.edits?.get(tile)?.image ?? sheet(item.prefix + "." + Math.floor(tile / count) + ".webp");
    const [start, end] = item.spans[span];
    if (f < start) {
      // Warm up the first visible frame while the layer is still hidden.
      if (start - f <= fps / 2) fetchTile(mediaTile(media, source(start)));
      return;
    }
    const index = source(f);
    const n = mediaTile(item.media, index);
    const image = fetchTile(n);
    // At a cut the next sheet can be earlier in the file, or skip many cues.
    // A held cue can also straddle a cut, so check this before skipping a redraw.
    const chunk = Math.floor(n / count);
    const next = cues ? cues[n + 1] : first + (chunk + 1) * count;
    if (next != null && next - index < end - f) {
      fetchTile((chunk + 1) * count);
    } else if (item.spans[span + 1]) {
      fetchTile(mediaTile(media, source(item.spans[span + 1][0])));
    }
    // Do not expose the plate while waiting for a new overlay after a seek.
    if ((item.drawn === n && item.displayed === image) || !image.complete || !image.naturalWidth)
      return;
    const ctx = item.img.getContext("2d")!;
    ctx.globalCompositeOperation = "copy";
    const tile = n % count;
    ctx.drawImage(
      image,
      (tile % grid) * width,
      Math.floor(tile / grid) * height,
      width,
      height,
      0,
      0,
      width,
      height,
    );
    item.drawn = n;
    item.displayed = image;
    item.img.dataset.frame = String(cues ? cues[n] : index);
  }

  // Map the editable source cues onto actual output spans, including repeated cuts.
  function sourceSpans(item: LayerView, v: LayerStyle) {
    const lines: Line[] = [];
    if (!item.media?.fields || !item.media.cues) return lines;
    const { cues, fields } = item.media;
    for (const [a, b] of item.spans) {
      const offset = (v.in_point ?? 0) + nativeFrame(item, a) - v.start;
      for (let n = mediaTile(item.media, offset); n < cues.length; n++) {
        const start = Math.max(a, a + cues[n] - offset);
        if (start >= b) break;
        if (!fields[n]) continue;
        const end = Math.min(b, a + (cues[n + 1] ?? item.media.stop) - offset);
        lines.push({ start, end, ...fields[n] });
      }
    }
    return lines;
  }

  const sourceHost = $("cue-source");
  const sourceEditor = createSourceEditor<[string, string]>(
    sourceHost,
    ([id, key], value) => {
      if (selection !== id || blocked || values[id].locked) return;
      edit({ sources: { ...values[id].sources, [key]: value } });
    },
    () => video.pause(),
  );

  let displayedLines: Line[] | undefined;
  let displayedField: SourceField | null = null;
  let displayedIndex = -1;
  let composing: { id: string | null; key?: string } | null = null;
  function sourcePanel(f: number) {
    const item = selected();
    const panel = $("text-panel");
    if (panel.hidden !== !item?.lines) panel.hidden = !item?.lines;
    if (!item?.lines || !item.media?.fields || !item.media.cues || !item.defaults.sources) return;
    const lines = item.lines,
      v = values[item.id];
    const i = lines.findIndex((line) => f < line.end);
    const single = item.media.cues.length === 1;
    const current = single ? item.media.fields[0] : i >= 0 && lines[i].start <= f ? lines[i] : null;
    if (displayedLines === lines && displayedField === current && displayedIndex === i) return;
    displayedLines = lines;
    displayedField = current;
    displayedIndex = i;
    const prev = lines[(i < 0 ? lines.length : i) - 1];
    const next = i < 0 ? null : lines[current ? i + 1 : i];
    const input = $("cue-text", "textarea");
    const text = current ? (v.sources?.[current.key] ?? "") : "";
    const language = current?.language || item.media.language;
    input.hidden = !!(current && language);
    sourceHost.hidden = !input.hidden;
    if (current && language) {
      sourceEditor.set([item.id, current.key], language, text, item.name + " 源码");
    } else if (input.value !== text && !composing) {
      input.value = text;
      input.scrollTop = 0;
    }
    input.classList.toggle("multiline-source", !!language);
    input.maxLength = language ? 65536 : 4096;
    input.disabled = !current;
    input.dataset.key = current?.key ?? "";
    const label = language ? language.toUpperCase() + " 源码" : "文字";
    $("cue-label").textContent = single
      ? label
      : current
        ? label + " " + (i + 1) + " / " + lines.length
        : "当前为空白段";
    $("text-hint").textContent = current?.hint ?? "";
    $("reset-text", "button").disabled = !current || text === item.defaults.sources[current.key];
    $("reset-text", "button").textContent = language ? "还原源码" : "还原本句";
    $("prev-text", "button").hidden = $("next-text", "button").hidden = single;
    $("prev-text", "button").disabled = !prev;
    $("next-text", "button").disabled = !next;
    $("prev-text", "button").onclick = () => pick(item, prev.start);
    $("next-text", "button").onclick = () => next && pick(item, next.start);
  }
  const textInput = $("cue-text", "textarea");
  textInput.onfocus = () => video.pause();
  textInput.onkeydown = (event) => {
    if (
      event.key === "Enter" &&
      !event.isComposing &&
      !textInput.classList.contains("multiline-source")
    ) {
      event.preventDefault();
      textInput.blur();
    }
  };
  textInput.addEventListener("compositionstart", () => {
    composing = { id: selection, key: textInput.dataset.key };
  });
  textInput.addEventListener("compositionend", () => {
    const target = composing;
    composing = null;
    if (target && target.id === selection && target.key === textInput.dataset.key) updateText();
    else {
      displayedLines = undefined;
      sourcePanel(now());
    }
  });
  textInput.oninput = updateText;
  function updateText() {
    const key = textInput.dataset.key;
    if (!key || !selection || composing) return;
    if (!textInput.classList.contains("multiline-source") && textInput.value.includes("\n"))
      textInput.value = textInput.value.replaceAll("\n", " ");
    const sources = values[selection].sources;
    if (!sources) return;
    if (sources[key] !== textInput.value) edit({ sources: { ...sources, [key]: textInput.value } });
  }
  $("reset-text", "button").onclick = () => {
    const key = textInput.dataset.key;
    const item = selected();
    if (!item?.defaults.sources || !key) return;
    edit({ sources: { ...values[item.id].sources, [key]: item.defaults.sources[key] } });
  };

  // Render only changed lines. Keep the previous image until its replacement decodes.
  function syncSources(item: LayerView, v: LayerStyle) {
    if (!item.media?.fields || !v.sources || !item.defaults.sources) return;
    item.lines = sourceSpans(item, v);
    if (v.sources === item.lastSources) return;
    item.lastSources = v.sources;
    item.edits ??= new Map();
    for (const [index, { key }] of Object.entries(item.media.fields)) {
      const cue = Number(index),
        text = v.sources[key],
        old = item.edits?.get(cue);
      if (old?.text === text) continue;
      clearTimeout(old?.timer);
      if (text === item.defaults.sources[key]) {
        item.edits.delete(cue);
        continue;
      }
      const entry: Edit = { text, image: old?.image, pending: true };
      item.edits.set(cue, entry);
      entry.timer = setTimeout(async () => {
        if (!items.includes(item)) return;
        let url;
        try {
          const r = await fetch("./text", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ version, revision, id: item.id, cue, text }),
          });
          if (r.status === 422) throw Error((await r.json()).error);
          if (!r.ok) throw Error("请检查源码或重新载入工程");
          const image = new Image();
          image.src = url = URL.createObjectURL(await r.blob());
          await image.decode();
          if (item.edits?.get(cue) !== entry || !items.includes(item)) return;
          entry.image = image;
          entry.pending = false;
          paint();
          panel();
        } catch (err) {
          if (item.edits?.get(cue) === entry && items.includes(item))
            $("layer-message").textContent =
              item.name + " · " + key + " 预览失败，" + errorMessage(err);
        } finally {
          if (url) URL.revokeObjectURL(url);
        }
      }, 100);
    }
  }
  function trim(item: LayerView, v: LayerStyle, edge: "start" | "end", target: number) {
    const bounded = item.media && !item.media.still ? item.media : null;
    const origin = v.in_point ?? 0;
    if (edge === "start") {
      const start = clamp(
        target,
        bounded ? Math.max(0, v.start + bounded.first - origin) : 0,
        v.end - 1,
      );
      return bounded ? { start, in_point: origin + start - v.start } : { start };
    }
    let last = Math.max(limit(item), v.start + 1);
    if (bounded) last = Math.min(last, v.start + bounded.stop - origin);
    return { end: clamp(target, v.start + 1, last) };
  }
  $("media-in", "input").onchange = () => {
    if (!selection) return;
    const input = $("media-in", "input");
    const v = values[selection];
    const next = Number.isFinite(input.valueAsNumber)
      ? clamp(Math.round(input.valueAsNumber), Number(input.min), Number(input.max))
      : (v.in_point ?? 0);
    input.valueAsNumber = next;
    if (next !== v.in_point) edit({ in_point: next });
  };

  function paint() {
    if (!items.length) return;
    const f = now(),
      editing = video.paused && !document.fullscreenElement;
    lanes.style.setProperty("--head", pct(f));
    sourcePanel(f);
    for (const item of items) {
      const v = values[item.id],
        span = item.spans.findIndex(([, end]) => f < end),
        active = span >= 0 && item.spans[span][0] <= f;
      // Explicit gaps pass pointer events through to lower layers.
      const gap =
        active &&
        item.media?.gaps?.includes(
          mediaTile(item.media, (v.in_point ?? 0) + nativeFrame(item, f) - v.start),
        );
      item.box.hidden = !active || !v.visible || !!gap;
      if (span >= 0 && v.visible && item.media) paintMedia(item, f, v, span);
      if (active && item.animated) position(item, pose(item, f));
      item.box.classList.toggle(
        "chosen",
        editing && item.id === selection && !v.locked && !blocked,
      );
      item.row.classList.toggle("active", active);
      item.box.style.pointerEvents = v.locked || blocked || !editing ? "none" : "auto";
    }
  }
  function toggles(eye: HTMLButtonElement, lock: HTMLButtonElement, v: LayerStyle, name?: string) {
    const target = name ? " · " + name : "";
    iconButton(
      eye,
      v.visible ? "eye" : "eye-off",
      "显示图层" + target,
      (v.locked ? "请先解锁图层" : v.visible ? "隐藏图层" : "显示图层") + target,
      v.visible,
    );
    iconButton(
      lock,
      v.locked ? "lock" : "unlock",
      "锁定图层" + target,
      (v.locked ? "解锁图层" : "锁定图层") + target,
      v.locked,
    );
    eye.disabled = blocked || v.locked;
    lock.disabled = blocked;
  }

  function layout() {
    const sorted = order();
    sorted.forEach((item, i) => {
      const v = values[item.id];
      const style = item.box.style;
      style.zIndex = String(i + 1);
      if (!item.animated) position(item, v);
      item.lane.style.order = item.group.style.order = String(-i);
      toggles(item.eye, item.lock, v, item.name);
      item.row.setAttribute("aria-pressed", String(selection === item.id));
      item.row.classList.toggle("modified", !same(v, saved[item.id]));
      item.lane.classList.toggle("chosen", selection === item.id);
      item.lane.classList.toggle("dim", !v.visible);
      item.spans = spans(item);
      if (item.media?.fields) syncSources(item, v);
      item.label.textContent = item.spans.length
        ? (item.anchor === "source" ? "跟随原片" : "固定成片") +
          " · " +
          ((v.end - v.start) / fps).toFixed(2) +
          "s"
        : "不在成片中";
      item.row.title =
        item.name +
        (item.media?.language
          ? " · " + item.media.language.toUpperCase()
          : item.media?.cues
            ? " · 图像序列"
            : item.media
              ? " · 视频"
              : " · 图片") +
        " · " +
        item.label.textContent;
      const key = JSON.stringify(item.spans);
      if (key === item.last) return;
      item.last = key;
      item.lane.replaceChildren();
      for (const [a, b] of item.spans) {
        const bar = el("button", "layer-clip", item.lane);
        bar.style.left = pct(a);
        bar.style.width = pct(b - a);
        bar.title = item.name + "  " + (a / fps).toFixed(2) + " – " + (b / fps).toFixed(2) + " s";
        bar.setAttribute("aria-label", bar.title);
        el("i", "trim-start", bar).dataset.op = "start";
        el("span", "", bar).textContent = item.name;
        el("i", "trim-end", bar).dataset.op = "end";
        bar.onpointerdown = (e) =>
          begin(e, item, (e.target instanceof HTMLElement && e.target.dataset.op) || "slide", [
            a,
            b,
          ]);
        bar.onclick = (e) => {
          if (!e.detail) pick(item, a);
        };
      }
    });
    paint();
  }

  let motionOwner: LayerView | null = null;
  function motionPanel(item: LayerView, v: LayerStyle) {
    const box = $("motion-panel");
    box.hidden = !item.component;
    if (!item.component) {
      motionOwner = null;
      box.replaceChildren();
      return;
    }
    if (motionOwner !== item) {
      motionOwner = item;
      box.replaceChildren();
      el("h3", "", box).textContent = item.component.name + " · Python";
      for (const field of item.component.fields) {
        const label = el("label", "alpha-row", box);
        label.textContent = field.label;
        const input = el("input", "", label);
        input.dataset.motion = field.id;
        Object.assign(input, {
          type: "range",
          min: field.min,
          max: field.max,
          step: field.step,
        });
        el("output", "", label);
        input.oninput = () =>
          edit({
            params: {
              ...values[item.id].params,
              [field.id]: input.valueAsNumber,
            },
          });
      }
    }
    for (const input of box.querySelectorAll("input")) {
      const id = input.dataset.motion;
      if (!id || !v.params) continue;
      const value = v.params[id];
      input.valueAsNumber = value;
      if (input.nextElementSibling) input.nextElementSibling.textContent = String(value);
    }
  }

  // Only resample changed components. Discard late responses after a new drag,
  // undo or project reload. A parameter never re-encodes video.
  function sampleChanged() {
    for (const item of items) {
      if (!item.component) continue;
      const params = values[item.id].params;
      if (same(params, item.requested)) continue;
      item.requested = params;
      clearTimeout(item.timer);
      item.pending = !same(params, item.defaults.params);
      if (!item.pending) {
        item.samples = null;
        continue;
      }
      item.timer = setTimeout(async () => {
        if (!items.includes(item)) return;
        try {
          const r = await fetch("./motion", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ version, revision, id: item.id, params }),
          });
          if (!r.ok) throw Error("动画计算失败，请核对脚本或放弃调整");
          const samples: Motion = await r.json();
          if (item.requested !== params || !items.includes(item)) return;
          item.samples = samples;
          item.pending = false;
          paint();
          panel();
        } catch (e) {
          if (item.requested === params && items.includes(item))
            $("png-message").textContent = errorMessage(e);
        }
      }, 65);
    }
  }

  function panel() {
    sampleChanged();
    $("add-png", "button").disabled = !version || blocked || dirty();
    $("png-anchor", "select").disabled = $("add-png", "button").disabled;
    const item = selected();
    $("layer-inspector").hidden = !item;
    $("no-selection").hidden = !!item || !!controls.selected();
    $("layer-commit").hidden = !dirty();
    $("layer-save", "button").disabled =
      saving ||
      conflict ||
      items.some(
        (i) => i.pending || (i.edits && [...i.edits.values()].some((line) => line.pending)),
      );
    $("layer-discard", "button").disabled = saving;
    $("layer-undo", "button").disabled = blocked || !undo.length;
    $("layer-redo", "button").disabled = blocked || !redo.length;
    $("objects").inert = dirty();
    $("inspector").inert = dirty();
    if (!item) return;
    const v = values[item.id];
    $("layer-title").textContent = item.name;
    iconButton(
      $("layer-reset", "button"),
      "restore",
      item.imported ? "恢复导入设置" : "恢复脚本默认值",
    );
    $("duplicate-layer", "button").disabled = $("remove-png", "button").disabled =
      dirty() || blocked;
    $("media-panel").hidden = !item.media || !!item.media.still;
    if (item.media) {
      $("media-panel").querySelector("h3")!.textContent = item.lines
        ? "源码序列 · " + item.lines.length + " 段"
        : item.media.cues
          ? "图像序列 · " + item.media.cues.length + " 张"
          : "视频素材 · 静音";
      const input = $("media-in", "input");
      input.min = String(item.media.first);
      input.max = String(item.media.stop - (v.end - v.start));
      if (input !== document.activeElement || drag) input.valueAsNumber = v.in_point ?? 0;
      $("media-out", "input").valueAsNumber = (v.in_point ?? 0) + v.end - v.start;
    }
    motionPanel(item, v);
    $("layer-anchor").textContent =
      (item.anchor === "source" ? "原工程" : "成片") +
      "帧 · " +
      fps +
      " FPS" +
      (item.animated ? " · Python 动画" : "");
    $("layer-props", "fieldset").disabled = v.locked || blocked;
    sourceHost.inert = v.locked || blocked;
    toggles($("layer-visible", "button"), $("layer-lock", "button"), v);
    $("layer-locate", "button").disabled = !item.spans.length;
    $("layer-locate", "button").textContent = item.spans.length
      ? "定位 " + (item.spans[0][0] / fps).toFixed(2) + "s"
      : "不在成片中";
    const sorted = order();
    $("raise", "button").disabled = sorted.at(-1) === item;
    $("lower", "button").disabled = sorted[0] === item;
    for (const { input, key: k } of inputs) {
      if (input !== document.activeElement || drag)
        input.valueAsNumber = round(v[k] * (["scale", "opacity"].includes(k) ? 100 : 1));
    }
    $("alpha-value").textContent = Math.round(100 * v.opacity) + "%";
  }
  function update() {
    if (!items.length) return;
    const { start, end } = current(),
      mode = controls.mode();
    let count = 0;
    for (const item of items) {
      item.group.hidden =
        mode !== "all" &&
        !item.spans.some(([a, b]) =>
          mode === "frame" ? a <= now() && now() < b : a < end * fps && b > start * fps,
        );
      if (!item.group.hidden) count++;
    }
    if (count) $("empty").hidden = true;
    $("layer-count").textContent = count + " / " + items.length;
    paint();
  }
  function refresh() {
    sampleChanged();
    layout();
    panel();
    changed();
  }
  function clear() {
    selection = null;
    layout();
    panel();
  }
  function pick(item: LayerView, frame?: number) {
    if (blocked) return;
    video.pause();
    controls.clear();
    selection = item.id;
    if (frame !== undefined) seek(frame / fps);
    refresh();
    if (item.media?.fields) $("tools").closest("aside")!.scrollTop = 0;
  }
  function locate(item: LayerView) {
    pick(item, item.spans[0]?.[0]);
  }
  function history(from: Styles[], to: Styles[]) {
    if (!from.length || blocked || drag) return;
    to.push(values);
    values = from.pop()!;
    refresh();
  }
  function record(previous: Styles) {
    if (same(previous, values)) return;
    undo.push(previous);
    if (undo.length > 100) undo.shift();
    redo.length = 0;
    $("layer-message").textContent = "";
  }
  function edit(patch: Partial<LayerStyle>, id = selection) {
    if (blocked || !id || drag) return;
    const v = values[id];
    if (v.locked && patch.locked !== false) return;
    const old = values;
    values = { ...values, [id]: { ...v, ...patch } };
    record(old);
    refresh();
  }
  function reorder(direction: number) {
    const item = selected();
    if (!item) return;
    const list = order(),
      i = list.indexOf(item),
      j = i + direction;
    if (!list[j] || blocked || values[item.id].locked) return;
    [list[i], list[j]] = [list[j], list[i]];
    const old = values;
    values = { ...old };
    // A total order also handles equal script z values.
    list.forEach((item, z) => {
      values[item.id] = { ...values[item.id], z };
    });
    record(old);
    refresh();
  }
  for (const { input, key: k } of inputs) {
    const apply = () => {
      let x = input.valueAsNumber;
      const item = selected();
      if (!item || !Number.isFinite(x)) return;
      const v = values[item.id];
      if (k === "scale") x = clamp(x / 100, 0.001, 100);
      if (k === "opacity") x = clamp(x / 100, 0, 1);
      if (k === "start" || k === "end") return edit(trim(item, v, k, Math.round(x)));
      edit({ [k]: round(clamp(x, -1e8, 1e8)) });
    };
    if (input.type === "range") input.oninput = apply;
    else input.onchange = apply;
    input.onblur = panel;
    input.onkeydown = (e) => {
      if (e.key === "Enter") input.blur();
    };
  }
  $("layer-undo", "button").onclick = () => history(undo, redo);
  $("layer-redo", "button").onclick = () => history(redo, undo);
  $("raise", "button").onclick = () => reorder(1);
  $("lower", "button").onclick = () => reorder(-1);
  $("center-layer", "button").onclick = () => edit({ x: W / 2, y: H / 2 });
  $("layer-close", "button").onclick = () => {
    clear();
    changed();
  };
  function withSelection(action: (item: LayerView, style: LayerStyle) => void) {
    return () => {
      const item = selected();
      if (item) action(item, values[item.id]);
    };
  }
  $("layer-locate", "button").onclick = withSelection(locate);
  $("layer-visible", "button").onclick = withSelection((_, v) => edit({ visible: !v.visible }));
  $("layer-lock", "button").onclick = withSelection((_, v) => edit({ locked: !v.locked }));
  $("layer-reset", "button").onclick = withSelection((item) => edit(item.defaults));
  $("magnet", "button").onclick = () => {
    $("magnet", "button").setAttribute("aria-pressed", String((snap = !snap)));
  };

  function begin(e: PointerEvent, item: LayerView, op: string, span?: Span) {
    if (e.button !== 0 || blocked || drag) return;
    e.preventDefault();
    const frame = now(),
      v = values[item.id];
    pick(item, span && !(span[0] <= frame && frame < span[1]) ? span[0] : undefined);
    if (v.locked || (!span && (e.ctrlKey || e.metaKey))) return;
    const rect = overlay.getBoundingClientRect(),
      ratio = W / rect.width;
    const at = pose(item, now());
    const cx = rect.left + at.x / ratio,
      cy = rect.top + at.y / ratio;
    const points = [
      frame,
      0,
      total,
      ...parts.map((p) => p.offset),
      ...items.filter((other) => other !== item).flatMap((other) => other.spans.flat()),
    ];
    drag = {
      op,
      item,
      span,
      points,
      cx,
      cy,
      ratio,
      x: e.clientX,
      y: e.clientY,
      old: values,
    };
    // Capture on a stable ancestor. Trimming can rebuild the bar under the pointer.
    (span ? lanes : overlay).setPointerCapture(e.pointerId);
  }
  function timeShift(e: PointerEvent, dx: number, drag: Drag, [a, b]: Span) {
    const { op, item, points, old } = drag;
    const v = old[item.id],
      duration = v.end - v.start,
      end = limit(item);
    const step = total / lanes.getBoundingClientRect().width;
    let delta = Math.round(dx * step);
    if (snap && !e.altKey && delta) {
      let best = 6 * step,
        fix = 0;
      for (const edge of op === "slide" ? [a, b] : [op === "start" ? a : b]) {
        for (const target of points) {
          const d = target - edge - delta;
          if (Math.abs(d) < best) {
            best = Math.abs(d);
            fix = d;
          }
        }
      }
      delta += fix;
    }
    if (!delta) return {};
    if (op === "end") {
      const last = nativeFrame(item, clamp(b - 1 + delta, 0, total - 1));
      return trim(item, v, "end", last + 1);
    }
    const first = nativeFrame(item, clamp(a + delta, 0, total - 1));
    if (op === "start") return trim(item, v, "start", first);
    const start = clamp(v.start + first - nativeFrame(item, a), 0, Math.max(0, end - duration));
    return { start, end: start + duration };
  }
  function move(e: PointerEvent) {
    if (!drag) return;
    const { op, item, old, x, y, ratio, cx, cy, span } = drag;
    const v = old[item.id],
      dx = e.clientX - x,
      dy = e.clientY - y;
    let patch: Partial<LayerStyle>;
    if (span) patch = timeShift(e, dx, drag, span);
    else if (op === "scale") {
      const factor =
        Math.hypot(e.clientX - cx, e.clientY - cy) / Math.max(1, Math.hypot(x - cx, y - cy));
      patch = { scale: round(clamp(v.scale * factor, 0.001, 100)) };
    } else if (op === "rotation") {
      const angle = Math.atan2(e.clientY - cy, e.clientX - cx) - Math.atan2(y - cy, x - cx);
      const deg = v.rotation + (angle * 180) / Math.PI;
      patch = { rotation: e.shiftKey ? Math.round(deg / 15) * 15 : round(deg) };
    } else {
      let px = round(v.x + dx * ratio),
        py = round(v.y + dy * ratio);
      if (snap && !e.altKey) {
        if (Math.abs(px - W / 2) < 5 * ratio) px = W / 2;
        if (Math.abs(py - H / 2) < 5 * ratio) py = H / 2;
      }
      patch = { x: px, y: py };
    }
    values = { ...old, [item.id]: { ...v, ...patch } };
    layout();
    panel();
  }
  function finish(cancel: boolean) {
    if (!drag) return;
    if (cancel) values = drag.old;
    else record(drag.old);
    drag = null;
    refresh();
  }
  for (const node of [overlay, lanes]) {
    node.onpointermove = move;
    node.onpointerup = () => finish(false);
    node.onpointercancel = () => finish(true);
    node.onlostpointercapture = () => finish(true);
  }

  function key(e: KeyboardEvent) {
    if (
      !items.length ||
      blocked ||
      !(e.target instanceof Element) ||
      e.target.matches("input,select,textarea")
    )
      return false;
    if ((e.ctrlKey || e.metaKey) && e.code === "KeyZ" && (e.shiftKey ? redo : undo).length) {
      if (e.shiftKey) history(redo, undo);
      else history(undo, redo);
    } else if (selection && e.key === "Escape") {
      if (drag) finish(true);
      else {
        clear();
        changed();
      }
    } else if (selection && (e.altKey || e.shiftKey) && e.key.startsWith("Arrow")) {
      const step = e.shiftKey ? 10 : 1,
        v = values[selection];
      const dx = Number(e.key === "ArrowRight") - Number(e.key === "ArrowLeft");
      const dy = Number(e.key === "ArrowDown") - Number(e.key === "ArrowUp");
      edit({ x: v.x + dx * step, y: v.y + dy * step });
    } else return false;
    e.preventDefault();
    return true;
  }

  function readStyle(style: WireStyle): LayerStyle {
    if (!style.texts) return style;
    const { texts, ...rest } = style;
    return { ...rest, sources: texts };
  }
  function writeStyle(item: LayerView): WireStyle {
    const style = values[item.id];
    if (!item.legacy) return style;
    const { sources, ...rest } = style;
    return { ...rest, texts: sources };
  }
  function accept(s: LayerState) {
    saved = Object.fromEntries(
      Object.entries(s.layerValues || {}).map(([id, style]) => [id, readStyle(style)]),
    );
    values = saved;
    revision = s.layerRevision;
    undo.length = redo.length = 0;
    conflict = false;
    $("layer-message").textContent = "";
    layout();
    panel();
  }
  function load(s: ReadyStatus) {
    drag = null;
    const m = s.meta;
    if (version !== s.version) {
      motion = s.motion || {};
      sheets.clear();
    }
    version = s.version;
    geometry = m.timeline;
    [W, H] = m.canvas || m.size;
    fps = m.fps;
    total = 0;
    parts = geometry.segments.map(([a, b]) => {
      const offset = total;
      total += b - a;
      return { a, b, offset };
    });
    const list = $("layer-list");
    list.replaceChildren();
    lanes.replaceChildren();
    overlay.replaceChildren();
    items = (m.layers || []).map((info, index) => {
      const group = el("div", "layer-item", list);
      const row = el("button", "layer-row", group);
      row.dataset.layer = info.id;
      const thumb = el("img", "", row);
      thumb.alt = "";
      const desc = el("span", "", row);
      el("strong", "", desc).textContent = info.name;
      const box = el("div", "sticker", overlay);
      box.dataset.layer = info.id;
      const prefix = "./" + s.version + "." + info.index;
      thumb.src = info.imported ? "./stickers/" + info.prototype + ".png" : prefix + ".png";
      let img: HTMLCanvasElement | HTMLImageElement;
      if (info.media) {
        img = el("canvas", "", box);
        img.width = info.media.width;
        img.height = info.media.height;
        img.setAttribute("aria-label", info.name);
      } else {
        img = el("img", "", box);
        img.alt = info.name;
        img.draggable = false;
        img.src = thumb.src;
      }
      const item: LayerView = {
        ...info,
        index,
        group,
        row,
        box,
        prefix,
        img,
        spans: [],
        label: el("small", "", desc),
        eye: el("button", "quick-eye", group),
        lock: el("button", "quick-lock", group),
        lane: el("div", "layer-lane", lanes),
        defaults: readStyle(info.defaults),
        legacy: !!info.defaults.texts,
      };
      // Older running services serve new static files alongside v1 metadata.
      const media = info.media;
      if (item.legacy && media?.cues && (media.markup || media.html)) {
        const gaps = media.cues.map((_, i) => i).filter((i) => !media.fields?.[i]);
        item.media = { ...media, language: media.markup || "html", gaps };
      }
      item.eye.onclick = () => edit({ visible: !values[item.id].visible }, item.id);
      item.lock.onclick = () => edit({ locked: !values[item.id].locked }, item.id);
      for (const pos of ["nw", "ne", "sw", "se", "turn"]) {
        const handle = el("i", pos, box);
        handle.dataset.op = pos === "turn" ? "rotation" : "scale";
        handle.title = pos === "turn" ? "旋转 · Shift 吸附 15°" : "等比缩放";
      }
      box.onpointerdown = (e) =>
        begin(e, item, (e.target instanceof HTMLElement && e.target.dataset.op) || "move");
      row.onclick = () =>
        pick(
          item,
          item.spans.some(([a, b]) => a <= now() && now() < b) ? undefined : item.spans[0]?.[0],
        );
      item.lane.dataset.layer = item.id;
      return item;
    });
    $("tools").hidden = $("hierarchy").hidden = !m.controls.length && !items.length;
    overlay.classList.toggle(
      "live-composite",
      items.some((item) => item.media?.live),
    );
    if (!selected()) selection = null;
    $("layer-tools").hidden = $("layer-library").hidden = $("layer-tracks").hidden = !items.length;
    accept(s);
    fit();
  }
  function block(value: boolean) {
    const next = !!(value || saving);
    if (next !== blocked) {
      blocked = next;
      $("layer-list").inert = lanes.inert = blocked;
      for (const item of items) toggles(item.eye, item.lock, values[item.id], item.name);
      panel();
      paint();
    }
  }
  function stale() {
    conflict = true;
    $("layer-message").textContent = "工程已从别处修改。请记录本次调整后放弃草稿，读取新版。";
    panel();
  }
  function status(s: Status) {
    if (!s.version || s.layerError) return;
    if (saving || s.version !== version || s.layerRevision === revision) return;
    if (dirty() || drag) stale();
    else {
      load(s);
      changed();
    }
  }

  // Adding or removing an asset changes the project immediately. Keep the
  // decoded video and the current playhead while refreshing just the layers.
  async function changeCatalog(body: CatalogEdit) {
    if (blocked || dirty() || !version) return;
    video.pause();
    saving = true;
    block(true);
    $("png-message").textContent = "更新贴图…";
    try {
      const response = await fetch("./stickers", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ version, revision, ...body }),
      });
      if (!response.ok)
        throw Error(
          response.status === 409
            ? "请等待工程更新后重试"
            : "请使用有效的静态 PNG（最多 1600 万像素）",
        );
      const { selected: id }: { selected: string | null } = await response.json();
      const s: Status = await (await fetch("./status")).json();
      if (!s.version || s.version !== version || s.layerError) throw Error("请等待工程更新");
      controls.clear();
      selection = id;
      load(s);
      $("png-message").textContent = id
        ? "duplicate" in body
          ? "已复制 · 可独立调整"
          : "已添加 · 从播放头起最多 3 秒"
        : "已移除 · 源文件已保留";
    } catch (err) {
      $("png-message").textContent = errorMessage(err);
    } finally {
      saving = false;
      block(false);
      refresh();
    }
  }
  function importImage(file?: File) {
    if (!file || blocked || dirty() || !version) return;
    if (file.size > 8 * 1024 * 1024 || file.type !== "image/png") {
      $("png-message").textContent = "请选择不超过 8 MiB 的静态 PNG";
      return;
    }
    video.pause();
    const anchor = $("png-anchor", "select").value;
    const start = nativeFrame({ anchor }, now());
    const reader = new FileReader();
    reader.onload = () =>
      changeCatalog({
        image: String(reader.result).split(",")[1],
        name: file.name.replace(/\.png$/i, ""),
        anchor,
        start,
      });
    reader.readAsDataURL(file);
  }
  $("add-png", "button").onclick = () => $("png-file", "input").click();
  $("png-file", "input").onchange = () => {
    const input = $("png-file", "input");
    importImage(input.files?.[0]);
    input.value = "";
  };
  $("stage").ondragover = (e) => e.preventDefault();
  $("stage").ondrop = (e) => {
    e.preventDefault();
    importImage(e.dataTransfer?.files[0]);
  };
  $("duplicate-layer", "button").onclick = () =>
    selection && changeCatalog({ duplicate: selection });
  $("remove-png", "button").onclick = () => {
    if (selection && confirm("移除当前图层？素材和其他实例会保留。"))
      changeCatalog({ remove: selection });
  };

  $("layer-discard", "button").onclick = () => {
    values = saved;
    undo.length = redo.length = 0;
    refresh();
  };
  $("layer-save", "button").onclick = async () => {
    if (blocked || !dirty() || conflict) return;
    const changes = Object.fromEntries(
      items.filter((x) => !same(values[x.id], saved[x.id])).map((x) => [x.id, writeStyle(x)]),
    );
    saving = true;
    block(true);
    try {
      const r = await fetch("./layers", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ version, revision, values: changes }),
      });
      if (!r.ok)
        throw Error(r.status === 409 ? "工程已变更，请核对版本。" : "无法保存，请检查图层属性。");
      const data: LayerState = await r.json();
      accept(data);
    } catch (e) {
      $("layer-message").textContent = errorMessage(e);
    } finally {
      saving = false;
      block(false);
      refresh();
    }
  };
  window.addEventListener("beforeunload", (e) => {
    if (dirty()) {
      e.preventDefault();
      e.returnValue = "";
    }
  });
  return {
    load,
    status,
    block,
    update,
    paint,
    clear,
    key,
    dirty,
    stale,
    selected: () => selection,
    cue: () => (selected()?.lines ? displayedField?.key : undefined),
    revision: () => revision,
  };
}
