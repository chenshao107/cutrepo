import { boundaryPreview } from "./boundary";
import { readOnly } from "./preview";
import { $, errorMessage } from "./dom";
import type { Metadata, Player, Span, Status, Timeline } from "./model";
import type { Controls } from "./controls";
import type { Layers } from "./layers";
type Attachments = Record<string, Record<string, number>>;
type Command =
  | { op: "split"; start: number }
  | { op: "keep" | "remove" | "trim"; start: number; end: number }
  | { op: "move"; index: number }
  | { op: "slip" | "roll"; delta: number }
  | { op: "duplicate" | "delete" | "reset" };

// Ruler and player always refer to the last rendered cut. Stage source-frame
// ranges separately so a pending reorder never silently reinterprets a selection.
export function setupTimeline({
  video,
  current,
  select,
  loopCut,
  controls,
  layers,
}: Player & { select: (start: number, end: number) => void; loopCut: (time: number) => void; controls: Controls; layers: Layers }) {
  const preview = boundaryPreview();
  const strip = $("segments"),
    history: { cuts: Span[]; owners: Timeline["owners"]; ids: string[]; bindings: Timeline["bindings"]; attachments: Attachments; index: number }[] = [];
  let source: Timeline,
    cuts: Span[],
    owners: Timeline["owners"],
    ids: string[],
    bindings: Timeline["bindings"],
    attachments: Attachments = {},
    pending = false,
    message = "",
    index = 0,
    saving = false,
    busy = false,
    version: string;
  const equal = (x: unknown, y: unknown) => JSON.stringify(x) === JSON.stringify(y);
  const dirty = () => source && (!equal(cuts, source.segments) || !equal(owners, source.owners) || !equal(ids, source.ids) || !equal(bindings, source.bindings));
  const frames = (list: Span[]) => list.reduce((n, [a, b]) => n + b - a, 0);
  function original() {
    const shots = source.shots;
    if (!shots?.length) return equal(cuts, [[0, source.frames]]) && ids[0] === "clip_0";
    return cuts.length === shots.length && shots.every((s, i) =>
      ids[i] === s.id && cuts[i][0] === s.offset && cuts[i][1] === s.end);
  }

  // Splitting alone leaves the existing preview valid for further cuts.
  function coalesce(list: Span[], shots: Timeline["owners"]) {
    const result: [number, number, string | null][] = [];
    for (const [i, [a, b]] of list.entries()) {
      const last = result.at(-1);
      if (last && last[1] === a && last[2] === shots[i]) last[1] = b;
      else result.push([a, b, shots[i]]);
    }
    return result;
  }
  const aligned = () => equal(coalesce(cuts, owners), coalesce(source.segments, source.owners));

  function update() {
    if (!source) return;
    const { time, start, end } = current();
    const frame = Math.round(time * source.fps);
    const total = frames(source.segments);
    const blocked = busy || pending || saving || controls.dirty() || layers.dirty();
    const changed = dirty();
    const full = start === 0 && Math.round(end * source.fps) === total;
    const synced = !changed || aligned();
    let offset = 0,
      boundary = false;
    for (const row of strip.querySelectorAll("button")) {
      const [a, b] = cuts[Number(row.dataset.index)];
      if (offset === frame) boundary = true;
      row.classList.toggle("playing", synced && offset <= frame && frame < offset + b - a);
      offset += b - a;
    }
    $("split", "button").disabled = blocked || !synced || frame <= 0 || frame >= total || boundary;
    $("remove-range", "button").disabled = $("keep-range", "button").disabled =
      blocked || !synced || full || Math.round(start * source.fps) >= Math.round(end * source.fps);
    $("undo-cut", "button").disabled = blocked || !history.length;
    $("original", "button").disabled = blocked || original();
    $("left", "button").disabled = blocked || index === 0;
    $("right", "button").disabled = blocked || index === cuts.length - 1;
    $("duplicate-attached", "button").disabled = $("duplicate", "button").disabled = blocked;
    $("remove-clip", "button").disabled = blocked || cuts.length < 2;
    $("save-cut", "button").disabled = blocked || !changed;
    $("trim-fields", "fieldset").disabled = blocked;
    $("roll", "button").disabled = index === cuts.length - 1;
    $("loop-cut", "button").disabled = !synced || index === cuts.length - 1;
    $("cut-actions").hidden = !changed;
    $("discard-cut", "button").disabled = pending || saving;
    $("tools").inert = !!changed;
    layers.block(changed || pending || saving || controls.dirty());
    const text =
      message || (saving ? "正在渲染…" : changed ? "草稿 · 播放器仍显示已应用版本" : "已应用");
    if ($("cut-status").textContent !== text) $("cut-status").textContent = text;
  }

  const shotAt = (i: number) => source.shots?.find(s => s.id === owners[i]);
  function bounds(i: number): Span {
    const s = shotAt(i);
    if (!s) return [0, source.frames];
    if (s.available === undefined) return [s.offset, s.end];
    return [s.offset - s.first, s.offset - s.first + s.available];
  }

  function focus(i: number) {
    index = i;
    for (const row of strip.querySelectorAll("button"))
      row.setAttribute("aria-pressed", String(Number(row.dataset.index) === i));
    const [a, b] = cuts[i];
    $("in-frame", "input").value = String(a);
    $("out-frame", "input").value = String(b);
    const [lo, hi] = bounds(i);
    $("in-frame", "input").min = String(lo);
    $("in-frame", "input").max = String(b - 1);
    $("out-frame", "input").min = String(a + 1);
    $("out-frame", "input").max = String(hi);
    for (const step of steps) {
      const left = step.closest(".trim-side")!.contains($("in-frame"));
      step.disabled = Number(step.dataset.step) < 0 ? (left ? a <= lo : b <= a + 1) : (left ? a >= b - 1 : b >= hi);
    }
    update();
  }

  function showEdge(side: 0 | 1, value: number, x: number, y: number) {
    const [a, b] = cuts[index];
    const frame = value - side; // the out point is exclusive
    const shot = shotAt(index);
    const seconds = (frame + (shot ? shot.first - shot.offset : 0)) / source.fps;
    const delta = side ? value - b : a - value;
    const caption = (side ? "末帧" : "首帧") + " " + seconds.toFixed(3) + "s · " +
      (delta > 0 ? "+" : "") + delta + " 帧";
    preview.show({ version, revision: layers.revision(), owner: owners[index], frame }, caption, x, y);
  }

  const steps = document.querySelectorAll<HTMLButtonElement>("#trim-fields [data-step]");
  for (const step of steps) step.onclick = () => {
    const side = step.closest(".trim-side")!.contains($("in-frame")) ? 0 : 1;
    const [start, end] = cuts[index], value = cuts[index][side] + Number(step.dataset.step);
    const rect = strip.children[index].getBoundingClientRect();
    showEdge(side, value, side ? rect.right : rect.left, rect.top);
    preview.dismiss();
    void change({ op: "trim", start: side ? start : value, end: side ? value : end });
  };

  function handle(item: HTMLButtonElement, i: number, side: 0 | 1) {
    const grip = document.createElement("span");
    grip.dataset.edge = side ? "end" : "start";
    grip.title = side ? "拖动修剪片尾，后续片段跟随" : "拖动修剪片头，后续片段跟随";
    grip.onclick = e => e.stopPropagation();
    grip.onpointerdown = down => {
      if (down.button !== 0 || !down.isPrimary || $("trim-fields", "fieldset").disabled) return;
      down.preventDefault();
      video.pause();
      focus(i);
      const rect = item.getBoundingClientRect(), [a, b] = cuts[i], [lo, hi] = bounds(i);
      const scale = (b - a) / rect.width;
      const edge = cuts[i][side];
      let value = edge;
      grip.setPointerCapture(down.pointerId);
      function move(e: PointerEvent) {
        const raw = edge + Math.round((e.clientX - down.clientX) * scale);
        value = side ? Math.max(a + 1, Math.min(hi, raw)) : Math.max(lo, Math.min(b - 1, raw));
        const dx = (value - edge) / scale;
        grip.style.transform = "translateX(" + dx + "px)";
        $(side ? "out-frame" : "in-frame", "input").value = String(value);
        showEdge(side, value, (side ? rect.right : rect.left) + dx, rect.top);
      }
      item.classList.add("trimming");
      move(down);
      grip.onpointermove = move;
      grip.onlostpointercapture = () => {
        grip.onpointermove = grip.onpointerup = null;
        item.classList.remove("trimming");
        grip.style.transform = "";
        if (item.isConnected) focus(i);
        preview.hide();
      };
      grip.onpointerup = e => {
        move(e);
        grip.onlostpointercapture = grip.onpointermove = grip.onpointerup = null;
        item.classList.remove("trimming");
        grip.style.transform = "";
        preview.dismiss();
        if (value !== edge && !$("trim-fields", "fieldset").disabled)
          void change({ op: "trim", start: side ? a : value, end: side ? value : b });
      };
    };
    item.append(grip);
  }

  function draw() {
    strip.replaceChildren();
    cuts.forEach(([a, b], i) => {
      const item = document.createElement("button");
      item.type = "button";
      item.dataset.index = String(i);
      item.dataset.clip = ids[i];
      item.style.flexGrow = String(b - a);
      item.textContent =
        String(i + 1).padStart(2, "0") + " · " + ((b - a) / source.fps).toFixed(2) + "s";
      handle(item, i, 0);
      handle(item, i, 1);
      const s = shotAt(i);
      const seconds = (f: number) => ((f - s!.offset + s!.first) / source.fps).toFixed(3);
      const refs = s ? [s.path + " · " + seconds(a) + "–" + seconds(b) + " s"] : [];
      item.title = [ids[i] + " · 工程帧 [" + a + ", " + b + ")", ...refs].join("\n");
      item.onclick = () => {
        focus(i);
        if (aligned()) {
          const start = frames(cuts.slice(0, i));
          select(start / source.fps, (start + b - a) / source.fps);
        }
      };
      strip.append(item);
    });
    $("cut-summary").textContent =
      cuts.length + " 段 · " + (frames(cuts) / source.fps).toFixed(2) + " s";
    focus(Math.min(index, cuts.length - 1));
  }

  const draft = () => ({ ...source, segments: cuts, ids, bindings, owners });
  async function change(command: Command, withAttached = false) {
    if (pending || saving || busy) return;
    video.pause();
    message = "";
    pending = true;
    const base = version;
    update();
    try {
      const res = await fetch("./sequence", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          version,
          revision: layers.revision(),
          timeline: draft(),
          attachments,
          withAttached,
          command: { ...command, id: ids[index] },
        }),
      });
      if (!res.ok) throw Error((await res.json().catch(() => null))?.error || "片段操作失败，请核对工程版本和帧范围");
      const next: { timeline: Timeline; selected: string; attachments: Attachments } = await res.json();
      if (version !== base) return;
      history.push({ cuts, owners, ids, bindings, attachments, index });
      attachments = next.attachments;
      cuts = next.timeline.segments;
      owners = next.timeline.owners;
      ids = next.timeline.ids;
      bindings = next.timeline.bindings;
      index = ids.indexOf(next.selected);
      draw();
    } catch (err) {
      message = errorMessage(err);
    } finally {
      pending = false;
      update();
    }
  }
  const at = (t: number) => Math.round(t * source.fps);
  const range = () => ({ start: at(current().start), end: at(current().end) });
  $("split", "button").onclick = () => change({ op: "split", start: at(current().time) });
  $("remove-range", "button").onclick = () => change({ op: "remove", ...range() });
  $("keep-range", "button").onclick = () => change({ op: "keep", ...range() });
  $("original", "button").onclick = () => change({ op: "reset" });
  $("undo-cut", "button").onclick = () => {
    const previous = history.pop();
    if (!previous) return;
    preview.hide();
    ({ cuts, owners, ids, bindings, attachments, index } = previous);
    draw();
  };
  $("discard-cut", "button").onclick = () => {
    history.length = 0;
    attachments = {};
    preview.hide();
    owners = source.owners;
    cuts = source.segments;
    bindings = source.bindings;
    ids = source.ids;
    draw();
  };
  $("left", "button").onclick = () => change({ op: "move", index: index - 1 });
  $("right", "button").onclick = () => change({ op: "move", index: index + 1 });
  $("duplicate", "button").onclick = () => change({ op: "duplicate" });
  $("duplicate-attached", "button").onclick = () => change({ op: "duplicate" }, true);
  $("remove-clip", "button").onclick = () => change({ op: "delete" });
  for (const op of ["slip", "roll"] as const)
    $(op, "button").onclick = () => change({ op, delta: $("cut-delta", "input").valueAsNumber });
  $("loop-cut", "button").onclick = () => loopCut(frames(cuts.slice(0, index + 1)) / source.fps);
  $("cut-fields", "form").onsubmit = (e) => {
    e.preventDefault();
    change({
      op: "trim",
      start: $("in-frame", "input").valueAsNumber,
      end: $("out-frame", "input").valueAsNumber,
    });
  };
  $("save-cut", "button").onclick = async () => {
    video.pause();
    saving = true;
    update();
    try {
      const res = await fetch("./timeline", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          version,
          revision: layers.revision(),
          timeline: draft(),
          attachments,
        }),
      });
      if (!res.ok) throw Error("时间线保存失败，请确认工程版本和源帧范围。");
    } catch (err) {
      saving = false;
      update();
      message = errorMessage(err);
    }
  };
  return {
    hasDraft: () => (dirty() || pending) && !saving,
    load(meta: Metadata, rev: string) {
      const resetSelection = saving;
      source = meta.timeline;
      version = rev;
      saving = false;
      message = "";
      history.length = 0;
      attachments = {};
      $("edit").hidden = !source;
      if (source) {
        preview.hide();
        owners = source.owners ?? source.segments.map(() => null);
        source.owners = owners;
        cuts = source.segments;
        bindings = source.bindings;
        ids = source.ids;
        draw();
      }
      return resetSelection;
    },
    update,
    clipAt(time: number) {
      if (!source) return null;
      let f = Math.floor(time * source.fps + 1e-7);
      for (const [i, [a, b]] of source.segments.entries()) {
        f -= b - a;
        if (f < 0) return source.ids[i];
      }
      return source.ids.at(-1);
    },
    status(s: Status) {
      busy = readOnly(s);
      if (saving && s.preview?.stale && !s.busy) message = "已保存，等待更新预览";
      if (s.error) saving = false;
      update();
    },
  };
}
