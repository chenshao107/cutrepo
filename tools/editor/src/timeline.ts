import { setupHistory, type Travel } from "./history";
import { setupRail } from "./rail";
import { boundaryPreview } from "./boundary";
import { readOnly } from "./preview";
import { $, errorMessage } from "./dom";
import type { ReadyStatus, Player, Span, Status, Timeline } from "./model";
import type { Controls } from "./controls";
import type { Layers } from "./layers";
type Command = Travel
  | { op: "split"; start: number }
  | { op: "keep" | "remove" | "trim"; start: number; end: number }
  | { op: "move"; index: number }
  | { op: "slip" | "roll"; delta: number }
  | { op: "duplicate" | "delete" | "reset" };

export function setupTimeline({
  video,
  current,
  select,
  loopCut,
  saved,
  controls,
  layers,
}: Player & { saved: (s: ReadyStatus, selected: string) => void; select: (start: number, end: number) => void; loopCut: (time: number) => void; controls: Controls; layers: Layers }) {
  const preview = boundaryPreview();
  const rail = setupRail();
  const history = setupHistory(layers, command => void change(command));
  const strip = $("segments");
  let source: Timeline,
    displayed: Timeline,
    cuts: Span[],
    owners: Timeline["owners"],
    ids: string[],
    pending = false,
    layerSaveFailed = false,
    message = "",
    index = 0,
    synced = true,
    historyStatus: Status | undefined,
    activity = "",
    revision = "",
    busy = false,
    version: string;
  const frames = (list: Span[]) => list.reduce((n, [a, b]) => n + b - a, 0);
  function original() {
    const shots = source.shots;
    if (!shots?.length) return cuts.length === 1 && cuts[0][0] === 0 && cuts[0][1] === source.frames && ids[0] === "clip_0";
    return cuts.length === shots.length && shots.every((s, i) =>
      ids[i] === s.id && cuts[i][0] === s.offset && cuts[i][1] === s.end);
  }

  function isBlocked(draft = layers.dirty()) {
    return busy || pending || controls.dirty() || (draft && !layers.canSave());
  }

  function update() {
    if (!source) return;
    const { time, start, end } = current();
    const frame = Math.round(time * source.fps);
    const total = frames(source.segments);
    layers.block(pending || controls.dirty());
    const draft = layers.dirty();
    const blocked = isBlocked(draft);
    const full = start === 0 && Math.round(end * source.fps) === total;
    let offset = 0,
      boundary = false;
    for (const row of strip.querySelectorAll("button")) {
      row.disabled = pending;
      const [a, b] = cuts[Number(row.dataset.index)];
      if (offset === frame) boundary = true;
      row.classList.toggle("playing", synced && offset <= frame && frame < offset + b - a);
      offset += b - a;
    }
    $("split", "button").disabled = blocked || !video.readyState || !synced || frame <= 0 || frame >= total || boundary;
    $("remove-range", "button").disabled = $("keep-range", "button").disabled =
      blocked || !synced || full || Math.round(start * source.fps) >= Math.round(end * source.fps);
    history.update(blocked, historyStatus);
    $("original", "button").disabled = blocked || original();
    $("left", "button").disabled = blocked || index === 0;
    $("right", "button").disabled = blocked || index === cuts.length - 1;
    $("duplicate-attached", "button").disabled = $("duplicate", "button").disabled = blocked;
    $("remove-clip", "button").disabled = blocked || cuts.length < 2;
    $("trim-fields", "fieldset").disabled = blocked;
    $("roll", "button").disabled = index === cuts.length - 1;
    $("loop-cut", "button").disabled = !video.readyState || !synced || index === cuts.length - 1;
    $("tools").inert = pending;
    let text = activity || "自动保存";
    if (!draft) layerSaveFailed = false;
    if (draft) text = layers.canSave() ? "剪辑时自动保存图层" : "请先检查图层调整";
    if (layerSaveFailed) text = "图层未保存，已保留草稿，剪辑未执行";
    if (pending) text = "正在保存…";
    if (message) text = message;
    if ($("cut-status").textContent !== text) $("cut-status").textContent = text;
  }

  const shotAt = (i: number) => source.shots?.find(s => s.id === owners[i]);
  function bounds(i: number): Span {
    const s = shotAt(i);
    if (!s) return [0, source.frames];
    if (s.available === undefined) return [s.offset, s.end];
    return [s.offset - s.first, s.offset - s.first + s.available];
  }

  function inspect(i: number) {
    if (!controls.dirty() && !layers.dirty()) {
      controls.clear();
      layers.clear();
      $("tools").closest("aside")!.scrollTop = 0;
    }
    focus(i);
  }

  function focus(i: number) {
    index = i;
    for (const row of strip.querySelectorAll("button"))
      row.setAttribute("aria-pressed", String(Number(row.dataset.index) === i));
    const [a, b] = cuts[i];
    const shot = shotAt(i);
    $("clip-name").textContent = "主轨 · " + ids[i];
    $("clip-length").textContent = ((b - a) / source.fps).toFixed(2) + " s";
    $("clip-source").textContent = shot ? shot.path + " · " +
      ((a - shot.offset + shot.first) / source.fps).toFixed(3) + "–" +
      ((b - shot.offset + shot.first) / source.fps).toFixed(3) + " s" : "工程帧 [" + a + ", " + b + ")";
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
    preview.show({ version, revision: revision || layers.revision(), owner: owners[index], frame }, caption, x, y);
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
      // Preventing pointer focus would otherwise skip change on a typed layer value.
      $("layer-inspector").querySelector<HTMLInputElement>("input:focus")?.blur();
      if (isBlocked()) return;
      down.preventDefault();
      video.pause();
      inspect(i);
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
      const label = document.createElement("span");
      label.className = "clip-label";
      const name = document.createElement("b"), length = document.createElement("small");
      name.textContent = String(i + 1).padStart(2, "0") + " · " + ids[i];
      length.textContent = ((b - a) / source.fps).toFixed(2) + "s";
      label.append(name, length);
      item.append(label);
      handle(item, i, 0);
      handle(item, i, 1);
      const s = shotAt(i);
      const seconds = (f: number) => ((f - s!.offset + s!.first) / source.fps).toFixed(3);
      const refs = s ? [s.path + " · " + seconds(a) + "–" + seconds(b) + " s"] : [];
      item.title = [ids[i] + " · 工程帧 [" + a + ", " + b + ")", ...refs].join("\n");
      item.onclick = () => {
        inspect(i);
        if (synced) {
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

  async function change(command: Command, withAttached = false) {
    if (isBlocked() || (["undo", "redo"].includes(command.op) && layers.dirty())) return;
    const id = ids[index];
    if (command.op === "undo" || command.op === "jump") layers.rememberRedo(historyStatus?.history?.current);
    video.pause();
    pending = true;
    message = "";
    try {
      // Start the save before update() locks the layer inspector. Only a committed
      // command reaches here, so clicking or cancelling a grip keeps the draft.
      const saving = layers.dirty() ? layers.save() : null;
      update();
      if (saving && !(await saving)) {
        layerSaveFailed = true;
        focus(index);
        return;
      }
      const res = await fetch("./cut", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          version, revision: revision || layers.revision(), withAttached,
          command: { ...command, id },
        }),
      });
      if (!res.ok) throw Error((await res.json().catch(() => null))?.error || "保存失败，请核对工程版本");
      const next: { status: ReadyStatus; selected: string } = await res.json();
      saved(next.status, next.selected);
    } catch (err) {
      message = errorMessage(err);
      focus(index);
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
  return {
    position: rail.position,
    hasDraft: () => pending || !!strip.querySelector(".trimming"),
    load(s: ReadyStatus, selected?: string) {
      const key = selected ?? ids?.[index];
      version = s.version;
      displayed = s.meta.timeline;
      source = s.cut?.timeline ?? displayed;
      revision = s.cut?.revision ?? "";
      synced = !s.cut || !!s.cut.runs;
      message = "";
      $("edit").hidden = !source;
      if (source) {
        if (!pending) preview.hide();
        owners = source.owners ?? source.segments.map(() => null);
        cuts = source.segments;
        ids = source.ids;
        index = Math.max(0, ids.indexOf(key));
        draw();
        rail.load(version, source);
      }
    },
    update,
    clipAt(time: number) {
      if (!displayed) return null;
      let f = Math.floor(time * displayed.fps + 1e-7);
      for (const [i, [a, b]] of displayed.segments.entries()) {
        f -= b - a;
        if (f < 0) return displayed.ids[i];
      }
      return displayed.ids.at(-1);
    },
    status(s: Status) {
      busy = s.cut ? s.preview.paused : readOnly(s);
      historyStatus = s;
      activity = s.cut ? (s.cut.runs ? "已保存 · 即时播放" : "已保存 · 播放器显示旧版") : "";
      update();
    },
  };
}
