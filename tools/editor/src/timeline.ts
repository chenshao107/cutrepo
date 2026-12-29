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
  const strip = $("segments"),
    history: { cuts: Span[]; ids: string[]; bindings: Timeline["bindings"]; attachments: Attachments; index: number }[] = [];
  let source: Timeline,
    cuts: Span[],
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
  const dirty = () => source && (!equal(cuts, source.segments) || !equal(ids, source.ids) || !equal(bindings, source.bindings));
  const frames = (list: Span[]) => list.reduce((n, [a, b]) => n + b - a, 0);
  function original() {
    const shots = source.shots;
    if (!shots?.length) return equal(cuts, [[0, source.frames]]) && ids[0] === "clip_0";
    return cuts.length === shots.length && shots.every((s, i) =>
      ids[i] === s.id && cuts[i][0] === s.offset && cuts[i][1] === s.end);
  }

  // Splitting alone leaves the existing preview valid for further cuts.
  function coalesce(list: Span[]) {
    const result: Span[] = [];
    for (const [a, b] of list) {
      const last = result.at(-1);
      if (last && last[1] === a) last[1] = b;
      else result.push([a, b]);
    }
    return result;
  }
  const aligned = () => equal(coalesce(cuts), coalesce(source.segments));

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

  function focus(i: number) {
    index = i;
    for (const row of strip.querySelectorAll("button"))
      row.setAttribute("aria-pressed", String(Number(row.dataset.index) === i));
    const [a, b] = cuts[i];
    $("in-frame", "input").value = String(a);
    $("out-frame", "input").value = String(b);
    const shot = source.shots?.find((s) => s.offset <= a && b <= s.end);
    $("in-frame", "input").min = String(shot?.offset ?? 0);
    $("in-frame", "input").max = String(b - 1);
    $("out-frame", "input").min = String(a + 1);
    $("out-frame", "input").max = String(shot?.end ?? source.frames);
    update();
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
      const refs = (source.shots ?? []).flatMap((s) => {
        const l = Math.max(a, s.offset), r = Math.min(b, s.end);
        if (l >= r) return [];
        const seconds = (f: number) => ((f - s.offset + s.first) / source.fps).toFixed(3);
        return [s.path + " · " + seconds(l) + "–" + seconds(r) + " s"];
      });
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

  const draft = () => ({ ...source, segments: cuts, ids, bindings });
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
      history.push({ cuts, ids, bindings, attachments, index });
      attachments = next.attachments;
      cuts = next.timeline.segments;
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
    ({ cuts, ids, bindings, attachments, index } = previous);
    draw();
  };
  $("discard-cut", "button").onclick = () => {
    history.length = 0;
    attachments = {};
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
