import { groupTree, type GroupEdit } from "./groups";
import { readOnly } from "./preview";
import { $, errorMessage } from "./dom";
import { setupAudio, setupAudioPanel, waveform } from "./audio";
import type { Controls } from "./controls";
import { setupTrackPreview } from "./trackPreview";
import { iconButton } from "./icons";
import { createSourceEditor } from "./editor";
import type {
  AudioInfo,
  AudioStyle,
  Metadata,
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
type Style = LayerStyle | AudioStyle;
type Styles = Record<string, Style>;
type Track = LayerView | SoundView;

function patched<T extends Style>(style: T, patch: Partial<T>): T {
  // Reject visual fields on sounds (and vice versa) before saving a draft.
  if (Object.keys(patch).some((key) => !Object.hasOwn(style, key))) throw Error("轨道属性不匹配");
  return { ...style, ...patch };
}
function enabled(v: Style) {
  return "muted" in v ? !v.muted : v.visible;
}
function togglePatch(v: Style) {
  return "muted" in v ? { muted: !v.muted } : { visible: !v.visible };
}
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
  | GroupEdit
  | { remove: string }
  | { duplicate: string }
  | { image: string; name: string; anchor: string; start: number };
interface Edit {
  text: string;
  pending: boolean;
  image?: HTMLImageElement;
  timer?: number;
}
interface Row {
  index: number;
  group: HTMLElement;
  row: HTMLButtonElement;
  eye: HTMLButtonElement;
  lock: HTMLButtonElement;
  label: HTMLElement;
  lane: HTMLElement;
  spans: Span[];
  occupied: Span[];
  last?: string;
}
type SoundView = AudioInfo & Row;
type LayerView = LayerInfo &
  Row & {
    raise: HTMLButtonElement;
    lower: HTMLButtonElement;
    thumb: HTMLImageElement;
    box: HTMLElement;
    img: HTMLImageElement | HTMLCanvasElement;
    prefix: string;
    legacy: boolean;
    drawn?: number;
    displayed?: HTMLImageElement;
    lines?: Line[];
    lastSources?: Sources;
    edits?: Map<number, Edit>;
    samples?: Motion | null;
    requested?: LayerStyle["params"];
    timer?: number;
    pending?: boolean;
  };
interface Drag {
  item: Track;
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
  const preview = setupTrackPreview();
  const expand = $("expand-tracks", "button");
  const compact = () => lanes.classList.contains("compact");
  let stack: LayerView[] = [];
  const inputs = [...document.querySelectorAll<HTMLInputElement>("[data-prop]")].map(bindProperty);
  let motion: Record<string, Motion> = {};
  const undo: Styles[] = [],
    redo: Styles[] = [];
  const sound = setupAudio(video);
  const audioPanel = setupAudioPanel(edit);
  let audioClock: Metadata["audioClock"];
  let items: Track[] = [],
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
    reviewing = false,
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
  function visualStyle(item: LayerView) {
    const v = values[item.id];
    if ("muted" in v) throw Error("音频没有画面属性");
    return v;
  }
  const order = () =>
    items
      .filter((i): i is LayerView => i.kind !== "audio")
      .sort((a, b) => visualStyle(a).z - visualStyle(b).z || a.index - b.index);
  const limit = (item: Track) => (item.anchor === "output" ? total : geometry.frames);
  const el = <T extends keyof HTMLElementTagNameMap>(tag: T, cls: string, parent: HTMLElement) => {
    const node = document.createElement(tag);
    node.className = cls;
    parent.append(node);
    return node;
  };

  type Clock = { anchor: string; clipId?: string; clipOffset?: number };
  function zero(item: Clock, index: number) {
    if (item.anchor !== "clip") return 0;
    const base = geometry.bindings[index]?.[item.clipId!];
    return typeof base === "number" ? base + (item.clipOffset ?? 0) : undefined;
  }
  // Source spans may appear several times, or disappear after trimming.
  function spans(item: Track): Span[] {
    const { start, end } = values[item.id];
    if (item.anchor === "output") return start < total ? [[start, Math.min(end, total)]] : [];
    return parts.flatMap(({ a, b, offset }, i) => {
      const base = zero(item, i);
      if (base === undefined) return [];
      a -= base;
      b -= base;
      const shot = item.anchor === "source" ? geometry.shots?.find(s => s.id === geometry.owners?.[i]) : undefined;
      const l = Math.max(a, start, shot?.offset ?? a),
        r = Math.min(b, end, shot?.end ?? b);
      return l < r ? [[offset + l - a, offset + r - a]] : [];
    });
  }
  function nativeFrame(item: Clock, f: number) {
    if (item.anchor === "output") return f;
    if (f >= total) return parts.at(-1)!.b - (zero(item, parts.length - 1) ?? 0);
    const part = parts.find((p) => p.offset <= f && f < p.offset + p.b - p.a);
    if (!part) throw Error("播放头超出时间线");
    return part.a + f - part.offset - (zero(item, parts.indexOf(part)) ?? 0);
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
    const base = visualStyle(item);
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
  // Each active layer needs its whole lookahead resident. Otherwise repainting
  // several sequences can evict and re-request one another's pending images.
  const sheets = new Map<string, HTMLImageElement>();
  let sheetLimit = 8;
  function windowSize(media: Media) {
    // Old previews store one WebP per animation frame. Keep extra lookahead
    // for small tiles, but don't queue a dozen full-resolution images.
    const pixels = media.width * media.height * media.grid ** 2;
    return clamp(Math.floor(2_097_152 / pixels), 2, 12);
  }
  function sheet(url: string) {
    let image = sheets.get(url);
    if (!image) {
      image = new Image();
      image.onload = () => {
        // Playback already repaints on every animation frame.
        if (video.paused && sheets.get(url) === image) paint();
      };
      image.onerror = () => {
        if (sheets.has(url)) $("png-message").textContent = "视频图层读取失败，请刷新工程";
      };
      image.src = url;
    }
    sheets.delete(url);
    sheets.set(url, image);
    if (sheets.size > sheetLimit) sheets.delete(sheets.keys().next().value!);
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
    const [start] = item.spans[span];
    const horizon = f + Math.ceil(fps / 2);
    if (start > horizon) return;
    const frame = Math.max(start, f);
    const index = source(frame);
    const n = mediaTile(media, index);
    const image = fetchTile(n);
    // Prefetch in output order, including before the first visible frame.
    // A cut may reverse the source order or skip over many pages.
    const limit = windowSize(media);
    let offset = frame - index, upcoming = n;
    for (let i = 1; i < limit; i++) {
      const next = (Math.floor(upcoming / count) + 1) * count;
      const cue = cues ? cues[next] : first + next;
      let at = cue == null ? Infinity : offset + cue;
      if (at < item.spans[span][1]) {
        upcoming = next;
      } else {
        span++;
        if (!item.spans[span]) break;
        at = item.spans[span][0];
        const head = source(at);
        offset = at - head;
        upcoming = mediaTile(media, head);
      }
      // Always warm the next page, even across a long hold.
      if (i > 1 && at > horizon) break;
      fetchTile(upcoming);
    }
    if (f < start) return;
    // Do not expose the plate while waiting for a new overlay after a seek.
    if (!image.complete) return image;
    if ((item.drawn === n && item.displayed === image) || !image.naturalWidth) return;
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

  // A seek directly into an animation skips its pre-roll. Wait only for the
  // visible frame, never the whole sequence or an unresponsive preview server.
  async function play() {
    if (video.ended) seek(0);
    const frame = now(), tracks = items;
    const pending = new Set<HTMLImageElement>();
    for (const item of tracks) {
      if (item.kind === "audio" || !item.media) continue;
      const v = visualStyle(item);
      if (!v.visible) continue;
      const span = item.spans.findIndex(([a, b]) => a <= frame && frame < b);
      if (span < 0) continue;
      const image = paintMedia(item, frame, v, span);
      if (image) pending.add(image);
    }
    if (pending.size) {
      await Promise.race([
        Promise.allSettled(Array.from(pending, (image) => image.decode())),
        new Promise((resolve) => setTimeout(resolve, 350)),
      ]);
      if (tracks !== items || now() !== frame || !video.paused) return;
      paint();
    }
    return sound.play();
  }

  // Projected cue intervals are shared by the source editor, frame list and thin tracks.
  // The full editable span still includes transparent gaps, so trimming stays lossless.
  function projectCues(item: LayerView, v: LayerStyle) {
    const media = item.media;
    if (!media?.cues || (!media.fields && !media.gaps?.length)) return;
    const gaps = new Set(media.gaps);
    if (gaps.size) item.occupied = [];
    if (media.fields) item.lines = [];
    for (const [a, b] of item.spans) {
      const offset = (v.in_point ?? 0) + nativeFrame(item, a) - v.start;
      for (let n = Math.max(0, mediaTile(media, offset)); n < media.cues.length; n++) {
        const start = Math.max(a, a + media.cues[n] - offset);
        if (start >= b) break;
        if (gaps.has(n)) continue;
        const end = Math.min(b, a + (media.cues[n + 1] ?? media.stop) - offset);
        if (media.fields?.[n]) item.lines!.push({ start, end, ...media.fields[n] });
        if (gaps.size) {
          const last = item.occupied.at(-1);
          if (last && last[1] === start && start > a) last[1] = end;
          else item.occupied.push([start, end]);
        }
      }
    }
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
    const hidden = item?.kind === "audio" || !item?.lines;
    if (panel.hidden !== hidden) panel.hidden = hidden;
    if (
      item?.kind === "audio" ||
      !item?.lines ||
      !item.media?.fields ||
      !item.media.cues ||
      !item.defaults.sources
    )
      return;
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
    if (item?.kind === "audio" || !item?.defaults.sources || !key) return;
    edit({ sources: { ...values[item.id].sources, [key]: item.defaults.sources[key] } });
  };

  // Render only changed lines. Keep the previous image until its replacement decodes.
  function syncSources(item: LayerView, v: LayerStyle) {
    if (!item.media?.fields || !v.sources || !item.defaults.sources) return;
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
  function trim(item: Track, v: Style, edge: "start" | "end", target: number) {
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
    sourcePanel(f);
    const mode = controls.mode();
    const { start, end } = current();
    let visible = 0,
      count = 0;
    for (const item of items) {
      const v = values[item.id],
        span = item.spans.findIndex(([, end]) => f < end),
        active = span >= 0 && item.spans[span][0] <= f;
      const here =
        active && (item.occupied === item.spans || item.occupied.some(([a, b]) => a <= f && f < b));
      if (here) count++;
      item.row.classList.toggle("active", here);
      const listed =
        mode === "all" ||
        (mode === "frame"
          ? here
          : item.occupied.some(([a, b]) => a < end * fps && b > start * fps));
      if (item.group.hidden === listed) item.group.hidden = !listed;
      if (listed) visible++;
      if (item.kind === "audio" || "muted" in v) continue;
      item.box.hidden = !here || !v.visible || !!item.groupHidden;
      if (span >= 0 && v.visible && !item.groupHidden && item.media) paintMedia(item, f, v, span);
      if (active && item.animated) position(item, pose(item, f));
      item.box.classList.toggle(
        "chosen",
        editing && item.id === selection && !v.locked && !blocked,
      );
      item.box.style.pointerEvents = v.locked || (blocked && !reviewing) || !editing ? "none" : "auto";
    }
    const summary = visible + " / " + items.length;
    if ($("layer-count").textContent !== summary) $("layer-count").textContent = summary;
    if ($("track-count").textContent !== String(count))
      $("track-count").textContent = String(count);
    updateStack();
  }

  // In frame mode, step over layers outside the current shot. Z order is still global.
  function listedStack() {
    return controls.mode() === "frame" ? stack.filter((item) => !item.group.hidden) : stack;
  }
  function updateStack() {
    const list = listedStack();
    for (const item of list) {
      const locked = blocked || values[item.id].locked;
      const top = locked || list.at(-1) === item;
      const bottom = locked || list[0] === item;
      if (item.raise.disabled !== top) item.raise.disabled = top;
      if (item.lower.disabled !== bottom) item.lower.disabled = bottom;
    }
    const item = selected();
    if (!item || item.kind === "audio") return;
    const raise = !list.includes(item) || item.raise.disabled;
    const lower = !list.includes(item) || item.lower.disabled;
    if ($("raise", "button").disabled !== raise) $("raise", "button").disabled = raise;
    if ($("lower", "button").disabled !== lower) $("lower", "button").disabled = lower;
  }

  function toggles(eye: HTMLButtonElement, lock: HTMLButtonElement, v: Style, name?: string) {
    const target = name ? " · " + name : "";
    if ("muted" in v) {
      iconButton(
        eye,
        v.muted ? "muted" : "volume",
        "音频开关" + target,
        (v.locked ? "请先解锁" : v.muted ? "取消静音" : "静音") + target,
        !v.muted,
      );
    } else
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
      ("muted" in v ? "锁定音频" : "锁定图层") + target,
      (v.locked ? "解锁" : "锁定") + target,
      v.locked,
    );
    eye.disabled = blocked || v.locked;
    lock.disabled = blocked;
  }

  function layout() {
    stack = order();
    const tracks = [...stack, ...items.filter((i) => i.kind === "audio")];
    const sounds: Record<string, AudioStyle> = {};
    tracks.forEach((item, i) => {
      const v = values[item.id];
      if (item.kind === "audio" && "muted" in v) {
        sounds[item.id] = v;
        item.lane.style.order = item.group.style.order = String(i + 1);
      } else if (item.kind !== "audio" && !("muted" in v)) {
        item.box.style.zIndex = String(i + 1);
        if (!item.animated) position(item, v);
        item.lane.style.order = item.group.style.order = String(-i);
      }
      toggles(item.eye, item.lock, v, item.name);
      item.row.setAttribute("aria-pressed", String(selection === item.id));
      item.row.classList.toggle("modified", !same(v, saved[item.id]));
      item.lane.classList.toggle("chosen", selection === item.id);
      item.lane.classList.toggle("dim", !!item.groupHidden || !enabled(v));
      item.spans = spans(item);
      item.occupied = item.spans;
      if (item.kind !== "audio") {
        projectCues(item, visualStyle(item));
        if (item.media?.fields) syncSources(item, visualStyle(item));
      }
      item.label.textContent = item.spans.length
        ? (item.clipId ? "仅 " + item.clipId : item.anchor === "source" ? "跟随原片" : "固定成片") +
          " · " +
          ((v.end - v.start) / fps).toFixed(2) +
          "s"
        : "不在成片中";
      item.row.title =
        item.name +
        (item.kind === "audio"
          ? " · 音频"
          : item.media?.language
            ? " · " + item.media.language.toUpperCase()
            : item.media?.cues
              ? " · 图像序列"
              : item.media
                ? " · 视频"
                : " · 图片") +
        " · " +
        item.label.textContent;
      const thin = compact() && selection !== item.id;
      const intervals = thin ? item.occupied : item.spans;
      const key = JSON.stringify([intervals, v.in_point, thin]);
      if (key === item.last) return;
      item.last = key;
      item.lane.replaceChildren();
      for (const [a, b] of intervals) {
        const bar = el("button", "layer-clip", item.lane);
        if (item.kind === "audio" && "muted" in v)
          waveform(bar, item, v, [a, b], nativeFrame(item, a) - v.start);
        bar.style.left = pct(a);
        bar.style.width = pct(b - a);
        const range = (a / fps).toFixed(2) + " – " + (b / fps).toFixed(2) + " s";
        bar.setAttribute("aria-label", item.name + " · " + range);
        bar.onclick = (e) => {
          if (!e.detail) thin ? inspectFrame(item, a) : pick(item, a);
        };
        if (thin) {
          bar.onpointermove = (e) => {
            if (drag || e.buttons) return;
            const f = frameAt(e, a, b);
            preview.show(e.clientX, e.clientY, item.name, range, thumbnail(item, bar, f));
          };
          bar.onpointerleave = preview.hide;
          bar.onpointerdown = (e) => {
            if (e.button !== 0 || drag) return;
            e.preventDefault();
            inspectFrame(item, frameAt(e, a, b));
          };
          continue;
        }
        bar.title = bar.getAttribute("aria-label")!;
        el("i", "trim-start", bar).dataset.op = "start";
        el("span", "", bar).textContent = item.name;
        el("i", "trim-end", bar).dataset.op = "end";
        bar.onpointerdown = (e) =>
          begin(e, item, (e.target instanceof HTMLElement && e.target.dataset.op) || "slide", [
            a,
            b,
          ]);
      }
    });
    sound.update(version, revision, sounds, audioClock, total / fps);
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
      if (item.kind === "audio" || !item.component) continue;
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

  function canSave() {
    return !blocked && !conflict && !drag && !items.some(
      (i) => i.kind !== "audio" &&
        (i.pending || (i.edits && [...i.edits.values()].some((line) => line.pending))),
    );
  }

  function panel() {
    sampleChanged();
    $("add-png", "button").disabled = !version || blocked || dirty();
    $("png-anchor", "select").disabled = $("add-png", "button").disabled;
    const item = selected();
    $("layer-inspector").hidden = !item;
    $("no-selection").hidden = !!item || !!controls.selected();
    $("layer-commit").hidden = !dirty();
    $("layer-save").textContent = items.some((i) => i.kind === "audio") ? "保存调整" : "保存图层";
    $("layer-save", "button").disabled = !canSave();
    $("layer-discard", "button").disabled = saving;
    $("objects").inert = dirty();
    $("inspector").inert = dirty();
    if (!item) return;
    const v = values[item.id];
    const isAudio = item.kind === "audio";
    $("audio-panel").hidden = !isAudio;
    $("visual-panel").hidden = isAudio;
    for (const id of ["center-layer", "raise", "lower"]) $(id).hidden = isAudio;
    $("layer-title").textContent = item.name;
    iconButton($("duplicate-layer", "button"), "copy", isAudio ? "复制音频" : "复制图层");
    iconButton($("remove-png", "button"), "trash", isAudio ? "移除音频" : "移除图层");
    iconButton(
      $("layer-reset", "button"),
      "restore",
      item.kind !== "audio" && item.imported ? "恢复导入设置" : "恢复脚本默认值",
    );
    $("duplicate-layer", "button").disabled = $("remove-png", "button").disabled =
      dirty() || blocked;
    $("media-panel").hidden = !item.media || !!item.media.still;
    if (item.media) {
      $("media-panel").querySelector("h3")!.textContent = isAudio
        ? "音频素材"
        : item.lines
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
    if (item.kind === "audio" && "muted" in v) {
      $("motion-panel").hidden = true;
      audioPanel(item, v);
      $("audio-play", "button").disabled = !item.spans.length;
    } else if (item.kind !== "audio" && !("muted" in v)) motionPanel(item, v);
    $("layer-anchor").textContent =
      (item.clipId ? item.clipId + " 局部" : item.anchor === "source" ? "原工程" : "成片") +
      "帧 · " +
      fps +
      " FPS" +
      (item.kind !== "audio" && item.animated ? " · Python 动画" : "");
    $("layer-props", "fieldset").disabled = v.locked || blocked;
    sourceHost.inert = v.locked || blocked;
    toggles($("layer-visible", "button"), $("layer-lock", "button"), v);
    $("layer-locate", "button").disabled = !item.spans.length;
    $("layer-locate", "button").textContent = item.spans.length
      ? "定位 " + (item.spans[0][0] / fps).toFixed(2) + "s"
      : "不在成片中";
    for (const { input, key: k } of inputs) {
      if (input === document.activeElement && !drag) continue;
      if (k === "start" || k === "end") input.valueAsNumber = v[k];
      else if (!("muted" in v))
        input.valueAsNumber = round(v[k] * (["scale", "opacity"].includes(k) ? 100 : 1));
    }
    if (!("muted" in v)) $("alpha-value").textContent = Math.round(100 * v.opacity) + "%";
  }
  function frameAt(e: PointerEvent, start = 0, end = total) {
    const rect = lanes.getBoundingClientRect();
    return clamp(Math.floor(((e.clientX - rect.left) * total) / rect.width), start, end - 1);
  }
  function thumbnail(item: Track, bar: HTMLElement, frame: number) {
    if (item.kind === "audio") {
      const image = bar.querySelector("canvas");
      return image ? { image } : undefined;
    }
    const media = item.media;
    if (!media) return { image: item.thumb };
    const v = visualStyle(item),
      grid = media.grid,
      size = grid * grid;
    const tile = mediaTile(media, (v.in_point ?? 0) + nativeFrame(item, frame) - v.start);
    const edited = item.edits?.get(tile)?.image;
    if (edited) return { image: edited };
    return {
      image: sheet(item.prefix + "." + Math.floor(tile / size) + ".webp"),
      grid,
      tile: tile % size,
    };
  }
  function inspectFrame(item?: Track, frame?: number) {
    if (!items.length || (blocked && !reviewing) || drag) return;
    preview.hide();
    video.pause();
    if (item) pick(item, frame);
    else {
      if (frame !== undefined) seek(frame / fps);
      if (selection && !selected()?.occupied.some(([a, b]) => a <= now() && now() < b)) clear();
    }
    controls.showFrame();
  }
  lanes.onpointerdown = (e) => {
    if (e.button !== 0 || e.defaultPrevented || !compact()) return;
    e.preventDefault();
    inspectFrame(undefined, frameAt(e));
  };
  $("frame-tracks", "button").onclick = () => inspectFrame();
  expand.onclick = () => {
    if (drag) return;
    const thin = lanes.classList.toggle("compact");
    expand.setAttribute("aria-pressed", String(!thin));
    expand.textContent = thin ? "展开全部轨道" : "压缩轨道";
    preview.hide();
    layout();
  };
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
  function pick(item: Track, frame?: number) {
    if (blocked && !reviewing) return;
    video.pause();
    controls.clear();
    selection = item.id;
    if (frame !== undefined) seek(frame / fps);
    refresh();
    $("tools").closest("aside")!.scrollTop = 0;
  }
  function locate(item: Track) {
    pick(item, item.spans[0]?.[0]);
  }
  // A draft undone all the way to its saved base can still be redone after
  // stepping back through older saved operations, then returning to that base.
  let future: { base: number; revision: string; states: Styles[] } | undefined;
  function rememberRedo(base?: number | null) {
    if (base && !undo.length && redo.length && !dirty()) {
      future = { base, revision, states: redo.slice() };
    }
  }
  let typing = "";
  function record(previous: Styles, field = "") {
    if (same(previous, values)) return;
    // The field editor owns per-character undo. Keep a single timeline entry
    // for consecutive changes to the same cue.
    if (!field || field !== typing) undo.push(previous);
    typing = field;
    future = undefined;
    if (undo.length > 100) undo.shift();
    redo.length = 0;
    $("layer-message").textContent = "";
  }
  function edit(patch: Partial<Style>, id = selection) {
    if (blocked || !id || drag) return;
    const v = values[id];
    if (v.locked && patch.locked !== false) return;
    const old = values;
    values = { ...values, [id]: patched<Style>(v, patch) };
    const field = patch.sources && Object.keys(patch.sources).find(k => v.sources?.[k] !== patch.sources?.[k]);
    record(old, field ? JSON.stringify([id, field]) : "");
    refresh();
  }
  function reorder(direction: number, item = selected()) {
    if (!item || item.kind === "audio" || blocked || drag || values[item.id].locked) return;
    const shown = listedStack(),
      i = shown.indexOf(item);
    const neighbor = shown[i + direction];
    if (i < 0 || !neighbor) return;
    video.pause();
    const list = [...stack];
    const target = list.indexOf(neighbor);
    list.splice(list.indexOf(item), 1);
    list.splice(target, 0, item);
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
  $("raise", "button").onclick = () => reorder(1);
  $("lower", "button").onclick = () => reorder(-1);
  $("center-layer", "button").onclick = () => edit({ x: W / 2, y: H / 2 });
  $("layer-close", "button").onclick = () => {
    clear();
    changed();
  };
  function withSelection(action: (item: Track, style: Style) => void) {
    return () => {
      const item = selected();
      if (item) action(item, values[item.id]);
    };
  }
  $("layer-locate", "button").onclick = withSelection(locate);
  $("layer-visible", "button").onclick = withSelection((_, v) => edit(togglePatch(v)));
  $("audio-play", "button").onclick = withSelection((item) => {
    if (item.kind !== "audio" || !item.spans.length || !controls.canPlay()) return;
    video.pause();
    seek(item.spans[0][0] / fps);
    play();
  });
  $("layer-lock", "button").onclick = withSelection((_, v) => edit({ locked: !v.locked }));
  $("layer-reset", "button").onclick = withSelection((item) => edit(item.defaults));
  $("magnet", "button").onclick = () => {
    $("magnet", "button").setAttribute("aria-pressed", String((snap = !snap)));
  };

  function begin(e: PointerEvent, item: Track, op: string, span?: Span) {
    if (e.button !== 0 || drag || (blocked && !reviewing)) return;
    e.preventDefault();
    const frame = now(),
      v = values[item.id];
    pick(item, span && !(span[0] <= frame && frame < span[1]) ? span[0] : undefined);
    if (blocked || v.locked || (!span && (e.ctrlKey || e.metaKey))) return;
    const rect = overlay.getBoundingClientRect(),
      ratio = W / rect.width;
    const at = item.kind === "audio" ? { x: 0, y: 0 } : pose(item, now());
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
    if (item.clipId) {
      const frame = (op === "end" ? b - 1 : a) + delta;
      const i = parts.findIndex((p) => p.offset <= frame && frame < p.offset + p.b - p.a);
      if (i < 0 || zero(item, i) === undefined) return {};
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
    else if ("muted" in v) return;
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
    values = { ...old, [item.id]: patched<Style>(v, patch) };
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
    if (selection && e.key === "Escape") {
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
      if ("muted" in v) {
        const item = selected();
        if (!item || !dx) return false;
        const delta = clamp(dx * step, -v.start, Math.max(0, limit(item) - v.end));
        edit({ start: v.start + delta, end: v.end + delta });
      } else edit({ x: v.x + dx * step, y: v.y + dy * step });
    } else return false;
    e.preventDefault();
    return true;
  }

  function readStyle(style: WireStyle): LayerStyle {
    if (!style.texts) return style;
    const { texts, ...rest } = style;
    return { ...rest, sources: texts };
  }
  function writeStyle(item: Track, style: Style): WireStyle | AudioStyle {
    if (item.kind === "audio" || !item.legacy) return style;
    const { sources, ...rest } = style;
    return { ...rest, texts: sources };
  }
  function accept(s: LayerState) {
    saved = Object.fromEntries(
      Object.entries(s.layerValues || {}).map(([id, style]) => [
        id,
        "muted" in style ? style : readStyle(style),
      ]),
    );
    values = saved;
    revision = s.layerRevision;
    typing = "";
    undo.length = redo.length = 0;
    conflict = false;
    $("layer-message").textContent = "";
    layout();
    panel();
  }
  function load(s: ReadyStatus) {
    preview.hide();
    drag = null;
    const m = s.meta;
    if (version !== s.version) {
      motion = s.motion || {};
      sheets.clear();
    }
    version = s.version;
    audioClock = m.audioClock;
    geometry = m.timeline;
    sheetLimit = 8 + m.layers.reduce(
      (sum, layer) => sum + (layer.media ? windowSize(layer.media) : 0), 0,
    );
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
    const parents = groupTree(list, m, changeCatalog);
    items = [...m.layers, ...(m.audio ?? [])].map((info, index): Track => {
      const group = el("div", "layer-item", parents.get(info.parent ?? "") ?? list);
      const row = el("button", "layer-row", group);
      row.dataset.layer = info.id;
      const desc = el("span", "", row);
      el("strong", "", desc).textContent = info.name;
      const common: Row = {
        index,
        group,
        row,
        spans: [],
        occupied: [],
        label: el("small", "", desc),
        eye: el("button", "quick-eye", group),
        lock: el("button", "quick-lock", group),
        lane: el("div", "layer-lane", lanes),
      };
      common.lane.dataset.layer = info.id;
      common.lane.dataset.track =
        info.kind === "audio"
          ? "audio"
          : info.media?.fields
            ? "graphic"
            : info.media && !info.media.cues
              ? "video"
              : "image";
      common.eye.onclick = () => edit(togglePatch(values[info.id]), info.id);
      common.lock.onclick = () => edit({ locked: !values[info.id].locked }, info.id);
      function bind(item: Track) {
        row.onclick = () =>
          pick(
            item,
            item.occupied.some(([a, b]) => a <= now() && now() < b)
              ? undefined
              : (item.occupied[0]?.[0] ?? item.spans[0]?.[0]),
          );
        return item;
      }
      if (info.kind === "audio") {
        common.lane.classList.add("sound-lane");
        const emblem = el("i", "wave-icon", row);
        emblem.setAttribute("aria-hidden", "true");
        row.prepend(emblem);
        return bind({ ...info, ...common });
      }
      const thumb = el("img", "", row);
      thumb.alt = "";
      row.prepend(thumb);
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
      const actions = el("div", "stack-actions", group);
      const raise = el("button", "", actions),
        lower = el("button", "", actions);
      iconButton(raise, "raise", "上移一层 · " + info.name);
      iconButton(lower, "lower", "下移一层 · " + info.name);
      const item: LayerView = {
        thumb,
        raise,
        lower,
        ...info,
        ...common,
        box,
        prefix,
        img,
        defaults: readStyle(info.defaults),
        legacy: !!info.defaults.texts,
      };
      raise.onclick = () => reorder(1, item);
      lower.onclick = () => reorder(-1, item);
      // Older running services serve new static files alongside v1 metadata.
      const media = info.media;
      if (item.legacy && media?.cues && (media.markup || media.html)) {
        const gaps = media.cues.map((_, i) => i).filter((i) => !media.fields?.[i]);
        item.media = { ...media, language: media.markup || "html", gaps };
      }
      for (const pos of ["nw", "ne", "sw", "se", "turn"]) {
        const handle = el("i", pos, box);
        handle.dataset.op = pos === "turn" ? "rotation" : "scale";
        handle.title = pos === "turn" ? "旋转 · Shift 吸附 15°" : "等比缩放";
      }
      box.onpointerdown = (e) =>
        begin(e, item, (e.target instanceof HTMLElement && e.target.dataset.op) || "move");
      return bind(item);
    });
    $("hierarchy").hidden = !m.controls.length && !items.length;
    overlay.classList.toggle(
      "live-composite",
      items.some((item) => item.kind !== "audio" && item.media?.live),
    );
    if (!selected()) selection = null;
    $("track-header").hidden =
      $("layer-tools").hidden =
      $("layer-library").hidden =
      $("layer-tracks").hidden =
        !items.length;
    if (!undo.length && redo.length && revision === s.layerRevision) rememberRedo(s.history?.current);
    accept(s);
    if (future && !s.history?.entries.some(row => row.id === future?.base)) future = undefined;
    if (future && s.history?.current === future.base && revision === future.revision) {
      redo.push(...future.states);
      future = undefined;
    }
    fit();
  }
  function block(value: boolean) {
    const next = !!(value || reviewing || saving);
    if (next !== blocked) {
      blocked = next;
      $("layer-list").inert = lanes.inert = blocked && !reviewing;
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
    reviewing = readOnly(s);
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
    if (blocked || !version) return;
    if (dirty()) {
      $("png-message").textContent = "请先应用或放弃图层调整";
      return;
    }
    video.pause();
    saving = true;
    block(true);
    $("png-message").textContent = "更新轨道…";
    try {
      const response = await fetch("op" in body ? "./groups" : "./stickers", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ version, revision, ...body }),
      });
      if (!response.ok)
        throw Error(
          response.status === 409
            ? "请等待工程更新后重试"
            : "op" in body ? "编组失败，请检查锁定、时间基准和取值范围"
            : "请使用有效的静态 PNG（最多 1600 万像素）",
        );
      const { selected: id }: { selected: string | null } = await response.json();
      const s: Status = await (await fetch("./status")).json();
      if (!s.version || s.version !== version || s.layerError) throw Error("请等待工程更新");
      controls.clear();
      selection = id;
      load(s);
      $("png-message").textContent = "op" in body ? "编组已更新" : id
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
    const start = anchor === "clip" ? Math.min(now(), total - 1) : nativeFrame({ anchor }, now());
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
    if (selection && confirm("移除当前对象？素材和其他实例会保留。"))
      changeCatalog({ remove: selection });
  };

  $("layer-discard", "button").onclick = () => {
    values = saved;
    typing = "";
    undo.length = redo.length = 0;
    refresh();
  };
  function delta(a: Styles, b: Styles) {
    return Object.fromEntries(items.filter(x => !same(a[x.id], b[x.id])).map(x => [x.id, writeStyle(x, b[x.id])]));
  }

  function draftLabels() {
    const states = [...undo, values, ...redo.slice().reverse()];
    return states.slice(1).map((next, i) => {
      const item = items.find(x => !same(states[i][x.id], next[x.id]));
      if (!item) return "调整图层";
      const a = states[i][item.id], b = next[item.id];
      const action = "muted" in b ? "调整音频" : "scale" in a && a.scale !== b.scale ? "缩放" :
        !same(a.sources, b.sources) ? "编辑文字或源码" : "调整";
      return action + " · " + item.name;
    });
  }

  function goDraft(index: number) {
    if (blocked || drag || index < 0 || index > undo.length + redo.length) return;
    typing = "";
    while (index < undo.length) {
      redo.push(values);
      values = undo.pop()!;
    }
    while (index > undo.length) {
      undo.push(values);
      values = redo.pop()!;
    }
    refresh();
  }

  async function save() {
    if (!dirty() || !canSave()) return false;
    const changes = delta(saved, values);
    // Capture drag endpoints only. If intermediate text is large, keep the
    // final adjustment as a single operation within the existing upload limit.
    const steps = [];
    let prev = saved, bytes = 0;
    for (const state of undo) {
      if (same(prev, state)) continue;
      const change = delta(prev, state);
      bytes += new Blob([JSON.stringify(change)]).size;
      if (bytes > 512000) { steps.length = 0; break; }
      steps.push(change);
      prev = state;
    }
    const body = { version, revision, values: changes };
    const batch = JSON.stringify({ ...body, steps });
    saving = true;
    block(true);
    try {
      const r = await fetch("./layers", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: new Blob([batch]).size > 1048576 ? JSON.stringify(body) : batch,
      });
      if (!r.ok)
        throw Error(r.status === 409 ? "工程已变更，请核对版本。" : "无法保存，请检查轨道属性。");
      const data: LayerState = await r.json();
      accept(data);
      return true;
    } catch (e) {
      $("layer-message").textContent = errorMessage(e);
      return false;
    } finally {
      saving = false;
      block(false);
      refresh();
    }
  }
  $("layer-save", "button").onclick = () => void save();
  window.addEventListener("beforeunload", (e) => {
    if (dirty()) {
      e.preventDefault();
      e.returnValue = "";
    }
  });
  return {
    play,
    load,
    status,
    block,
    inspectFrame,
    paint,
    clear,
    key,
    dirty,
    canSave,
    save,
    draftLabels,
    rememberRedo,
    goDraft,
    drafts: () => ({ index: undo.length, count: undo.length + redo.length, blocked: blocked || !!drag }),
    stale,
    selected: () => selection,
    reviewTarget() {
      const item = selected(),
        frame = now();
      if (!item?.occupied.some(([a, b]) => a <= frame && frame < b)) return null;
      const cue =
        item.kind === "audio"
          ? undefined
          : item.lines?.find((line) => line.start <= frame && frame < line.end)?.key;
      return { object: item.id, cue };
    },
    recall(id: string) {
      const item = items.find((x) => x.id === id);
      if ((blocked && !reviewing) || !item) return false;
      pick(item);
      return true;
    },
    cue: () => {
      const item = selected();
      return item?.kind !== "audio" && item?.lines ? displayedField?.key : undefined;
    },
    revision: () => revision,
  };
}
