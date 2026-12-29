import { $, errorMessage } from "./dom";
import type { Status } from "./model";

export function readOnly(s: Status): boolean {
  return s.busy || !!s.error || s.preview?.stale || s.preview?.paused;
}

export function setupPreview() {
  const mode = $("preview-mode", "select");
  const refresh = $("preview-refresh", "button");
  const resume = $("preview-resume", "button");
  const label = $("status");
  let pending = false;
  let error = "";

  async function send(action: string) {
    if (pending) return;
    pending = mode.disabled = refresh.disabled = resume.disabled = true;
    error = "";
    try {
      const response = await fetch("./preview", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ action }),
      });
      if (!response.ok) throw Error("预览操作失败，请重试");
    } catch (exc) {
      error = errorMessage(exc);
    } finally {
      pending = false;
    }
  }
  mode.onchange = () => void send(mode.value);
  refresh.onclick = () => void send("refresh");
  resume.onclick = () => void send("resume");

  return (s: Status) => {
    if (!s.preview) {
      label.textContent = "请重启 CutRepo 服务以启用预览控制";
      return;
    }
    const { paused, remaining, stale } = s.preview;
    if (!pending) {
      if (mode.value !== s.preview.mode) mode.value = s.preview.mode;
      mode.disabled = resume.disabled = false;
      refresh.disabled = s.busy;
    }
    resume.hidden = !paused;
    const time = Math.floor(remaining / 60) + ":" + String(remaining % 60).padStart(2, "0");
    const state = s.error ? "构建失败" : s.busy ? "正在渲染" :
      !s.version ? "等待首次预览" : stale ? "有修改待更新" : "预览已更新";
    const old = stale && s.version ? s.cut?.runs ? " · 即时播放" : " · 正在看旧版" : "";
    label.dataset.pending = String(paused || stale);
    label.textContent = error || (paused ? "Agent 批量编辑 " + time + " · " : "● ") + state + old;
    label.title = s.cut && !paused ? "主轨可继续剪辑。完整预览更新后可调整独立图层和脚本参数。" : readOnly(s) ? "当前只能审阅和写反馈。更新预览并结束暂停后可继续编辑。" : "";
  };
}
