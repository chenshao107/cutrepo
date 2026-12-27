// Ruler and player always refer to the last rendered cut. Stage source-frame
// ranges separately so a pending reorder never silently reinterprets a selection.
function setupTimeline({ video, current, select, controls, layers }) {
  const $ = (id) => document.getElementById(id);
  const strip = $("segments"),
    history = [];
  let source,
    cuts,
    ids,
    pending = false,
    message = "",
    index = 0,
    saving = false,
    busy = false,
    version;
  const equal = (x, y) => JSON.stringify(x) === JSON.stringify(y);
  const dirty = () =>
    source && (!equal(cuts, source.segments) || !equal(ids, source.ids));
  const frames = (list) => list.reduce((n, [a, b]) => n + b - a, 0);
  const original = () => [[0, source.frames]];

  // Splitting alone leaves the existing preview valid for further cuts.
  function coalesce(list) {
    const result = [];
    for (const [a, b] of list) {
      const last = result.at(-1);
      if (last && last[1] === a) last[1] = b;
      else result.push([a, b]);
    }
    return result;
  }
  const aligned = () => equal(coalesce(cuts), coalesce(source.segments));

  function update() {
    if (!source) return;
    const { time, start, end } = current();
    const frame = Math.round(time * source.fps);
    const total = frames(source.segments);
    const blocked =
      busy || pending || saving || controls.dirty() || layers.dirty();
    const changed = dirty();
    const full = start === 0 && Math.round(end * source.fps) === total;
    const synced = !changed || aligned();
    let offset = 0,
      boundary = false;
    for (const row of strip.children) {
      const [a, b] = cuts[Number(row.dataset.index)];
      if (offset === frame) boundary = true;
      row.classList.toggle(
        "playing",
        synced && offset <= frame && frame < offset + b - a,
      );
      offset += b - a;
    }
    $("split").disabled =
      blocked || !synced || frame <= 0 || frame >= total || boundary;
    $("remove-range").disabled = $("keep-range").disabled =
      blocked ||
      !synced ||
      full ||
      Math.round(start * source.fps) >= Math.round(end * source.fps);
    $("undo-cut").disabled = blocked || !history.length;
    $("original").disabled = blocked || equal(cuts, original());
    $("left").disabled = blocked || index === 0;
    $("right").disabled = blocked || index === cuts.length - 1;
    $("duplicate").disabled = blocked;
    $("remove-clip").disabled = blocked || cuts.length < 2;
    $("save-cut").disabled = blocked || !changed;
    $("trim-fields").disabled = blocked;
    $("cut-actions").hidden = !changed;
    $("discard-cut").disabled = pending || saving;
    $("tools").inert = !!changed;
    layers.block(changed || pending || saving || controls.dirty());
    const text =
      message ||
      (saving
        ? "正在渲染…"
        : changed
          ? "草稿 · 播放器仍显示已应用版本"
          : "已应用");
    if ($("cut-status").textContent !== text)
      $("cut-status").textContent = text;
  }

  function focus(i) {
    index = i;
    for (const row of strip.children)
      row.setAttribute("aria-pressed", Number(row.dataset.index) === i);
    const [a, b] = cuts[i];
    $("in-frame").value = a;
    $("out-frame").value = b;
    $("in-frame").max = b - 1;
    $("out-frame").min = a + 1;
    $("out-frame").max = source.frames;
    update();
  }

  function draw() {
    strip.replaceChildren();
    cuts.forEach(([a, b], i) => {
      const item = document.createElement("button");
      item.type = "button";
      item.dataset.index = i;
      item.dataset.clip = ids[i];
      item.style.flexGrow = b - a;
      item.textContent =
        String(i + 1).padStart(2, "0") +
        " · " +
        ((b - a) / source.fps).toFixed(2) +
        "s";
      item.title = ids[i] + " · 源帧 [" + a + ", " + b + ")";
      item.onclick = () => {
        focus(i);
        if (aligned()) {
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

  const draft = () => ({ ...source, segments: cuts, ids });
  async function change(op, args = {}) {
    if (pending || saving || busy) return;
    video.pause();
    message = "";
    pending = true;
    const base = version;
    update();
    try {
      const res = await fetch("./sequence", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          version,
          revision: layers.revision(),
          timeline: draft(),
          command: { op, id: ids[index], ...args },
        }),
      });
      if (!res.ok) throw Error("片段操作失败，请核对工程版本和帧范围");
      const next = await res.json();
      if (version !== base) return;
      history.push({ cuts, ids, index });
      cuts = next.timeline.segments;
      ids = next.timeline.ids;
      index = ids.indexOf(next.selected);
      draw();
    } catch (err) {
      message = err.message;
    } finally {
      pending = false;
      update();
    }
  }
  const at = (t) => Math.round(t * source.fps);
  const range = () => ({ start: at(current().start), end: at(current().end) });
  $("split").onclick = () => change("split", { start: at(current().time) });
  $("remove-range").onclick = () => change("remove", range());
  $("keep-range").onclick = () => change("keep", range());
  $("original").onclick = () => change("reset");
  $("undo-cut").onclick = () => {
    ({ cuts, ids, index } = history.pop());
    draw();
  };
  $("discard-cut").onclick = () => {
    history.length = 0;
    cuts = source.segments;
    ids = source.ids;
    draw();
  };
  $("left").onclick = () => change("move", { index: index - 1 });
  $("right").onclick = () => change("move", { index: index + 1 });
  $("duplicate").onclick = () => change("duplicate");
  $("remove-clip").onclick = () => change("delete");
  $("cut-fields").onsubmit = (e) => {
    e.preventDefault();
    change("trim", {
      start: $("in-frame").valueAsNumber,
      end: $("out-frame").valueAsNumber,
    });
  };
  $("save-cut").onclick = async () => {
    video.pause();
    saving = true;
    update();
    try {
      const res = await fetch("./timeline", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          version,
          revision: layers.revision(),
          timeline: draft(),
        }),
      });
      if (!res.ok) throw Error("时间线保存失败，请确认工程版本和源帧范围。");
    } catch (err) {
      saving = false;
      update();
      message = err.message;
    }
  };
  return {
    hasDraft: () => (dirty() || pending) && !saving,
    load(meta, rev) {
      const resetSelection = saving;
      source = meta.timeline;
      version = rev;
      saving = false;
      message = "";
      history.length = 0;
      $("edit").hidden = !source;
      if (source) {
        cuts = source.segments;
        ids = source.ids;
        draw();
      }
      return resetSelection;
    },
    update,
    clipAt(time) {
      if (!source) return null;
      let f = Math.floor(time * source.fps + 1e-7);
      for (const [i, [a, b]] of source.segments.entries()) {
        f -= b - a;
        if (f < 0) return source.ids[i];
      }
      return source.ids.at(-1);
    },
    status(s) {
      busy = s.busy;
      if (s.error) saving = false;
      update();
    },
  };
}
