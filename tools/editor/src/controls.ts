import { readOnly } from "./preview";
import { $, errorMessage } from "./dom";
import { createSourceEditor } from "./editor";
import type { Control, ObjectInfo, Inspector, Status } from "./model";
export type Controls = ReturnType<typeof setupControls>;

interface ObjectView extends ObjectInfo {
  row: HTMLButtonElement;
  body: HTMLElement;
  target: HTMLElement;
  lastGroup?: string;
  lastAt?: number | null;
}
// The browser only knows the control descriptions and opaque project IDs.
export function setupControls({
  video,
  seek,
  current,
  fps,
  changed,
  onPick,
}: Inspector & { fps: () => number; onPick: () => void }) {
  const still = $("still", "img"),
    badge = $("badge"),
    panel = $("groups");
  const message = (text: string) => ($("message").textContent = text);
  let specs: Control[] = [],
    values: Record<string, Control["value"]> = {},
    dirty = false,
    saving = false,
    busy = false;
  let generation = 0,
    running = false,
    pending = false,
    url: string | null = null;
  const fields = new Map<string, () => void>();
  const editors: ReturnType<typeof createSourceEditor<string>>[] = [];
  let sourcePending = false,
    sourceTimer: number,
    editRevision = 0;

  function buttons() {
    $("apply", "button").disabled = !dirty || saving || busy || sourcePending;
    $("discard", "button").disabled = !dirty || saving;
    $("defaults", "button").disabled = saving || busy;
    panel.inert = saving || busy;
    $("full", "button").disabled = dirty;
    $("commit").hidden = !dirty;
    for (const obj of objects.values()) {
      obj.row.classList.toggle(
        "modified",
        specs.some((s) => s.object.id === obj.id && values[s.id] !== s.value),
      );
    }
  }

  function clearFrame() {
    generation++;
    clearTimeout(sourceTimer);
    pending = false;
    still.hidden = badge.hidden = true;
    if (url) URL.revokeObjectURL(url);
    url = null;
  }

  // At most one request in flight. A drag replaces the pending frame.
  async function paint() {
    if (!dirty || saving) return;
    // Keep showing intermediate frames while dragging; only cancelling or
    // loading a new version invalidates the whole sequence.
    pending = true;
    if (running) return;
    running = true;
    try {
      while (pending) {
        pending = false;
        const seq = generation;
        const revision = editRevision;
        try {
          const res = await fetch("./frame", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ ...current(), values }),
          });
          if (!res.ok) throw Error("预览请求失败");
          if (!res.headers.get("content-type")?.startsWith("image/")) {
            throw Error((await res.json()).error);
          }
          const blob = await res.blob();
          if (generation !== seq) continue;
          if (revision === editRevision && sourcePending) {
            sourcePending = false;
            buttons();
          }
          const old = url;
          url = URL.createObjectURL(blob);
          still.src = url;
          still.hidden = badge.hidden = false;
          if (old) URL.revokeObjectURL(old);
          message("当前帧已更新。应用后保存所有改动并重新生成带声音的预览。");
        } catch (err) {
          if (generation === seq && revision === editRevision && !pending) {
            clearFrame();
            message(errorMessage(err));
          }
        }
      }
    } finally {
      running = false;
    }
  }

  function preview(source = false) {
    video.pause();
    editRevision++;
    dirty = specs.some((s) => values[s.id] !== s.value);
    clearTimeout(sourceTimer);
    sourcePending = specs.some((s) => s.kind === "source" && values[s.id] !== s.value);
    changed();
    buttons();
    if (dirty) {
      if (still.hidden) message("正在试调当前帧…");
      if (source) sourceTimer = setTimeout(paint, 150);
      else paint();
    } else {
      clearFrame();
      message("已恢复已保存的画面。");
    }
  }

  function field(spec: Control, parent: HTMLElement) {
    if (spec.kind === "source") {
      const label = document.createElement("h3");
      label.textContent = spec.label;
      const host = document.createElement("div");
      host.dataset.key = spec.id;
      parent.append(label, host);
      const editor = createSourceEditor<string>(
        host,
        (key, value) => {
          values[key] = value;
          preview(true);
        },
        () => video.pause(),
      );
      editors.push(editor);
      const sync = () => editor.set(spec.id, spec.language, String(values[spec.id]), spec.label);
      fields.set(spec.id, sync);
      sync();
      return;
    }
    const row = document.createElement("label");
    row.className = "field";
    const name = document.createElement("span");
    name.textContent = spec.label;
    row.append(name);
    let input: HTMLInputElement | HTMLSelectElement;
    if (spec.kind === "select") {
      input = document.createElement("select");
      for (const choice of spec.options) input.add(new Option(choice, choice));
    } else {
      input = document.createElement("input");
      input.type =
        spec.kind === "slider" ? "range" : spec.kind === "toggle" ? "checkbox" : spec.kind;
      if ("min" in spec) {
        input.min = String(spec.min);
        input.max = String(spec.max);
        input.step = String(spec.step);
      }
    }
    input.dataset.key = spec.id;
    const display = document.createElement("output");
    const sync = () => {
      const value = values[spec.id];
      if (input instanceof HTMLInputElement && spec.kind === "toggle")
        input.checked = Boolean(value);
      else input.value = String(value);
      display.textContent = String(value);
    };
    fields.set(spec.id, sync);
    sync();
    input.oninput = () => {
      if ("min" in spec && (!input.value || !input.validity.valid)) return;
      let value: Control["value"] = input.value;
      if (input instanceof HTMLInputElement) {
        if (spec.kind === "toggle") value = input.checked;
        else if ("min" in spec) value = input.valueAsNumber;
      }
      values[spec.id] = value;
      display.textContent = String(value);
      preview();
    };
    input.onblur = sync;
    if (spec.kind === "color") row.append(display);
    row.append(input);
    if (spec.kind === "slider") row.append(display);
    parent.append(row);
  }

  const objects = new Map<string, ObjectView>();
  let selected: string | null = null,
    pinned = false,
    mode = "all",
    duration: number;
  const inspector = $("inspector");

  function active(obj: ObjectInfo, t: number) {
    return (obj.spans || [[obj.start, obj.end ?? duration]]).some(([a, b]) => a <= t && t < b);
  }

  function filter() {
    const { time, start, end } = current();
    // At the end of playback the video still displays its last frame.
    const t = Math.min(time, Math.max(0, duration - 1 / fps()));
    let count = 0;
    for (const obj of objects.values()) {
      const here = active(obj, t);
      const visible =
        obj.spans?.length !== 0 &&
        (mode === "all" ||
          (mode === "frame"
            ? here
            : (obj.spans || [[obj.start, obj.end ?? duration]]).some(
                ([a, b]) => a < end && b > start,
              )));
      if (visible) count++;
      if (obj.row.hidden === visible) obj.row.hidden = !visible;
      if (obj.row.classList.contains("active") !== here) obj.row.classList.toggle("active", here);
    }
    if ($("empty").hidden !== !!count) $("empty").hidden = !!count;
    const summary = count + " / " + objects.size;
    if ($("object-count").textContent !== summary) $("object-count").textContent = summary;
    if (selected && !pinned && objects.get(selected)?.row.hidden) show(null);
  }

  function jump(obj: Pick<ObjectInfo, "start" | "at">) {
    video.pause();
    const t = obj.at ?? obj.start;
    seek(Math.max(obj.start, Math.round(t * fps()) / fps()));
  }

  function show(id: string | null) {
    selected = id;
    if (!id) pinned = false;
    const obj = id && objects.get(id);
    $("no-selection").hidden = !!obj;
    inspector.hidden = !obj;
    $("pin", "button").hidden = !obj;
    $("pin", "button").title = pinned ? "取消固定属性面板" : "固定属性面板";
    $("pin", "button").setAttribute("aria-pressed", String(pinned));
    for (const item of objects.values()) {
      item.row.setAttribute("aria-pressed", String(item.id === id));
      item.body.hidden = item.id !== id;
    }
    if (obj) {
      $("object-title").textContent = obj.name;
      $("locate", "button").textContent = "定位  " + (obj.at ?? obj.start).toFixed(2) + "s  ↗";
      $("locate", "button").onclick = () => jump(obj);
    }
    buttons();
  }

  function addObject(info: ObjectInfo): ObjectView {
    const row = document.createElement("button");
    row.className = "object";
    row.dataset.object = info.id;
    const title = document.createElement("span");
    title.textContent = info.name;
    const span = document.createElement("small");
    span.textContent =
      info.start === 0 && info.end == null
        ? "全片"
        : info.start.toFixed(2) + " – " + (info.end ?? duration).toFixed(2) + " s";
    row.append(title, span);
    const body = document.createElement("div");
    const obj = { ...info, row, body, target: body };
    row.onclick = () => {
      video.pause();
      pinned = false;
      onPick();
      show(info.id);
      if (!active(obj, current().time)) jump(obj);
      changed();
    };
    $("objects").append(row);
    panel.append(body);
    objects.set(obj.id, obj);
    return obj;
  }

  function setMode(value: string) {
    mode = value;
    for (const tab of $("filters").querySelectorAll("button"))
      tab.setAttribute("aria-pressed", String(tab.dataset.mode === mode));
    changed();
  }
  for (const tab of $("filters").querySelectorAll("button"))
    tab.onclick = () => setMode(tab.dataset.mode ?? "all");
  $("pin", "button").onclick = () => {
    pinned = !pinned;
    show(selected);
    changed();
  };
  $("close-object", "button").onclick = () => {
    show(null);
    changed();
  };

  function restore(key: "default" | "value") {
    for (const spec of specs) {
      if (key === "default" && spec.object.id !== selected) continue;
      values[spec.id] = spec[key];
      fields.get(spec.id)?.();
    }
    preview();
  }

  function addGroup(obj: ObjectView, spec: Control) {
    const group = document.createElement("details");
    group.open = true;
    group.className = "group";
    const heading = document.createElement("summary");
    heading.textContent = spec.group;
    group.append(heading);
    if (spec.at != null) {
      const locate = document.createElement("button");
      locate.className = "jump";
      locate.textContent = "定位 " + spec.at.toFixed(2) + "s ↗";
      locate.onclick = () => jump({ start: 0, at: spec.at });
      group.append(locate);
    }
    obj.body.append(group);
    return group;
  }

  function load(list: Control[], length: number, hasLayers: number) {
    const stale = dirty && !saving;
    clearFrame();
    duration = length;
    specs = list;
    for (const editor of editors.splice(0)) editor.destroy();
    sourcePending = false;
    saving = dirty = false;
    $("hierarchy").hidden = !list.length && !hasLayers;
    values = Object.fromEntries(list.map((s) => [s.id, s.value]));
    panel.replaceChildren();
    $("objects").replaceChildren();
    fields.clear();
    objects.clear();
    for (const spec of specs) {
      spec.object ??= {
        id: "__global__",
        name: "全局参数",
        start: 0,
        end: null,
      };
      const obj = objects.get(spec.object.id) || addObject(spec.object);
      if (obj.lastGroup !== spec.group || obj.lastAt !== spec.at) {
        obj.lastGroup = spec.group;
        obj.lastAt = spec.at;
        obj.target = spec.group === "参数" && spec.at == null ? obj.body : addGroup(obj, spec);
      }
      field(spec, obj.target);
    }
    const activeObject = selected && objects.get(selected);
    show(activeObject && activeObject.spans?.length !== 0 ? activeObject.id : null);
    message(stale ? "工程已更改，已清除未应用的试调。" : "");
  }

  $("defaults", "button").onclick = () => restore("default");
  $("discard", "button").onclick = () => restore("value");
  $("apply", "button").onclick = async () => {
    saving = true;
    buttons();
    message("正在保存并更新视频…");
    try {
      const res = await fetch("./parameters", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          version: current().version,
          revision: current().layerRevision,
          values,
        }),
      });
      if (!res.ok) throw Error("保存失败");
      const result: { error?: string; deferred?: boolean } = await res.json();
      if (result.error) throw Error(result.error);
      if (saving && result.deferred) {
        // The disk edit is committed. Show controls matching the playable version.
        saving = false;
        busy = true;
        restore("value");
        message("参数已保存，当前仍可播放旧版。点击 ↻ 更新预览。");
      }
    } catch (err) {
      saving = false;
      buttons();
      message(errorMessage(err));
    }
  };
  return {
    hasDraft: () => dirty && !saving,
    load,
    filter,
    selected: () => selected,
    reviewTarget() {
      const obj = selected && objects.get(selected);
      return obj && active(obj, Math.min(current().time, duration - 1 / fps()))
        ? { object: obj.id }
        : null;
    },
    recall(id: string) {
      if (!objects.has(id)) return false;
      pinned = false;
      show(id);
      return true;
    },
    mode: () => mode,
    showFrame: () => setMode("frame"),
    clear: () => show(null),
    dirty: () => dirty,
    seek: paint,
    canPlay() {
      if (dirty) message("请先应用或撤销试调，再播放视频。");
      return !dirty;
    },
    status(s: Status) {
      busy = readOnly(s);
      if (saving && s.error) {
        saving = false;
        message("构建失败，请检查错误并重新应用。");
      }
      buttons();
    },
  };
}
