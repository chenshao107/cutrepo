import { mappedPlayback } from "./playback";
import { setupPreview } from "./preview";
import { setupSettings } from "./settings";
import { $, errorMessage } from "./dom";
import { iconButton } from "./icons";
import { setupFeedback } from "./feedback";
import { setupLayers } from "./layers";
import { setupControls } from "./controls";
import { setupLocations } from "./locations";
import { setupTimeline } from "./timeline";
import type { Status, ReadyStatus, Playhead } from "./model";

const v = $("video", "video");
let ver = "", cutId = "", generation = 0,
  D = 0,
  F = 24,
  a = 0,
  b = 0,
  loop = false,
  drag: number | null = null,
  ranged = false,
  timer: number,
  ready = false,
  targetTime = 0;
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
const hint = (s: string) => ($("hint").textContent = s);
async function saveState() {
  const r = await fetch("./state", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(state()),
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
const playback = mappedPlayback(v, hint);
const cuts = setupTimeline({
  saved(s, selected) {
    generation++;
    load(s, selected);
    accept(s);
  },
  video: v, current: state, select, controls, layers,
  loopCut(t) {
    if (!ready || !controls.canPlay()) return;
    select(t - 1, t + 1);
    setLoop(true);
  },
});
const settings = setupSettings(
  () => controls.dirty() || layers.dirty() || cuts.hasDraft(),
  s => { generation++; accept(s); },
);
const showLocations = setupLocations({ video: v, current: state, cue: layers.cue });
const feedback = setupFeedback({
  video: v,
  current: state,
  fmt,
  ready: () => ready,
  fps: () => F,
  duration: () => D,
  target: () => layers.reviewTarget() ?? controls.reviewTarget(),
  clipAt: cuts.clipAt,
  resume: toggle,
  recall(note) {
    if (!ready) return false;
    v.pause();
    a = note.scope === "point" ? 0 : clamp(note.start);
    b = note.scope === "point" ? D : clamp(note.end);
    if (a >= b) {
      a = 0;
      b = D;
    }
    controls.clear();
    layers.clear();
    seek(note.time);
    const found = !note.object || layers.recall(note.object) || controls.recall(note.object);
    draw();
    return found && (!note.cue || layers.reviewTarget()?.cue === note.cue);
  },
});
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
    layers.paint();
    showLocations();
  }
  $("clock").textContent = fmt(clamp(v.currentTime));
  cuts.position(clamp(v.currentTime) / D, false);
  $("area").classList.toggle("whole", a === 0 && b === D);
  $("area").style.left = (a / D) * 100 + "%";
  $("area").style.width = ((b - a) / D) * 100 + "%";
  $("range").textContent = fmt(a) + " – " + fmt(b);
  $("frames").textContent =
    (b - a).toFixed(3) + " s  ·  帧 [" + Math.round(a * F) + ", " + Math.round(b * F) + ")";
  clearTimeout(timer);
  if (ready) timer = setTimeout(() => saveState().catch((e) => hint(errorMessage(e))), 120);
}
function seek(t: number) {
  targetTime = clamp(t);
  if (ready) {
    v.currentTime = clamp(t);
    controls.seek();
    draw();
  }
}
function select(l: number, r: number) {
  if (!D) return;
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
  if (D) cuts.position(clamp(v.currentTime) / D, true);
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
  setLoop(!loop);
};
function setLoop(active: boolean) {
  loop = active;
  $("loop", "button").setAttribute("aria-pressed", String(loop));
  $("loop", "button").title = loop ? "停止循环" : "循环选段";
  if (loop) {
    seek(a);
    layers.play();
  }
}
document.onkeydown = (e) => {
  if (!(e.target instanceof Element) || e.target.closest(".source-editor, dialog")) return;
  if (e.defaultPrevented || e.isComposing || e.target.closest("textarea,input,select,[contenteditable=true]")) return;
  if ((e.ctrlKey || e.metaKey) && !e.altKey && (e.code === "KeyZ" || e.code === "KeyY")) {
    e.preventDefault();
    $(e.shiftKey || e.code === "KeyY" ? "redo-cut" : "undo-cut", "button").click();
    return;
  }
  if (layers.key(e)) return;
  if (e.target.matches("textarea,input,select") || e.ctrlKey || e.metaKey || e.altKey) return;
  const shortcuts: Record<string, () => void> = {
    Space: toggle,
    ArrowLeft: () => step(-1),
    ArrowRight: () => step(1),
    KeyM: feedback.begin,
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
  ranged = false;
  drag = pos(e);
  seek(drag);
};
ruler.onpointermove = (e) => {
  if (drag === null) return;
  let t = pos(e);
  if (t !== drag) {
    ranged = true;
    a = Math.min(drag, t);
    b = Math.max(drag, t);
    seek(t);
  }
};
ruler.onpointerup = () => {
  if (drag !== null && !ranged) layers.inspectFrame();
  drag = null;
  draw();
};
ruler.onpointercancel = () => (drag = null);
function button(label: string, fn: () => void) {
  let x = document.createElement("button");
  x.textContent = label;
  x.onclick = fn;
  return x;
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
    s.cut ||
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
function load(s: ReadyStatus, selected?: string) {
  const old = ready ? v.currentTime : targetTime,
    all = b === D && a === 0,
    m = s.meta;
  ready = false;
  targetTime = old;
  v.pause();
  clearTimeout(timer);
  ver = s.version;
  cutId = s.cut?.id ?? "";
  hideFocus();
  D = m.duration;
  F = m.fps;
  if (all || a >= D) {
    a = 0;
    b = D;
  } else b = Math.min(b, D);
  controls.load(m.controls || [], D, m.layers.length + (m.audio?.length ?? 0));
  layers.load(s);
  cuts.load(s, selected);
  if (selected) {
    setLoop(false);
    a = 0;
    b = D;
  }
  document.title = m.title + " · CutRepo";
  $("title").textContent = m.title;
  $("total").textContent = "/ " + fmt(D);
  $("spec").textContent = m.canvas.join(" × ") + " · " + F + " FPS · 预览 " + m.size[1] + "p";
  $("chapters").replaceChildren(
    ...m.chapters.map(([t, name], i) =>
      button("0" + (i + 1) + "　" + name, () => select(t, m.chapters[i + 1]?.[0] ?? D)),
    ),
  );
  const src = playback(s);
  if (v.getAttribute("src") === src && v.readyState) {
    ready = true;
    seek(old);
    return;
  }
  v.onloadedmetadata = () => {
    ready = true;
    seek(targetTime);
  };
  v.onerror = () => hint("浏览器无法加载预览，请检查 H.264 支持。");
  v.src = src;
  v.load();
}
const preview = setupPreview();
function accept(s: Status) {
  preview(s);
  layers.status(s);
  controls.status(s);
  cuts.status(s);
  if (s.version && !s.layerError) settings(s);
  feedback.update(s);
}

async function poll(): Promise<void> {
  const epoch = generation;
  try {
    const response = await fetch("./status");
    if (response.status === 410) {
      $("status").textContent = "工程已关闭，请返回工程列表重新打开";
      return;
    }
    if (!response.ok) throw Error("读取工程失败");
    const s: Status = await response.json();
    if (epoch !== generation || cuts.hasDraft()) {
      setTimeout(poll, 150);
      return;
    }
    $("error").textContent = s.error || "";
    previewFocus(s);
    if (s.version && (s.version !== ver || (s.cut?.id ?? "") !== cutId) && !s.layerError) {
      if (cutId && !v.paused && s.layerRevision === layers.revision()) {
        setTimeout(poll, 250);
        return;
      }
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
      if (epoch !== generation || cuts.hasDraft()) {
        setTimeout(poll, 150);
        return;
      }
      load(s);
    }
    accept(s);
    if (!focusFrame.hidden && !s.preview?.paused) $("status").textContent = "● 当前帧已更新，正在渲染视频";
  } catch {
    $("status").textContent = "● 连接中断";
  }
  setTimeout(poll, 400);
}
poll();
