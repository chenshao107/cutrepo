import { $ } from "./dom";
import type { Layers } from "./layers";
import type { Status } from "./model";

export type Travel = { op: "undo" | "redo" } | { op: "jump"; target: number };

export function setupHistory(layers: Layers, travel: (command: Travel) => void) {
  const panel = $("operation-history");
  const list = $("history-steps");
  const undo = $("undo-cut", "button"), redo = $("redo-cut", "button");
  let status: Status | undefined, locked = true, last = "";

  function step(direction: -1 | 1) {
    const local = layers.drafts();
    const next = local.index + direction;
    if (next >= 0 && next <= local.count) layers.goDraft(next);
    else travel({ op: direction < 0 ? "undo" : "redo" });
  }
  undo.onclick = () => step(-1);
  redo.onclick = () => step(1);

  function render() {
    if (!panel.matches(":popover-open")) return;
    const history = status?.history;
    const local = layers.drafts();
    const drafts = layers.draftLabels();
    const key = JSON.stringify([history, status?.historyError, local, locked, drafts]);
    if (key === last) return;
    last = key;
    list.replaceChildren();
    const rows = history?.entries ?? [];
    const index = rows.findIndex(row => row.id === history?.current);
    const info = $("history-info");
    info.textContent = status?.historyError || (!history ? "当前服务未提供操作历史，请更新服务。" :
      local.index ? "草稿尚未保存。选择更早的操作前会先保存草稿。" :
      history.boundary ? "工程已从外部修改。下一次编辑将重新开始记录。" :
      "点击操作回到当时的状态。回退后保存新操作会清除后续记录。");
    function add(label: string, time: string, offset: number, disabled: boolean, apply: () => void) {
      const button = document.createElement("button");
      button.type = "button";
      const text = document.createElement("span"), stamp = document.createElement("small");
      text.textContent = label;
      stamp.textContent = offset === 0 ? "当前" : time;
      button.title = label + "  " + time;
      button.disabled = disabled || offset === 0;
      if (!offset) button.setAttribute("aria-current", "step");
      if (offset > 0) button.classList.add("future");
      button.append(text, stamp);
      button.onclick = apply;
      list.append(button);
    }
    const saved = local.count ? rows.slice(0, index + 1) : rows;
    for (const [i, row] of saved.entries()) {
      const time = new Date(row.time).toLocaleTimeString("zh-CN", { hour12: false });
      const base = i === index && local.index > 0;
      add(row.label, time, i - index - local.index, base ? local.blocked : locked,
        () => base ? layers.goDraft(0) : travel({ op: "jump", target: row.id }));
    }
    if (!saved.length) add("编辑起点", "", -local.index, local.blocked, () => layers.goDraft(0));
    drafts.forEach((label, i) =>
      add(label, "草稿", i + 1 - local.index, local.blocked, () => layers.goDraft(i + 1)));
    $("history-count").textContent = (list.childElementCount - 1) + " 步";
    list.querySelector('[aria-current]')?.scrollIntoView({ block: "nearest" });
  }

  function update(blocked: boolean, state?: Status) {
    if (state) status = state;
    locked = blocked;
    const local = layers.drafts(), h = status?.history;
    undo.disabled = local.index ? local.blocked : locked || layers.dirty() || !status?.undoCut;
    redo.disabled = local.index < local.count ? local.blocked :
      locked || !!local.count || !h?.current || h.entries.at(-1)?.id === h.current;
    render();
  }
  panel.ontoggle = () => {
    if (!panel.matches(":popover-open")) return;
    const rect = $("history-open").getBoundingClientRect();
    panel.style.bottom = Math.max(12, window.innerHeight - rect.top + 6) + "px";
    panel.style.maxHeight = Math.max(170, rect.top - 20) + "px";
    last = "";
    render();
  };
  $("history-checkpoints").onclick = () => {
    panel.hidePopover();
    $("project-open").click();
    const section = $("checkpoints", "details");
    section.open = true;
    section.scrollIntoView({ block: "nearest" });
  };
  return { update };
}
