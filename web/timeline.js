// Ruler and player always refer to the last rendered cut. Stage source-frame
// ranges separately so a pending reorder never silently reinterprets a selection.
function setupTimeline({ video, current, select, controls, layers }) {
  const $ = (id) => document.getElementById(id);
  const strip = $("segments"),
    history = [];
  let source,
    cuts,
    index = 0,
    saving = false,
    busy = false,
    version;
  const equal = (x, y) => JSON.stringify(x) === JSON.stringify(y);
  const dirty = () => source && !equal(cuts, source.segments);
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
    const blocked = busy || saving || controls.dirty() || layers.dirty();
    const changed = dirty();
    const full = start === 0 && Math.round(end * source.fps) === total;
    const synced = !changed || aligned();
    let offset = 0, boundary = false;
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
      blocked ||
      !synced ||
      frame <= 0 ||
      frame >= total ||
      boundary;
    $("remove-range").disabled = $("keep-range").disabled =
      blocked || !synced || full || Math.round(start * source.fps) >= Math.round(end * source.fps);
    $("undo-cut").disabled = blocked || !history.length;
    $("original").disabled = blocked || equal(cuts, original());
    $("left").disabled = blocked || index === 0;
    $("right").disabled = blocked || index === cuts.length - 1;
    $("duplicate").disabled = blocked;
    $("remove-clip").disabled = blocked || cuts.length < 2;
    $("save-cut").disabled = blocked || !changed;
    $("trim-fields").disabled = blocked;
    $("cut-actions").hidden = !changed;
    $("discard-cut").disabled = saving;
    $("tools").inert = !!changed;
    layers.block(changed || saving || controls.dirty());
    const text = saving
      ? "正在渲染…"
      : changed
        ? "草稿 · 播放器仍显示已应用版本"
        : "已应用";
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
      item.style.flexGrow = b - a;
      item.textContent =
        String(i + 1).padStart(2, "0") +
        " · " +
        ((b - a) / source.fps).toFixed(2) +
        "s";
      item.title = "源帧 [" + a + ", " + b + ")";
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

  function change(next, i) {
    if (!next.length || equal(next, cuts)) return;
    video.pause();
    history.push({ cuts, index });
    cuts = next;
    index = i;
    draw();
  }

  // Intersect an output interval with each segment, preserving the source offsets.
  function slice(l, r) {
    let pos = 0,
      result = [];
    for (const [a, b] of cuts) {
      const start = Math.max(a, a + l - pos),
        end = Math.min(b, a + r - pos);
      if (start < end) result.push([start, end]);
      pos += b - a;
    }
    return result;
  }
  const at = (t) => Math.round(t * source.fps);
  $("split").onclick = () => {
    const frame = at(current().time),
      left = slice(0, frame);
    change([...left, ...slice(frame, Infinity)], left.length);
  };
  $("remove-range").onclick = () => {
    const { start, end } = current();
    const left = slice(0, at(start));
    change([...left, ...slice(at(end), Infinity)], left.length);
  };
  $("keep-range").onclick = () =>
    change(slice(at(current().start), at(current().end)), 0);
  $("original").onclick = () => change(original(), 0);
  $("undo-cut").onclick = () => {
    ({ cuts, index } = history.pop());
    draw();
  };
  $("discard-cut").onclick = () => {
    history.length = 0;
    cuts = source.segments;
    draw();
  };
  function move(delta) {
    const next = cuts.slice();
    next.splice(index, 1);
    next.splice(index + delta, 0, cuts[index]);
    change(next, index + delta);
  }
  $("left").onclick = () => move(-1);
  $("right").onclick = () => move(1);
  $("duplicate").onclick = () => {
    const next = cuts.slice();
    next.splice(index, 0, cuts[index]);
    change(next, index + 1);
  };
  $("remove-clip").onclick = () =>
    change(
      cuts.filter((_, i) => i !== index),
      index,
    );
  $("cut-fields").onsubmit = (e) => {
    e.preventDefault();
    const next = cuts.slice();
    next[index] = [$("in-frame").valueAsNumber, $("out-frame").valueAsNumber];
    change(next, index);
  };
  $("save-cut").onclick = async () => {
    video.pause();
    saving = true;
    update();
    try {
      const res = await fetch("/timeline", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ version, segments: cuts }),
      });
      if (!res.ok) throw Error("时间线保存失败，请确认工程版本和源帧范围。");
    } catch (err) {
      saving = false;
      update();
      $("cut-status").textContent = err.message;
    }
  };
  return {
    load(meta, rev) {
      const resetSelection = saving;
      source = meta.timeline;
      version = rev;
      saving = false;
      history.length = 0;
      $("edit").hidden = !source;
      if (source) {
        cuts = source.segments;
        draw();
      }
      return resetSelection;
    },
    update,
    status(s) {
      busy = s.busy;
      if (s.error) saving = false;
      update();
    },
  };
}
