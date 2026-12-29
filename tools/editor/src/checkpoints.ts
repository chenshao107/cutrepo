import { $, errorMessage } from "./dom";

interface Snapshot { id: string; label: string; time: string; notes: string[] }
interface Diff { against: string; changes: Record<string, string>; objects: string[] }

export function setupCheckpoints(hasDraft: () => boolean) {
  const section = $("checkpoints", "details");
  const pick = $("checkpoint-list", "select");
  const info = $("checkpoint-info");
  const restore = $("checkpoint-restore", "button");
  const label = $("checkpoint-label", "input");
  let against = "";

  async function request<T>(action: string, options: Record<string, string> = {}): Promise<T> {
    const response = await fetch("./checkpoint", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ action, ...options }),
    });
    if (response.status === 409) throw Error("工程已改变或正在渲染，请稍后重新核对。");
    if (!response.ok) throw Error("检查点操作失败，请检查文件和路径。");
    return response.json();
  }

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

  async function load() {
    const list = await request<Snapshot[]>("list");
    pick.replaceChildren(...list.map((v) => new Option(
      new Date(v.time).toLocaleString() + " · " + v.label + (v.notes.length ? " · " + v.notes.length + " 条反馈" : ""),
      v.id,
    )));
    await diff();
  }

  section.ontoggle = () => { if (section.open) void run(load); };
  pick.onchange = () => run(diff);
  $("checkpoint-refresh").onclick = () => run(diff);
  $("checkpoint-create").onclick = () => run(async () => {
    if (hasDraft()) throw Error("请先应用或撤销草稿。");
    await request("create", { label: label.value.trim() || "手动保存" });
    label.value = "";
    await load();
  });
  restore.onclick = () => {
    if (!confirm("恢复整个工程？将先备份当前版本，并移除上面列出的新增文件。")) return;
    void run(async () => {
      if (hasDraft()) throw Error("请先应用或撤销草稿。");
      const result = await request<{ backup: string }>("restore", { id: pick.value, against });
      await load();
      info.textContent = "已恢复。恢复前的版本已备份为 " + result.backup;
      restore.disabled = true;
    });
  };
}
