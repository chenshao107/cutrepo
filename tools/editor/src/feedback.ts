import { $, errorMessage } from "./dom";
import type { Feedback, NoteAnchor, Player, Status } from "./model";

interface Review extends Player {
  ready(): boolean;
  fps(): number;
  duration(): number;
  fmt(t: number): string;
  target(): { object: string; cue?: string } | null;
  clipAt(t: number): string | null | undefined;
  recall(note: Feedback): boolean;
  resume(): void;
}

type Request =
  | [url: "./note", data: (NoteAnchor & { text: string }) | { editId: string; text: string }]
  | [url: "./delete", data: { id: string }];

async function post(...[url, data]: Request) {
  const r = await fetch(url, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(data),
  });
  if (r.status === 409) throw Error("预览或反馈已变化，请核对后重试。");
  if (!r.ok) throw Error("未能写入反馈，请核对工程。");
}

export function setupFeedback(player: Review) {
  const { video, current, fmt } = player;
  const input = $("text", "textarea"),
    save = $("save", "button"),
    cancel = $("cancel-note", "button"),
    scope = $("note-scope", "button"),
    object = $("note-object", "button"),
    batch = $("batch", "button");
  const markers = $("note-markers"),
    list = $("notes");
  const hint = (s: string) => ($("hint").textContent = s);
  let path = "",
    key = "",
    pending: Feedback[] = [],
    active = "";
  let draft: ReturnType<typeof capture> | undefined,
    editing: Feedback | undefined,
    playing = false;

  // Freeze the reference before the user types, even if the player later seeks or reloads.
  function capture() {
    const s = current(),
      fps = player.fps(),
      duration = player.duration();
    const frame = Math.min(Math.floor(s.time * fps + 1e-7), Math.round(duration * fps) - 1);
    const point = { start: frame / fps, end: Math.min(duration, (frame + 1) / fps) };
    const hasRange = s.start > 0 || s.end < duration;
    const target = player.target();
    return {
      s,
      fps,
      point,
      hasRange,
      target,
      clip: player.clipAt(s.time),
      range: hasRange && s.start <= s.time && s.time <= s.end,
      attach: !!target,
    };
  }

  function anchor(d: ReturnType<typeof capture>): NoteAnchor {
    return {
      ...d.s,
      ...(d.range ? {} : d.point),
      scope: d.range ? "range" : "point",
      object: null,
      ...(d.attach ? d.target : null),
    };
  }

  function label(n: Feedback | NoteAnchor) {
    const time = n.scope === "point" ? fmt(n.time) : fmt(n.start) + " – " + fmt(n.end);
    return [time, n.object, n.cue].filter(Boolean).join(" · ");
  }

  function describe() {
    $("note-options").hidden = $("note-anchor").hidden = !draft && !editing;
    save.textContent = editing ? "更新反馈" : "保存反馈";
    scope.hidden = !draft?.hasRange;
    object.hidden = !draft?.target;
    scope.textContent = draft?.range ? "只记此帧" : "引用选段";
    object.textContent = draft?.attach ? "移除对象" : "引用对象";
    $("note-anchor").textContent = editing
      ? "修改 · " + label(editing)
      : draft
        ? label(anchor(draft))
        : "";
  }

  function focusInput() {
    if (!player.ready() || save.disabled) return;
    if (!editing && !draft) {
      playing = !video.paused;
      video.pause();
      draft = capture();
      describe();
    }
    if (document.fullscreenElement) void document.exitFullscreen();
    input.focus({ preventScroll: true });
    input.scrollIntoView({ block: "center" });
  }

  // A second M after an empty, abandoned draft should mark the new playhead.
  function begin() {
    if (!editing && !input.value.trim() && player.ready() && !save.disabled) {
      draft = undefined;
    }
    focusInput();
  }

  function finish(message: string) {
    const resume = playing;
    draft = editing = undefined;
    playing = false;
    input.value = "";
    input.blur();
    describe();
    hint(message);
    if (resume && video.paused && player.ready()) player.resume();
  }

  $("add-note", "button").onclick = begin;
  input.onfocus = focusInput;
  scope.onclick = () => {
    if (draft) draft.range = !draft.range;
    describe();
    input.focus();
  };
  object.onclick = () => {
    if (draft) draft.attach = !draft.attach;
    describe();
    input.focus();
  };
  cancel.onclick = () => finish("已取消。");
  input.onkeydown = (e) => {
    if (e.isComposing) return;
    if (e.key === "Escape") cancel.click();
    else if ((e.ctrlKey || e.metaKey) && e.key === "Enter") save.click();
    else return;
    e.preventDefault();
  };
  save.onclick = async () => {
    const text = input.value.trim();
    if (!text || (!editing && !draft)) return hint("请填写反馈。");
    if (!path) return hint("请重启旧版预览服务并刷新页面。");
    const data = editing ? { editId: editing.id, text } : { ...anchor(draft!), text };
    save.disabled = cancel.disabled = scope.disabled = object.disabled = input.readOnly = true;
    try {
      await post("./note", data);
      finish(editing ? "已更新反馈。" : "已加入待处理列表。按 M 继续记录。");
    } catch (e) {
      hint(errorMessage(e));
    } finally {
      save.disabled = cancel.disabled = scope.disabled = object.disabled = input.readOnly = false;
    }
  };

  async function copy(text: string) {
    try {
      await navigator.clipboard.writeText(text);
      hint("已复制，可粘贴到 Codex。");
    } catch {
      hint(text);
    }
  }
  $("copy", "button").onclick = () => {
    if (!player.ready()) return;
    const d = draft ?? capture();
    const n = editing ?? anchor(d);
    void copy(
      ["main.py", editing ? "" : d.clip, label(n), d.fps + " fps", input.value]
        .filter(Boolean)
        .join(" · "),
    );
  };
  batch.onclick = () => {
    void copy(
      "请处理 CutRepo 工程 " +
        JSON.stringify(path) +
        " 的待办反馈。在工程目录用 cutrepo notes list 读取，批量修改并验证，最后用 cutrepo notes resolve 加上已完成的 ID 归档。保留未完成、新增和改写的反馈。",
    );
  };

  const stale = (n: Feedback) =>
    n.version !== current().version ||
    !!(n.layerRevision && n.layerRevision !== current().layerRevision);
  function jump(n: Feedback) {
    if (!player.ready()) return;
    active = n.id;
    const found = player.recall(n);
    for (const row of list.children) row.classList.toggle("active", row.id === "note-" + active);
    const message = !found ? "对象或原句已变化，请核对。" : stale(n) ? "旧版时间码，请核对。" : "";
    hint(message + n.text);
    document.getElementById("note-" + active)?.scrollIntoView({ block: "nearest" });
  }

  // Adjacent markers share a hit area. Repeated clicks cycle through that group.
  function drawMarkers() {
    const width = markers.clientWidth,
      duration = player.duration();
    if (!duration || !width) return;
    const groups: { x: number; notes: Feedback[] }[] = [];
    for (const note of [...pending].sort((a, b) => a.time - b.time)) {
      const x = Math.min(width - 10, Math.max(10, (width * note.time) / duration));
      const group = groups.at(-1);
      if (group && x - group.x < 20) group.notes.push(note);
      else groups.push({ x, notes: [note] });
    }
    markers.replaceChildren(
      ...groups.map(({ x, notes }) => {
        const pin = document.createElement("button");
        pin.textContent = notes.length > 1 ? String(notes.length) : "◆";
        pin.title = notes.map((n) => label(n) + "　" + n.text).join("\n");
        pin.setAttribute("aria-label", pin.title);
        pin.style.left = x + "px";
        pin.classList.toggle("old", notes.every(stale));
        pin.onclick = () =>
          jump(notes[(notes.findIndex((n) => n.id === active) + 1) % notes.length]);
        return pin;
      }),
    );
  }
  new ResizeObserver(drawMarkers).observe(markers.parentElement!);

  function edit(n: Feedback) {
    if (save.disabled || ((editing || input.value.trim()) && !confirm("放弃当前输入？"))) return;
    playing = false;
    draft = undefined;
    editing = n;
    input.value = n.text;
    jump(n);
    describe();
    begin();
  }

  function update(status: Status) {
    path = status.projectPath;
    const { version, layerRevision } = current();
    const next = JSON.stringify([status.notes, version, layerRevision, path]);
    if (key === next) return;
    key = next;
    pending = status.notes;
    $("count").textContent = String(pending.length);
    batch.disabled = !path || !pending.length;
    drawMarkers();
    list.replaceChildren(
      ...[...pending].reverse().map((n) => {
        const row = document.createElement("article");
        row.id = "note-" + n.id;
        row.classList.toggle("active", active === n.id);
        function action(label: string, fn: () => void) {
          const button = document.createElement("button");
          button.textContent = label;
          button.onclick = fn;
          row.append(button);
        }
        action(label(n), () => jump(n));
        const p = document.createElement("p");
        p.textContent = n.text;
        row.append(p);
        if (stale(n)) row.append("旧版时间码　");
        action("编辑", () => edit(n));
        action("删除", async () => {
          if (!confirm("删除这条反馈？")) return;
          try {
            await post("./delete", { id: n.id });
          } catch (e) {
            hint(errorMessage(e));
          }
        });
        return row;
      }),
    );
  }
  return { begin, update };
}
