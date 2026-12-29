import { $, errorMessage } from "./dom";
import type { ReadyStatus } from "./model";
import { readOnly } from "./preview";

type Shot = { id: string; path: string; start: number; end: number };
export type Idea = { title: string; note: string; shots: Shot[]; original?: Shot[]; selected: boolean; stale?: boolean };

export function setupCandidates(hasDraft: () => boolean, saved: (s: ReadyStatus) => void) {
  const dialog = $("ideas", "dialog"), open = $("ideas-open", "button");
  const player = $("idea-player", "video"), list = $("idea-list"), rows = $("idea-rows");
  const message = $("idea-message"), keep = $("idea-keep", "input"), save = $("idea-save", "button");
  let status: ReadyStatus, base: ReadyStatus, key = "", shots: Shot[] = [];
  let generation = 0, url = "", dirty = false, saving = false;
  const data = () => ({ version: base.version, revision: base.layerRevision, key });
  function stop() {
    generation++;
    player.onended = null;
    player.pause();
    player.removeAttribute("src");
    player.load();
    URL.revokeObjectURL(url);
    for (const row of rows.children) row.classList.remove("active");
  }
  function mark() {
    dirty = true;
    save.disabled = false;
    message.textContent = "未保存 · 仅调整选题，不改主轨";
  }
  function valid() {
    if (shots.every(s => s.start >= 0 && s.end > s.start && Number.isFinite(s.end))) return true;
    message.textContent = "请检查原片起止秒数";
    return false;
  }
  async function watch(index: number, all: boolean, offset = 0) {
    stop();
    if (!valid()) return;
    const token = generation;
    const shot = shots[index];
    rows.children[index].classList.add("active");
    message.textContent = "正在读取原片区间…";
    try {
      const res = await fetch("./audition", { method:"POST", headers: {"Content-Type":"application/json"},
        body: JSON.stringify({ ...data(), shot, offset }) });
      if (!res.ok) throw Error((await res.json().catch(() => null))?.error ?? "工程已改变，请重新打开选题");
      const blob = await res.blob();
      if (generation !== token) return;
      player.src = url = URL.createObjectURL(blob);
      player.onended = () => {
        if (shot.end - shot.start > offset + 30.00001) void watch(index, all, offset + 30);
        else if (all && index+1 < shots.length) void watch(index+1, true);
      };
      message.textContent = shot.id + " · 原片 " + (shot.start + offset).toFixed(2) + " s 起";
      await player.play();
    } catch (e) { if (generation === token) message.textContent = errorMessage(e); }
  }
  function draw() {
    stop();
    rows.replaceChildren();
    shots.forEach((s, i) => {
      const row = document.createElement("div");
      row.className = "idea-row";
      const title = document.createElement("small");
      title.textContent = s.id + " · " + s.path;
      row.append(title);
      for (const field of ["start", "end"] as const) {
        const box = document.createElement("input");
        box.type = "number"; box.min = "0"; box.step = "0.1"; box.value = String(s[field]);
        box.ariaLabel = s.id + (field === "start" ? " 原片入秒" : " 原片出秒");
        box.oninput = () => { stop(); s[field] = box.valueAsNumber; mark(); };
        row.append(box);
      }
      function action(label: string, run: () => void, disabled = false) {
        const b = document.createElement("button");
        b.textContent = label; b.disabled = disabled; b.onclick = run; row.append(b);
      }
      function move(j: number) {
        shots.splice(i, 1);
        if (j >= 0) shots.splice(j, 0, s);
        mark(); draw();
      }
      action("播放", () => void watch(i, false));
      action("↑", () => move(i-1), i === 0);
      action("↓", () => move(i+1), i === shots.length-1);
      action("移除", () => move(-1), shots.length === 1);
      rows.append(row);
    });
  }
  const discard = () => !saving && (!dirty || confirm("放弃未保存的选题调整？"));
  function pick(id: string) {
    const idea = base.meta.candidates![id];
    key = id; shots = structuredClone(idea.shots);
    keep.checked = idea.selected;
    dirty = false; save.disabled = true;
    $("idea-note").textContent = idea.note;
    message.textContent = idea.stale ? "脚本区间已变化，已显示新声明。核对后保存。" : "";
    for (const b of list.querySelectorAll("button")) b.setAttribute("aria-pressed", String(b.dataset.key === key));
    draw();
  }
  function populate() {
    list.replaceChildren();
    for (const [id, item] of Object.entries(base.meta.candidates!)) {
      const b = document.createElement("button");
      b.textContent = (item.selected ? "✓ " : "") + item.title;
      b.dataset.key = id;
      b.onclick = () => { if (discard()) pick(id); };
      list.append(b);
    }
  }
  open.onclick = () => {
    $("video", "video").pause();
    base = status;
    populate(); pick(Object.keys(base.meta.candidates!)[0]);
    dialog.showModal();
  };
  keep.onchange = mark;
  $("idea-reset").onclick = () => {
    const idea = base.meta.candidates![key];
    shots = structuredClone(idea.original ?? idea.shots);
    mark(); draw();
  };
  $("idea-all").onclick = () => void watch(0, true);
  $("idea-close").onclick = () => { if (discard()) dialog.close(); };
  dialog.oncancel = e => { if (!discard()) e.preventDefault(); };
  dialog.onclose = stop;
  save.onclick = async () => {
    if (saving || !valid()) return;
    saving = true; dialog.inert = true;
    try {
      const res = await fetch("./candidate", { method:"POST", headers: {"Content-Type":"application/json"},
        body: JSON.stringify({ ...data(), selected: keep.checked, shots }) });
      if (!res.ok) throw Error("保存失败，请核对区间和工程版本");
      const fresh: ReadyStatus = await (await fetch("./status")).json();
      if (fresh.version !== base.version || !fresh.meta.candidates?.[key]) throw Error("工程已变化，请重新打开");
      base = fresh;
      saved(fresh);
      populate(); pick(key);
      message.textContent = "已保存选题 · 主轨未改变";
    } catch(e) { message.textContent = errorMessage(e); }
    finally { saving = false; dialog.inert = false; }
  };
  return (s: ReadyStatus) => {
    status = s;
    const count = Object.keys(s.meta.candidates ?? {}).length;
    open.hidden = !count;
    open.disabled = hasDraft() || readOnly(s);
    open.textContent = "候选选题 · " + count;
  };
}
