import { setupComparison, type Comparison } from "./compare";
import { $, errorMessage } from "./dom";

interface Snapshot { kind: "checkpoint" | "commit" | "legacy"; id: string; label: string; time: string; notes: string[] }
interface Diff { against: string; changes: Record<string, string>; objects: string[] }

export function setupCheckpoints(hasDraft: () => boolean) {
  const section = $("checkpoints", "details");
  const pick = $("checkpoint-list", "select");
  const info = $("checkpoint-info");
  const restore = $("checkpoint-restore", "button");
  const label = $("checkpoint-label", "input");
  let against = "";

  async function request<T>(action: string, options: Record<string, string | number> = {}): Promise<T> {
    const response = await fetch("./checkpoint", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ action, ...options }),
    });
    if (response.status === 409) throw Error("工程已改变或正在渲染，请稍后重新核对。");
    if (!response.ok) {
      const result = await response.json().catch(() => null);
      throw Error(result?.error || "检查点操作失败，请检查文件和路径。");
    }
    return response.json();
  }

  setupComparison(pick, hasDraft, (time, other, seconds) => request<Comparison>("compare", {
    id: pick.value, time, seconds, ...(other ? { other } : {}),
  }));

  async function run(task: () => Promise<void>) {
    if (section.inert) return;
    section.inert = true;
    restore.disabled = true;
    try {
      await task();
    } catch (err) {
      info.textContent = errorMessage(err);
    } finally {
      section.inert = false;
    }
  }

  async function diff() {
    if (!pick.value) {
      info.textContent = "暂无检查点";
      return;
    }
    const result = await request<Diff>("diff", { id: pick.value });
    const files = Object.entries(result.changes).map(([file, op]) => op + " · " + file);
    if (result.objects.length) files.push("对象 · " + result.objects.join("、"));
    info.textContent = files.join("\n") || "当前文件与此版本一致";
    against = result.against;
    restore.disabled = !files.length;
  }

  async function load(selected?: string) {
    const list = await request<Snapshot[]>("list");
    const kinds = { commit: "提交", checkpoint: "检查点", legacy: "旧版" };
    pick.replaceChildren(...list.map((v) => new Option(
      kinds[v.kind] + " · " + v.label + " · " + new Date(v.time).toLocaleString() + " · " + v.id.slice(0, 8) + (v.notes.length ? " · " + v.notes.length + " 条反馈" : ""),
      v.id,
    )));
    if (selected && list.some((v) => v.id === selected)) pick.value = selected;
    $("checkpoint-compare", "button").disabled = !pick.value;
    await diff();
  }

  const git = $("checkpoint-git", "button");
  git.onclick = async () => {
    const status = $("checkpoint-git-status");
    git.disabled = true;
    try {
      const response = await fetch("./git", {
        method: "POST", headers: { "Content-Type": "application/json" }, body: "{}",
      });
      if (!response.ok) throw Error((await response.json()).error || "请检查 VS Code 连接");
      status.textContent = "已发送到 VS Code。未装扩展时按 Ctrl+Shift+G。";
    } catch (err) {
      status.textContent = errorMessage(err);
    } finally {
      git.disabled = false;
    }
  };

  section.ontoggle = () => { if (section.open) void run(() => load()); };
  pick.onchange = () => run(diff);
  $("checkpoint-refresh").onclick = () => run(() => load(pick.value));
  $("checkpoint-create").onclick = () => run(async () => {
    if (hasDraft()) throw Error("请先应用或撤销草稿。");
    const saved = await request<Snapshot>("create", { label: label.value.trim() || "手动保存" });
    label.value = "";
    await load(saved.id);
  });
  restore.onclick = () => {
    if (!confirm("恢复整个工程？将先备份当前版本，并移除上面列出的新增文件。")) return;
    void run(async () => {
      if (hasDraft()) throw Error("请先应用或撤销草稿。");
      const result = await request<{ backup: string }>("restore", { id: pick.value, against });
      await load(pick.value);
      info.textContent = "已恢复。恢复前的版本已备份为 " + result.backup;
      restore.disabled = true;
    });
  };
}
