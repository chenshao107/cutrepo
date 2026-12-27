import { $, errorMessage } from "./dom";
import { iconButton } from "./icons";
import { setupLayers } from "./layers";
import { setupControls } from "./controls";
import { setupLocations } from "./locations";
import { setupTimeline } from "./timeline";
import type { Status, ReadyStatus, Playhead, Feedback } from "./model";

const v = $("video", "video");
let ver = "",
  D = 0,
  F = 24,
  a = 0,
  b = 0,
  loop = false,
  drag: number | null = null,
  timer: number,
  notesKey = "",
  ready = false;
const fmt = (t: number) => {
  const ms = Math.round(1000 * t);
  return (
    String(Math.floor(ms / 60000)).padStart(2, "0") +
    ":" +
    ((ms % 60000) / 1000).toFixed(3).padStart(6, "0")
  );
};
const clamp = (t: number) => Math.min(D, Math.max(0, t)),
  snap = (t: number) => clamp(Math.round(t * F) / F);
const range = (l: number, r: number) => fmt(l) + " – " + fmt(r);
const hint = (s: string) => ($("hint").textContent = s);
type ReviewRequest =
  | [url: "./state", data: Playhead]
  | [url: "./note", data: Playhead & { text: string }]
  | [url: "./delete", data: { id: string }];

