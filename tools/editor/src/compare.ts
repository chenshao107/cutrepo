import { $, errorMessage } from "./dom";

interface Side {
  image?: string;
  video?: string;
  error?: string;
  frame?: number;
  fps?: number;
}
interface Field { field: string; content?: boolean; before?: unknown; after?: unknown }
interface Change { name: string; kind: string; id: string | null; op: string; fields: Field[] }
export interface Comparison { left: Side; right: Side; time: number; changes: Change[] | null }

const types: Record<string, string> = {
  clip: "片段", layer: "图层", audio: "音频", effect: "效果", group: "编组", settings: "工程",
};
const names: Record<string, string> = {
  recording: "原片", sourceFrame: "原片入帧", parent: "所属组", anchor: "时间依据", clipId: "绑定片段", name: "名称", prototype: "原型",
  hidden: "隐藏", members: "成员", start: "起始帧", end: "结束帧", in_point: "素材入帧",
  out_point: "素材出帧", duration: "时长（帧）", x: "水平位置", y: "垂直位置", scale: "缩放",
  rotation: "旋转", opacity: "不透明度", visible: "显示", locked: "锁定", z: "层级",
  muted: "静音", volume: "音量", fade_in: "淡入", fade_out: "淡出", width: "宽度",
  height: "高度", fps: "帧率", background: "画布背景", preview_height: "预览高度",
  preset: "导出预设", crf: "CRF",
};

function show(value: unknown): string {
  if (value == null) return "—";
  if (typeof value === "boolean") return value ? "是" : "否";
  if (Array.isArray(value)) return value.join("、");
  return String(value);
}

function renderChanges(rows: Change[] | null) {
  const list = $("comparison-changes");
  list.replaceChildren();
  if (!rows?.length) {
    list.textContent = rows ? "可读取的对象属性相同。脚本逻辑或画面仍可能不同。" : "有版本加载失败，无法比较对象。";
    return;
  }
  for (const row of rows) {
    const block = document.createElement("div");
    const title = document.createElement("strong");
    title.textContent = row.op + " · " + (types[row.kind] ?? row.kind) + " · " + row.name;
    if (row.id) title.title = row.id;
    block.append(title);
    for (const f of row.fields) {
      const line = document.createElement("div");
      const key = f.field.split(".").at(-1)!;
      line.textContent = f.content ? "内容已修改 · " + key :
        (names[key] ?? key) + "　" + show(f.before) + " → " + show(f.after);
      block.append(line);
    }
    list.append(block);
  }
}

