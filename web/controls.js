// The browser only knows the control descriptions and opaque project IDs.
function setupControls({ video, seek, current, fps }) {
  const el = (id) => document.getElementById(id);
  const still = el("still"),
    badge = el("badge"),
    panel = el("groups");
  const message = (text) => (el("message").textContent = text);
  let specs = [],
    values = {},
    dirty = false,
    saving = false,
    busy = false;
  let generation = 0,
    running = false,
    pending = false,
    url;
  const fields = new Map();

  function buttons() {
    el("apply").disabled = !dirty || saving || busy;
    el("discard").disabled = !dirty || saving;
    el("defaults").disabled = saving;
    panel.inert = saving;
    el("full").disabled = dirty;
  }

  function clearFrame() {
    generation++;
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
        try {
          const res = await fetch("/frame", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ ...current(), values }),
          });
          if (!res.ok) throw Error("预览请求失败");
          if (!res.headers.get("content-type").startsWith("image/")) {
            throw Error((await res.json()).error);
          }
          const blob = await res.blob();
          if (generation !== seq) continue;
          const old = url;
          url = URL.createObjectURL(blob);
          still.src = url;
          still.hidden = badge.hidden = false;
          if (old) URL.revokeObjectURL(old);
          message("当前帧已更新。应用后保存参数并重新生成带声音的预览。");
        } catch (err) {
          if (generation === seq && !pending) {
            clearFrame();
            message(err.message);
          }
        }
      }
    } finally {
      running = false;
    }
  }

  function preview() {
    video.pause();
    dirty = specs.some((s) => values[s.id] !== s.value);
    buttons();
    if (dirty) {
      if (still.hidden) message("正在试调当前帧…");
      paint();
    } else {
      clearFrame();
      message("已恢复已保存的画面。");
    }
  }

  function field(spec, parent) {
    const row = document.createElement("label");
    row.className = "field";
    const name = document.createElement("span");
    name.textContent = spec.label;
    row.append(name);
    const input = document.createElement(
      spec.kind === "select" ? "select" : "input",
    );
    input.dataset.key = spec.id;
    const display = document.createElement("output");
    if (spec.kind === "select") {
      for (const choice of spec.options) input.add(new Option(choice, choice));
    } else {
      input.type =
        { slider: "range", toggle: "checkbox" }[spec.kind] || spec.kind;
      if (spec.min !== undefined) {
        Object.assign(input, { min: spec.min, max: spec.max, step: spec.step });
      }
    }
    const sync = () => {
      const value = values[spec.id];
      if (spec.kind === "toggle") input.checked = value;
      else input.value = value;
      display.textContent = value;
    };
    fields.set(spec.id, sync);
    sync();
    input.oninput = () => {
      if (spec.min !== undefined && (!input.value || !input.validity.valid))
        return;
      const value =
        spec.kind === "toggle"
          ? input.checked
          : spec.min !== undefined
            ? input.valueAsNumber
            : input.value;
      values[spec.id] = value;
      display.textContent = value;
      preview();
    };
    input.onblur = sync;
    if (spec.kind === "color") row.append(display);
    row.append(input);
    if (spec.kind === "slider") row.append(display);
    parent.append(row);
  }

  function restore(key) {
    for (const spec of specs) {
      values[spec.id] = spec[key];
      fields.get(spec.id)();
    }
    preview();
  }

  function load(list) {
    const stale = dirty && !saving;
    clearFrame();
    specs = list;
    saving = dirty = false;
    el("inspector").hidden = !list.length;
    values = Object.fromEntries(list.map((s) => [s.id, s.value]));
    panel.replaceChildren();
    fields.clear();
    let group;
    for (const spec of specs) {
      if (!group || group.dataset.group !== spec.group) {
        group = document.createElement("div");
        group.dataset.group = spec.group;
        group.className = "group";
        const title = document.createElement("div");
        title.className = "row";
        const heading = document.createElement("h3");
        heading.textContent = spec.group;
        title.append(heading);
        if (spec.at != null) {
          const jump = document.createElement("button");
          jump.className = "jump right";
          jump.textContent = "定位  " + Number(spec.at).toFixed(2) + "s  ↗";
          jump.onclick = () => {
            video.pause();
            seek(Math.round(spec.at * fps()) / fps());
          };
          title.append(jump);
        }
        group.append(title);
        panel.append(group);
      }
      field(spec, group);
    }
    buttons();
    message(
      stale
        ? "工程已更改，已清除未应用的试调。"
        : "先点「定位」查看效果。拖动可试调，应用后写入工程。",
    );
  }

  el("defaults").onclick = () => restore("default");
  el("discard").onclick = () => restore("value");
  el("apply").onclick = async () => {
    saving = true;
    buttons();
    message("正在保存并更新视频…");
    try {
      const res = await fetch("/parameters", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ version: current().version, values }),
      });
      if (!res.ok) throw Error("保存失败");
      const result = await res.json();
      if (result.error) throw Error(result.error);
    } catch (err) {
      saving = false;
      buttons();
      message(err.message);
    }
  };
  return {
    load,
    seek: paint,
    canPlay() {
      if (dirty) message("请先应用或撤销试调，再播放视频。");
      return !dirty;
    },
    status(s) {
      busy = s.busy;
      if (saving && s.error) {
        saving = false;
        message("构建失败，请检查错误并重新应用。");
      }
      buttons();
    },
  };
}