async function post(...[url, obj]: ReviewRequest) {
  const r = await fetch(url, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(obj),
  });
  if (!r.ok) throw Error("未写入，请检查预览版本");
}
const state = (): Playhead => ({
  version: ver,
  time: clamp(v.currentTime),
  start: a,
  end: b,
  object: layers.selected() || controls.selected(),
  layerRevision: layers.revision(),
});
const controls = setupControls({
  video: v,
  seek,
  current: state,
  fps: () => F,
  changed: draw,
  onPick: () => layers.clear(),
});
const layers = setupLayers({ video: v, seek, current: state, controls, changed: draw });
const cuts = setupTimeline({ video: v, current: state, select, controls, layers });
const showLocations = setupLocations({ video: v, current: state, cue: layers.cue });
v.addEventListener("seeked", () => {
  draw();
});
v.addEventListener("play", () => showLocations());
$("overlay").addEventListener("click", (e) => {
  if ((e.ctrlKey || e.metaKey) && e.target instanceof Element && e.target.closest(".sticker"))
    showLocations(true);
});
function draw() {
  if (!D) return;
  if (ready) {
    if (controls.dirty() || layers.dirty() || cuts.hasDraft()) hideFocus();
    controls.filter();
    cuts.update();
    layers.update();
    showLocations();
  }
  $("clock").textContent = fmt(clamp(v.currentTime));
  $("cursor").style.left = (clamp(v.currentTime) / D) * 100 + "%";
  $("area").style.left = (a / D) * 100 + "%";
  $("area").style.width = ((b - a) / D) * 100 + "%";
  $("range").textContent = range(a, b);
  $("frames").textContent =
    (b - a).toFixed(3) + " s  ·  帧 [" + Math.round(a * F) + ", " + Math.round(b * F) + ")";
  clearTimeout(timer);
  if (ready)
    timer = setTimeout(() => post("./state", state()).catch((e) => hint(errorMessage(e))), 120);
}
function seek(t: number) {
  if (ready) {
    v.currentTime = clamp(t);
    controls.seek();
    draw();
  }
}
function select(l: number, r: number) {
  if (!ready) return;
  v.pause();
  a = snap(l);
  b = snap(r);
  if (b <= a) {
    a = 0;
    b = D;
  }
  seek(a);
}
function toggle() {
  if (!ready) return;
  if (!controls.canPlay()) return;
  if (v.paused) {
    if (loop && (v.currentTime < a || v.currentTime >= b)) seek(a);
    layers.play();
  } else v.pause();
}
$("play", "button").onclick = toggle;
v.onclick = toggle;
v.onplay = () => {
  iconButton($("play", "button"), "pause", "暂停", "暂停 · 空格");
  tick();
};
v.onpause = () => {
  iconButton($("play", "button"), "play", "播放", "播放 · 空格");
  draw();
};
function tick() {
  if (v.paused) return;
  controls.filter();
  layers.paint();
  if (loop && v.currentTime >= b) seek(a);
  requestAnimationFrame(tick);
}
v.onended = () => {
  if (loop) {
    seek(a);
    layers.play();
  }
};
v.ontimeupdate = draw;
$("mute", "button").onclick = () => {
  v.muted = !v.muted;
};
v.onvolumechange = () => {
  iconButton(
    $("mute", "button"),
    v.muted ? "muted" : "volume",
    "静音",
    v.muted ? "取消静音" : "静音",
    v.muted,
  );
};
$("full", "button").onclick = () => $("stage").requestFullscreen();
function step(n: number) {
  v.pause();
  seek(Math.min(D - 1 / F, snap(v.currentTime + n / F)));
}
$("prev", "button").onclick = () => step(-1);
$("next", "button").onclick = () => step(1);
function markIn() {
  if (ready) {
    a = Math.min(D - 1 / F, snap(v.currentTime));
    if (b <= a) b = D;
    draw();
  }
}
function markOut() {
  if (ready) {
    b = Math.max(1 / F, snap(v.currentTime));
    if (a >= b) a = 0;
    draw();
  }
}
$("markIn", "button").onclick = markIn;
$("markOut", "button").onclick = markOut;
$("reset", "button").onclick = () => select(0, D);
$("loop", "button").onclick = () => {
  if (!controls.canPlay()) return;
  loop = !loop;
  $("loop", "button").setAttribute("aria-pressed", String(loop));
  $("loop", "button").title = loop ? "停止循环" : "循环选段";
  if (loop) {
    seek(a);
    layers.play();
  }
};
document.onkeydown = (e) => {
  if (!(e.target instanceof Element) || e.target.closest(".source-editor")) return;
  if (layers.key(e)) return;
  if (e.target.matches("textarea,input,select") || e.ctrlKey || e.metaKey || e.altKey) return;
  const shortcuts: Record<string, () => void> = {
    Space: toggle,
    ArrowLeft: () => step(-1),
    ArrowRight: () => step(1),
    KeyI: markIn,
    KeyO: markOut,
  };
  const action = shortcuts[e.code];
  if (action) {
    e.preventDefault();
    action();
  }
};
const ruler = $("ruler");
function pos(e: PointerEvent) {
  let r = ruler.getBoundingClientRect();
  return snap(((e.clientX - r.left) / r.width) * D);
}
ruler.onpointerdown = (e) => {
  if (!ready) return;
  v.pause();
  ruler.setPointerCapture(e.pointerId);
  drag = pos(e);
  seek(drag);
};
ruler.onpointermove = (e) => {
  if (drag === null) return;
  let t = pos(e);
  if (t !== drag) {
    a = Math.min(drag, t);
    b = Math.max(drag, t);
    seek(t);
  }
};
ruler.onpointerup = () => {
  drag = null;
  draw();
};
ruler.onpointercancel = () => (drag = null);
$("save", "button").onclick = async () => {
  const text = $("text", "textarea").value.trim();
  if (!ready || !text) return hint("请先选择片段并填写反馈。");
  try {
    await post("./note", { ...state(), text });
    $("text", "textarea").value = "";
    hint("已保存至 .review/notes.json，告诉 Codex 读取反馈。");
  } catch (e) {
    hint(errorMessage(e));
  }
};
$("copy", "button").onclick = async () => {
  const s =
    "main.py · " +
    cuts.clipAt(v.currentTime) +
    " · " +
    (state().object ? state().object + " · " : "") +
    range(a, b) +
    " · " +
    F +
    " fps · " +
    $("text", "textarea").value;
  try {
    await navigator.clipboard.writeText(s);
    hint("已复制，可粘贴到 Codex。");
  } catch {
    hint(s);
  }
};
function button(label: string, fn: () => void) {
  let x = document.createElement("button");
  x.textContent = label;
  x.onclick = fn;
  return x;
}
function notes(list: Feedback[]) {
  const key = JSON.stringify(list) + ver + layers.revision();
  if (key === notesKey) return;
  notesKey = key;
  $("count").textContent = String(list.length);
  $("notes").replaceChildren();
  for (let n of list.reverse()) {
    let row = document.createElement("article"),
      p = document.createElement("p");
    p.textContent = n.text;
    row.append(
      button(range(n.start, n.end), () => select(n.start, n.end)),
      p,
    );
    if (n.object) {
      const tag = document.createElement("small");
      tag.textContent = "对象 · " + n.object + "　";
      row.append(tag);
    }
    if (n.version !== ver || (n.layerRevision && n.layerRevision !== layers.revision()))
      row.append("旧版时间码　");
    row.append(
      button("删除", async () => {
        if (confirm("删除这条反馈？")) await post("./delete", { id: n.id });
      }),
    );
    $("notes").append(row);
  }
}
const focusFrame = $("focus-frame", "img");
let focusRequest: string | null;
function hideFocus() {
  focusRequest = null;
  focusFrame.hidden = true;
}
v.addEventListener("play", hideFocus);
v.addEventListener("seeking", hideFocus);
function previewFocus(s: Status) {
  const f = s.focus;
  if (
    !f ||
    !s.busy ||
    s.error ||
    s.version !== ver ||
    !ready ||
    !v.paused ||
    Math.abs(v.currentTime - f.time) > 0.5 / F ||
    layers.dirty() ||
    controls.dirty() ||
    cuts.hasDraft()
  )
    return hideFocus();
  if (focusRequest === f.version) return;
  focusRequest = f.version;
  focusFrame.onload = () => {
    if (focusRequest === f.version && v.paused && !layers.dirty() && !controls.dirty())
      focusFrame.hidden = false;
  };
  focusFrame.src = "./" + f.version + ".focus.jpg";
}
function load(s: ReadyStatus) {
  const old = v.currentTime,
    all = b === D && a === 0,
    m = s.meta;
  ready = false;
  v.pause();
  clearTimeout(timer);
  ver = s.version;
  D = m.duration;
  F = m.fps;
  if (all || a >= D) {
    a = 0;
    b = D;
  } else b = Math.min(b, D);
  controls.load(m.controls || [], D, m.layers.length + (m.audio?.length ?? 0));
  layers.load(s);
  if (cuts.load(m, s.version)) {
    a = 0;
    b = D;
  }
  document.title = m.title + " · CutRepo";
  $("title").textContent = m.title;
  $("total").textContent = "/ " + fmt(D);
  $("spec").textContent = m.size.join(" × ") + "  /  " + F + " FPS";
  $("ticks").replaceChildren(
    ...Array.from({ length: 6 }, (_, i) => {
      let x = document.createElement("span");
      x.textContent = +((D * i) / 5).toFixed(2) + "s";
      return x;
    }),
  );
  $("chapters").replaceChildren(
    ...m.chapters.map(([t, name], i) =>
      button("0" + (i + 1) + "　" + name, () => select(t, m.chapters[i + 1]?.[0] ?? D)),
    ),
  );
  v.onloadedmetadata = () => {
    ready = true;
    seek(old);
  };
  v.onerror = () => hint("浏览器无法加载预览，请检查 H.264 支持。");
  v.src = "./" + ver + ".mp4";
}
async function poll(): Promise<void> {
  try {
    const response = await fetch("./status");
    if (response.status === 410) {
      $("status").textContent = "工程已关闭，请返回工程列表重新打开";
      return;
    }
    if (!response.ok) throw Error("读取工程失败");
    const s: Status = await response.json();
    $("status").textContent = s.error ? "● 构建失败" : s.busy ? "● 正在渲染" : "● 预览已更新";
    $("error").textContent = s.error || "";
    previewFocus(s);
    if (!focusFrame.hidden) $("status").textContent = "● 当前帧已更新，正在渲染视频";
    if (s.version && s.version !== ver && !s.layerError) {
      if (controls.hasDraft() || cuts.hasDraft()) {
        $("status").textContent = "工程有新版，请先记录并撤销未保存的试调或剪辑";
        setTimeout(poll, 500);
        return;
      }
      if (layers.dirty()) {
        $("status").textContent = "工程有新版，请先处理图层草稿";
        layers.stale();
        setTimeout(poll, 700);
        return;
      }
      if (s.meta.layers?.some((item) => item.animated)) {
        const response = await fetch("./" + s.version + ".motion.json");
        if (!response.ok) throw Error("图层动画读取失败");
        s.motion = await response.json();
      }
      load(s);
    }
    layers.status(s);
    controls.status(s);
    cuts.status(s);
    notes(s.notes);
  } catch {
    $("status").textContent = "● 连接中断";
  }
  setTimeout(poll, 400);
}
poll();
