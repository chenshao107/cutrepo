import { iconButton } from "./icons";
import type { Metadata } from "./model";

export type GroupEdit =
  | { op: "create"; name: string; members: string[] }
  | { op: "duplicate" | "ungroup"; group: string }
  | { op: "transform" | "mix"; group: string; changes: Record<string, number | boolean> };

const folded = new Set<string>();

function button(parent: HTMLElement, label: string, run: () => void) {
  const b = document.createElement("button");
  b.type = "button";
  b.textContent = label;
  b.onclick = run;
  parent.append(b);
  return b;
}

// Group membership only affects the object tree. Compositing still uses global z.
export function groupTree(root: HTMLElement, meta: Metadata, change: (edit: GroupEdit) => void) {
  const nodes = new Map<string, HTMLElement>();
  const free = [...meta.layers, ...(meta.audio ?? [])].filter((i) => !i.parent);
  if (free.length > 1) {
    const create = document.createElement("details");
    create.className = "make-group";
    create.innerHTML = '<summary>新建编组</summary><input placeholder="组名" aria-label="组名" maxlength="64">';
    const checks = free.map((item) => {
      const label = document.createElement("label");
      const box = document.createElement("input");
      box.type = "checkbox";
      label.append(box, item.name);
      create.append(label);
      return box;
    });
    button(create, "编组", () => {
      const members = free.filter((_, i) => checks[i].checked).map((i) => i.id);
      if (members.length) change({ op: "create", name: create.querySelector("input")!.value.trim() || "编组", members });
    });
    root.append(create);
  }
  for (const [group, spec] of Object.entries(meta.objectGroups ?? {})) {
    const section = document.createElement("details");
    section.className = "track-group";
    section.open = !folded.has(group);
    section.ontoggle = () => section.open ? folded.delete(group) : folded.add(group);
    const title = document.createElement("summary");
    title.textContent = spec.name + " · " + spec.members.length + (spec.hidden ? " · 已隐藏" : "");
    section.append(title);
    const tools = document.createElement("div");
    tools.className = "group-actions";
    const transform = (changes: Record<string, number | boolean>) =>
      change({ op: "transform", group, changes });
    const visibility = spec.hidden ? "显示并恢复声音" : "隐藏并静音";
    iconButton(button(tools, visibility, () => transform({ hidden: !spec.hidden })),
      spec.hidden ? "eye-off" : "eye", visibility);
    if (spec.volume !== undefined) {
      const mix = (changes: Record<string, number | boolean>) => change({ op: "mix", group, changes });
      const level = document.createElement("input");
      level.type = "number"; level.min = "0"; level.max = "400"; level.step = "any";
      level.value = String(Number((spec.volume * 100).toFixed(4)));
      level.ariaLabel = spec.name + " 组音量百分比";
      level.onchange = () => {
        if (level.value && level.reportValidity()) mix({ volume: level.valueAsNumber / 100 });
      };
      const label = document.createElement("label");
      label.append(level, "%");
      tools.append(label);
      const mute = spec.muted ? "恢复组音" : "仅静音";
      iconButton(button(tools, mute, () => mix({ muted: !spec.muted })),
        spec.muted ? "muted" : "volume", mute);
    }
    iconButton(button(tools, "复制组", () => change({ op: "duplicate", group })), "copy-group", "复制组");
    if (!spec.scripted) button(tools, "解组", () => change({ op: "ungroup", group }));
    const form = document.createElement("form");
    form.innerHTML = '<label>ΔX<input type="number" name="dx" step="any" value="0" required></label>' +
      '<label>ΔY<input type="number" name="dy" step="any" value="0" required></label>' +
      '<label>缩放倍数<input type="number" name="scale" min="0.001" step="any" value="1" required></label>' +
      '<label>偏移帧<input type="number" name="frames" value="0" required></label><button>应用组变换</button>';
    form.onsubmit = (e) => {
      e.preventDefault();
      transform(Object.fromEntries(Array.from(form.querySelectorAll("input"), (i) => [i.name, i.valueAsNumber])));
    };
    const members = document.createElement("div");
    members.className = "group-members";
    const advanced = document.createElement("details");
    advanced.className = "group-transform";
    advanced.innerHTML = "<summary>整组变换</summary>";
    advanced.append(form);
    section.append(tools, advanced, members);
    nodes.set(group, members);
    root.append(section);
  }
  return nodes;
}
