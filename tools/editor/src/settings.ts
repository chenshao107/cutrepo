import { setupCandidates } from "./candidates";
import { setupCheckpoints } from "./checkpoints";
import { readOnly } from "./preview";
import { $, errorMessage } from "./dom";
import type { ProjectSettings, ReadyStatus } from "./model";

export function setupSettings(otherDraft: () => boolean, saved: (s: ReadyStatus) => void) {
  const form = $("project-form", "form");
  const field = (key: string) => form.elements.namedItem(key) as HTMLInputElement | HTMLSelectElement;
  const format = $("format", "select");
  const info = $("project-info");
  const save = $("project-save", "button");
  const defaults = $("project-defaults", "button");
  const meter = $("meter", "button"), report = $("meter-result");
  let measuring = false;
  meter.onclick = async () => {
    if (!current || measuring) return;
    const source = version(current);
    measuring = true;
    report.textContent = "分析中…";
    refresh();
    try {
      const res = await fetch("./loudness", { method:"POST", headers: {"Content-Type":"application/json"},
        body: JSON.stringify({ version: current.version, revision: current.layerRevision }) });
      if (!res.ok) throw Error("请检查工程是否更新，稍后重试");
      const r = await res.json();
      report.textContent = !r.audio ? "无音轨" : !Number.isFinite(r.truePeak) ? "静音" :
        (r.overload ? "真峰值过高 · " : "") + (r.lufs ?? "—") + " LUFS · " + r.truePeak + " dBTP · LRA " + r.lra + " LU";
    } catch (e) { report.textContent = errorMessage(e); }
    finally {
      measuring = false;
      if (!current || source !== version(current)) report.textContent = "";
      refresh();
    }
  };
  const render = $("project-export", "button");
  const options = $("edition-options"), jobs = $("edition-results"), batch = $("edition-export", "button");
  const checked = () => Array.from(options.querySelectorAll("input:checked"), i => (i as HTMLInputElement).value);
  let catalog = "", lastResults = "";
  options.onchange = () => refresh();
  batch.onclick = () => void post("export", checked());

  function editions(s: ReadyStatus) {
    const specs = s.meta.deliveries ?? {};
    const serialized = JSON.stringify(specs);
    if (catalog !== serialized) {
      catalog = serialized;
      options.replaceChildren();
      $("editions").hidden = Object.keys(specs).length === 0;
      for (const [name, v] of Object.entries(specs)) {
        const box = document.createElement("input"), label = document.createElement("label");
        box.type = "checkbox"; box.value = name;
        const size = v.size?.join("×") ?? "工程尺寸";
        const range = v.start || v.end != null ? " · " + v.start + "–" + (v.end ?? "末尾") + " s" : "";
        label.append(box, name + " · " + v.preset + " · " + size + range + (v.cover != null ? " · 封面" : ""));
        options.append(label);
      }
    }
    const rows = s.delivery?.results ?? [];
    const signature = JSON.stringify(rows);
    if (signature === lastResults) return;
    lastResults = signature;
    jobs.replaceChildren();
    rows.forEach((row, i) => {
      const item = document.createElement("div");
      for (const kind of ["file","cover"] as const) {
        if (!row[kind]) continue;
        const link = document.createElement("a");
        link.textContent = row[kind]; link.href = "./export/" + i + "/" + kind;
        link.download = row[kind]; item.append(link);
      }
      if (row.error) {
        const retry = document.createElement("button");
        retry.textContent = "重试 " + row.name;
        retry.onclick = () => void post("export", [row.name]);
        item.append(retry, row.error);
      }
      jobs.append(item);
    });
  }
  let current: ReadyStatus | undefined;
  let base = "";
  let dirty = false;
  let pending = false;
  const candidates = setupCandidates(() => dirty || pending || otherDraft(), saved);
  setupCheckpoints(() => dirty || pending || otherDraft());
  const version = (s: ReadyStatus) => s.version + "/" + s.layerRevision;

  $("project-open").onclick = () => {
    $("video", "video").pause();
    $("project-dialog", "dialog").showModal();
  };

  $("project-close").onclick = () => $("project-dialog", "dialog").close();

  function refresh() {
    if (!current) return;
    const blocked = pending || readOnly(current) || otherDraft();
    const stale = dirty && base !== version(current);
    save.disabled = blocked || !dirty || stale;
    $("project-discard", "button").disabled = !dirty || pending;
    defaults.disabled = dirty || blocked;
    meter.disabled = measuring || defaults.disabled;
    render.disabled = defaults.disabled || !!current.delivery?.busy;
    batch.disabled = render.disabled || !checked().length;
    jobs.inert = render.disabled;
    options.inert = render.disabled;
    form.inert = pending;
    if (stale) info.textContent = "工程已更新，请撤销设置草稿后重试。";
    else if (otherDraft()) info.textContent = "请先处理其他未保存的调整。";
    else if (dirty && !info.textContent) info.textContent = "应用后可导出。更改画布请复查各图层位置。";
  }

  function describe() {
    format.value = field("width").value + "x" + field("height").value;
    if (format.selectedIndex < 0) format.value = "";
    const preset = field("preset").value;
    $("quality").hidden = field("crf").disabled = preset !== "delivery";
    $("codec").textContent = preset === "lossless"
      ? "画布原尺寸 · FFV1 + PCM · 文件较大"
      : preset === "review"
        ? "最高 540p · H.264 CRF 23 · AAC 128 kbps"
        : "画布原尺寸 · H.264 · AAC 48 kHz / 256 kbps";
    refresh();
  }

  function fill(values: ProjectSettings, reset = false) {
    if (!current) return;
    base = version(current);
    for (const [key, value] of Object.entries(values)) field(key).value = String(value);
    field("fps").disabled = current.fpsLocked;
    $("fps-lock").hidden = !current.fpsLocked;
    if (current.fpsLocked) field("fps").value = String(current.settings.fps);
    dirty = reset;
    info.textContent = "";
    describe();
  }

  $("project-reset").onclick = () => current && fill(current.meta.settingsDefaults, true);
  $("project-discard").onclick = () => current && fill(current.settings);
  form.oninput = (e) => {
    if (e.target === format) {
      if (!format.value) { field("width").focus(); return; }
      [field("width").value, field("height").value] = format.value.split("x") as [string, string];
    }
    dirty = true;
    info.textContent = "";
    describe();
  };

  async function post(action: "settings" | "defaults" | "export", editions?: string[]) {
    if (!current || pending || otherDraft() || base !== version(current)) return;
    const { version: id, layerRevision: revision, settings } = current;
    const values = Object.fromEntries(Object.entries(settings).map(([k, v]) => {
      const raw = field(k).value;
      return [k, field(k).disabled ? v : typeof v === "number" ? Number(raw) : raw];
    }));
    pending = true;
    refresh();
    try {
      const response = await fetch("./" + action, {
        method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ version: id, revision, values, editions }),
      });
      if (response.status === 409) throw Error("工程已更新，请撤销草稿后重试。");
      if (!response.ok) throw Error((await response.json()).error || "操作失败");
      if (action === "settings") {
        dirty = false;
        base = "";
        current = undefined;
      }
      info.textContent = { settings: "已应用", defaults: "仅影响此后创建的工程", export: "" }[action];
    } catch (error) {
      info.textContent = errorMessage(error);
    } finally {
      pending = false;
      refresh();
    }
  }
  form.onsubmit = (e) => { e.preventDefault(); if (!save.disabled) void post("settings"); };
  defaults.onclick = () => void post("defaults");
  render.onclick = () => void post("export");

  return (s: ReadyStatus) => {
    if (!current || version(s) !== version(current)) report.textContent = "";
    current = s;
    candidates(s);
    if (!dirty && base !== version(s)) fill(s.settings);
    editions(s);
    const job = s.delivery;
    $("delivery-state").textContent = job?.busy ? "正在导出 " + (job.active ?? "") + "…" : job?.error || "";
    const link = $("delivery-file", "a");
    link.hidden = !job?.file;
    if (job?.file) link.textContent = "下载上次导出 · output/" + job.file;
    refresh();
  };
}