export function setupComparison(
  pick: HTMLSelectElement,
  hasDraft: () => boolean,
  compare: (time: number, other: string, seconds: number) => Promise<Comparison>,
) {
  const dialog = $("comparison", "dialog");
  const video = $("video", "video");
  const other = $("comparison-other", "select");
  const time = $("comparison-time", "input");
  const run = $("comparison-render", "button");
  const message = $("comparison-message");
  const stage = $("comparison-stage");
  const mode = $("comparison-mode", "select");
  const divider = $("comparison-divider", "input");
  const flip = $("comparison-flip", "button");
  const left = $("comparison-left", "img");
  const right = $("comparison-right", "img");
  const length = $("comparison-length", "select");
  const movies = [$("movie-a", "video"), $("movie-b", "video")];
  const playback = $("comparison-play", "button");
  const listen = $("comparison-listen", "button");
  let pending = false;
  let hearB = false;
  function audio() {
    movies[0].muted = hearB;
    movies[1].muted = !hearB;
    listen.textContent = hearB ? "试听 B · 切到 A" : "试听 A · 切到 B";
  }
  listen.onclick = () => { hearB = !hearB; audio(); };
  function pause() {
    for (const v of movies) v.pause();
    playback.textContent = "同步播放";
  }
  for (const v of movies) v.onended = pause;
  movies[0].ontimeupdate = () => {
    const [a, b] = movies;
    if (!a.paused && !b.paused && Math.abs(b.currentTime - a.currentTime) > .09) b.currentTime = a.currentTime;
  };
  playback.onclick = async () => {
    if (movies.some(v => !v.paused)) return pause();
    if (movies.some(v => v.ended)) for (const v of movies) v.currentTime = 0;
    try {
      await Promise.all(movies.filter(v => !v.hidden).map(v => v.play()));
      playback.textContent = "暂停";
    } catch { pause(); message.textContent = "请检查浏览器是否支持预览编码"; }
  };
  dialog.onclose = () => clear();

  function layout() {
    stage.dataset.mode = mode.value;
    divider.hidden = mode.value !== "wipe";
    flip.hidden = mode.value !== "flip";
    stage.style.setProperty("--divider", divider.value + "%");
    flip.textContent = stage.classList.contains("show-b") ? "正在看 B · 切换到 A" : "正在看 A · 切换到 B";
  }
  mode.onchange = divider.oninput = layout;
  flip.onclick = () => { stage.classList.toggle("show-b"); layout(); };
  $("comparison-close").onclick = () => dialog.close();

  function clear() {
    pause();
    for (const v of movies) { v.hidden = true; v.removeAttribute("src"); v.load(); }
    playback.hidden = listen.hidden = true;
    stage.hidden = true;
    $("comparison-modes").hidden = true;
    $("comparison-changes").replaceChildren();
    message.textContent = "";
    for (const image of [left, right]) image.removeAttribute("src");
  }
  other.onchange = time.oninput = clear;
  length.onchange = () => { clear(); run.textContent = length.value === "0" ? "重新取帧" : "生成对比片段"; };

  async function render() {
    if (pending || !time.reportValidity()) return;
    clear();
    if (!other.value && hasDraft()) {
      message.textContent = "当前有未保存的调整，请先应用或撤销。";
      return;
    }
    pending = length.disabled = run.disabled = time.disabled = other.disabled = true;
    message.textContent = "正在分别渲染两个版本…";
    try {
      const result = await compare(time.valueAsNumber, other.value, Number(length.value));
      if (!dialog.open) return;
      for (const [side, data, image] of [["A", result.left, left], ["B", result.right, right]] as const) {
        const v = movies[side === "A" ? 0 : 1];
        v.hidden = !data.video;
        if (data.video) v.src = data.video;
        image.hidden = !data.image;
        if (data.image) image.src = data.image;
        $("comparison-" + side).textContent = side + " · " +
          (data.error ?? ("第 " + data.frame + " 帧 · " + data.fps + " fps"));
      }
      stage.hidden = false;
      playback.hidden = !result.left.video && !result.right.video;
      listen.hidden = !result.left.video || !result.right.video;
      hearB = !result.left.video;
      audio();
      $("comparison-modes").hidden = !(result.left.image && result.right.image || result.left.video && result.right.video);
      if ($("comparison-modes").hidden) mode.value = "pair";
      stage.classList.remove("show-b");
      layout();
      message.textContent = "按成片时间 " + result.time + " 秒对齐 · 仅比较已保存的属性";
      renderChanges(result.changes);
    } catch (err) {
      message.textContent = errorMessage(err);
    } finally {
      pending = length.disabled = run.disabled = time.disabled = other.disabled = false;
    }
  }

  run.onclick = () => void render();
  $("checkpoint-compare").onclick = () => {
    if (pending || !pick.value) return;
    video.pause();
    length.value = "0"; run.textContent = "重新取帧";
    $("comparison-version").textContent = pick.selectedOptions[0].textContent;
    other.replaceChildren(new Option("当前磁盘版本", ""), ...Array.from(pick.options)
      .filter((o) => o.value !== pick.value).map((o) => new Option(o.text, o.value)));
    time.value = String(Number(video.currentTime.toFixed(7)));
    clear();
    dialog.showModal();
    void render();
  };
}
